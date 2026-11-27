"""Unit tests for FaceEmbedder — ONNX face embedding wrapper."""

import numpy as np
import pytest


class TestFaceEmbedder:
    """Tests for FaceEmbedder. These use a real model when available,
    and verify the interface contract even without one."""

    def test_import_succeeds(self):
        from Visual.infrastructure.faces.embedder import FaceEmbedder
        assert FaceEmbedder is not None

    def test_init_raises_file_not_found_for_missing_model(self):
        from Visual.infrastructure.faces.embedder import FaceEmbedder
        with pytest.raises(FileNotFoundError, match="(?i)face embedder"):
            FaceEmbedder(model_path="/nonexistent/model.onnx", device="cpu")

    def test_init_succeeds_with_valid_model(self):
        """Skip if no model available — tests the constructor contract."""
        import os
        from Visual.infrastructure.faces.embedder import FaceEmbedder
        model_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "models", "face_embedder.onnx"
        )
        if not os.path.isfile(model_path):
            pytest.skip("No embedder model available")
        embedder = FaceEmbedder(model_path, device="cpu")
        assert embedder._session is not None


class _RecordingSession:
    """Stands in for the ONNX session: records the batch, returns one vector per face."""

    def __init__(self):
        self.batches = []

    def run(self, _outputs, feeds):
        batch = next(iter(feeds.values()))
        self.batches.append(batch.copy())
        return [np.ones((batch.shape[0], 4), np.float32)]


def _stub_embedder(preprocess="insightface"):
    from Visual.infrastructure.faces.embedder import FaceEmbedder

    embedder = FaceEmbedder.__new__(FaceEmbedder)
    embedder._input_size = (112, 112)
    embedder._session = _RecordingSession()
    embedder._input_name, embedder._output_name = "input", "output"
    embedder._preprocess = preprocess
    return embedder


def test_extract_aligns_when_landmarks_are_given():
    """Face-ID 2026-11-25: with landmarks the model sees the ArcFace-aligned crop."""
    import cv2

    from Visual.infrastructure.faces.align import ARCFACE_DST, align_arcface

    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
    landmarks = ARCFACE_DST * 2.0 + np.array([200.0, 100.0])
    box = (200.0, 100.0, 424.0, 324.0)
    embedder = _stub_embedder()

    embedder.extract(frame, [box], landmarks=[landmarks])
    embedder.extract(frame, [box])

    aligned, cropped = embedder._session.batches
    rgb = cv2.cvtColor(align_arcface(frame, landmarks), cv2.COLOR_BGR2RGB).astype(np.float32)
    expected = ((rgb - 127.5) / 127.5).transpose(2, 0, 1)[None]
    np.testing.assert_allclose(aligned, expected, atol=1e-5)
    crop = cv2.resize(cv2.cvtColor(frame[100:324, 200:424], cv2.COLOR_BGR2RGB), (112, 112))
    np.testing.assert_allclose(
        cropped, ((crop.astype(np.float32) - 127.5) / 127.5).transpose(2, 0, 1)[None], atol=1e-5
    )


def test_a_face_without_landmarks_falls_back_to_its_box():
    from Visual.infrastructure.faces.align import ARCFACE_DST

    frame = np.zeros((480, 640, 3), np.uint8)
    embedder = _stub_embedder()
    out = embedder.extract(
        frame, [(10, 10, 120, 120), (200, 100, 424, 324)],
        landmarks=[None, ARCFACE_DST * 2.0 + np.array([200.0, 100.0])],
    )
    assert len(out) == 2 and embedder._session.batches[0].shape == (2, 3, 112, 112)


def test_extract_accepts_landmarks_in_its_signature():
    import inspect

    from Visual.infrastructure.faces.embedder import FaceEmbedder

    assert "landmarks" in inspect.signature(FaceEmbedder.extract).parameters
