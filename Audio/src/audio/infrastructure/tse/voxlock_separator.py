"""VoxLock v2 causal streaming target-speaker extraction behind the Separator port.

Self-contained ONNX Runtime wrapper for the Apache-2.0 VoxLock v2 ONNX models
(``enroll.onnx`` / ``chunk.onnx``) without requiring the external ``voxlock`` package.
Supports both the standard ``separate(mix, enroll)`` interface and exact one-call
causal streaming via ``separate_stream(...)`` with a 384-sample (24 ms) look-ahead.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from audio.domain.signal import SAMPLE_RATE

logger = logging.getLogger(__name__)

HOP = 128  # 8 ms STFT hop at 16 kHz
NFFT = 512  # 32 ms STFT window at 16 kHz
PAD = 256  # torch.stft centre reflect padding
OLA_LAG = NFFT - HOP  # 384 samples = 24 ms overlap-add algorithmic lag
GAIN = -0.5  # VoxLock v2 outputs ~-2x target scale (scale-invariant SI-SDR loss)
ENROLL_SAMPLES = 3 * SAMPLE_RATE  # 48_000 samples (exact integer multiple of HOP)
WARM_SILENCE_SAMPLES = 63 * HOP  # 8_064 samples (~0.504 s) -> n_in - n_out == OLA_LAG
_INPUT_RMS = 10 ** (-25 / 20)
_WIN2 = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(NFFT) / NFFT)).astype(np.float32) ** 2
_PRECISIONS: dict[str, tuple[str, str]] = {
    "fp32": ("enroll", "chunk"),
    "fp16": ("enroll_fp16", "chunk_fp16"),
}


@dataclass
class _StreamState:
    """Mutable causal LSTM + STFT overlap-add state for one VoxLock stream."""

    voice: dict[str, np.ndarray]
    h: np.ndarray
    c: np.ndarray
    head: np.ndarray
    buf: np.ndarray | None
    ola: np.ndarray
    env: np.ndarray
    dropped: int
    n_in: int
    n_out: int

    @classmethod
    def fresh(
        cls, voice: dict[str, np.ndarray], state_shape: tuple[int, ...]
    ) -> _StreamState:
        return cls(
            voice=voice,
            h=np.zeros(state_shape, dtype=np.float32),
            c=np.zeros(state_shape, dtype=np.float32),
            head=np.zeros(0, dtype=np.float32),
            buf=None,
            ola=np.zeros(NFFT, dtype=np.float32),
            env=np.zeros(NFFT, dtype=np.float32),
            dropped=0,
            n_in=0,
            n_out=0,
        )

    def clone(self) -> _StreamState:
        return _StreamState(
            voice=self.voice,
            h=self.h.copy(),
            c=self.c.copy(),
            head=self.head.copy(),
            buf=None if self.buf is None else self.buf.copy(),
            ola=self.ola.copy(),
            env=self.env.copy(),
            dropped=self.dropped,
            n_in=self.n_in,
            n_out=self.n_out,
        )

    def _run(self, chunk_session: Any, frames_per_run: int) -> np.ndarray:
        out: list[np.ndarray] = []
        while self.buf is not None and len(self.buf) >= NFFT:
            k = min(frames_per_run, 1 + (len(self.buf) - NFFT) // HOP)
            seg = self.buf[: (k - 1) * HOP + NFFT]
            fr, self.h, self.c = chunk_session.run(
                None,
                {"wav": seg[None], **self.voice, "h": self.h, "c": self.c},
            )
            ola = np.concatenate([self.ola, np.zeros(k * HOP, dtype=np.float32)])
            env = np.concatenate([self.env, np.zeros(k * HOP, dtype=np.float32)])
            for j in range(k):
                start = j * HOP
                ola[start : start + NFFT] += fr[0, j]
                env[start : start + NFFT] += _WIN2
            done = k * HOP
            y = ola[:done] / np.where(env[:done] > 1e-11, env[:done], 1.0)
            self.ola, self.env = ola[done:], env[done:]
            self.buf = self.buf[done:]
            cut = min(self.dropped, len(y))
            self.dropped -= cut
            out.append(y[cut:] * GAIN)
        return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)

    def push(
        self, chunk_session: Any, chunk: np.ndarray, *, frames_per_run: int = 100
    ) -> np.ndarray:
        arr = np.asarray(chunk, dtype=np.float32).reshape(-1)
        if len(arr) == 0:
            return np.zeros(0, dtype=np.float32)
        self.n_in += len(arr)
        if self.buf is None:
            self.head = np.concatenate([self.head, arr])
            if len(self.head) <= PAD:
                return np.zeros(0, dtype=np.float32)
            self.buf = np.concatenate([self.head[1 : PAD + 1][::-1], self.head])
            self.dropped = PAD
        else:
            self.buf = np.concatenate([self.buf, arr])
        y = self._run(chunk_session, frames_per_run)
        self.n_out += len(y)
        return y

    def flush(self, chunk_session: Any) -> np.ndarray:
        if self.buf is None:
            return np.zeros(0, dtype=np.float32)
        if len(self.buf) >= PAD + 1:
            tail_pad = self.buf[-PAD - 1 : -1][::-1]
        else:
            tail_pad = np.zeros(PAD, dtype=np.float32)
        x = np.concatenate([self.buf, tail_pad])
        nfr = 1 + max(0, len(x) - NFFT) // HOP
        need = (nfr - 1) * HOP + NFFT
        if len(x) < need:
            x = np.pad(x, (0, need - len(x)))
        self.buf = x
        y = self._run(chunk_session, 100)
        rem = self.ola / np.where(self.env > 1e-11, self.env, 1.0) * GAIN
        full = np.concatenate([y, rem])
        need_out = max(0, self.n_in - self.n_out)
        self.n_out += min(len(full), need_out)
        return full[:need_out]


def _rms(audio: np.ndarray) -> float:
    return (
        float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))
        if len(audio)
        else 0.0
    )


def _rms_dbfs(audio: np.ndarray) -> float:
    level = _rms(audio)
    return max(-96.0, 20.0 * float(np.log10(max(level, 1e-12))))


def _enrolment_key(sample: np.ndarray) -> bytes:
    return np.clip(np.round(sample * 32768.0), -32768, 32767).astype(np.int16).tobytes()


class VoxLockSeparator:
    """Causal streaming VoxLock v2 separator on ONNX Runtime (CUDA or CPU)."""

    window_samples = 2 * SAMPLE_RATE
    enroll_samples = ENROLL_SAMPLES
    context_s = 0.48  # 7_680 samples = 60 * HOP context on stretch start
    stream_hop_packets = 1
    stream_lookahead_samples = OLA_LAG
    still_face_check = True
    voice_checked = True
    tse_kind = "voxlock"

    def __init__(
        self,
        model_dir: str | Path,
        *,
        device: str = "cuda",
        precision: str = "fp32",
        enroll_session: Any = None,
        chunk_session: Any = None,
    ) -> None:
        if precision not in _PRECISIONS:
            raise ValueError(
                f"precision must be one of {tuple(_PRECISIONS)}, got {precision!r}"
            )
        self._enrolment_key: bytes | None = None
        self._warm_state: _StreamState | None = None
        self._active: _StreamState | None = None
        self._pushed_ahead = 0

        if enroll_session is not None and chunk_session is not None:
            self._enroll = enroll_session
            self._chunk = chunk_session
            self._state_shape = _state_shape(chunk_session)
            self.provider = "mock"
            return

        import onnxruntime as ort

        base = Path(model_dir).expanduser()
        enroll_name, chunk_name = _PRECISIONS[precision]
        enroll_path = base / f"{enroll_name}.onnx"
        chunk_path = base / f"{chunk_name}.onnx"
        if not enroll_path.is_file():
            raise FileNotFoundError(f"VoxLock enroll ONNX not found: {enroll_path}")
        if not chunk_path.is_file():
            raise FileNotFoundError(f"VoxLock chunk ONNX not found: {chunk_path}")

        providers: list[Any] = ["CPUExecutionProvider"]
        if device.startswith("cuda"):
            if hasattr(ort, "preload_dlls"):
                ort.preload_dlls()
            if "CUDAExecutionProvider" in ort.get_available_providers():
                providers = [
                    (
                        "CUDAExecutionProvider",
                        {"use_tf32": "0", "cudnn_conv_algo_search": "HEURISTIC"},
                    ),
                    "CPUExecutionProvider",
                ]

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 3

        started = time.monotonic()
        self._enroll = ort.InferenceSession(str(enroll_path), opts, providers=providers)
        self._chunk = ort.InferenceSession(str(chunk_path), opts, providers=providers)
        self._state_shape = _state_shape(self._chunk)
        active = self._chunk.get_providers()
        self.provider = active[0] if active else "unknown"

        # Warm up both sessions so the first guest call has no JIT stall.
        self.separate(
            np.zeros(SAMPLE_RATE, dtype=np.float32),
            np.zeros(ENROLL_SAMPLES, dtype=np.float32),
        )
        self.clear_session()
        logger.info(
            "VoxLock separator (%s) loaded from %s on %s (warm-up %.2f s)",
            precision,
            base,
            self.provider,
            time.monotonic() - started,
        )

    def prepare_enrolment(self, enroll: np.ndarray) -> None:
        """Encode the 3 s enrolment and build the warmed LSTM state (cached)."""
        raw = np.asarray(enroll, dtype=np.float32).reshape(-1)
        if len(raw) >= ENROLL_SAMPLES:
            sample = raw[-ENROLL_SAMPLES:].copy()
        else:
            sample = np.zeros(ENROLL_SAMPLES, dtype=np.float32)
            if len(raw):
                sample[-len(raw) :] = raw
        key = _enrolment_key(sample)
        if key == self._enrolment_key and self._warm_state is not None:
            return
        level = _rms(sample)
        if level > 1e-6:
            sample = (sample * (_INPUT_RMS / level)).astype(np.float32)
        outputs = self._enroll.run(None, {"enroll": sample[None]})
        voice = dict(zip(("enroll_n", "k", "v"), outputs, strict=True))
        state = _StreamState.fresh(voice, self._state_shape)
        warm_audio = np.concatenate(
            [sample, np.zeros(WARM_SILENCE_SAMPLES, dtype=np.float32)]
        )
        state.push(self._chunk, warm_audio)
        if state.n_in - state.n_out != OLA_LAG:
            lag = state.n_in - state.n_out
            raise RuntimeError(
                f"VoxLock warm-state lag mismatch: expected {OLA_LAG}, got {lag}"
            )
        self._enrolment_key = key
        self._warm_state = state
        self._active = None
        self._pushed_ahead = 0

    def reset_stream(self) -> None:
        """Drop the active streaming LSTM cursor while keeping the cached enrolment."""
        self._active = None
        self._pushed_ahead = 0

    def clear_session(self) -> None:
        """Privacy boundary: drop both active stream and cached guest enrolment."""
        self._enrolment_key = None
        self._warm_state = None
        self._active = None
        self._pushed_ahead = 0

    def separate_stream(
        self,
        stretch: np.ndarray,
        lookahead: np.ndarray,
        enroll: np.ndarray,
        *,
        context: np.ndarray | None = None,
        contiguous: bool = False,
    ) -> np.ndarray:
        """Separate `stretch` using causal state and optional 24 ms look-ahead.

        When `len(lookahead) >= 384` and `len(stretch)` is a multiple of 128
        (e.g. 40 ms = 640 or 80 ms = 1280 samples), contiguous calls run one
        ONNX `chunk` pass aligned to an offline stream (zero boundary clicks).
        """
        arr = np.asarray(stretch, dtype=np.float32).reshape(-1)
        n = len(arr)
        if n == 0:
            return np.zeros(0, dtype=np.float32)
        la = np.asarray(lookahead, dtype=np.float32).reshape(-1)
        self.prepare_enrolment(enroll)
        assert self._warm_state is not None

        if (
            contiguous
            and self._active is not None
            and self._pushed_ahead == OLA_LAG
            and len(la) >= OLA_LAG
            and n >= OLA_LAG
            and n % HOP == 0
        ):
            seg = np.concatenate([arr[OLA_LAG:], la[:OLA_LAG]])
            out = self._active.push(self._chunk, seg)
            if len(out) != n or not np.isfinite(out).all():
                self.reset_stream()
                raise ValueError("non-finite or mis-sized VoxLock contiguous output")
            return out

        if len(la) >= OLA_LAG and n % HOP == 0:
            state = self._warm_state.clone()
            ctx = _trim_context(
                context, int(self.context_s * SAMPLE_RATE), align_hop=True
            )
            seg = np.concatenate([ctx, arr, la[:OLA_LAG]])
            y = state.push(self._chunk, seg)
            start = OLA_LAG + len(ctx)
            out = y[start : start + n]
            if len(out) != n or not np.isfinite(out).all():
                self.reset_stream()
                raise ValueError("non-finite or mis-sized VoxLock stretch-start output")
            self._active = state
            self._pushed_ahead = OLA_LAG
            return out

        # Tail / short-lookahead fallback: flush a temporary clone and reset cursor.
        if contiguous and self._active is not None:
            state = self._active.clone()
            pushed = self._pushed_ahead
            if pushed <= n:
                tail_in = np.concatenate([arr[pushed:], la])
            else:
                tail_in = la[pushed - n :]
            y1 = (
                state.push(self._chunk, tail_in)
                if len(tail_in)
                else np.zeros(0, dtype=np.float32)
            )
            y2 = state.flush(self._chunk)
            full = np.concatenate([y1, y2])
            skip = max(0, OLA_LAG - pushed)
            out = full[skip : skip + n]
        else:
            state = self._warm_state.clone()
            ctx = _trim_context(
                context, int(self.context_s * SAMPLE_RATE), align_hop=False
            )
            seg = np.concatenate([ctx, arr, la])
            y1 = state.push(self._chunk, seg)
            y2 = state.flush(self._chunk)
            full = np.concatenate([y1, y2])
            start = OLA_LAG + len(ctx)
            out = full[start : start + n]
        self.reset_stream()
        if len(out) != n or not np.isfinite(out).all():
            raise ValueError("non-finite or mis-sized VoxLock fallback output")
        return out

    def rescue_stream(
        self,
        stretch: np.ndarray,
        lookahead: np.ndarray,
        enroll: np.ndarray,
        *,
        current_out: np.ndarray,
        min_gain_db: float = 8.0,
        max_loss_db: float = 10.0,
        min_out_dbfs: float = -26.0,
    ) -> tuple[np.ndarray, bool]:
        """Try recovering trapped owner speech from a fresh cloned ``_warm_state``.

        Probes a clean enrolled stream without altering internal LSTM tensors,
        and atomically commits it as ``_active`` ONLY when fresh VoxLock itself
        recovers strong owner speech. Otherwise rolls back completely.
        """
        arr = np.asarray(stretch, dtype=np.float32).reshape(-1)
        cur = np.asarray(current_out, dtype=np.float32).reshape(-1)
        la = np.asarray(lookahead, dtype=np.float32).reshape(-1)
        n = len(arr)
        if n == 0 or len(cur) != n or len(la) < OLA_LAG or n < OLA_LAG or n % HOP != 0:
            return cur, False
        self.prepare_enrolment(enroll)
        if self._warm_state is None:
            return cur, False

        candidate = self._warm_state.clone()
        seg = np.concatenate([arr, la[:OLA_LAG]])
        y = candidate.push(self._chunk, seg)
        out = y[OLA_LAG : OLA_LAG + n]
        if (
            len(out) != n
            or not np.isfinite(y).all()
            or not np.isfinite(candidate.ola).all()
        ):
            return cur, False

        in_db = _rms_dbfs(arr)
        cur_db = _rms_dbfs(cur)
        fresh_db = _rms_dbfs(out)
        if (
            fresh_db >= cur_db + min_gain_db
            and fresh_db >= in_db - max_loss_db
            and fresh_db >= min_out_dbfs
        ):
            self._active = candidate
            self._pushed_ahead = OLA_LAG
            return out, True
        return cur, False

    def separate(self, mix: np.ndarray, enroll: np.ndarray) -> np.ndarray:
        """Non-streaming entry point (used by warm-up and generic callers)."""
        arr = np.asarray(mix, dtype=np.float32).reshape(-1)
        n = len(arr)
        if n == 0:
            return np.zeros(0, dtype=np.float32)
        self.prepare_enrolment(enroll)
        assert self._warm_state is not None
        state = self._warm_state.clone()
        y1 = state.push(self._chunk, arr)
        y2 = state.flush(self._chunk)
        full = np.concatenate([y1, y2])
        out = full[OLA_LAG : OLA_LAG + n]
        if len(out) != n or not np.isfinite(out).all():
            raise ValueError("non-finite VoxLock separation")
        return out


def _trim_context(
    context: np.ndarray | None, max_samples: int, *, align_hop: bool
) -> np.ndarray:
    if context is None or len(context) == 0:
        return np.zeros(0, dtype=np.float32)
    ctx = np.asarray(context, dtype=np.float32).reshape(-1)[-max_samples:]
    if align_hop:
        rem = len(ctx) % HOP
        if rem:
            ctx = ctx[rem:]
    return ctx


def _state_shape(chunk_session: Any) -> tuple[int, ...]:
    for inp in chunk_session.get_inputs():
        if inp.name == "h":
            return tuple(int(d) for d in inp.shape)
    return (6, 32, 256)
