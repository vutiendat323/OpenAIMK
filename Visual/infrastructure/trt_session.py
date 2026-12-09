"""TensorRT fp16 sessions for the per-frame face models (ONNX Runtime's TensorRT EP).

2026-12-06 on the kiosk RTX 3060 (output/gpu-stack-2026-12-06/ in the workspace): SCRFD-10g
at 320x320 2.85 -> 0.93 ms, the ArcFace R50 embedder on two faces 5.26 -> 1.38 ms, the
landmark model 1.76 -> 1.04 ms per face; outputs 57 / 41 / 47 dB from the CUDA EP's fp32.
A frame with two faces took 15.4 -> 7.4 ms, and the GPU it frees is the one the voice
gate's separator shares (an AV call beside it 519 instead of 732 ms). Light-ASD keeps its
own fp32 engine (`active_speaker/light_asd.py`).
"""
from __future__ import annotations

import os
from typing import Mapping, Sequence

import onnxruntime as ort

# input name -> (min, opt, max) shape of the engine's one optimisation profile
Profile = Mapping[str, tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]]


def _load_tensorrt_libs() -> None:
    """Loads NVIDIA's TensorRT libraries (the `tensorrt-cu13-libs` wheel); ImportError without."""
    import tensorrt_libs  # noqa: F401  its import loads libnvinfer and the ONNX parser


def input_name(model_path: str) -> str:
    """The model's first input, read from a CPU session (an engine profile names its inputs)."""
    return ort.InferenceSession(model_path, providers=["CPUExecutionProvider"]).get_inputs()[0].name


def tensorrt_fp16_session(model_path: str, options, fallback: Sequence, cache_dir: str,
                          profile: Profile, label: str):
    """A session on a TensorRT fp16 engine (kept in `cache_dir`, built on first use: 30-70 s)
    with `fallback` behind it, or None (printed) when TensorRT cannot run the model; the caller
    then builds its usual session."""
    def spec(i: int) -> str:
        return ",".join(f"{name}:{'x'.join(map(str, shapes[i]))}"
                        for name, shapes in profile.items())

    try:
        _load_tensorrt_libs()
        os.makedirs(cache_dir, exist_ok=True)
        trt = ("TensorrtExecutionProvider", {
            "trt_fp16_enable": True,
            "trt_engine_cache_enable": True,
            "trt_engine_cache_path": str(cache_dir),
            "trt_profile_min_shapes": spec(0),
            "trt_profile_opt_shapes": spec(1),
            "trt_profile_max_shapes": spec(2),
        })
        session = ort.InferenceSession(model_path, sess_options=options,
                                       providers=[trt, *fallback])
    except Exception as e:  # noqa: BLE001 - the CUDA EP runs the model as before
        print(f"[{label}] TensorRT unavailable ({type(e).__name__}: {e}); using CUDA")
        return None
    if session.get_providers()[0] != "TensorrtExecutionProvider":
        # ONNX Runtime drops a provider it cannot load without raising.
        print(f"[{label}] TensorRT unavailable (ONNX Runtime did not load it); using CUDA")
        return None
    return session
