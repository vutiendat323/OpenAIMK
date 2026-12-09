"""CAM++ ONNX speaker embeddings behind the SpeakerEmbedder port."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import numpy as np

from audio.domain.signal import SAMPLE_RATE

logger = logging.getLogger(__name__)

_FRAME_LEN = 400  # 25 ms at 16 kHz
_FRAME_SHIFT = 160  # 10 ms at 16 kHz
_FFT_SIZE = 512
_NUM_MEL_BINS = 80
_LOW_FREQ = 20.0
_HIGH_FREQ = 7600.0  # Kaldi high_freq=-400 (3D-Speaker) & below 6.8 kHz FIR roll-off
_PREEMPH = 0.97
_EPS = float(np.finfo(np.float32).eps)


def _hz_to_mel(freq: float | np.ndarray) -> float | np.ndarray:
    return 1127.0 * np.log(1.0 + np.asarray(freq, dtype=np.float64) / 700.0)


def _build_povey_window(length: int) -> np.ndarray:
    n = np.arange(length, dtype=np.float64)
    hann = 0.5 - 0.5 * np.cos(2.0 * np.pi * n / (length - 1))
    return np.power(np.maximum(hann, 0.0), 0.85).astype(np.float32)


def _build_mel_filterbank(
    sample_rate: int = SAMPLE_RATE,
    fft_size: int = _FFT_SIZE,
    num_mel_bins: int = _NUM_MEL_BINS,
    low_freq: float = _LOW_FREQ,
    high_freq: float = _HIGH_FREQ,
) -> np.ndarray:
    """Kaldi triangular mel filterbank of shape (fft_size // 2 + 1, num_mel_bins)."""
    num_fft_bins = fft_size // 2 + 1
    fft_bin_width = sample_rate / float(fft_size)
    mel_low = float(_hz_to_mel(low_freq))
    mel_high = float(_hz_to_mel(high_freq))
    mel_delta = (mel_high - mel_low) / (num_mel_bins + 1)

    freqs = np.arange(num_fft_bins, dtype=np.float64) * fft_bin_width
    mels = _hz_to_mel(freqs)

    bank = np.zeros((num_fft_bins, num_mel_bins), dtype=np.float32)
    for b in range(num_mel_bins):
        left = mel_low + b * mel_delta
        center = mel_low + (b + 1) * mel_delta
        right = mel_low + (b + 2) * mel_delta
        up = (mels - left) / (center - left)
        down = (right - mels) / (right - center)
        bank[:, b] = np.maximum(0.0, np.minimum(up, down)).astype(np.float32)
    return bank


_POVEY_WINDOW = _build_povey_window(_FRAME_LEN)
_MEL_FILTERBANK = _build_mel_filterbank()


def kaldi_fbank_80(pcm: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Kaldi-compliant 80-dim log-mel FBank with utterance-level CMVN.

    Accepts 1D int16 (kept at Kaldi int16 amplitude scale) or normalized float32
    audio in [-1, 1] (scaled to int16 range). Returns float32 `(num_frames, 80)`.
    """
    if sample_rate != SAMPLE_RATE:
        raise ValueError(
            f"kaldi_fbank_80 expects {SAMPLE_RATE} Hz audio, got {sample_rate}"
        )
    arr = np.asarray(pcm).reshape(-1)
    if arr.dtype == np.int16 or np.issubdtype(arr.dtype, np.integer):
        sig = arr.astype(np.float32)
    else:
        sig = arr.astype(np.float32)
        if sig.size and float(np.max(np.abs(sig))) <= 1.5:
            sig = sig * 32768.0
    if len(sig) < _FRAME_LEN:
        padded = np.zeros(_FRAME_LEN, dtype=np.float32)
        padded[: len(sig)] = sig
        sig = padded

    num_frames = 1 + (len(sig) - _FRAME_LEN) // _FRAME_SHIFT
    starts = np.arange(num_frames, dtype=np.int64)[:, None] * _FRAME_SHIFT
    indices = starts + np.arange(_FRAME_LEN, dtype=np.int64)[None, :]
    frames = sig[indices].copy()

    # Per-frame DC offset removal, pre-emphasis (0.97), and Povey windowing.
    frames -= frames.mean(axis=1, keepdims=True)
    pre = np.empty_like(frames)
    pre[:, 0] = frames[:, 0] * (1.0 - _PREEMPH)
    pre[:, 1:] = frames[:, 1:] - _PREEMPH * frames[:, :-1]
    windowed = pre * _POVEY_WINDOW[None, :]

    spectrum = np.fft.rfft(windowed, n=_FFT_SIZE, axis=1)
    power = (spectrum.real**2 + spectrum.imag**2).astype(np.float32)
    mel_energy = power @ _MEL_FILTERBANK
    feats = np.log(np.maximum(mel_energy, _EPS)).astype(np.float32)
    feats -= feats.mean(axis=0, keepdims=True)
    return feats


class CamPlusPlusEmbedder:
    """3D-Speaker / WeSpeaker CAM++ ONNX speaker embedder (192-d).

    Matches `SpeakerEmbedder` (`embed(pcm: np.ndarray) -> np.ndarray`).
    Not assumed thread-safe; `EMBEDDING_EXECUTOR` serialises calls.
    """

    def __init__(
        self,
        model_path: str | Path,
        *,
        device: str = "cpu",
        use_cuda: bool = False,
        session: object | None = None,
    ) -> None:
        if session is not None:
            self._session = session
            self._input_name = session.get_inputs()[0].name
            self._output_name = session.get_outputs()[0].name
            self.provider = "mock"
            return

        import onnxruntime as ort

        path = Path(model_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"CAM++ ONNX model not found: {path}")

        # CPUExecutionProvider (4 threads) runs at steady ~7-12 ms with 0 VRAM
        # and avoids CUDAExecutionProvider's ~300 ms cuDNN dynamic-shape stalls
        # on variable-length windows; CUDA is opt-in via `use_cuda=True`.
        providers = ["CPUExecutionProvider"]
        if use_cuda and device == "cuda":
            if hasattr(ort, "preload_dlls"):
                ort.preload_dlls()
            if "CUDAExecutionProvider" in ort.get_available_providers():
                providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]

        opts = ort.SessionOptions()
        opts.log_severity_level = 3  # suppress harmless dynamic-shape Memcpy notices
        if providers == ["CPUExecutionProvider"]:
            opts.intra_op_num_threads = 4
            opts.inter_op_num_threads = 1

        self._session = ort.InferenceSession(
            str(path), sess_options=opts, providers=providers
        )
        self._input_name = self._session.get_inputs()[0].name
        self._output_name = self._session.get_outputs()[0].name
        active = self._session.get_providers()
        self.provider = active[0] if active else "unknown"

        started = time.monotonic()
        self.embed(np.zeros(SAMPLE_RATE, np.int16))
        logger.info(
            "speaker embedder campp loaded from %s on %s (warm-up %.2f s)",
            path,
            self.provider,
            time.monotonic() - started,
        )

    def embed(self, pcm: np.ndarray) -> np.ndarray:
        feats = kaldi_fbank_80(pcm)[None, :, :]
        outputs = self._session.run([self._output_name], {self._input_name: feats})
        vec = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        return vec
