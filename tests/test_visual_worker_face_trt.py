"""The kiosk runs Visual's face models on TensorRT fp16 (2026-12-06).

SCRFD, the face embedder and the landmark model: a frame with two faces 15.4 -> 7.4 ms, outputs
41-57 dB from fp32 (output/gpu-stack-2026-12-06/). TREND_FACE_TENSORRT=0 keeps the CUDA EP.
"""

from pathlib import Path

from trendcoffee.visual_worker import face_tensorrt_cache


def test_the_kiosk_runs_the_face_models_on_tensorrt_with_engines_under_runtime():
    root = Path("/kiosk")
    assert face_tensorrt_cache({}, root) == str(root / ".runtime/models/face_trt16")


def test_trend_face_tensorrt_0_keeps_the_cuda_ep():
    assert face_tensorrt_cache({"TREND_FACE_TENSORRT": "0"}, Path("/kiosk")) == ""
    assert face_tensorrt_cache({"TREND_FACE_TENSORRT": " 0 "}, Path("/kiosk")) == ""
