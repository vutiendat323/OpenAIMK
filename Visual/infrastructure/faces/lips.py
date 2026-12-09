"""Lip opening from MediaPipe face landmarks (ONNX, Apache-2.0).

Model: Google's Face Landmarker landmark network converted to ONNX
(huggingface.co/naklitechie/face-landmarks-onnx): a 256x256 RGB [0, 1] face
crop in, 478 (x, y, z) points out.  On the kiosk host (2026-11-20) 1.8 ms per face on
the GPU, 9.7 ms on the CPU.
"""
from __future__ import annotations

import cv2
import numpy as np
import onnxruntime as ort

from Visual.infrastructure.trt_session import input_name, tensorrt_fp16_session

_SIZE = 256
_UP, _LO, _LEFT, _RIGHT = 13, 14, 78, 308  # inner lips
_CROP_SCALE = 1.5  # MediaPipe's face-box expansion


class LipReader:
    """Inner-lip gap over inner-lip width for one face box."""

    def __init__(self, model_path: str, device: str = "cpu", tensorrt_cache: str | None = None):
        # GPU when the service runs on CUDA (2026-11-20): on the CPU three faces took 29 ms of
        # a 34 ms camera frame, and the track loop also feeds Trend's "others talking" signal.
        if device == "cuda":
            ort.preload_dlls()  # as Light-ASD: ORT may not find the pip CUDA libraries itself
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        else:
            providers = ["CPUExecutionProvider"]
        # TensorRT fp16 with a cache (2026-12-06: 1.76 -> 1.04 ms per face); else the CUDA EP.
        self._session = None
        if device == "cuda" and tensorrt_cache:
            self._session = tensorrt_fp16_session(
                model_path, None, providers, tensorrt_cache,
                {input_name(model_path): ((1, _SIZE, _SIZE, 3),) * 3}, "lips")
        if self._session is None:
            self._session = ort.InferenceSession(model_path, providers=providers)
        self.provider = self._session.get_providers()[0]
        print(f"[lips] face landmarks on {self.provider}")
        self._input = self._session.get_inputs()[0].name
        self._dst = np.float32([[0, 0], [_SIZE, 0], [0, _SIZE]])

    def opening(self, frame_bgr: np.ndarray, box) -> float | None:
        x1, y1, x2, y2 = box[:4]
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        half = _CROP_SCALE * max(x2 - x1, y2 - y1) / 2
        if half <= 0:
            return None
        src = np.float32([[cx - half, cy - half], [cx + half, cy - half], [cx - half, cy + half]])
        crop = cv2.warpAffine(frame_bgr, cv2.getAffineTransform(src, self._dst),
                              (_SIZE, _SIZE), borderMode=cv2.BORDER_CONSTANT)
        rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB).astype(np.float32)[None] / 255.0
        points = self._session.run(None, {self._input: rgb})[0].reshape(-1, 3)[:, :2]
        width = float(np.linalg.norm(points[_LEFT] - points[_RIGHT]))
        if width < 1.0:
            return None
        return float(np.linalg.norm(points[_UP] - points[_LO])) / width
