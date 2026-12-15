"""VoxLock v2 causal streaming separator tests (mock ORT + real ONNX verification)."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from audio.infrastructure.tse.voxlock_separator import (
    ENROLL_SAMPLES,
    GAIN,
    HOP,
    NFFT,
    OLA_LAG,
    VoxLockSeparator,
)

ROOT = Path(__file__).resolve().parents[3]
_MODEL_DIR = ROOT / ".runtime/models/voxlock/onnx/v2"
_WIN2 = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(NFFT) / NFFT)).astype(np.float32) ** 2


class _FakeEnrollSession:
    def __init__(self) -> None:
        self.calls = 0

    def run(self, _outputs, feeds):
        self.calls += 1
        assert feeds["enroll"].shape == (1, ENROLL_SAMPLES)
        return (
            np.zeros((257, 376), dtype=np.float32),
            np.zeros((32, 2, 64, 298), dtype=np.float32),
            np.zeros((32, 2, 298, 64), dtype=np.float32),
        )


class _FakeChunkSession:
    """Identity OLA model returning each 512-sample frame scaled by `scale * WIN2`."""

    def __init__(self, *, scale: float = 1.0 / GAIN, non_finite: bool = False) -> None:
        self.calls = 0
        self.wav_lengths: list[int] = []
        self.scale = scale
        self.non_finite = non_finite

    def get_inputs(self):
        return [SimpleNamespace(name="h", shape=[6, 32, 256])]

    def run(self, _outputs, feeds):
        self.calls += 1
        wav = feeds["wav"][0]
        self.wav_lengths.append(len(wav))
        k = 1 + (len(wav) - NFFT) // HOP
        frames = np.zeros((1, k, NFFT), dtype=np.float32)
        for j in range(k):
            frames[0, j] = wav[j * HOP : j * HOP + NFFT] * _WIN2 * self.scale
        if self.non_finite:
            frames[0, 0, 0] = np.nan
        return frames, feeds["h"] + 1.0, feeds["c"] + 1.0


def _fake_sep(*, non_finite: bool = False):
    en = _FakeEnrollSession()
    ch = _FakeChunkSession(non_finite=non_finite)
    sep = VoxLockSeparator("unused", device="cpu", enroll_session=en, chunk_session=ch)
    return sep, en, ch


def test_port_attributes():
    sep, _, _ = _fake_sep()
    assert sep.enroll_samples == 48000
    assert sep.stream_hop_packets == 1
    assert sep.stream_lookahead_samples == OLA_LAG == 384
    assert sep.still_face_check is True
    assert sep.voice_checked is True
    assert sep.tse_kind == "voxlock"


@pytest.mark.parametrize("chunk_samples", [640, 1280])
def test_streaming_matches_offline_bit_for_bit_at_40ms_and_80ms(chunk_samples: int):
    rng = np.random.default_rng(7)
    enroll = (rng.standard_normal(ENROLL_SAMPLES) * 0.05).astype(np.float32)
    # 10 chunks of signal + 1 trailing lookahead chunk
    total = 10 * chunk_samples
    audio = (rng.standard_normal(total + chunk_samples) * 0.05).astype(np.float32)

    sep_ref, _, _ = _fake_sep()
    ref = sep_ref.separate(audio[:total], enroll)

    sep, en, ch = _fake_sep()
    sep.prepare_enrolment(enroll)
    assert en.calls == 1
    calls_after_prepare = ch.calls

    parts = []
    for k in range(10):
        s = k * chunk_samples
        stretch = audio[s : s + chunk_samples]
        la = audio[s + chunk_samples : s + 2 * chunk_samples]
        out = sep.separate_stream(stretch, la, enroll, contiguous=(k > 0))
        assert out.shape == (chunk_samples,) and out.dtype == np.float32
        parts.append(out)
    streamed = np.concatenate(parts)

    # Exact identity reconstruction AND exact match to offline separate()
    assert np.allclose(streamed, audio[:total], atol=1e-5)
    assert np.allclose(streamed, ref, atol=1e-5)
    # Exactly 1 ONNX chunk call per streaming packet after prepare_enrolment
    assert ch.calls - calls_after_prepare == 10
    assert en.calls == 1  # cached enrolment reused


def test_non_contiguous_resync_with_context_and_tail_fallback():
    rng = np.random.default_rng(11)
    enroll = (rng.standard_normal(ENROLL_SAMPLES) * 0.05).astype(np.float32)
    ctx = (rng.standard_normal(7680) * 0.05).astype(np.float32)  # 0.48 s
    p0 = (rng.standard_normal(640) * 0.05).astype(np.float32)
    p1 = (rng.standard_normal(640) * 0.05).astype(np.float32)
    p2 = (rng.standard_normal(640) * 0.05).astype(np.float32)

    sep, _, _ = _fake_sep()
    y0 = sep.separate_stream(p0, p1, enroll, context=ctx, contiguous=False)
    y1 = sep.separate_stream(p1, p2, enroll, contiguous=True)
    # Short look-ahead tail fallback (e.g. end of clip, empty lookahead)
    y2 = sep.separate_stream(p2, np.zeros(0, dtype=np.float32), enroll, contiguous=True)

    assert np.allclose(y0, p0, atol=1e-5)
    assert np.allclose(y1, p1, atol=1e-5)
    assert np.allclose(y2, p2, atol=1e-5)
    # After tail fallback, cursor is reset cleanly
    assert sep._active is None and sep._pushed_ahead == 0


def test_silent_enrolment_and_clear_session_and_non_finite_raises():
    sep, en, _ = _fake_sep()
    y = sep.separate(
        np.zeros(640, dtype=np.float32), np.zeros(ENROLL_SAMPLES, dtype=np.float32)
    )
    assert y.shape == (640,) and np.isfinite(y).all()
    assert en.calls == 1
    sep.clear_session()
    assert sep._warm_state is None and sep._enrolment_key is None
    sep.prepare_enrolment(np.zeros(ENROLL_SAMPLES, dtype=np.float32))
    assert en.calls == 2

    bad, _, _ = _fake_sep(non_finite=True)
    with pytest.raises(ValueError, match="non-finite"):
        bad.separate(
            np.ones(640, dtype=np.float32) * 0.01,
            np.ones(ENROLL_SAMPLES, dtype=np.float32) * 0.01,
        )


@pytest.mark.skipif(
    not (_MODEL_DIR / "chunk.onnx").is_file(), reason="VoxLock v2 ONNX not present"
)
def test_real_voxlock_40ms_streaming_matches_offline_and_meets_latency():
    import onnxruntime as ort

    device = (
        "cuda" if "CUDAExecutionProvider" in ort.get_available_providers() else "cpu"
    )
    sep = VoxLockSeparator(_MODEL_DIR, device=device)
    rng = np.random.default_rng(20261214)
    enroll = (rng.standard_normal(ENROLL_SAMPLES) * 0.05).astype(np.float32)
    chunk = 640  # 40 ms
    n_chunks = 25  # 1.0 s
    audio = (rng.standard_normal((n_chunks + 1) * chunk) * 0.05).astype(np.float32)

    ref = sep.separate(audio[: n_chunks * chunk], enroll)
    sep.reset_stream()

    times_ms: list[float] = []
    parts: list[np.ndarray] = []
    for k in range(n_chunks):
        s = k * chunk
        t0 = time.perf_counter()
        out = sep.separate_stream(
            audio[s : s + chunk],
            audio[s + chunk : s + 2 * chunk],
            enroll,
            contiguous=(k > 0),
        )
        ms = (time.perf_counter() - t0) * 1000.0
        if k > 0:
            times_ms.append(ms)
        parts.append(out)

    streamed = np.concatenate(parts)
    # Exclude the final OLA_LAG samples where offline separate() used reflect-flush.
    diff = float(np.max(np.abs(streamed[:-OLA_LAG] - ref[:-OLA_LAG])))
    assert diff < 1e-4, f"40 ms streaming diverged from offline by {diff}"
    if sep.provider == "CUDAExecutionProvider":
        p50 = float(np.median(times_ms))
        assert p50 < 25.0, f"40 ms CUDA p50 too slow: {p50:.2f} ms"


def test_causal_stream_carries_hidden_and_cell_state_through_silence():
    sep, en, chunk = _fake_sep()
    enroll = np.ones(ENROLL_SAMPLES, dtype=np.float32)
    voice = np.full(640, 0.20, dtype=np.float32)
    quiet = np.zeros_like(voice)
    sep.separate_stream(voice, quiet, enroll, contiguous=False)
    active = sep._active
    assert active is not None
    h, c = active.h.copy(), active.c.copy()
    calls = chunk.calls
    # The fake model increments both states once per inference.
    packets = [quiet] * 150 + [voice, voice]
    for i, (packet, lookahead) in enumerate(zip(packets, packets[1:]), start=1):
        out = sep.separate_stream(packet, lookahead, enroll, contiguous=True)
        assert sep._active is active
        np.testing.assert_array_equal(active.h, h + i)
        np.testing.assert_array_equal(active.c, c + i)
        np.testing.assert_allclose(out, packet, atol=1e-5)
    assert chunk.calls == calls + 151 and en.calls == 1


def test_rescue_stream_commits_fresh_warm_state_and_rolls_back_when_still_suppressed():
    sep, _, chunk = _fake_sep()
    enroll = np.full(ENROLL_SAMPLES, 0.1, dtype=np.float32)
    voice = np.full(640, 0.25, dtype=np.float32)
    lookahead = np.full(640, 0.25, dtype=np.float32)
    sep.separate_stream(voice, lookahead, enroll, contiguous=False)
    old_active = sep._active
    assert old_active is not None

    # Crushed output (-50 dBFS) vs loud input (-12 dBFS) -> fresh recovers -> commits
    crushed = np.full(640, 0.003, dtype=np.float32)
    rescued, committed = sep.rescue_stream(
        voice, lookahead, enroll, current_out=crushed
    )
    assert committed is True
    assert sep._active is not old_active
    assert sep._pushed_ahead == OLA_LAG
    np.testing.assert_allclose(rescued, voice, atol=1e-5)

    # Already loud output -> gain < min_gain_db -> rolls back and keeps active state
    active_after_commit = sep._active
    kept, committed_loud = sep.rescue_stream(
        voice, lookahead, enroll, current_out=voice
    )
    assert committed_loud is False
    assert sep._active is active_after_commit
    np.testing.assert_array_equal(kept, voice)

    # Suppressed fresh output -> rolls back and preserves active state
    chunk.scale = 0.01 / GAIN
    kept_low, committed_low = sep.rescue_stream(
        voice, lookahead, enroll, current_out=crushed
    )
    assert committed_low is False
    assert sep._active is active_after_commit
    np.testing.assert_array_equal(kept_low, crushed)

    # Non-finite fresh output -> rolls back safely
    chunk.scale = 1.0 / GAIN
    chunk.non_finite = True
    kept_nan, committed_nan = sep.rescue_stream(
        voice, lookahead, enroll, current_out=crushed
    )
    assert committed_nan is False
    assert sep._active is active_after_commit
    np.testing.assert_array_equal(kept_nan, crushed)

    # Invalid chunk/lookahead lengths -> returns current_out without touching active
    chunk.non_finite = False
    kept_bad, committed_bad = sep.rescue_stream(
        voice[:100], lookahead[:100], enroll, current_out=crushed[:100]
    )
    assert committed_bad is False
    assert sep._active is active_after_commit
    np.testing.assert_array_equal(kept_bad, crushed[:100])


@pytest.mark.skipif(
    not (_MODEL_DIR / "chunk.onnx").is_file(), reason="VoxLock v2 ONNX not present"
)
def test_real_voxlock_rescue_stream_executes_cleanly():
    import onnxruntime as ort

    device = (
        "cuda" if "CUDAExecutionProvider" in ort.get_available_providers() else "cpu"
    )
    sep = VoxLockSeparator(_MODEL_DIR, device=device)
    rng = np.random.default_rng(77)
    enroll = (rng.standard_normal(ENROLL_SAMPLES) * 0.08).astype(np.float32)
    chunk = (rng.standard_normal(640) * 0.08).astype(np.float32)
    la = (rng.standard_normal(640) * 0.08).astype(np.float32)
    cur = sep.separate_stream(chunk, la, enroll, contiguous=False)
    out, committed = sep.rescue_stream(chunk, la, enroll, current_out=cur)
    assert out.shape == (640,) and np.isfinite(out).all()
    assert isinstance(committed, bool)
