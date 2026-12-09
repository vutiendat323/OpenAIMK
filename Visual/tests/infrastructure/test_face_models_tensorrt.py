"""SCRFD, the face embedder and the landmark model on TensorRT fp16 (2026-12-06).

Each asks `trt_session.tensorrt_fp16_session` for an engine with its own input shapes when a
TensorRT cache is given on CUDA, and builds its usual session when that gives None. No GPU:
the TensorRT session is faked (a CPU session or a stand-in).
"""

import os

import numpy as np
import onnxruntime as ort
import pytest

from Visual.config import Config

CFG = Config()
CUDA = ["CUDAExecutionProvider", "CPUExecutionProvider"]


def _cpu_session(path, options=None):
    return ort.InferenceSession(path, sess_options=options, providers=["CPUExecutionProvider"])


def _asking(monkeypatch, module, answer):
    """Fakes `module.tensorrt_fp16_session`: records what it is asked, returns answer(path)."""
    asked = []

    def fake(model_path, options, fallback, cache_dir, profile, label):
        asked.append(dict(model_path=model_path, fallback=list(fallback), cache_dir=cache_dir,
                          profile=dict(profile), label=label))
        return answer(model_path, options)

    monkeypatch.setattr(module, "tensorrt_fp16_session", fake)
    return asked


@pytest.mark.skipif(not os.path.isfile(CFG.scrfd_model), reason="SCRFD model missing")
def test_scrfd_asks_for_an_engine_of_its_input_size_and_uses_it(tmp_path, monkeypatch):
    from Visual.infrastructure.faces import scrfd

    asked = _asking(monkeypatch, scrfd, _cpu_session)
    det = scrfd.SCRFDFaceDetector(CFG.scrfd_model, input_size=(320, 320), device="cuda",
                                  tensorrt_cache=str(tmp_path / "scrfd"))
    assert asked == [dict(model_path=CFG.scrfd_model, fallback=CUDA,
                          cache_dir=str(tmp_path / "scrfd"),
                          profile={"input.1": ((1, 3, 320, 320),) * 3}, label="face")]
    assert det.detect(np.zeros((480, 640, 3), np.uint8)) == []


@pytest.mark.skipif(not os.path.isfile(CFG.scrfd_model), reason="SCRFD model missing")
def test_scrfd_without_tensorrt_or_its_cache_builds_its_usual_session(tmp_path, monkeypatch):
    from Visual.infrastructure.faces import scrfd

    asked = _asking(monkeypatch, scrfd, lambda path, options: None)
    built = []
    real = ort.InferenceSession
    monkeypatch.setattr(scrfd.ort, "InferenceSession",
                        lambda path, sess_options=None, providers=None:
                        built.append(providers) or real(path, sess_options=sess_options,
                                                        providers=["CPUExecutionProvider"]))
    scrfd.SCRFDFaceDetector(CFG.scrfd_model, input_size=(320, 320), device="cuda",
                            tensorrt_cache=str(tmp_path / "scrfd"))
    assert len(asked) == 1 and built[-1] == CUDA  # TensorRT said no: the CUDA EP
    asked.clear()
    scrfd.SCRFDFaceDetector(CFG.scrfd_model, input_size=(320, 320), device="cuda")
    scrfd.SCRFDFaceDetector(CFG.scrfd_model, input_size=(320, 320), device="cpu",
                            tensorrt_cache=str(tmp_path / "scrfd"))
    assert asked == []  # no cache, or the CPU: never TensorRT


class _EmbedSession:
    """An embedder stand-in: embedding i of a batch is the one-hot vector of its row index."""

    def __init__(self):
        self.batches = []

    def get_inputs(self):
        return [type("I", (), {"name": "input.1"})()]

    def get_outputs(self):
        return [type("O", (), {"name": "683"})()]

    def get_providers(self):
        return ["TensorrtExecutionProvider", *CUDA]

    def run(self, names, feed):
        batch = feed["input.1"]
        self.batches.append(len(batch))
        out = np.zeros((len(batch), 512), np.float32)
        out[np.arange(len(batch)), (batch[:, 0, 0, 0] * 100).round().astype(int) % 512] = 1.0
        return [out]


@pytest.mark.skipif(not os.path.isfile(CFG.embedder_model_path), reason="embedder missing")
def test_the_embedder_asks_for_a_batch_profile_and_runs_big_batches_in_chunks(
        tmp_path, monkeypatch):
    from Visual.infrastructure.faces import embedder

    stand_in = _EmbedSession()
    asked = _asking(monkeypatch, embedder, lambda path, options: stand_in)
    emb = embedder.FaceEmbedder(CFG.embedder_model_path, device="cuda",
                                tensorrt_cache=str(tmp_path / "embedder"))
    assert asked[0]["profile"] == {
        "input.1": ((1, 3, 112, 112), (2, 3, 112, 112), (8, 3, 112, 112))}
    assert asked[0]["label"] == "embed" and asked[0]["fallback"] == CUDA
    # Ten faces: the engine takes at most 8 at once; embeddings come back in face order.
    frame = np.zeros((480, 640, 3), np.uint8)
    for i in range(10):
        frame[:, i * 60:(i + 1) * 60] = 128 + 10 * i
    boxes = [(i * 60 + 5, 100, i * 60 + 55, 160) for i in range(10)]
    stand_in.batches.clear()
    got = emb.extract(frame, boxes)
    assert stand_in.batches == [8, 2] and len(got) == 10
    assert len({int(np.argmax(e)) for e in got}) == 10  # ten different faces, each its own


@pytest.mark.skipif(not os.path.isfile(CFG.lip_model_path), reason="landmark model missing")
def test_the_lip_reader_asks_for_a_one_face_profile(tmp_path, monkeypatch):
    from Visual.infrastructure.faces import lips

    monkeypatch.setattr(lips.ort, "preload_dlls", lambda *a, **k: None)
    asked = _asking(monkeypatch, lips, _cpu_session)
    reader = lips.LipReader(CFG.lip_model_path, device="cuda",
                            tensorrt_cache=str(tmp_path / "lips"))
    assert asked == [dict(model_path=CFG.lip_model_path, fallback=CUDA,
                          cache_dir=str(tmp_path / "lips"),
                          profile={"input_12": ((1, 256, 256, 3),) * 3}, label="lips")]
    value = reader.opening(np.full((480, 640, 3), 128, np.uint8), (200.0, 150.0, 360.0, 330.0))
    assert value is None or 0.0 <= value < 5.0


@pytest.mark.skipif(not os.path.isfile(CFG.scrfd_model), reason="SCRFD model missing")
def test_scrfd_profile_is_height_by_width(tmp_path, monkeypatch):
    # input_size is (width, height); the engine's input is NCHW (review 2026-12-06).
    from Visual.infrastructure.faces import scrfd

    asked = _asking(monkeypatch, scrfd, _cpu_session)
    scrfd.SCRFDFaceDetector(CFG.scrfd_model, input_size=(320, 256), device="cuda",
                            tensorrt_cache=str(tmp_path / "scrfd"))
    assert asked[0]["profile"] == {"input.1": ((1, 3, 256, 320),) * 3}


@pytest.mark.skipif(not os.path.isfile(CFG.embedder_model_path), reason="embedder missing")
def test_the_embedder_on_tensorrt_does_not_warn_that_cuda_is_missing(
        tmp_path, monkeypatch, caplog):
    from Visual.infrastructure.faces import embedder

    _asking(monkeypatch, embedder, lambda path, options: _EmbedSession())
    embedder.FaceEmbedder(CFG.embedder_model_path, device="cuda",
                          tensorrt_cache=str(tmp_path / "embedder"))
    assert "CUDA requested but not available" not in caplog.text
