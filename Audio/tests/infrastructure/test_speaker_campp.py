"""Tests for the CAM++ ONNX speaker embedder and Kaldi 80-dim FBank extractor."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from audio.infrastructure.wespeaker.campp import CamPlusPlusEmbedder, kaldi_fbank_80

ROOT = Path(__file__).resolve().parents[3]
MODEL_PATH = ROOT / ".runtime/models/campplus_sv_zh_en_16k.onnx"


def _sine_pcm(freq: float, seconds: float = 1.0, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(16000 * seconds), dtype=np.float64) / 16000.0
    wave = amp * np.sin(2.0 * np.pi * freq * t)
    return np.clip(np.round(wave * 32767.0), -32768, 32767).astype(np.int16)


def test_kaldi_fbank_80_shape_cmvn_and_short_padding():
    pcm = _sine_pcm(440.0, 1.0)
    feats = kaldi_fbank_80(pcm)
    assert feats.dtype == np.float32
    # 1 + (16000 - 400) // 160 = 98 frames
    assert feats.shape == (98, 80)
    assert np.isfinite(feats).all()
    assert np.max(np.abs(feats.mean(axis=0))) < 1e-4

    # Short clips (< 25 ms) zero-pad cleanly to 1 frame instead of raising.
    short = kaldi_fbank_80(np.zeros(120, dtype=np.int16))
    assert short.shape == (1, 80)
    assert np.isfinite(short).all()


def test_kaldi_fbank_80_cmvn_is_gain_invariant_for_audible_signal():
    loud = kaldi_fbank_80(_sine_pcm(300.0, 0.5, amp=0.5))
    quiet = kaldi_fbank_80(_sine_pcm(300.0, 0.5, amp=0.05))
    # Log-energy shift cancels out under utterance-level CMVN (except tiny quantization noise).
    assert float(np.max(np.abs(loud - quiet))) < 0.15


def test_campp_embedder_runs_with_mock_session():
    seen = {}

    class _FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name="x")]

        def get_outputs(self):
            return [SimpleNamespace(name="embedding")]

        def run(self, outputs, inputs):
            seen["outputs"] = outputs
            seen["shape"] = inputs["x"].shape
            seen["dtype"] = inputs["x"].dtype
            return [np.ones((1, 192), dtype=np.float32)]

    embedder = CamPlusPlusEmbedder("unused.onnx", session=_FakeSession())
    vec = embedder.embed(_sine_pcm(220.0, 0.48))
    assert seen["outputs"] == ["embedding"]
    assert seen["shape"] == (1, 46, 80)
    assert seen["dtype"] == np.float32
    assert vec.shape == (192,)
    assert vec.dtype == np.float32


@pytest.mark.skipif(not MODEL_PATH.is_file(), reason="CAM++ ONNX checkpoint not present")
def test_campp_real_model_shape_speed_and_separation():
    import wave

    from scipy.signal import resample_poly

    embedder = CamPlusPlusEmbedder(MODEL_PATH, device="cpu")

    def load_16k(wav_path: Path) -> np.ndarray:
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        if sr != 16000:
            raw = np.clip(
                np.round(resample_poly(raw.astype(np.float64), 16000, sr)), -32768, 32767
            ).astype(np.int16)
        return raw

    cove_greet = load_16k(ROOT / "trendcoffee/static/voice/cove/greeting.wav")
    cove_bye = load_16k(ROOT / "trendcoffee/static/voice/cove/goodbye.wav")
    juniper_bye = load_16k(ROOT / "trendcoffee/static/voice/juniper/goodbye.wav")

    t0 = time.perf_counter()
    v1 = embedder.embed(cove_greet[:16000])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    v2 = embedder.embed(cove_bye[:16000])
    v_other = embedder.embed(juniper_bye[:16000])

    assert v1.shape == (192,)
    assert v1.dtype == np.float32
    assert np.isfinite(v1).all()
    assert elapsed_ms < 50.0, f"CAM++ 1 s embed took {elapsed_ms:.1f} ms"

    def cos(x, y):
        return float(np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))

    assert embedder.provider == "CPUExecutionProvider"
    assert cos(v1, v2) > cos(v1, v_other) + 0.15
