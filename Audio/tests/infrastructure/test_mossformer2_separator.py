"""MossFormer2 separation behind the Separator port, the guest picked by voiceprint.

All but the last test inject a fake model (two known streams) and a fake embedder
(a stream's "voice" is its tone): no torch, no GPU. The last runs the real weights.
"""

from __future__ import annotations

import os
import wave
from pathlib import Path

import numpy as np
import pytest

from audio.domain.signal import SAMPLE_RATE
from audio.infrastructure.tse.mossformer2_separator import MossFormer2Separator

ROOT = Path(__file__).resolve().parents[3]
_CHECKPOINT = Path(
    os.environ.get(
        "TREND_TSE_MODEL",
        ROOT / ".runtime/models/mossformer2_ss_16k/last_best_checkpoint.pt",
    )
)
# pyannote-audio tutorial asset (MIT), fetched by test_speaker_sortformer.
_SAMPLE = Path.home() / ".cache" / "openjarvis-test-assets" / "sample.wav"
GUEST_HZ, OTHER_HZ, THIRD_HZ = 220.0, 600.0, 1000.0


def tone(hz: float, seconds: float, amplitude: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (amplitude * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def corr(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.corrcoef(a, b)[0, 1])


class ToneEmbedder:
    """A stream's voice is how much of each tone it holds (int16 in, like TitaNet)."""

    def __init__(self, tones: tuple[float, ...] = (GUEST_HZ, OTHER_HZ)) -> None:
        self.calls: list[np.ndarray] = []
        self.tones = tones

    def embed(self, pcm: np.ndarray) -> np.ndarray:
        assert pcm.dtype == np.int16
        self.calls.append(pcm.copy())
        x = pcm.astype(np.float64)
        t = np.arange(len(x)) / SAMPLE_RATE
        power = [
            np.hypot(x @ np.sin(2 * np.pi * hz * t), x @ np.cos(2 * np.pi * hz * t))
            for hz in self.tones
        ]
        return np.asarray(power, dtype=np.float32)


class TwoStreams:
    """Separation that knows the answer: the other talker first, the guest second."""

    def __init__(self, guest: np.ndarray, other: np.ndarray) -> None:
        self.guest, self.other = guest, other
        self.windows: list[int] = []

    def __call__(self, window: np.ndarray) -> list[np.ndarray]:
        self.windows.append(len(window))
        w = len(window)
        return [3.0 * self.other[-w:], 2.0 * self.guest[-w:]]


def separator(guest_s: float = 2.0, embedder=None):
    guest = tone(GUEST_HZ, max(guest_s, 2.0), 0.2)
    other = tone(OTHER_HZ, max(guest_s, 2.0), 0.4)  # the other talker is louder
    model = TwoStreams(guest, other)
    embedder = embedder or ToneEmbedder()
    sep = MossFormer2Separator("unused.pt", embedder, device="cpu", model=model)
    return sep, model, embedder, guest, other


def test_the_port_values_are_the_two_second_window():
    sep, *_ = separator()
    assert sep.window_samples == 32000
    assert sep.enroll_samples == 48000
    assert sep.context_s == 1.04


def test_the_stream_closest_to_the_enrolment_is_returned():
    sep, model, _, guest, other = separator()
    mix = guest + other
    out = sep.separate(mix, tone(GUEST_HZ, 3.0, 0.1))
    assert out.dtype == np.float32 and out.shape == mix.shape
    assert model.windows == [32000]
    assert corr(out, guest) > 0.99
    # Least squares onto the mix: the guest's own level in the mix, not the model's.
    assert np.allclose(out, guest, atol=1e-3)


def test_the_output_is_aligned_to_the_end_of_the_mix():
    sep, _, _, guest, other = separator(3.0)
    mix = guest + other
    out = sep.separate(mix, tone(GUEST_HZ, 3.0, 0.1))
    assert out.shape == (3 * SAMPLE_RATE,)
    assert not out[:SAMPLE_RATE].any()
    assert corr(out[SAMPLE_RATE:], guest[SAMPLE_RATE:]) > 0.99


def test_a_mix_shorter_than_the_window_returns_the_same_length():
    sep, model, _, guest, other = separator()
    mix = (guest + other)[-SAMPLE_RATE // 2 :]
    out = sep.separate(mix, tone(GUEST_HZ, 3.0, 0.1))
    assert out.shape == (SAMPLE_RATE // 2,) and np.isfinite(out).all()
    assert model.windows == [32000]  # zeros before the mix, as before a session's start
    assert corr(out, guest[-SAMPLE_RATE // 2 :]) > 0.99


def test_a_changed_enrolment_is_embedded_again():
    sep, _, embedder, guest, other = separator()
    mix = guest + other
    first, second = tone(GUEST_HZ, 3.0, 0.1), tone(GUEST_HZ, 3.0, 0.15)

    def enrolment_embeds(enroll: np.ndarray) -> int:
        pcm = np.round(enroll * 32768).astype(np.int16)
        return sum(np.array_equal(call, pcm) for call in embedder.calls)

    sep.separate(mix, first)
    sep.separate(mix, first)
    assert enrolment_embeds(first) == 1  # cached while the enrolment is unchanged
    sep.separate(mix, second)
    assert enrolment_embeds(second) == 1  # a restarted enrolment is embedded again
    # After a restart the other talker's enrolment picks the other talker.
    out = sep.separate(mix, tone(OTHER_HZ, 3.0, 0.1))
    assert corr(out, other) > 0.99


def three_voices() -> ToneEmbedder:
    return ToneEmbedder((GUEST_HZ, OTHER_HZ, THIRD_HZ))


def test_the_floor_defaults_to_the_gates_voice_reject():
    sep, *_ = separator()
    assert sep.min_cosine == 0.25


def test_the_enrolled_speaker_present_is_returned_above_the_floor():
    sep, _, _, guest, other = separator(embedder=three_voices())
    out = sep.separate(guest + other, tone(GUEST_HZ, 3.0, 0.1))
    assert np.allclose(out, guest, atol=1e-3)


def test_no_stream_in_the_enrolled_voice_returns_silence():
    # Final review 2026-11-16: the stream closest to the enrolment was returned even
    # when neither was the guest (a companion's words over the guest's moving lips).
    sep, _, _, guest, other = separator(embedder=three_voices())
    mix = guest + other
    out = sep.separate(mix, tone(THIRD_HZ, 3.0, 0.1))  # enrolled: a third voice
    assert out.dtype == np.float32 and out.shape == mix.shape
    assert not out.any()


class NanFor(ToneEmbedder):
    """TitaNet that returns a non-finite embedding for the other talker's stream."""

    def embed(self, pcm: np.ndarray) -> np.ndarray:
        power = super().embed(pcm)
        return np.full_like(power, np.nan) if power[1] > power[0] else power


def test_a_non_finite_embedding_never_wins():
    sep, _, _, guest, other = separator(embedder=NanFor())
    out = sep.separate(guest + other, tone(GUEST_HZ, 3.0, 0.1))
    assert np.allclose(out, guest, atol=1e-3)


def test_a_non_finite_separation_raises():
    guest = tone(GUEST_HZ, 2.0, 0.2)
    broken = guest.copy()
    broken[100] = np.nan

    def model(window: np.ndarray) -> list[np.ndarray]:
        return [broken, np.zeros_like(guest)]

    sep = MossFormer2Separator("unused.pt", ToneEmbedder(), device="cpu", model=model)
    with pytest.raises(ValueError, match="non-finite"):
        sep.separate(guest, tone(GUEST_HZ, 3.0, 0.1))


@pytest.mark.nvidia
def test_real_weights_keep_a_lone_speaker():
    torch = pytest.importorskip("torch")
    pytest.importorskip("nemo.collections.asr")
    if not torch.cuda.is_available():
        pytest.skip("CUDA not available")
    if not _CHECKPOINT.exists() or not _SAMPLE.exists():
        pytest.skip("MossFormer2 checkpoint or sample asset missing")
    from audio.infrastructure.nemo.titanet import TitaNetEmbedder

    with wave.open(str(_SAMPLE)) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768.0

    def seg(a: float, b: float) -> np.ndarray:
        return audio[int(a * SAMPLE_RATE) : int(b * SAMPLE_RATE)].astype(np.float32)

    # speaker91 alone: 2 s to pass through, 3 s of other solo speech to enroll.
    target, enroll = seg(21.8, 23.8), seg(14.8, 17.8)
    sep = MossFormer2Separator(str(_CHECKPOINT), TitaNetEmbedder("titanet_small"))
    out = sep.separate(target, enroll)
    assert out.shape == target.shape and np.isfinite(out).all()
    assert corr(out, target) > 0.9
