"""Tests for causal 16 kHz DPDFNetDenoiser (mock ORT + real dpdfnet4.onnx)."""

from __future__ import annotations

import math
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from audio.infrastructure.tse.dpdfnet_denoiser import (
    DEFAULT_HOP_SIZE,
    DEFAULT_WIN_LEN,
    DPDFNetDenoiser,
    vorbis_window,
)

ROOT = Path(__file__).resolve().parents[3]
_REAL_MODEL = ROOT / ".runtime/models/dpdfnet/dpdfnet4.onnx"


class _FakeDPDFSession:
    """Identity spectral session that echoes input spectrum and increments state."""

    def __init__(
        self, *, non_finite: bool = False, meta: dict[str, str] | None = None
    ) -> None:
        self.calls = 0
        self.non_finite = non_finite
        self._meta = meta or {}
        self.seen_states: list[float] = []

    def get_inputs(self):
        return [
            SimpleNamespace(name="spec", shape=[1, 1, DEFAULT_WIN_LEN // 2 + 1, 2]),
            SimpleNamespace(name="state", shape=[4]),
        ]

    def get_outputs(self):
        return [
            SimpleNamespace(name="spec_e", shape=[1, 1, DEFAULT_WIN_LEN // 2 + 1, 2]),
            SimpleNamespace(name="state_out", shape=[4]),
        ]

    def get_modelmeta(self):
        return SimpleNamespace(custom_metadata_map=self._meta)

    def run(self, _outputs, feeds):
        self.calls += 1
        state = np.asarray(feeds["state"], dtype=np.float32)
        self.seen_states.append(float(state[0]))
        out = np.array(feeds["spec"], dtype=np.float32, copy=True)
        if self.non_finite:
            out[0, 0, 0, 0] = np.nan
        return out, state + 1.0


def _rms_db(x: np.ndarray) -> float:
    return 10.0 * math.log10(max(float(np.mean(x.astype(np.float64) ** 2)), 1e-12))


def test_vorbis_window_satisfies_cola():
    w = vorbis_window(DEFAULT_WIN_LEN)
    assert w.shape == (DEFAULT_WIN_LEN,)
    cola = w[:DEFAULT_HOP_SIZE] ** 2 + w[DEFAULT_HOP_SIZE:] ** 2
    assert np.allclose(cola, 1.0, atol=1e-6)


@pytest.mark.parametrize("chunk_samples", [640, 1280])
def test_identity_streaming_exact_length_cola_and_causality(chunk_samples: int):
    sess = _FakeDPDFSession(
        meta={
            "state_size": "4",
            "erb_norm_state_size": "2",
            "spec_norm_state_size": "2",
            "erb_norm_init": "1.5,2.5",
            "spec_norm_init": "-0.5,0.25",
        }
    )
    den = DPDFNetDenoiser("unused", session=sess)
    assert den.win_len == DEFAULT_WIN_LEN
    assert den.hop_size == DEFAULT_HOP_SIZE
    assert den.provider == "mock"
    # Warm-up ran 4 frames (40 ms) then reset() restored metadata init state
    assert sess.calls == 4

    rng = np.random.default_rng(42)
    audio = (rng.standard_normal(6 * chunk_samples) * 0.1).astype(np.float32)
    parts = []
    for s0 in range(0, len(audio), chunk_samples):
        out = den.denoise_chunk(audio[s0 : s0 + chunk_samples])
        assert out.shape == (chunk_samples,) and out.dtype == np.float32
        parts.append(out)
    full = np.concatenate(parts)

    # First frame after reset received metadata init_state[0] == 1.5
    assert sess.seen_states[4] == pytest.approx(1.5)
    # 1-hop (160 samples) pre-roll delay -> full[160:] matches audio[:-160]
    assert np.allclose(full[DEFAULT_HOP_SIZE:], audio[:-DEFAULT_HOP_SIZE], atol=1e-5)

    # Strict causality: altering the second half cannot change prefix output
    den.reset()
    alt = audio.copy()
    alt[3 * chunk_samples :] = 0.0
    parts_alt = [
        den.denoise_chunk(alt[s0 : s0 + chunk_samples])
        for s0 in range(0, len(alt), chunk_samples)
    ]
    full_alt = np.concatenate(parts_alt)
    prefix_diff = float(
        np.max(np.abs(full[: 3 * chunk_samples] - full_alt[: 3 * chunk_samples]))
    )
    assert prefix_diff == 0.0


def test_reset_pcm16_unaligned_and_non_finite_handling():
    sess = _FakeDPDFSession()
    den = DPDFNetDenoiser("unused", session=sess)

    pcm = (
        (np.sin(2 * np.pi * 440.0 * np.arange(640) / 16000.0) * 8000)
        .astype("<i2")
        .tobytes()
    )
    out_pcm = den.denoise_pcm16(pcm)
    assert len(out_pcm) == len(pcm)
    assert den.denoise_pcm16(b"") == b""
    assert den.denoise_chunk(np.zeros(0, dtype=np.float32)).size == 0

    with pytest.raises(ValueError, match="multiple of hop_size"):
        den.denoise_chunk(np.zeros(100, dtype=np.float32))
    with pytest.raises(ValueError, match="even"):
        den.denoise_pcm16(b"\x00\x01\x02")

    # Reset restores state to initial zeros
    den.reset()
    calls_before = len(sess.seen_states)
    den.denoise_chunk(np.zeros(640, dtype=np.float32))
    assert sess.seen_states[calls_before] == 0.0

    # Non-finite output raises and resets state
    bad_sess = _FakeDPDFSession(non_finite=False)
    bad_den = DPDFNetDenoiser("unused", session=bad_sess)
    bad_sess.non_finite = True
    with pytest.raises(ValueError, match="non-finite"):
        bad_den.denoise_chunk(np.zeros(640, dtype=np.float32))
    bad_sess.non_finite = False
    idx = len(bad_sess.seen_states)
    bad_den.denoise_chunk(np.zeros(640, dtype=np.float32))
    assert bad_sess.seen_states[idx] == 0.0


@pytest.mark.skipif(
    not _REAL_MODEL.is_file(), reason="dpdfnet4.onnx not installed in .runtime/models"
)
def test_real_dpdfnet4_causality_noise_suppression_and_latency():
    den = DPDFNetDenoiser(_REAL_MODEL, threads=1)
    assert den.provider == "CPUExecutionProvider"

    rng = np.random.default_rng(123)
    sr = 16000
    t = np.arange(3 * sr, dtype=np.float32) / sr
    # 3 seconds of stationary low-frequency hum + broadband noise (~-28 dBFS)
    noise = (
        0.04 * np.sin(2 * np.pi * 100.0 * t) + 0.02 * rng.standard_normal(len(t))
    ).astype(np.float32)

    chunks = []
    lat_ms = []
    for s0 in range(0, len(noise), 640):
        t0 = time.perf_counter()
        out = den.denoise_chunk(noise[s0 : s0 + 640])
        lat_ms.append((time.perf_counter() - t0) * 1000.0)
        assert out.shape == (640,) and np.isfinite(out).all()
        chunks.append(out)
    cleaned = np.concatenate(chunks)

    # After 1 s convergence, stationary hum + white noise is suppressed by > 20 dB
    drop_db = _rms_db(noise[sr:]) - _rms_db(cleaned[sr:])
    assert drop_db > 20.0, f"expected >20 dB noise suppression, got {drop_db:.1f} dB"

    # Real-time CPU latency budget well below 40 ms chunk size
    p95 = sorted(lat_ms[5:])[int(0.95 * len(lat_ms[5:]))]
    assert p95 < 25.0, f"expected p95 < 25 ms per 40 ms chunk, got {p95:.2f} ms"

    # Strict causality check on real ONNX graph
    den.reset()
    a = np.concatenate(
        [den.denoise_chunk(noise[s : s + 640]) for s in range(0, 2 * sr, 640)]
    )
    den.reset()
    noise_alt = noise[: 2 * sr].copy()
    noise_alt[sr:] = 0.0
    b = np.concatenate(
        [den.denoise_chunk(noise_alt[s : s + 640]) for s in range(0, 2 * sr, 640)]
    )
    assert float(np.max(np.abs(a[:sr] - b[:sr]))) == 0.0
