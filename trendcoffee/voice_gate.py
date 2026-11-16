"""Kiosk voice gate: decides per 80 ms microphone packet which audio reaches the assistant.

Pure decision core (standard library only). A driver feeds one `Signals` per packet and forwards
the returned `Out` list in order; a packet that is not accepted is returned as silence of the same
length. See docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md.

Rules covered: 1 (Trend is playing: only the guest's barge-in passes), 2 (voiceprint not ready:
hold an utterance until the guest's face confirms it; the release skips a companion talking before
the word and keeps at most 0.64 s before the confirmation), 3 and 4 (voiceprint ready: guest
visible or hidden; each utterance's onset is held too, until the first decisive evidence; lip
movement alone does not open it, see `_decide_known`), 5
(overlap once TSE enrolment exists: the stretch goes to target speaker extraction; the driver
collects `take_tse_requests()` and answers with `separated()`) and 6 (overlap without TSE
enrolment: the unseparated mix is forwarded on high guest ASD, otherwise silence).

Every `Out` leaves in microphone order: once a TSE stretch is open or pending, later packets wait
in a queue behind it until its separated audio arrives. At most one request is in flight: a stretch
that closes meanwhile leaves as if its separation failed, and once `TSE_MAX_WAIT_PACKETS` wait
behind an unanswered request the core gives it up the same way (a later answer is stale), so a
release always fits the native input queue. An open stretch absorbs up to two non-overlap packets
(a brief pause in the other face's mouth) before it closes.

An `Out` returned later than the `step` call of its own packet is `late`. Late silence has
`forward=False`: the driver logs it but does not send it on, because the native input
(`native_peer.FilteredTrack`) already played its own silence for that time and would queue the
late zeros as a backlog. Late accepted audio is forwarded; the gate counts it as debt and drops
on-time silence until the native input has caught up.

Word start before the VAD onset (user decision 2026-11-16): Silero can score a word's first
syllable under its threshold, and that audio left as silence ("Thanh toán" heard as "Toán"). Up to
`LEAD_IN_PACKETS` non-speech packets with VAD probability >= `lead_vad`, while Trend is silent,
nobody else talks and nothing is held or queued, wait without an on-time `Out`; they leave just
before the utterance's first packet, as `kept_lead_in` when that packet is accepted and as late
silence otherwise (also before Trend's playback, an overlap or an owner change).
"""

from collections import deque
from dataclasses import dataclass, field, replace
from itertools import islice

PACKET_BYTES = 2560  # 80 ms of 16 kHz mono 16-bit PCM
PACKET_S = 0.08
HOLD_MAX_PACKETS = 24  # at most ~1.9 s of an unconfirmed utterance is held
TSE_HOP_PACKETS = 12  # ≈1.0 s per separation request
TSE_MAX_WAIT_PACKETS = 14  # packets queued behind an unanswered request before it counts as failed
PHRASE_GAP_PACKETS = 4  # pause (≤0.32 s) that does not end a phrase: VAD cuts sentences into runs
ASD_DISTRUST_PACKETS = 125  # ≈10 s without ASD-only releases after lips moved over another voice
RECHECK_ACCEPT = 3.0  # a releasing packet's lip sync that covers the low-scored onset before it
SYNC_CARRY_PACKETS = 125  # ≈10 s, as ASD_DISTRUST_PACKETS: a lip-sync score still counts for
# overlap packets without one (live 09:43:08: the first second of an overlap followed lips scored
# low 5 s earlier)
SCORE_WAIT_PACKETS = 18  # held speech after which a missing voice score no longer blocks ASD
_TSE_JOIN_PACKETS = 2  # non-overlap packets an open stretch absorbs; the next one closes it
_VETO_PACKETS = 2  # consecutive explicit vetoes (visible guest, low ASD) that drop a held onset
_PREROLL_PACKETS = 8  # rule 2: held audio released from before the confirming packet (0.64 s)
_SILENT_FACE_END_PACKETS = 4  # rule 2: consecutive silent-face packets that end a release
_ASD_ONLY = ("kept_asd", "kept_asd_short", "kept_barge_in")  # releases a low lip sync vetoes
# Non-speech packets kept before a VAD onset (0.16 s). Live 2026-11-14: the two "Toán" turns had
# VAD 0.04-0.24 in the two packets before the onset; 3+ packets back is mostly room sound.
LEAD_IN_PACKETS = 2


@dataclass(frozen=True)
class Thresholds:
    asd_accept: float = 0.7
    asd_reject: float = 0.3
    voice_match: float = 0.65
    # 0.35 (2026-11-11 logs: guest p5 0.42, other voices ≤ 0.32) cut the guest's own short answers
    # (2026-11-12, 0.16-0.37); 0.25 with lip sync covering the ASD-only releases it opens.
    voice_reject: float = 0.25
    trend_match: float = 0.70
    confirm_packets: int = 2
    # Lip-sync confidence (SyncNet) under which the guest's face is not the voice heard. User
    # decision 2026-11-12, 2.5 (was 3.0, which cut parts of a guest's long talk scored 2-3). Staff
    # capture 2026-11-11 at 2.5: keeps 99 % of guest speech, rejects 90 % of silent mouthing over
    # other speech; replay of the 2026-11-12 lip tests: all still stopped.
    sync_accept: float = 2.5
    # VAD probability of a non-speech packet that may be a word's start (Silero's threshold is
    # 0.5). Kiosk Silero on 60 labelled clips: "VAD >= 0.03, at most 2 packets" leaves no word
    # start over 80 ms lost at -50 dBFS room noise (2 of 240 at -30 dBFS).
    lead_vad: float = 0.03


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
    # Lip-sync confidence of the guest's face for the last 1.52 s (Vision's SyncNet), when that
    # window is mostly speech; None when there is no such score (short phrase, model off).
    guest_sync: float | None = None
    vad: float | None = None  # Silero's speech probability of the packet; None: not known


@dataclass(frozen=True)
class Out:
    t: float
    pcm: bytes  # silence when not accepted
    accepted: bool
    reason: str
    late: bool = False  # returned later than the `step` call of its own packet
    forward: bool = True  # False: late silence, for the decision log only


@dataclass(frozen=True)
class TseRequest:
    id: int
    packets: tuple[bytes, ...]


@dataclass
class _Stretch:
    """Overlapped packets in the output queue, waiting for their separated audio."""

    signals: list[Signals] = field(default_factory=list)
    own: list[Out | None] = field(default_factory=list)  # a joined packet's own decision
    joined: int = 0  # consecutive non-overlap packets at the end of the stretch
    request_id: int | None = None  # set once the stretch is closed and requested
    outs: list[Out] | None = None  # set once its separated audio (or its failure) is known


DEFAULT_THRESHOLDS = Thresholds()


class VoiceGate:
    def __init__(self, thresholds: Thresholds = DEFAULT_THRESHOLDS) -> None:
        self.thresholds = thresholds
        self.owner: int | None = None
        self.voiceprint_ready = False
        self.tse_ready = False
        self._held: deque[Signals] = deque()
        self._confirmed = False  # the open utterance has been released
        self._known = False  # the open utterance is judged with the guest voiceprint (rules 3/4)
        self._vetoes = 0  # consecutive explicit vetoes in a held onset
        self._gap = 0  # pause packets since the last held packet of an onset without a score
        self._distrust = 0  # packets left in which ASD alone does not release a short phrase
        self._steps = 0  # packets stepped so far
        self._sync_seen: tuple[int, float] | None = None  # (step, score) of the newest lip sync
        self._silent_face = 0  # rule 2: consecutive explicit vetoes since the release
        self._debt = 0  # packets the native input still has queued (one plays per step)
        self._queue: deque[Out | _Stretch] = deque()  # outputs waiting behind a TSE stretch
        self._open: _Stretch | None = None  # the stretch still collecting overlapped packets
        self._requests: list[TseRequest] = []
        self._next_request_id = 1  # never reset, so a stale result cannot match a new request
        self._step_t: float | None = None  # the packet being stepped: its Out is on time
        self._lead_in: deque[Signals] = deque()  # non-speech packets that may be a word's start
        self._lead_in_onset: float | None = None  # t of the speech packet that follows them

    def reset(self, owner: int | None) -> None:
        """New guest: clears everything, including enrolment."""
        self.owner = owner
        self.voiceprint_ready = False
        self.tse_ready = False
        self._held.clear()
        self._end_state()
        self._distrust = 0
        self._sync_seen = None
        self._debt = 0
        self._queue.clear()
        self._open = None
        self._requests.clear()
        self._lead_in.clear()
        self._lead_in_onset = None

    def set_owner(self, owner: int | None) -> list[Out]:
        if owner == self.owner:
            return []
        outs: list[Out] = []
        self._release_lead_in(outs, accepted=False)
        for entry in self._queue:  # the previous guest's waiting audio leaves as silence
            for w in entry.signals if isinstance(entry, _Stretch) else [entry]:
                if isinstance(w, Signals) or w.accepted:
                    w = Out(w.t, bytes(len(w.pcm)), False, "silenced_owner_changed")
                self._send(outs, w)
        self._queue.clear()
        self._open = None
        self._requests.clear()
        for held in self._held:
            self._silence(outs, held, "silenced_owner_changed")
        self._held.clear()
        self._end_state()
        self._sync_seen = None
        self.owner = owner
        return outs

    def set_enrolment(self, voiceprint_ready: bool, tse_ready: bool) -> None:
        self.voiceprint_ready = voiceprint_ready
        self.tse_ready = tse_ready

    def step(self, s: Signals) -> list[Out]:
        outs: list[Out] = []
        self._step_t = s.t
        self._steps += 1
        if s.guest_sync is not None:
            self._sync_seen = (self._steps, s.guest_sync)
        if s.speech and self._high_asd(s) and self._lip_vetoed(s):
            # The lips move but the voice heard does not follow them: ASD alone misleads a while.
            self._distrust = ASD_DISTRUST_PACKETS
        try:
            self._decide(outs, s)
            self._give_up_waiting(outs)
        finally:
            self._step_t = None
        self._debt = max(0, self._debt - 1)  # the native input played one packet meanwhile
        self._distrust = max(0, self._distrust - 1)
        return outs

    def _decide(self, outs: list[Out], s: Signals) -> None:
        if self.owner is None:
            self._silence(outs, s, "silenced_no_guest")
            return
        if not s.speech:
            if self._awaits_score() and self._gap < PHRASE_GAP_PACKETS:
                self._gap += 1  # a short pause inside a phrase: it waits with the held onset
                self._hold(outs, s)
                return
            self._end_utterance(outs)
            if self._may_lead_in(s):
                self._lead_in.append(s)  # no on-time Out: the native input plays its own silence
                if len(self._lead_in) > LEAD_IN_PACKETS:
                    old = self._lead_in.popleft()
                    self._send(outs, Out(old.t, bytes(len(old.pcm)), False, "silenced_no_voice"))
                return
            self._release_lead_in(outs, accepted=False)
            self._silence(outs, s, "silenced_no_voice")
            return
        if self._lead_in and self._lead_in_onset is None:
            if s.playing:  # Trend's playback started: its echo is no word start
                self._release_lead_in(outs, accepted=False)
            else:
                self._lead_in_onset = s.t
        self._gap = 0
        if not self._held and not self._confirmed:  # a new utterance
            self._known = self.voiceprint_ready
        if self._known:
            self._decide_known(outs, s)
        elif s.playing:  # rule 1; an open rule 2 utterance ends unconfirmed first, to keep order
            self._end_utterance(outs)
            self._decide_playing(outs, s)
        elif self._confirmed:
            self._decide_released(outs, s)
        else:
            self._hold(outs, s)
            if self._confirmations() >= self.thresholds.confirm_packets:
                self._release(outs)

    def _may_lead_in(self, s: Signals) -> bool:
        return (
            s.vad is not None
            and s.vad >= self.thresholds.lead_vad
            and not s.playing
            and not s.others_talking
            and not self._held
            and not self._confirmed
            and self._open is None
            and not self._queue
        )

    def _release_lead_in(self, outs: list[Out], *, accepted: bool) -> None:
        """The waiting word start leaves, before the packet that ended its wait."""
        lead_in, self._lead_in_onset = list(self._lead_in), None
        self._lead_in.clear()
        for s in lead_in:
            if accepted:
                out = Out(s.t, s.pcm, True, "kept_lead_in")
            else:
                out = Out(s.t, bytes(len(s.pcm)), False, "silenced_no_voice")
            if self._queue:
                self._queue.append(out)
            else:
                self._send(outs, out)

    def take_tse_requests(self) -> list[TseRequest]:
        """Closed overlap stretches for the driver to separate, oldest first."""
        requests, self._requests = self._requests, []
        return requests

    def separated(self, request_id: int, pcm: bytes | None) -> list[Out]:
        """Delivers a request's guest audio (`None` = separation failed) and releases what waits.

        Audio of the wrong length counts as a failed separation. An unknown or stale request id
        (for example from before an owner change) returns nothing.
        """
        stretch = next(
            (e for e in self._queue if isinstance(e, _Stretch) and e.request_id == request_id),
            None,
        )
        if stretch is None or stretch.outs is not None:
            return []
        stretch.outs = self._separated_outs(stretch, pcm)
        outs: list[Out] = []
        self._flush(outs)
        return outs

    def may_enroll(self, s: Signals, *, lip_sync_running: bool = False) -> bool:
        """True for clear solo guest speech: the only audio the voiceprint may learn from.

        While lip sync is running the packet also needs a lip-sync score of at least
        `sync_accept`: ASD alone is high when the guest's lips move over somebody else's voice.
        """
        if lip_sync_running and (
            s.guest_sync is None or s.guest_sync < self.thresholds.sync_accept
        ):
            return False
        return (
            s.speech
            and s.guest_visible
            and not s.others_talking
            and not s.playing
            and s.guest_asd is not None
            and s.guest_asd >= self.thresholds.asd_accept
        )

    def contradicts_voiceprint(self, s: Signals) -> bool:
        """The enrolled voice speaks while the guest's face is clearly silent: it is not theirs."""
        return (
            self.voiceprint_ready
            and s.speech
            and not s.playing
            and self._vetoed(s)
            and s.guest_voice is not None
            and s.guest_voice >= self.thresholds.voice_match
        )

    def _decide_playing(self, outs: list[Out], s: Signals) -> None:
        th = self.thresholds
        guest_face = s.guest_asd is not None and s.guest_asd >= th.asd_accept
        not_trend = s.trend_voice is None or s.trend_voice < th.trend_match
        # With a voiceprint the voice must not be another: the guest's own barge-in scores
        # 0.5-0.6 against Trend's echo (live logs 2026-11-11), so a match is not required.
        guest_voice = not self.voiceprint_ready or (
            s.guest_voice is not None and s.guest_voice > th.voice_reject
        )
        if guest_face and not_trend and guest_voice and not self._lip_vetoed(s):
            self._accept(outs, s, "kept_barge_in")
        else:
            self._silence(outs, s, "silenced_echo")

    def _decide_known(self, outs: list[Out], s: Signals) -> None:
        """Voiceprint ready: the onset is held until decisive evidence, then rules 1/3/4 per packet.

        Released on a guest voice match, or on `confirm_packets` packets of high guest ASD with
        nobody else talking (while Trend plays: that are not Trend's voice) once the onset has a
        voice score; dropped on a voice reject, on `_VETO_PACKETS` consecutive explicit vetoes or
        when the utterance ends undecided. An overlap during the hold sends the held audio and the
        packet to rule 5/6.

        Lip movement alone does not open an utterance (user decision 2026-11-11: Light-ASD is high
        when the guest's mouth moves over anybody's voice). Without a score the onset stays held,
        through pauses of up to `PHRASE_GAP_PACKETS`; ASD alone releases it only when the phrase
        ends that short ("dạ", "Kem": `kept_asd_short`), after `SCORE_WAIT_PACKETS` held packets
        (no score is coming). While Trend plays the same holds (live lip test, 16:56:57: lips
        over Trend's voice gave high ASD): a barge-in passes once its score is not a reject, and
        after the release each packet needs a score above `voice_reject`. An onset dropped on a
        voice reject although the guest's lips moved stops those short releases for
        `ASD_DISTRUST_PACKETS`: the other person's short phrases would pass on the same lips. Lips
        that move while lip sync is low start the same distrust; during it an ASD-only release of an
        onset also needs the releasing packet's own lip sync of at least `sync_accept`.
        """
        if self._confirmed:
            if s.playing:
                self._decide_playing(outs, s)
            else:
                self._decide_known_voice(outs, s)
            return
        th = self.thresholds
        voice = s.guest_voice
        matches = voice is not None and voice >= th.voice_match
        rejects = voice is not None and voice <= th.voice_reject
        veto = self._vetoed(s)
        if (
            not s.playing
            and s.guest_visible
            and not veto
            and s.others_talking
            and (self._high_asd(s) or not (matches or rejects))
        ):
            self._overlap_held(outs, s)
            return
        self._hold(outs, s)
        self._vetoes = self._vetoes + 1 if veto else 0
        if self._vetoes >= _VETO_PACKETS:
            self._drop(outs, "silenced_echo" if s.playing else "silenced_guest_silent")
        elif matches and not veto and not self._trend(s):
            if s.playing:
                self._release_known(outs, "kept_barge_in")
            else:
                self._release_known(outs, "kept_voice" if s.guest_visible else "kept_voice_hidden")
        elif rejects:
            if self._onset_confirmations() >= th.confirm_packets:
                # The guest's lips moved over another voice: ASD alone misleads for a while.
                self._distrust = ASD_DISTRUST_PACKETS
            self._drop(outs, "silenced_echo" if s.playing else "silenced_other_voice")
        elif (
            self._onset_confirmations() >= th.confirm_packets
            and (
                not self._awaits_score() or sum(h.speech for h in self._held) >= SCORE_WAIT_PACKETS
            )
            and (not self._distrust or self._lip_good(s))
        ):
            self._release_known(outs, "kept_barge_in" if s.playing else "kept_asd")

    def _awaits_score(self) -> bool:
        """A held onset under the voiceprint that has no voice score yet (Trend playing or not)."""
        return (
            self._known
            and not self._confirmed
            and bool(self._held)
            and not any(h.speech and h.guest_voice is not None for h in self._held)
        )

    def _onset_confirmations(self) -> int:
        return sum(
            1
            for h in self._held
            if h.speech
            and self._high_asd(h)
            and not self._lip_vetoed(h)
            and not (self._trend(h) if h.playing else h.others_talking)
        )

    def _release_known(self, outs: list[Out], reason: str) -> None:
        covered = self._covered()
        for held in self._held:
            if not held.speech:  # a pause held inside the phrase
                self._silence(outs, held, "silenced_no_voice")
            elif self._trend(held):  # rule 1 never passes Trend's own voice
                self._silence(outs, held, "silenced_echo")
            elif reason in _ASD_ONLY and self._lip_vetoed(held) and not covered:
                self._silence(outs, held, "silenced_lip_sync")
            else:
                self._accept(outs, held, reason)
        self._held.clear()
        self._confirmed = True
        self._vetoes = 0

    def _overlap_held(self, outs: list[Out], s: Signals) -> None:
        """Rule 5/6 for the held onset and this overlapped packet, in order."""
        held = [*self._held, s]
        self._held.clear()
        self._confirmed = True
        self._vetoes = 0
        for h in held:
            self._overlap(outs, h)

    def _vetoed(self, s: Signals) -> bool:
        """A visible guest whose face clearly is not speaking."""
        return (
            s.guest_visible
            and s.guest_asd is not None
            and s.guest_asd <= self.thresholds.asd_reject
        )

    def _trend(self, s: Signals) -> bool:
        return (
            s.playing and s.trend_voice is not None and s.trend_voice >= self.thresholds.trend_match
        )

    def _decide_known_voice(self, outs: list[Out], s: Signals) -> None:
        th = self.thresholds
        voice = s.guest_voice
        matches = voice is not None and voice >= th.voice_match
        high_asd = s.guest_asd is not None and s.guest_asd >= th.asd_accept
        if not s.guest_visible:
            if matches:
                self._accept(outs, s, "kept_voice_hidden")
            else:
                self._silence(outs, s, "silenced_hidden_unknown")
        elif s.guest_asd is not None and s.guest_asd <= th.asd_reject:
            # a silent face vetoes any voice score
            reason = "silenced_overlap" if s.others_talking else "silenced_guest_silent"
            self._silence(outs, s, reason)
        elif s.others_talking and high_asd:
            self._overlap(outs, s)
        elif matches:
            self._accept(outs, s, "kept_voice")
        elif voice is not None and voice <= th.voice_reject:
            self._silence(outs, s, "silenced_other_voice")
        elif s.others_talking:  # uncertain voice in an overlap
            self._overlap(outs, s)
        elif high_asd and self._lip_vetoed(s):
            self._silence(outs, s, "silenced_lip_sync")
        elif high_asd:
            self._accept(outs, s, "kept_asd")
        else:
            self._silence(outs, s, "silenced_uncertain")

    def _overlap(self, outs: list[Out], s: Signals) -> None:
        self._release_lead_in(outs, accepted=False)  # a word start is not separated
        if not self.tse_ready:  # rule 6: the mix on high guest ASD, otherwise silence
            if self._high_asd(s) and not self._overlap_vetoed(s):
                self._accept(outs, s, "kept_mix_overlap")
            else:
                self._silence(outs, s, "silenced_overlap")
            return
        if self._open is None:
            self._open = _Stretch()
            self._queue.append(self._open)
        self._open.signals.append(s)
        self._open.own.append(None)
        self._open.joined = 0
        if len(self._open.signals) >= TSE_HOP_PACKETS:
            self._close_stretch()

    def _close_stretch(self) -> None:
        stretch = self._open
        if stretch is None:
            return
        self._open = None
        in_flight = (
            isinstance(e, _Stretch) and e.request_id is not None and e.outs is None
            for e in self._queue
        )
        if any(in_flight):
            # one request at a time: this stretch leaves as if its separation failed
            stretch.outs = self._separated_outs(stretch, None)
            return
        stretch.request_id = self._next_request_id
        self._next_request_id += 1
        self._requests.append(TseRequest(stretch.request_id, tuple(s.pcm for s in stretch.signals)))

    def _give_up_waiting(self, outs: list[Out]) -> None:
        """Too much waits behind an unanswered request: it counts as failed; its answer is stale."""
        head = self._queue[0] if self._queue else None
        if not isinstance(head, _Stretch) or head.request_id is None or head.outs is not None:
            return
        waiting = sum(
            len(e.signals) if isinstance(e, _Stretch) else 1 for e in islice(self._queue, 1, None)
        )
        if waiting >= TSE_MAX_WAIT_PACKETS:
            head.outs = self._separated_outs(head, None)
            self._flush(outs)

    def _flush(self, outs: list[Out]) -> None:
        """Sends what no longer waits for separated audio, from the head of the queue."""
        while self._queue:
            head = self._queue[0]
            if isinstance(head, _Stretch) and head.outs is None:
                break
            self._queue.popleft()
            for out in head.outs if isinstance(head, _Stretch) else [head]:
                self._send(outs, out)

    def _separated_outs(self, stretch: _Stretch, pcm: bytes | None) -> list[Out]:
        """Overlapped packets get the separated audio; on failure the mix where the guest's face
        spoke, silence elsewhere. A joined non-overlap packet keeps its own decision, with the
        separated audio when it was accepted. A stretch whose lip sync says the guest's face is
        not the voice (`_stretch_vetoed`) leaves as silence, separated or not: TSE extracts
        "the guest" from a mix even when the guest said nothing."""
        ok = pcm is not None and len(pcm) == sum(len(s.pcm) for s in stretch.signals)
        vetoed = self._stretch_vetoed(stretch)
        outs, start = [], 0
        for s, own in zip(stretch.signals, stretch.own, strict=True):
            part = pcm[start : start + len(s.pcm)] if ok and pcm is not None else b""
            start += len(s.pcm)
            if own is None and vetoed:  # an overlapped packet whose lips do not follow the voice
                outs.append(Out(s.t, bytes(len(s.pcm)), False, "silenced_lip_sync"))
            elif ok and (own is None or own.accepted):
                outs.append(Out(s.t, part, True, "separated"))
            elif own is not None:
                outs.append(own)
            elif self._high_asd(s) and not self._lip_vetoed(s):
                outs.append(Out(s.t, s.pcm, True, "kept_mix_tse_failed"))
            else:
                outs.append(Out(s.t, bytes(len(s.pcm)), False, "silenced_overlap"))
        return outs

    def _high_asd(self, s: Signals) -> bool:
        return s.guest_asd is not None and s.guest_asd >= self.thresholds.asd_accept

    def _confirmations(self) -> int:
        return sum(1 for h in self._held if self._high_asd(h) and not self._lip_vetoed(h))

    def _recent_low_sync(self) -> bool:
        """The newest lip-sync score is low and no older than `SYNC_CARRY_PACKETS`."""
        return (
            self._sync_seen is not None
            and self._steps - self._sync_seen[0] <= SYNC_CARRY_PACKETS
            and self._sync_seen[1] < self.thresholds.sync_accept
        )

    def _overlap_vetoed(self, s: Signals) -> bool:
        """Overlap path: the packet's own score, else the newest one (the first packets of a phrase
        have none yet; live 09:43:08 they carried the other face's voice)."""
        if s.guest_sync is not None:
            return s.guest_sync < self.thresholds.sync_accept
        return self._recent_low_sync()

    def _stretch_vetoed(self, stretch: _Stretch) -> bool:
        """The middle score of the stretch's packets, else the newest score now, is low."""
        scores = sorted(s.guest_sync for s in stretch.signals if s.guest_sync is not None)
        if scores:
            return scores[len(scores) // 2] < self.thresholds.sync_accept
        return self._recent_low_sync()

    def _covered(self) -> bool:
        """The releasing (newest held) packet scores at least `RECHECK_ACCEPT`: its window covers
        the 1.5 s before it, so low scores of the onset (windows still holding the sound before
        the phrase) do not cut the guest's first words."""
        h = self._held[-1] if self._held else None
        return h is not None and h.guest_sync is not None and h.guest_sync >= RECHECK_ACCEPT

    def _lip_good(self, s: Signals) -> bool:
        """The packet's own lip sync says the guest's lips follow the voice heard."""
        return s.guest_sync is not None and s.guest_sync >= self.thresholds.sync_accept

    def _lip_vetoed(self, s: Signals) -> bool:
        """The guest's lips do not move with the voice heard (ASD alone cannot tell)."""
        return s.guest_sync is not None and s.guest_sync < self.thresholds.sync_accept

    def _release(self, outs: list[Out]) -> None:
        """Rule 2 release: the guest's word from its onset, not the companion talking before it.

        Leading held packets where another face talks and the guest's face is silent are rule 6
        silence; at most `_PREROLL_PACKETS` before the confirming packet are released.
        """
        covered = self._covered()
        held = list(self._held)
        self._held.clear()
        last = len(held) - 1
        lead = 0
        while lead < last and held[lead].others_talking and self._low_asd(held[lead]):
            lead += 1
        first = max(lead, last - _PREROLL_PACKETS)
        for i, h in enumerate(held):
            if i < lead:
                self._silence(outs, h, "silenced_overlap")
            elif i < first:
                self._silence(outs, h, "silenced_preroll_limit")
            elif self._lip_vetoed(h) and not covered:
                self._silence(outs, h, "silenced_lip_sync")
            else:
                self._accept(outs, h, self._reason(h))
        self._confirmed = True
        self._silent_face = 0

    def _decide_released(self, outs: list[Out], s: Signals) -> None:
        """Rule 2 after a release: live, except a companion over a silent guest face (rule 6); a
        silent guest face for `_SILENT_FACE_END_PACKETS` starts a new held utterance."""
        self._silent_face = self._silent_face + 1 if self._vetoed(s) else 0
        if self._silent_face >= _SILENT_FACE_END_PACKETS:
            self._end_state()
            self._decide(outs, s)
        elif s.others_talking and self._low_asd(s):
            self._silence(outs, s, "silenced_overlap")
        elif self._lip_vetoed(s):
            self._silence(outs, s, "silenced_lip_sync")
        else:
            self._accept(outs, s, self._reason(s))

    def _low_asd(self, s: Signals) -> bool:
        return s.guest_asd is not None and s.guest_asd <= self.thresholds.asd_reject

    def _hold(self, outs: list[Out], s: Signals) -> None:
        self._close_stretch()  # a held packet is not overlap: an open stretch is over
        self._held.append(s)
        if len(self._held) > HOLD_MAX_PACKETS:
            self._silence(outs, self._held.popleft(), "silenced_hold_limit")

    def _drop(self, outs: list[Out], reason: str) -> None:
        for held in self._held:
            self._silence(outs, held, reason if held.speech else "silenced_no_voice")
        self._held.clear()
        self._vetoes = 0

    def _end_utterance(self, outs: list[Out]) -> None:
        if self._awaits_score() and any(self._lip_vetoed(h) for h in self._held):
            self._drop(outs, "silenced_lip_sync")
        elif (
            self._awaits_score() and self._onset_confirmations() >= self.thresholds.confirm_packets
        ):
            if self._distrust:
                self._drop(outs, "silenced_asd_distrusted")
            else:
                self._release_known(outs, "kept_asd_short")  # too short for a voice score
        self._drop(outs, "silenced_uncertain" if self._known else "silenced_unconfirmed")
        self._end_state()

    def _end_state(self) -> None:
        self._confirmed = False
        self._vetoes = 0
        self._gap = 0
        self._silent_face = 0

    @staticmethod
    def _reason(s: Signals) -> str:
        return "kept_mix_overlap" if s.others_talking else "kept_confirmed"

    def _accept(self, outs: list[Out], s: Signals, reason: str) -> None:
        self._emit(outs, Out(s.t, s.pcm, True, reason), s)

    def _silence(self, outs: list[Out], s: Signals, reason: str) -> None:
        self._emit(outs, Out(s.t, bytes(len(s.pcm)), False, reason), s)

    def _emit(self, outs: list[Out], out: Out, s: Signals) -> None:
        """A non-overlap packet joins an open TSE stretch (at most two in a row) or closes it, and
        waits behind a pending one. The utterance's first packet takes the waiting word start along."""
        if self._lead_in and out.t == self._lead_in_onset:
            self._release_lead_in(outs, accepted=out.accepted)
        stretch = self._open
        if stretch is not None:
            if out.t == self._step_t and stretch.joined < _TSE_JOIN_PACKETS:
                stretch.signals.append(s)
                stretch.own.append(out)
                stretch.joined += 1
                if len(stretch.signals) >= TSE_HOP_PACKETS:
                    self._close_stretch()
                return
            self._close_stretch()
        if self._queue:
            self._queue.append(out)  # leaves late, from `separated`
        else:
            self._send(outs, out)

    def _send(self, outs: list[Out], out: Out) -> None:
        if out.t != self._step_t:  # late: the native input already played silence for it
            out = replace(out, late=True, forward=out.accepted)
        elif not out.accepted and self._debt > 0:
            return  # on-time silence is dropped while the native input still has audio queued
        if out.forward:
            self._debt += 1
        outs.append(out)
