"""EdgeFader: the forwarded stream fades in and out where the voice gate switches (2026-12-07).

A hard switch between the guest's audio and digital silence clicks: in the 10:07 session 10 of 16
switches happened while the guest was loud, 9 of them where the gate opened. Pure Python (the
root environment has no numpy).
"""

import array

from trendcoffee.gate_fade import FADE_SAMPLES, EdgeFader

LOUD = 8000


def packet(value=LOUD):
    return array.array("h", [value] * 1280).tobytes()


SILENCE = bytes(2560)


def samples(pcm):
    return array.array("h", pcm)


def test_the_first_kept_packet_after_silence_fades_in():
    fader = EdgeFader()
    assert fader.shape(0.0, SILENCE, False, packet()) == SILENCE
    out = samples(fader.shape(0.08, packet(), True, packet()))
    assert len(out) == 1280
    assert abs(out[0]) < LOUD * 0.01  # starts at (almost) zero, no click
    ramp = out[:FADE_SAMPLES]
    assert all(a <= b for a, b in zip(ramp, ramp[1:], strict=False))  # rises smoothly
    assert list(out[FADE_SAMPLES:]) == [LOUD] * (1280 - FADE_SAMPLES)


def test_the_first_kept_packet_of_the_session_fades_in():
    out = samples(EdgeFader().shape(0.0, packet(), True, packet()))
    assert abs(out[0]) < LOUD * 0.01


def test_contiguous_kept_packets_pass_unchanged():
    fader = EdgeFader()
    fader.shape(0.0, packet(), True, packet())
    assert fader.shape(0.080001, packet(), True, packet()) == packet()


def test_a_kept_packet_after_a_gap_fades_in():
    # The packets between were not forwarded (held, or silence dropped while the native input
    # still had audio queued): the two packets meet in the native input without their middle.
    fader = EdgeFader()
    fader.shape(0.0, packet(), True, packet())
    out = samples(fader.shape(0.24, packet(), True, packet()))
    assert abs(out[0]) < LOUD * 0.01


def test_silence_right_after_kept_audio_fades_the_real_audio_out():
    fader = EdgeFader()
    fader.shape(0.0, packet(), True, packet())
    out = samples(fader.shape(0.08, SILENCE, False, packet()))
    assert len(out) == 1280
    tail = out[:FADE_SAMPLES]
    assert tail[0] > LOUD * 0.9  # continues the guest's audio...
    assert abs(tail[-1]) < LOUD * 0.05  # ...down to (almost) zero
    assert all(a >= b for a, b in zip(tail, tail[1:], strict=False))
    assert not any(out[FADE_SAMPLES:])  # then the gate's silence


def test_silence_after_a_gap_stays_silent():
    # A tail that does not follow the kept audio directly would be a click of its own.
    fader = EdgeFader()
    fader.shape(0.0, packet(), True, packet())
    assert fader.shape(0.24, SILENCE, False, packet()) == SILENCE


def test_silence_without_its_original_audio_stays_silent():
    fader = EdgeFader()
    fader.shape(0.0, packet(), True, packet())
    assert fader.shape(0.08, SILENCE, False, None) == SILENCE


def test_kept_digital_silence_is_not_kept_audio():
    # AV's voice check answers "not the guest" with zeros that leave as accepted: no tail after it.
    fader = EdgeFader()
    fader.shape(0.0, SILENCE, True, packet())
    assert fader.shape(0.08, SILENCE, False, packet()) == SILENCE
