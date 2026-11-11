"""Kiosk voice gate: decides per 80 ms microphone packet which audio reaches the assistant.

Pure decision core (standard library only). A driver feeds one `Signals` per packet and forwards
the returned `Out` list in order; a packet that is not accepted is returned as silence of the same
length. See docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md.

Rules covered: 1 (Trend is playing: only the guest's barge-in passes), 2 (voiceprint not ready:
hold an utterance until the guest's face confirms it), 3 and 4 (voiceprint ready: guest visible or
hidden) and 6 (the unseparated mix is forwarded while another face talks and the guest ASD is
high, in the rule 2 path). An uncertain voice while another face talks waits for the overlap path.
"""

from collections import deque
from dataclasses import dataclass

PACKET_BYTES = 2560  # 80 ms of 16 kHz mono 16-bit PCM
PACKET_S = 0.08
HOLD_MAX_PACKETS = 24  # at most ~1.9 s of an unconfirmed utterance is held


@dataclass(frozen=True)
class Thresholds:
    asd_accept: float = 0.7
    asd_reject: float = 0.3
    voice_match: float = 0.65
    voice_reject: float = 0.45
    trend_match: float = 0.70
    confirm_packets: int = 2


@dataclass(frozen=True)
class Signals:
    t: float
    pcm: bytes
    speech: bool
    guest_asd: float | None
    guest_visible: bool
    others_talking: bool
    playing: bool
    guest_voice: float | None = None
    trend_voice: float | None = None


@dataclass(frozen=True)
class Out:
    t: float
    pcm: bytes  # silence when not accepted
    accepted: bool
    reason: str


DEFAULT_THRESHOLDS = Thresholds()


class VoiceGate:
    def __init__(self, thresholds: Thresholds = DEFAULT_THRESHOLDS) -> None:
        self.thresholds = thresholds
        self.owner: int | None = None
        self.voiceprint_ready = False
        self.tse_ready = False
        self._held: deque[Signals] = deque()
        self._confirmed = False  # the open utterance has been released
        self._debt = 0  # accepted packets that left late, still to be paid back by dropped silence

    def reset(self, owner: int | None) -> None:
        """New guest: clears everything, including enrolment."""
        self.owner = owner
        self.voiceprint_ready = False
        self.tse_ready = False
        self._held.clear()
        self._confirmed = False
        self._debt = 0

    def set_owner(self, owner: int | None) -> list[Out]:
        if owner == self.owner:
            return []
        outs: list[Out] = []
        for held in self._held:
            self._silence(outs, held, "silenced_owner_changed")
        self._held.clear()
        self._confirmed = False
        self.owner = owner
        return outs

    def set_enrolment(self, voiceprint_ready: bool, tse_ready: bool) -> None:
        self.voiceprint_ready = voiceprint_ready
        self.tse_ready = tse_ready

    def step(self, s: Signals) -> list[Out]:
        outs: list[Out] = []
        if self.owner is None:
            self._silence(outs, s, "silenced_no_guest")
            return outs
        if not s.speech:
            for held in self._held:
                self._silence(outs, held, "silenced_unconfirmed")
            self._held.clear()
            self._confirmed = False
            self._silence(outs, s, "silenced_no_voice")
            return outs
        if s.playing:  # rule 1 decides at once and leaves an open rule 2 utterance alone
            self._decide_playing(outs, s)
            return outs
        if self.voiceprint_ready and not self._held and not self._confirmed:
            self._decide_known_voice(outs, s)
            return outs
        if self._confirmed:
            outs.append(Out(s.t, s.pcm, True, self._reason(s)))
            return outs
        self._held.append(s)
        if len(self._held) > HOLD_MAX_PACKETS:
            self._silence(outs, self._held.popleft(), "silenced_hold_limit")
        if self._confirmations() >= self.thresholds.confirm_packets:
            self._release(outs)
        return outs

    def may_enroll(self, s: Signals) -> bool:
        """True for clear solo guest speech: the only audio the voiceprint may learn from."""
        return (
            s.speech
            and s.guest_visible
            and not s.others_talking
            and not s.playing
            and s.guest_asd is not None
            and s.guest_asd >= self.thresholds.asd_accept
        )

    def _decide_playing(self, outs: list[Out], s: Signals) -> None:
        th = self.thresholds
        guest_face = s.guest_asd is not None and s.guest_asd >= th.asd_accept
        not_trend = s.trend_voice is None or s.trend_voice < th.trend_match
        guest_voice = not self.voiceprint_ready or (
            s.guest_voice is not None and s.guest_voice >= th.voice_match
        )
        if guest_face and not_trend and guest_voice:
            outs.append(Out(s.t, s.pcm, True, "kept_barge_in"))
        else:
            self._silence(outs, s, "silenced_echo")

    def _decide_known_voice(self, outs: list[Out], s: Signals) -> None:
        th = self.thresholds
        voice = s.guest_voice
        matches = voice is not None and voice >= th.voice_match
        if not s.guest_visible:
            if matches:
                outs.append(Out(s.t, s.pcm, True, "kept_voice_hidden"))
            else:
                self._silence(outs, s, "silenced_hidden_unknown")
        elif s.guest_asd is not None and s.guest_asd <= th.asd_reject:
            self._silence(outs, s, "silenced_guest_silent")  # a silent face vetoes any voice score
        elif matches:
            outs.append(Out(s.t, s.pcm, True, "kept_voice"))
        elif voice is not None and voice <= th.voice_reject:
            self._silence(outs, s, "silenced_other_voice")
        elif s.others_talking:  # uncertain voice in an overlap: TSE path comes later
            self._silence(outs, s, "silenced_other_voice")
        elif s.guest_asd is not None and s.guest_asd >= th.asd_accept:
            outs.append(Out(s.t, s.pcm, True, "kept_asd"))
        else:
            self._silence(outs, s, "silenced_guest_silent")

    def _confirmations(self) -> int:
        accept = self.thresholds.asd_accept
        return sum(1 for h in self._held if h.guest_asd is not None and h.guest_asd >= accept)

    def _release(self, outs: list[Out]) -> None:
        reason = (
            "kept_mix_overlap" if any(h.others_talking for h in self._held) else "kept_confirmed"
        )
        late = len(self._held) - 1  # the packet that confirmed is on time
        for held in self._held:
            outs.append(Out(held.t, held.pcm, True, reason))
        self._debt += late
        self._held.clear()
        self._confirmed = True

    @staticmethod
    def _reason(s: Signals) -> str:
        return "kept_mix_overlap" if s.others_talking else "kept_confirmed"

    def _silence(self, outs: list[Out], s: Signals, reason: str) -> None:
        if self._debt > 0:  # silence is dropped to pay back the delay of released packets
            self._debt -= 1
            return
        outs.append(Out(s.t, bytes(len(s.pcm)), False, reason))
