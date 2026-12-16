"""Light-ASD active-speaker detection: ONNX Runtime provider (CPU or CUDA).

The exported ONNX graph already contains the model's own audio/visual
frontends and the softmax classifier (see tools/export_light_asd.py); this
module only prepares its two inputs and validates the artifact + manifest
pair written at export time.  It never imports the upstream Light-ASD
checkout or torch -- that belongs to the exporter, at export time only.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os

import numpy as np
import onnxruntime as ort

# Fixed preprocessing contract (spec section 5): one 1.0 s / 16 kHz window,
# 240 zero samples appended before framing so the MFCC gives exactly 100 rows.
_SAMPLE_RATE = 16000
_PAD_SAMPLES = 240
_NUM_CEP = 13
_WIN_LEN = 0.025
_WIN_STEP = 0.01


def prepare_audio(pcm16: np.ndarray) -> np.ndarray:
    """MFCC features for one 1.0 s PCM window: float32 (1, 100, 13).

    Computed from raw int16 amplitudes (not amplitude-normalized floats), on
    240 zero samples appended only for this computation -- python_speech_features'
    own frame padding never kicks in, so exactly 100 frames come out.
    """
    # python_speech_features 0.6 `mfcc` (the manifest's library), its steps in its order, with the
    # filterbank, DCT and lifter built once by `_mfcc_tables`. 2026-11-21, per window: the library
    # 1.51 ms, numpy below 0.42 ms, the Rust module `asd_mfcc` (Visual/native/asd_mfcc, built with
    # maturin; it releases the GIL) 0.22 ms; both differ from the library by at most 4.7e-10.
    # Tests hold both to the library's output; without the module numpy runs.
    fb, dct, lift = _mfcc_tables()
    if _rust_mfcc is not None:
        pcm = np.ascontiguousarray(pcm16, dtype=np.int16)
        return np.asarray(_rust_mfcc.mfcc(pcm, fb, dct, lift), dtype=np.float32)[None]
    fb, dct, lift = _mfcc_tables()
    padded = np.concatenate([pcm16.astype(np.float64), np.zeros(_PAD_SAMPLES, dtype=np.float64)])
    signal = np.append(padded[0], padded[1:] - _PREEMPH * padded[:-1])
    frames = np.lib.stride_tricks.sliding_window_view(signal, _FRAME_LEN)[::_FRAME_STEP]
    pspec = 1.0 / _NFFT * np.square(np.absolute(np.fft.rfft(frames, _NFFT)))
    eps = np.finfo(float).eps
    energy = np.sum(pspec, 1)
    energy = np.where(energy == 0, eps, energy)
    feat = np.dot(pspec, fb.T)
    feat = np.where(feat == 0, eps, feat)
    feat = lift * np.dot(np.log(feat), dct)
    feat[:, 0] = np.log(energy)
    return feat[None].astype(np.float32)


try:
    import asd_mfcc as _rust_mfcc  # Visual/native/asd_mfcc (optional)
except ImportError:
    _rust_mfcc = None

_PREEMPH = 0.97
_NFFT = 512
_NFILT = 26
_CEPLIFTER = 22
_FRAME_LEN = round(_WIN_LEN * _SAMPLE_RATE)   # 400; 1 s + 240 pad gives exactly 100 frames
_FRAME_STEP = round(_WIN_STEP * _SAMPLE_RATE)  # 160


@functools.lru_cache(maxsize=1)
def _mfcc_tables():
    """python_speech_features' own mel filterbank, its orthonormal DCT-II as a matrix (first 13
    columns) and its cepstral lifter."""
    from python_speech_features.base import get_filterbanks  # see requirements-asd.txt
    from scipy.fftpack import dct

    fb = get_filterbanks(_NFILT, _NFFT, _SAMPLE_RATE, 0, _SAMPLE_RATE / 2)
    basis = np.ascontiguousarray(dct(np.eye(_NFILT), type=2, axis=1, norm="ortho")[:, :_NUM_CEP])
    n = np.arange(_NUM_CEP)
    lift = 1 + (_CEPLIFTER / 2.0) * np.sin(np.pi * n / _CEPLIFTER)
    return fb, basis, lift


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_manifest(model_path: str) -> dict:
    manifest_path = model_path + ".json"
    if not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"no manifest next to {model_path}: expected {manifest_path}")
    with open(manifest_path) as f:
        manifest = json.load(f)
    expected = manifest.get("artifact_sha256")
    if expected != _sha256(model_path):
        raise ValueError(f"{model_path} does not match artifact_sha256 in {manifest_path}")
    return manifest


def _load_tensorrt_libs() -> None:
    """Loads NVIDIA's TensorRT libraries (the `tensorrt-cu13-libs` wheel); ImportError without."""
    import tensorrt_libs  # noqa: F401  its import loads libnvinfer and the ONNX parser


def _tensorrt_session(model_path, options, cuda_providers, cache_dir):
    """A TensorRT fp32 session, or None (printed) when TensorRT cannot run this model.

    2026-11-21 (output/asd-tensorrt-2026-11-21/): 3.5 ms per window against 8.8 ms on the CUDA
    EP; on the staff calibration captures F1/precision/recall unchanged, max probability diff
    0.0027 (TensorRT may use TF32, which the CUDA EP keeps off)."""
    try:
        _load_tensorrt_libs()
        os.makedirs(cache_dir, exist_ok=True)
        trt = ("TensorrtExecutionProvider", {
            "trt_fp16_enable": False,
            "trt_engine_cache_enable": True,
            "trt_engine_cache_path": str(cache_dir),
        })
        session = ort.InferenceSession(
            model_path, sess_options=options, providers=[trt, *cuda_providers])
    except Exception as e:  # noqa: BLE001 - the CUDA EP runs the model as before
        print(f"[asd] TensorRT unavailable ({type(e).__name__}: {e}); using CUDA")
        return None
    if session.get_providers()[0] != "TensorrtExecutionProvider":
        # ONNX Runtime drops a provider it cannot load without raising.
        print("[asd] TensorRT unavailable (ONNX Runtime did not load it); using CUDA")
        return None
    return session


class LightASD:
    """Active-speaker probabilities from one 1.0 s audio window and 25 face crops."""

    def __init__(self, model_path: str, device: str = "cpu", tensorrt_cache: str | None = None):
        """*tensorrt_cache* (CUDA only): run on TensorRT, fp32, keeping the built engine in that
        directory (the first build takes about 30 s). When TensorRT cannot run, the model runs
        on the CUDA EP as without it, after a printed warning."""
        # Fail the load, not the first inference, when the optional MFCC
        # dependency is missing: main then reports ASD unavailable, not ready.
        import python_speech_features  # noqa: F401  see requirements-asd.txt
        self.manifest = _load_manifest(model_path)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        if device == "cuda":
            # Load CUDA/cuDNN from the pip nvidia packages ourselves: without
            # torch imported first, ORT could not find libcublasLt and fell
            # back to one CPU thread (~150 ms per window).
            ort.preload_dlls()
            # TF32 off: measured max diff vs CPU 3.6e-7 on this model.
            providers = [("CUDAExecutionProvider", {"use_tf32": 0}), "CPUExecutionProvider"]
        else:
            providers = ["CPUExecutionProvider"]
        self._session = None
        if device == "cuda" and tensorrt_cache:
            self._session = _tensorrt_session(model_path, options, providers, tensorrt_cache)
        if self._session is None:
            self._session = ort.InferenceSession(
                model_path, sess_options=options, providers=providers)
        if device == "cuda" and self._session.get_providers()[0] not in (
                "TensorrtExecutionProvider", "CUDAExecutionProvider"):
            # Never run a silently slower model: main reports ASD unavailable.
            raise RuntimeError(
                f"Light-ASD asked for CUDA but ONNX Runtime gave "
                f"{self._session.get_providers()[0]}")
        print(f"[asd] Light-ASD on {self._session.get_providers()[0]}")
        self._audio_input, self._visual_input = (i.name for i in self._session.get_inputs())
        self._output = self._session.get_outputs()[0].name

    def prepare_audio(self, pcm16: np.ndarray) -> np.ndarray:
        """Compute MFCC features once so multiple faces share one audio pass."""
        if pcm16.shape != (16000,) or pcm16.dtype != np.int16:
            raise ValueError(f"pcm16 must be int16 (16000,), got {pcm16.dtype} {pcm16.shape}")
        return prepare_audio(pcm16)

    def predict_with_audio(self, audio: np.ndarray, crops: np.ndarray) -> np.ndarray:
        """Score 25 face crops against precomputed float32 (1, 100, 13) MFCC features."""
        if audio.shape != (1, 100, 13) or audio.dtype != np.float32:
            raise ValueError(f"audio must be float32 (1,100,13), got {audio.dtype} {audio.shape}")
        if crops.shape != (25, 112, 112) or crops.dtype != np.uint8:
            raise ValueError(f"crops must be uint8 (25,112,112), got {crops.dtype} {crops.shape}")

        visual = crops[None].astype(np.float32)
        probs = self._session.run([self._output], {
            self._audio_input: audio,
            self._visual_input: visual,
        })[0]
        probs = np.asarray(probs, dtype=np.float32).reshape(-1)

        if probs.shape != (25,):
            raise ValueError(f"model output must have 25 values, got {probs.shape}")
        if not np.isfinite(probs).all():
            raise ValueError("model output has non-finite probabilities")
        if not ((probs >= 0.0) & (probs <= 1.0)).all():
            raise ValueError("model output has probabilities outside [0, 1]")
        return probs

    def predict(self, pcm16: np.ndarray, crops: np.ndarray) -> np.ndarray:
        return self.predict_with_audio(self.prepare_audio(pcm16), crops)
