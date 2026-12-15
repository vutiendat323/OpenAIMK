"""Causal 16 kHz DPDFNet ONNX speech-enhancement denoiser (CPU, zero extra deps).

Implements the exact streaming STFT/ISTFT and metadata-driven RNN state
initialization of ``ceva-ip/DPDFNet`` (``dpdfnet4.onnx``) using only NumPy and
ONNX Runtime on ``CPUExecutionProvider``.

A 1-hop (10 ms = 160 samples) pre-roll in ``_in_buf`` guarantees exact 1-to-1
output length on every multiple-of-160 streaming chunk (e.g. 40 ms = 640 or
80 ms = 1280 samples) starting from the very first packet, with 50% COLA
Vorbis overlap-add and zero future-frame leakage.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import numpy as np

from audio.domain.signal import SAMPLE_RATE

logger = logging.getLogger(__name__)

DEFAULT_WIN_LEN = 320  # 20 ms at 16 kHz
DEFAULT_HOP_SIZE = DEFAULT_WIN_LEN // 2  # 10 ms at 16 kHz


def vorbis_window(window_len: int) -> np.ndarray:
    """50%-overlap COLA Vorbis window matching ``ceva-ip/DPDFNet``."""
    half = window_len / 2.0
    indices = np.arange(window_len, dtype=np.float64)
    s = np.sin(0.5 * np.pi * (indices + 0.5) / half)
    return np.sin(0.5 * np.pi * s * s).astype(np.float32)


def _infer_win_len(session: Any) -> int:
    inputs = session.get_inputs()
    if inputs:
        spec_shape = getattr(inputs[0], "shape", None) or ()
        if len(spec_shape) >= 2:
            freq_bins = spec_shape[-2]
            if isinstance(freq_bins, int) and freq_bins > 1:
                return int((freq_bins - 1) * 2)
    return DEFAULT_WIN_LEN


def _load_init_state(session: Any) -> np.ndarray:
    inputs = session.get_inputs()
    if len(inputs) < 2:
        raise ValueError(
            "Expected streaming DPDFNet ONNX model with (spec, state) inputs"
        )

    meta_obj = session.get_modelmeta() if hasattr(session, "get_modelmeta") else None
    meta = getattr(meta_obj, "custom_metadata_map", None) or {}
    if "state_size" in meta:
        state_size = int(meta["state_size"])
        erb_size = int(meta["erb_norm_state_size"])
        spec_size = int(meta["spec_norm_state_size"])
        erb_init = np.array(
            [float(x) for x in meta["erb_norm_init"].split(",")], dtype=np.float32
        )
        spec_init = np.array(
            [float(x) for x in meta["spec_norm_init"].split(",")], dtype=np.float32
        )
        init_state = np.zeros(state_size, dtype=np.float32)
        init_state[0:erb_size] = erb_init
        init_state[erb_size : erb_size + spec_size] = spec_init
        return np.ascontiguousarray(init_state)

    # Fallback for mock ONNX sessions in unit tests without embedded metadata.
    raw_shape = getattr(inputs[1], "shape", None) or (1,)
    shape = tuple(
        int(dim) if isinstance(dim, int) and dim > 0 else 1 for dim in raw_shape
    )
    return np.zeros(shape, dtype=np.float32)


class DPDFNetDenoiser:
    """Stateful causal 16 kHz streaming denoiser backed by DPDFNet ONNX on CPU."""

    def __init__(
        self,
        model_path: str | Path,
        *,
        threads: int = 1,
        session: Any | None = None,
    ) -> None:
        started = time.monotonic()
        if session is not None:
            self._session = session
            self.provider = "mock"
        else:
            import onnxruntime as ort

            path = Path(model_path).expanduser().resolve()
            if not path.is_file():
                raise FileNotFoundError(f"DPDFNet ONNX model not found: {path}")

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(1, int(threads))
            opts.inter_op_num_threads = 1
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            opts.log_severity_level = 3

            self._session = ort.InferenceSession(
                str(path),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            active = self._session.get_providers()
            self.provider = active[0] if active else "unknown"

        inputs = self._session.get_inputs()
        outputs = self._session.get_outputs()
        if len(inputs) < 2 or len(outputs) < 2:
            raise ValueError(
                "Expected streaming DPDFNet ONNX model with 2 inputs and 2 outputs"
            )

        self._in_spec = inputs[0].name
        self._in_state = inputs[1].name
        self._out_spec = outputs[0].name
        self._out_state = outputs[1].name
        self._win_len = _infer_win_len(self._session)
        self._hop_size = self._win_len // 2
        self._window = vorbis_window(self._win_len)
        self._init_state = _load_init_state(self._session)

        self._state: np.ndarray = self._init_state.copy()
        self._in_buf: np.ndarray = np.zeros(self._hop_size, dtype=np.float32)
        self._out_buf: np.ndarray = np.zeros(self._win_len, dtype=np.float32)
        self.reset()

        # Warm up ORT CPU kernels once so the first guest packet has no cold spike.
        self.denoise_chunk(np.zeros(4 * self._hop_size, dtype=np.float32))
        self.reset()
        if session is None:
            logger.info(
                "DPDFNet denoiser loaded from %s on %s (win=%d hop=%d, warm-up %.2f s)",
                model_path,
                self.provider,
                self._win_len,
                self._hop_size,
                time.monotonic() - started,
            )

    @property
    def sample_rate(self) -> int:
        return SAMPLE_RATE

    @property
    def win_len(self) -> int:
        return self._win_len

    @property
    def hop_size(self) -> int:
        return self._hop_size

    def reset(self) -> None:
        """Reset RNN state and OLA buffers (privacy boundary between sessions)."""
        self._state = self._init_state.copy()
        self._in_buf = np.zeros(self._hop_size, dtype=np.float32)
        self._out_buf = np.zeros(self._win_len, dtype=np.float32)

    def denoise_chunk(self, chunk: np.ndarray) -> np.ndarray:
        """Denoise one causal 16 kHz float32 chunk (length multiple of hop_size)."""
        arr = np.asarray(chunk, dtype=np.float32).reshape(-1)
        n = len(arr)
        if n == 0:
            return np.zeros(0, dtype=np.float32)
        if n % self._hop_size != 0:
            raise ValueError(
                f"DPDFNet chunk {n} is not a multiple of hop_size {self._hop_size}"
            )

        self._in_buf = np.concatenate([self._in_buf, arr])
        out_frames: list[np.ndarray] = []
        win_len = self._win_len
        hop = self._hop_size
        win = self._window

        while len(self._in_buf) >= win_len:
            windowed = self._in_buf[:win_len] * win
            spec = np.fft.rfft(windowed, n=win_len)
            spec_ri = np.stack(
                [spec.real.astype(np.float32), spec.imag.astype(np.float32)],
                axis=-1,
            )
            spec_t = spec_ri[np.newaxis, np.newaxis, :, :]
            spec_e, self._state = self._session.run(
                [self._out_spec, self._out_state],
                {self._in_spec: spec_t, self._in_state: self._state},
            )
            ri = spec_e[0, 0]
            complex_frame = ri[:, 0] + 1j * ri[:, 1]
            time_frame = (np.fft.irfft(complex_frame, n=win_len) * win).astype(
                np.float32
            )
            self._out_buf += time_frame
            out_frames.append(self._out_buf[:hop].copy())
            self._out_buf[: win_len - hop] = self._out_buf[hop:]
            self._out_buf[win_len - hop :] = 0.0
            self._in_buf = self._in_buf[hop:]

        out = (
            np.concatenate(out_frames) if out_frames else np.zeros(0, dtype=np.float32)
        )
        if len(out) != n or not np.isfinite(out).all():
            self.reset()
            raise ValueError("non-finite or mis-sized DPDFNet output")
        return out

    def denoise_pcm16(self, pcm: bytes) -> bytes:
        """Denoise little-endian PCM16 16 kHz mono bytes with exact 1-to-1 length."""
        if not pcm:
            return b""
        if len(pcm) % 2 != 0:
            raise ValueError(f"PCM16 byte length must be even, got {len(pcm)}")
        arr = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        out = self.denoise_chunk(arr)
        return np.clip(np.round(out * 32768.0), -32768, 32767).astype("<i2").tobytes()
