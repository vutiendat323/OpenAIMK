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


def test_blend_cell_state_only_changes_active_c_and_keeps_one_pass_per_packet():
    sep, en, chunk = _fake_sep()
    enroll = np.ones(ENROLL_SAMPLES, dtype=np.float32)
    packet = np.full(640, 0.2, dtype=np.float32)
    assert not sep.blend_cell_state(0.35)
    sep.separate_stream(packet, packet, enroll, contiguous=False)
    active, warm = sep._active, sep._warm_state
    assert active is not None and warm is not None
    warm_c = warm.c.copy()
    active.c[:] = warm_c + 8.0
    saved = {k: getattr(active, k).copy() for k in ("h", "buf", "head", "ola", "env")}
    cursor = active.n_in, active.n_out, active.dropped
    calls = chunk.calls

    assert sep.blend_cell_state(0.25)
    assert sep._active is active and sep._warm_state is warm
    expected = warm_c + 8.0
    expected[-2:] -= 2.0
    np.testing.assert_array_equal(active.c, expected)
    np.testing.assert_array_equal(warm.c, warm_c)
    for key, before in saved.items():
        np.testing.assert_array_equal(getattr(active, key), before)
    assert cursor == (active.n_in, active.n_out, active.dropped)
    assert sep._pushed_ahead == OLA_LAG and chunk.calls == calls

    out = sep.separate_stream(packet, packet, enroll, contiguous=True)
    np.testing.assert_allclose(out, packet, atol=1e-5)
    np.testing.assert_array_equal(active.c, expected + 1.0)
    assert chunk.calls == calls + 1 and en.calls == 1


def test_blend_cell_state_rejects_invalid_weight_reference_and_discontinuity():
    sep, _, _ = _fake_sep()
    packet = np.ones(640, dtype=np.float32)
    sep.separate_stream(packet, packet, np.ones(ENROLL_SAMPLES, dtype=np.float32))
    active, warm = sep._active, sep._warm_state
    assert active is not None and warm is not None
    before = active.c.copy()
    for alpha in (0.0, -0.1, 1.1, np.inf, np.nan):
        assert not sep.blend_cell_state(alpha)
    sep._pushed_ahead = 0
    assert not sep.blend_cell_state(0.7)
    sep._pushed_ahead = OLA_LAG
    warm.c.flat[-1] = np.nan
    assert not sep.blend_cell_state(0.7)
    np.testing.assert_array_equal(active.c, before)
    sep.reset_stream()
    assert not sep.blend_cell_state(0.7)
