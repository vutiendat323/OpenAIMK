"""Smooth edges in the audio the voice gate forwards to the native voice (2026-12-07).

The gate decides per 80 ms packet: the guest's audio or digital silence. A hard switch while the
guest is loud clicks; in the 10:07 session 10 of 16 switches happened while the guest was loud,
9 of them where the gate opened. `EdgeFader` fades the first `FADE_SAMPLES` of a kept packet in
when the packet before it in the forwarded stream was not kept audio, and lets the real audio fade
out over the first `FADE_SAMPLES` of a silence packet that directly follows kept audio. Packet
sizes never change (the native input takes 2560-byte packets only). Pure Python: the root
environment has no numpy.
"""

from __future__ import annotations

import array
import math

FADE_SAMPLES = 80  # 5 ms at 16 kHz
PACKET_S = 0.08
CONTIGUOUS_S = 0.02  # `t` steps by 80 ms (+1 µs where GateSession keeps it strictly increasing)

_RISE = tuple(0.5 - 0.5 * math.cos(math.pi * (i + 0.5) / FADE_SAMPLES) for i in range(FADE_SAMPLES))
_FALL = tuple(1.0 - g for g in _RISE)


def fade_in(pcm: bytes) -> bytes:
    """`pcm` with its first `FADE_SAMPLES` rising from silence (a raised-cosine ramp)."""
    s = array.array("h", pcm)
    for i in range(min(FADE_SAMPLES, len(s))):
        s[i] = round(s[i] * _RISE[i])
    return s.tobytes()


def _tail(original: bytes, size: int) -> bytes:
    """`size` bytes: the start of `original` fading to zero over `FADE_SAMPLES`, then silence."""
    source = array.array("h", original[: FADE_SAMPLES * 2])
    out = array.array("h", bytes(size))
    for i in range(min(len(source), len(out))):
        out[i] = round(source[i] * _FALL[i])
    return out.tobytes()


class EdgeFader:
    """One guest session's forwarded stream, shaped packet by packet in forwarding order."""

    def __init__(self) -> None:
        self._last_end: float | None = None
        self._last_voice = False  # the last forwarded packet carried kept (non-zero) audio

    def shape(self, t: float, pcm: bytes, accepted: bool, original: bytes | None) -> bytes:
        """The bytes to forward for the gate's Out at `t` (`pcm`, `accepted`). `original` is the
        packet's microphone audio, the source of the fade-out tail (None: no tail)."""
        packet_s = len(pcm) / 32000.0 if pcm else PACKET_S
        follows = (
            self._last_voice
            and self._last_end is not None
            and abs(t - self._last_end) <= CONTIGUOUS_S
        )
        voice = accepted and any(pcm)
        if voice and not follows:
            out = fade_in(pcm)
        elif not accepted and follows and original:
            out = _tail(original, len(pcm))
        else:
            out = pcm
        self._last_end, self._last_voice = t + packet_s, voice
        return out

    def passthrough(self, t: float, packet_s: float = PACKET_S) -> None:
        """Record an un-gated continuous packet so a following silence fades out smoothly."""
        self._last_end, self._last_voice = t + packet_s, True
