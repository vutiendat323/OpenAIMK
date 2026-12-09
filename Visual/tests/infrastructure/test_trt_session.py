"""TensorRT fp16 sessions for the per-frame face models (2026-12-06).

SCRFD-10g 320x320 2.85 -> 0.93 ms, the ArcFace R50 embedder (two faces) 5.26 -> 1.38 ms,
the landmark model 1.76 -> 1.04 ms per face, outputs 57 / 41 / 47 dB from the CUDA EP's
fp32 (output/gpu-stack-2026-12-06/). No GPU here: ONNX Runtime is faked.
"""

import pytest

from Visual.infrastructure import trt_session as tensorrt


class _Session:
    def __init__(self, path, sess_options=None, providers=None):
        self.path, self.sess_options, self.providers = path, sess_options, providers

    def get_providers(self):
        return [p[0] if isinstance(p, tuple) else p for p in self.providers]


def _libs(monkeypatch, available=True):
    loaded = []

    def load():
        if not available:
            raise ImportError("no tensorrt_libs")
        loaded.append(True)

    monkeypatch.setattr(tensorrt, "_load_tensorrt_libs", load)
    return loaded


SHAPES = {"input.1": ((1, 3, 112, 112), (2, 3, 112, 112), (8, 3, 112, 112))}
FALLBACK = ["CUDAExecutionProvider", "CPUExecutionProvider"]


def test_an_fp16_engine_with_one_profile_is_asked_for_before_the_fallback(
        tmp_path, monkeypatch):
    loaded = _libs(monkeypatch)
    monkeypatch.setattr(tensorrt.ort, "InferenceSession", _Session)
    session = tensorrt.tensorrt_fp16_session(
        "embedder.onnx", "options", FALLBACK, str(tmp_path / "trt" / "embedder"), SHAPES, "embed")
    assert loaded and session.path == "embedder.onnx" and session.sess_options == "options"
    name, options = session.providers[0]
    assert name == "TensorrtExecutionProvider" and session.providers[1:] == FALLBACK
    assert options == {
        "trt_fp16_enable": True,
        "trt_engine_cache_enable": True,
        "trt_engine_cache_path": str(tmp_path / "trt" / "embedder"),
        "trt_profile_min_shapes": "input.1:1x3x112x112",
        "trt_profile_opt_shapes": "input.1:2x3x112x112",
        "trt_profile_max_shapes": "input.1:8x3x112x112",
    }
    assert (tmp_path / "trt" / "embedder").is_dir()


def test_missing_tensorrt_libraries_give_no_session(tmp_path, monkeypatch, capsys):
    _libs(monkeypatch, available=False)
    monkeypatch.setattr(tensorrt.ort, "InferenceSession", _Session)
    assert tensorrt.tensorrt_fp16_session(
        "m.onnx", None, FALLBACK, str(tmp_path / "trt"), SHAPES, "embed") is None
    assert "[embed] TensorRT unavailable" in capsys.readouterr().out


def test_a_failed_engine_build_gives_no_session(tmp_path, monkeypatch, capsys):
    _libs(monkeypatch)

    def fail(path, sess_options=None, providers=None):
        raise RuntimeError("engine build failed")

    monkeypatch.setattr(tensorrt.ort, "InferenceSession", fail)
    assert tensorrt.tensorrt_fp16_session(
        "m.onnx", None, FALLBACK, str(tmp_path / "trt"), SHAPES, "face") is None
    out = capsys.readouterr().out
    assert "[face] TensorRT unavailable" in out and "engine build failed" in out


def test_tensorrt_that_onnx_runtime_drops_silently_gives_no_session(
        tmp_path, monkeypatch, capsys):
    _libs(monkeypatch)

    class _Dropped(_Session):
        def get_providers(self):
            return list(FALLBACK)

    monkeypatch.setattr(tensorrt.ort, "InferenceSession", _Dropped)
    assert tensorrt.tensorrt_fp16_session(
        "m.onnx", None, FALLBACK, str(tmp_path / "trt"), SHAPES, "lips") is None
    assert "[lips] TensorRT unavailable" in capsys.readouterr().out


@pytest.mark.parametrize("shapes, spec", [
    ({"input_12": ((1, 256, 256, 3),) * 3}, "input_12:1x256x256x3"),
    ({"a": ((1, 2),) * 3, "b": ((1, 3),) * 3}, "a:1x2,b:1x3"),
])
def test_profiles_name_every_input(tmp_path, monkeypatch, shapes, spec):
    _libs(monkeypatch)
    monkeypatch.setattr(tensorrt.ort, "InferenceSession", _Session)
    session = tensorrt.tensorrt_fp16_session(
        "m.onnx", None, FALLBACK, str(tmp_path / "trt"), shapes, "x")
    options = session.providers[0][1]
    assert options["trt_profile_min_shapes"] == options["trt_profile_max_shapes"] == spec
