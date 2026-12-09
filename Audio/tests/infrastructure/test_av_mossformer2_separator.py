"""AV-MossFormer2 lip-conditioned extraction behind the gate's AV request.

All but the two nvidia tests at the end inject a fake model (it records what it is fed)
and, for the enrolment check, a fake embedder (a stream's "voice" is its tone): no
torch, no GPU. The nvidia tests run the real weights.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np
import pytest

from audio.domain.signal import SAMPLE_RATE
from audio.infrastructure.tse.av_mossformer2_separator import (
    AvMossFormer2Separator,
    CompiledModel,
)

GUEST_HZ, OTHER_HZ = 220.0, 600.0

ROOT = Path(__file__).resolve().parents[3]
_INSTALLED = ROOT / ".runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt"
_EVALUATED = (
    ROOT
    / "output/av-tse-2026-12-04/models/AV_MossFormer2_TSE_16K/last_best_checkpoint.pt"
)


def _checkpoint() -> Path:
    if "TREND_AV_TSE_MODEL" in os.environ:
        return Path(os.environ["TREND_AV_TSE_MODEL"])
    return _INSTALLED if _INSTALLED.exists() else _EVALUATED


WINDOW = 48000  # 3 s: 2.28 s earlier audio, a 0.48 s stretch, 0.24 s look-ahead
SKIP, N = 36480, 7680


def tone(hz: float, seconds: float, amplitude: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (amplitude * np.sin(2 * np.pi * hz * t)).astype(np.float32)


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


def lips75(seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, (75, 112, 112), dtype=np.uint8)


class Recorder:
    """A model that scales its audio by ``gain`` and keeps what it was given."""

    def __init__(self, gain: float = 0.5) -> None:
        self.gain = gain
        self.audio: list[np.ndarray] = []
        self.visual: list[np.ndarray] = []

    def __call__(self, audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        self.audio.append(audio.copy())
        self.visual.append(visual.copy())
        return (self.gain * audio).astype(np.float32)


def separator(model=None, embedder=None, **kwargs) -> AvMossFormer2Separator:
    return AvMossFormer2Separator(
        "unused.pt",
        embedder,
        device="cpu",
        model=model if model is not None else Recorder(),
        **kwargs,
    )


def test_the_port_values_are_the_three_second_av_window():
    sep = separator()
    assert sep.window_samples == WINDOW
    assert sep.context_s == 2.28
    assert sep.lookahead_packets == 3
    assert sep.fps == 25
    assert sep.enroll_samples == 48000
    assert sep.min_cosine == 0.25


def test_the_stretch_part_is_scaled_onto_the_mix():
    mix = tone(GUEST_HZ, 3.0, 0.2)
    sep = separator(Recorder(0.5))  # the model's level is not the mix's level
    out = sep.separate(mix, lips75(), None, skip=SKIP, n=N)
    assert out.dtype == np.float32 and out.shape == (N,)
    np.testing.assert_allclose(out, mix[SKIP : SKIP + N], atol=1e-5)


def test_audio_is_peak_normalised_for_the_model_but_not_in_the_output():
    mix = tone(GUEST_HZ, 3.0, 0.2)
    model = Recorder()
    out = separator(model).separate(mix, lips75(), None, SKIP, N)
    assert float(np.abs(model.audio[0]).max()) == pytest.approx(1.0, abs=1e-6)
    assert model.audio[0].dtype == np.float32 and model.audio[0].shape == (WINDOW,)
    assert float(np.abs(out).max()) == pytest.approx(0.2, abs=1e-3)  # the mix's level


def test_lips_are_normalised_as_clearvoice():
    crops = lips75(1)
    model = Recorder()
    separator(model).separate(tone(GUEST_HZ, 3.0), crops, None, SKIP, N)
    seen = model.visual[0]
    assert seen.shape == (75, 112, 112) and seen.dtype == np.float32
    np.testing.assert_allclose(
        seen, (crops.astype(np.float32) / 255 - 0.4161) / 0.1688, atol=1e-5
    )


def test_a_short_mix_is_padded_at_the_front():
    mix = tone(GUEST_HZ, 30000 / SAMPLE_RATE, 0.2)
    model = Recorder()
    # skip counts in the mix as the caller holds it: the stretch is its last N samples.
    out = separator(model).separate(mix, lips75(), None, skip=30000 - N, n=N)
    seen = model.audio[0]
    assert seen.shape == (WINDOW,)
    assert not seen[: WINDOW - 30000].any()  # zeros first
    assert seen[WINDOW - 30000 :].any()
    np.testing.assert_allclose(out, mix[-N:], atol=1e-5)


def test_a_long_mix_uses_its_newest_window():
    mix = tone(GUEST_HZ, 4.0, 0.2)
    model = Recorder()
    out = separator(model).separate(mix, lips75(), None, skip=16000 + SKIP, n=N)
    assert len(model.audio[0]) == WINDOW
    np.testing.assert_allclose(out, mix[16000 + SKIP : 16000 + SKIP + N], atol=1e-5)


def test_a_silent_window_gives_silence_not_nan():
    out = separator().separate(np.zeros(WINDOW, np.float32), lips75(), None, SKIP, N)
    assert out.shape == (N,) and not out.any()


def test_lips_must_cover_the_window():
    sep = separator()
    mix = tone(GUEST_HZ, 3.0)
    with pytest.raises(ValueError, match="75"):
        sep.separate(mix, lips75()[:50], None, SKIP, N)
    with pytest.raises(ValueError, match="112"):
        sep.separate(mix, np.zeros((75, 96, 96), np.uint8), None, SKIP, N)


def test_a_stretch_outside_the_window_raises():
    sep = separator()
    mix = tone(GUEST_HZ, 3.0)
    with pytest.raises(ValueError, match="stretch"):
        sep.separate(mix, lips75(), None, skip=WINDOW - N + 1, n=N)
    with pytest.raises(ValueError, match="stretch"):
        sep.separate(mix[:30000], lips75(), None, skip=-1, n=N)


def test_without_an_enrolment_the_model_output_is_returned_unchecked():
    embedder = ToneEmbedder()
    sep = separator(embedder=embedder)
    out = sep.separate(tone(OTHER_HZ, 3.0, 0.2), lips75(), None, SKIP, N)
    assert out.any() and not embedder.calls


def test_with_an_enrolment_the_enrolled_voice_is_returned():
    mix = tone(GUEST_HZ, 3.0, 0.2)
    sep = separator(embedder=ToneEmbedder())
    out = sep.separate(mix, lips75(), tone(GUEST_HZ, 3.0, 0.1), SKIP, N)
    np.testing.assert_allclose(out, mix[SKIP : SKIP + N], atol=1e-5)


def test_with_an_enrolment_a_foreign_voice_is_silenced():
    mix = tone(GUEST_HZ, 3.0, 0.2)
    sep = separator(embedder=ToneEmbedder())
    out = sep.separate(mix, lips75(), tone(OTHER_HZ, 3.0, 0.1), SKIP, N)
    assert out.dtype == np.float32 and out.shape == (N,)
    assert not out.any()


def test_two_seconds_ending_at_the_stretch_are_embedded_and_the_enrolment_once():
    mix = tone(GUEST_HZ, 3.0, 0.2)
    embedder = ToneEmbedder()
    sep = separator(embedder=embedder)
    enroll = tone(GUEST_HZ, 3.0, 0.1)
    sep.separate(mix, lips75(), enroll, SKIP, N)
    sep.separate(mix, lips75(), enroll, SKIP, N)
    lengths = [len(c) for c in embedder.calls]
    assert lengths.count(32000) == 2  # 2.0 s of model output, per call
    assert lengths.count(48000) == 1  # the enrolment, cached


# A 3-packet stretch (0.24 s) as the gate sends it: it ends 6 packets (0.48 s) before
# the window's end; the 2.0 s ending at it start at sample 8320 of the window.
SHORT_N = 3840
SHORT_SKIP = WINDOW - 7680 - SHORT_N  # 36480
CHECK_START = WINDOW - 7680 - 32000  # 8320


def pieces(*parts: tuple[float, int, float]) -> np.ndarray:
    """(tone Hz, samples, amplitude) pieces end to end, a 3 s mix in all."""
    mix = np.concatenate([tone(hz, n / SAMPLE_RATE, amp) for hz, n, amp in parts])
    assert len(mix) == WINDOW
    return mix


def test_a_short_stretch_of_the_guest_is_judged_on_the_two_seconds_before_it():
    # The guest talked for the 1.76 s before the stretch; the stretch alone sounds
    # foreign (a short phrase TitaNet cannot place). The 2 s ending at it are the
    # guest's: kept.
    mix = pieces(
        (OTHER_HZ, CHECK_START, 0.2),
        (GUEST_HZ, SHORT_SKIP - CHECK_START, 0.2),
        (OTHER_HZ, SHORT_N, 0.2),
        (OTHER_HZ, 7680, 0.2),
    )
    sep = separator(embedder=ToneEmbedder())
    out = sep.separate(mix, lips75(), tone(GUEST_HZ, 3.0, 0.1), SHORT_SKIP, SHORT_N)
    np.testing.assert_allclose(out, mix[SHORT_SKIP : SHORT_SKIP + SHORT_N], atol=1e-5)


def test_audio_outside_the_two_seconds_does_not_vouch_for_the_stretch():
    # The 2 s ending at the stretch are another voice (the stretch itself sounds like
    # the guest); the loud guest before them and in the look-ahead does not count:
    # silenced.
    mix = pieces(
        (GUEST_HZ, CHECK_START, 0.3),
        (OTHER_HZ, SHORT_SKIP - CHECK_START, 0.05),
        (GUEST_HZ, SHORT_N, 0.05),
        (GUEST_HZ, 7680, 0.3),
    )
    sep = separator(embedder=ToneEmbedder())
    out = sep.separate(mix, lips75(), tone(GUEST_HZ, 3.0, 0.1), SHORT_SKIP, SHORT_N)
    assert out.shape == (SHORT_N,) and not out.any()


def test_the_voice_check_skips_the_zeros_before_a_short_mix():
    mix = tone(GUEST_HZ, 30000 / SAMPLE_RATE, 0.2)  # 18000 zeros pad the window's front
    embedder = ToneEmbedder()
    sep = separator(embedder=embedder)
    sep.separate(mix, lips75(), tone(GUEST_HZ, 3.0, 0.1), skip=30000 - 7680 - N, n=N)
    lengths = [len(c) for c in embedder.calls]
    assert 30000 - 7680 in lengths  # from the mix's first sample to the stretch's end


class NanEmbedder(ToneEmbedder):
    def embed(self, pcm: np.ndarray) -> np.ndarray:
        return np.full(2, np.nan, np.float32)


def test_a_non_finite_cosine_is_silence():
    sep = separator(embedder=NanEmbedder())
    out = sep.separate(tone(GUEST_HZ, 3.0), lips75(), tone(GUEST_HZ, 3.0), SKIP, N)
    assert not out.any()


def test_an_enrolment_without_an_embedder_raises():
    with pytest.raises(ValueError, match="embedder"):
        separator().separate(
            tone(GUEST_HZ, 3.0), lips75(), tone(GUEST_HZ, 3.0), SKIP, N
        )


def test_a_non_finite_output_raises():
    def model(audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        out = audio.copy()
        out[SKIP + 10] = np.nan
        return out

    with pytest.raises(ValueError, match="non-finite"):
        separator(model).separate(tone(GUEST_HZ, 3.0), lips75(), None, SKIP, N)


def test_a_non_finite_output_in_the_checked_two_seconds_raises():
    def model(audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        out = audio.copy()
        out[SKIP - 1000] = np.nan  # before the stretch, inside the 2 s ending at it
        return out

    sep = separator(model, ToneEmbedder())
    with pytest.raises(ValueError, match="non-finite"):
        sep.separate(tone(GUEST_HZ, 3.0), lips75(), tone(GUEST_HZ, 3.0, 0.1), SKIP, N)


def test_a_non_finite_output_raises_even_with_an_enrolment():
    def model(audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        return np.full_like(audio, np.nan)

    sep = separator(model, ToneEmbedder())
    with pytest.raises(ValueError, match="non-finite"):
        sep.separate(tone(GUEST_HZ, 3.0), lips75(), tone(GUEST_HZ, 3.0, 0.1), SKIP, N)


# The compiled fp16 network (2026-12-06, output/gpu-stack-2026-12-06/): built while the
# worker loads, before any other thread uses torch (a build beside autocast on another
# thread deadlocked); it serves once it agrees with its TF32 reference.


class Gain:
    """An AvModel that scales its audio by ``gain`` and counts its calls."""

    def __init__(self, gain: float = 0.5, fail_after: int | None = None) -> None:
        self.gain, self.calls, self.fail_after = gain, 0, fail_after

    def __call__(self, audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise RuntimeError("compiled call failed")
        return (self.gain * audio).astype(np.float32)


AUDIO, VISUAL = tone(GUEST_HZ, 3.0), np.zeros((75, 112, 112), np.float32)


def test_the_compiled_model_serves_the_eager_model_until_its_build_passes():
    eager, fast = Gain(), Gain()
    model = CompiledModel(eager, lambda: (fast, Gain()))
    assert model.state == "eager"
    model(AUDIO, VISUAL)
    assert (eager.calls, fast.calls) == (1, 0)
    model.build_now()
    assert model.state == "compiled"
    checked = fast.calls  # the agreement check ran it once
    out = model(AUDIO, VISUAL)
    assert (eager.calls, fast.calls) == (1, checked + 1)
    assert np.allclose(out, 0.5 * AUDIO)


def test_a_failed_build_keeps_the_eager_model(caplog):
    eager = Gain()

    def build():
        raise RuntimeError("inductor failed")

    model = CompiledModel(eager, build)
    model.build_now()
    assert model.state == "failed" and "inductor failed" in caplog.text
    model(AUDIO, VISUAL)
    assert eager.calls == 1


def test_a_build_that_disagrees_with_its_reference_is_refused(caplog):
    # 0.5 against 0.4: 12 dB apart, under the 30 dB the swap needs (measured: 43-64 dB).
    eager, fast = Gain(), Gain(0.5)
    model = CompiledModel(eager, lambda: (fast, Gain(0.4)))
    model.build_now()
    assert model.state == "failed" and "agree" in caplog.text
    model(AUDIO, VISUAL)
    assert eager.calls == 1 and fast.calls == 1


def test_a_non_finite_compiled_output_is_refused():
    def nan_model(audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        return np.full_like(audio, np.nan)

    eager = Gain()
    model = CompiledModel(eager, lambda: (nan_model, Gain()))
    model.build_now()
    assert model.state == "failed"
    model(AUDIO, VISUAL)
    assert eager.calls == 1


class NanAfter(Gain):
    """Agrees with its reference for ``good`` calls, then answers NaN."""

    def __init__(self, good: int) -> None:
        super().__init__()
        self.good = good

    def __call__(self, audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        out = super().__call__(audio, visual)
        return out if self.calls <= self.good else np.full_like(out, np.nan)


def test_a_non_finite_compiled_answer_is_replaced_by_the_eager_one(caplog):
    eager, fast = Gain(), NanAfter(good=1)
    model = CompiledModel(eager, lambda: (fast, Gain()))
    model.build_now()
    out = model(AUDIO, VISUAL)
    assert np.isfinite(out).all() and eager.calls == 1 and model.state == "compiled"
    assert "not finite" in caplog.text


def test_three_non_finite_compiled_answers_in_a_row_leave_eager_for_good():
    eager, fast = Gain(), NanAfter(good=1)
    model = CompiledModel(eager, lambda: (fast, Gain()))
    model.build_now()
    for _ in range(3):
        model(AUDIO, VISUAL)
    assert model.state == "failed"
    model(AUDIO, VISUAL)
    assert fast.calls == 4 and eager.calls == 4  # the fourth call went to TF32 only


def test_a_finite_answer_resets_the_non_finite_count():
    class Pattern(Gain):
        """Agrees with its reference first, then answers NaN, good, NaN, NaN."""

        def __call__(self, audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
            out = super().__call__(audio, visual)
            return np.full_like(out, np.nan) if self.calls in (2, 4, 5) else out

    model = CompiledModel(Gain(), lambda: (Pattern(), Gain()))
    model.build_now()
    for _ in range(4):
        model(AUDIO, VISUAL)
    assert model.state == "compiled"  # two in a row since the last finite answer


def test_a_compiled_call_that_raises_falls_back_to_eager_for_good(caplog):
    eager, fast = Gain(), Gain(fail_after=1)  # passes the check, then raises
    model = CompiledModel(eager, lambda: (fast, Gain()))
    model.build_now()
    assert model.state == "compiled"
    out = model(AUDIO, VISUAL)  # this call still gets an answer, from the eager model
    assert np.allclose(out, 0.5 * AUDIO) and eager.calls == 1
    assert model.state == "failed" and "compiled call failed" in caplog.text
    model(AUDIO, VISUAL)
    assert eager.calls == 2 and fast.calls == 2  # never called again


@pytest.mark.nvidia
def test_real_weights_compiled_in_fp16_agree_with_tf32_and_run_faster():
    torch = pytest.importorskip("torch")
    pytest.importorskip("einops")
    pytest.importorskip("rotary_embedding_torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA not available")
    checkpoint = _checkpoint()
    if not checkpoint.exists():
        pytest.skip("no AV-MossFormer2 checkpoint")
    from audio.infrastructure.tse.av_mossformer2_separator import _load

    case = ROOT / "output/gpu-stack-2026-12-06/av_window_case.npz"
    if not case.exists():
        pytest.skip("no real AV window (a ViCocktail speech mix and its lips)")
    torch.backends.cuda.matmul.allow_tf32 = True  # as the worker sets it
    model = _load(str(checkpoint), "cuda", compiled=True)  # built by the caller
    window = np.load(case)
    audio = window["mix"] / float(np.abs(window["mix"]).max())  # as `separate` feeds it
    lips = ((window["lips"] / 255.0 - 0.4161) / 0.1688).astype(np.float32)
    eager_out = model(audio, lips)
    model.build_now()  # about 2 min with a cold inductor cache
    assert model.state == "compiled"
    fast_out = model(audio, lips)
    want = eager_out.astype(np.float64)
    err = fast_out.astype(np.float64) - want
    snr = 10 * np.log10((want**2).sum() / ((err**2).sum() + 1e-12))
    assert snr > 30, f"compiled fp16 against TF32: {snr:.1f} dB"  # measured 43-64 dB

    times: dict[str, list[float]] = {"compiled": [], "tf32": []}
    for _ in range(12):  # alternating, so a busier GPU slows both alike
        for name, run in (("compiled", model), ("tf32", model._eager)):
            started = time.perf_counter()
            run(audio, lips)
            times[name].append(time.perf_counter() - started)
    fast_s, tf32_s = (float(np.median(times[k][2:])) for k in ("compiled", "tf32"))
    said = f"compiled {fast_s * 1000:.0f} ms, TF32 {tf32_s * 1000:.0f} ms"
    assert fast_s < tf32_s, said
    # Another window shape would need a new trace: never at run time. TF32 answers the
    # call, and the compiled network is not used again.
    short = model(audio[:32000], lips[:50])
    assert short.shape == (32000,) and np.isfinite(short).all()
    assert model.state == "failed"


@pytest.mark.nvidia
def test_real_weights_load_and_run_a_window_in_under_a_second():
    torch = pytest.importorskip("torch")
    pytest.importorskip("einops")
    pytest.importorskip("rotary_embedding_torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA not available")
    checkpoint = _checkpoint()
    if not checkpoint.exists():
        pytest.skip("no AV-MossFormer2 checkpoint")
    sep = AvMossFormer2Separator(str(checkpoint), None)  # warm-up runs in __init__
    mix = np.zeros(WINDOW, np.float32)
    lips = np.zeros((75, 112, 112), np.uint8)
    started = time.monotonic()
    out = sep.separate(mix, lips, None, SKIP, N)
    elapsed = time.monotonic() - started
    assert out.shape == (N,) and out.dtype == np.float32 and np.isfinite(out).all()
    assert elapsed < 1.0, f"one 3 s window took {elapsed:.2f} s"
