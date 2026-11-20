"""LipReader: MediaPipe face landmarks -> inner-lip opening ratio."""

import os

import numpy as np
import pytest

from Visual.config import Config

MODEL = Config().lip_model_path
pytestmark = pytest.mark.skipif(not os.path.isfile(MODEL), reason="landmark model missing")


def test_opening_is_a_small_ratio_on_a_blank_face_box():
    from Visual.infrastructure.faces.lips import LipReader

    reader = LipReader(MODEL)
    frame = np.full((480, 640, 3), 128, np.uint8)
    value = reader.opening(frame, (200.0, 150.0, 360.0, 330.0))
    assert value is None or 0.0 <= value < 5.0


def test_box_outside_the_frame_is_still_answered_without_error():
    from Visual.infrastructure.faces.lips import LipReader

    reader = LipReader(MODEL)
    frame = np.zeros((480, 640, 3), np.uint8)
    reader.opening(frame, (600.0, 400.0, 700.0, 520.0))


class _Session:
    def __init__(self, path, providers=None, **_):
        self.providers = providers

    def get_inputs(self):
        return [type("Input", (), {"name": "input"})()]

    def get_providers(self):
        return list(self.providers)


def test_lips_run_on_the_gpu_when_the_service_runs_on_cuda(monkeypatch):
    # 2026-11-20 on the kiosk host: 1.8 ms per face on the GPU, 9.7 ms on the CPU; three faces
    # took 29 ms of a 34 ms camera frame on the CPU.
    from Visual.infrastructure.faces import lips

    preloaded = []
    monkeypatch.setattr(lips.ort, "InferenceSession", _Session)
    monkeypatch.setattr(lips.ort, "preload_dlls", lambda *a, **k: preloaded.append(True))
    gpu = lips.LipReader("face_landmarks.onnx", device="cuda")
    assert gpu._session.providers == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    assert preloaded and gpu.provider == "CUDAExecutionProvider"
    preloaded.clear()
    cpu = lips.LipReader("face_landmarks.onnx", device="cpu")
    assert cpu._session.providers == ["CPUExecutionProvider"] and not preloaded
