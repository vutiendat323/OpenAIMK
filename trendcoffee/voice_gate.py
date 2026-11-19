"""Kiosk voice gate: decides per 80 ms microphone packet which audio reaches the assistant.

Pure decision core (standard library only). A driver feeds one `Signals` per packet and forwards
the returned `Out` list in order; a packet that is not accepted is returned as silence of the same
length. See docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md and, for the reduced
decision rules, docs/superpowers/specs/2026-11-16-voice-gate-reduction-design.md.

One set of rules before and after the guest's voiceprint exists (before it, the voice conditions
are simply absent; an utterance keeps the phase it started in):

- Rule 1, echo: while Trend plays only the guest's barge-in passes (high guest ASD, not Trend's
  voice and, with a voiceprint, a voice score that is not a reject).
- Onset: each utterance is held until the first decisive evidence: a voice match or
  `confirm_packets` packets of high guest ASD with nobody else talking release it; a voice reject
  or `_VETO_PACKETS` silent-face vetoes drop it. The hold limit `HOLD_MAX_PACKETS` (0.48 s) counts
  from the first held packet with evidence (a guest ASD value; for a barge-in with a voiceprint,
  once its voice score exists). Before any evidence the onset waits as the old core did, the oldest
  packet beyond `HOLD_WAIT_MAX_PACKETS` (1.9 s) leaving as `silenced_hold_limit`. At the hold
  limit, or when the phrase ends undecided, it is released if one held packet had high guest ASD
  and none a veto, a voice reject or another face talking, otherwise dropped
  (`silenced_unconfirmed`). On a release a held packet Trend played over leaves only if it passes
  rule 1, otherwise as `silenced_echo`. With a voiceprint a pause of up to `PHRASE_GAP_PACKETS`
  waits with the held onset; before it, and after a release, any pause ends the utterance.
- After the release every packet is checked on its own: a silent guest face, a voice reject (which
  ends the utterance) and a companion over a silent guest face are silence; a hidden guest passes
  only on a voice match.
- Overlap (another face talks): once TSE enrolment exists the stretch goes to target speaker
  extraction (the driver collects `take_tse_requests()` and answers with `separated()`); without
  it, or when the separation fails, the unseparated mix is forwarded on high guest ASD unless its
  voice score is a reject (`silenced_other_voice`), otherwise silence.

Lip sync (SyncNet) takes part only in `may_enroll`: no lip-sync window short enough for these
decisions separated the guest's lips from lips moving over another voice (2026-11-16).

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
silence otherwise (also before Trend's playback, an overlap or an owner change). Since the voice
gate reduction (2026-11-16) a word start over a silent visible guest face stays silence, as any
released packet does.
"""

from collections import deque
from dataclasses import dataclass, field, replace
from itertools import islice

PACKET_BYTES = 2560  # 80 ms of 16 kHz mono 16-bit PCM
PACKET_S = 0.08
# At most 0.48 s of an undecided onset is held (was 1.9 s; 2026-11-14 logs: 28 % of kept packets
# reached Codex late, p90 0.5 s, and 14 % of speech packets were dropped unconfirmed).
HOLD_MAX_PACKETS = 6
HOLD_WAIT_MAX_PACKETS = 24  # no evidence yet: wait as long as the old core did (1.9 s)
TSE_HOP_PACKETS = 12  # ≈1.0 s per separation request
TSE_MAX_WAIT_PACKETS = 14  # packets queued behind an unanswered request before it counts as failed
PHRASE_GAP_PACKETS = 4  # pause (≤0.32 s) that does not end a phrase: VAD cuts sentences into runs
_TSE_JOIN_PACKETS = 2  # non-overlap packets an open stretch absorbs; the next one closes it
_VETO_PACKETS = 2  # consecutive explicit vetoes (visible guest, low ASD) that drop a held onset
_SILENT_FACE_END_PACKETS = 4  # consecutive silent-face packets that end a released utterance
# A packet the VAD still counts as speech (hangover) but hears below this is the pause after the
# words: a still face there is no veto (live 2026-11-19 16:17:46: two such vetoes dropped a held
# barge-in one packet before its voice score came).
_PAUSE_VAD = 0.5
# Non-speech packets kept before a VAD onset (0.16 s). Live 2026-11-14: the two "Toán" turns had
# VAD 0.04-0.24 in the two packets before the onset; 3+ packets back is mostly room sound.
LEAD_IN_PACKETS = 2


@dataclass(frozen=True)
class Thresholds:
    asd_accept: float = 0.7
    asd_reject: float = 0.3
    # Lips that move under a voice already scored as the guest's while Trend plays (2026-11-19).
    asd_lips: float = 0.5
    # The guest voice score that path needs: Trend's echo scored up to 0.435 against the guest's
    # voiceprint (301 echo packets, logs 2026-11-19), the guest's barge-ins 0.53 at the median.
    voice_lips: float = 0.45
    voice_match: float = 0.65
    # 0.35 (2026-11-11 logs: guest p5 0.42, other voices ≤ 0.32) cut the guest's own short answers
    # (2026-11-12, 0.16-0.37).
    voice_reject: float = 0.25
    trend_match: float = 0.70
    confirm_packets: int = 2
    # Lip-sync confidence (SyncNet) under which the guest's face is not the voice heard; used by
    # `may_enroll` only. User decision 2026-11-12, 2.5 (was 3.0, which cut parts of a guest's long
    # talk scored 2-3). Staff capture 2026-11-11 at 2.5: keeps 99 % of guest speech, rejects 90 %
    # of silent mouthing over other speech.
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
    # window is mostly speech; None when there is no such score (short phrase, model off). Read by
    # `may_enroll` only.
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
        self._known = False  # the open utterance is judged with the guest voiceprint
        self._vetoes = 0  # consecutive explicit vetoes in a held onset
        self._gap = 0  # pause packets held since the last speech packet of an onset
        self._silent_face = 0  # consecutive explicit vetoes since the release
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
        self.owner = owner
        return outs

    def set_enrolment(self, voiceprint_ready: bool, tse_ready: bool) -> None:
        self.voiceprint_ready = voiceprint_ready
        self.tse_ready = tse_ready

    def step(self, s: Signals) -> list[Out]:
        outs: list[Out] = []
        self._step_t = s.t
        try:
            self._decide(outs, s)
            self._give_up_waiting(outs)
        finally:
            self._step_t = None
        self._debt = max(0, self._debt - 1)  # the native input played one packet meanwhile
        return outs

    def _decide(self, outs: list[Out], s: Signals) -> None:
        if self.owner is None:
            self._silence(outs, s, "silenced_no_guest")
            return
        if not s.speech:
            if self._known and self._held and self._gap < PHRASE_GAP_PACKETS:
                # A short pause inside a phrase waits with the held onset (VAD cuts sentences
                # into runs shorter than the audio a voice score needs).
                self._gap += 1
                self._hold(s)
                self._hold_limit(outs)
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
        if s.playing and not self._known:
            # Rule 1 per packet before the voiceprint; an open utterance ends first, in order.
            self._end_utterance(outs)
            self._decide_playing(outs, s)
        elif self._confirmed:
            self._decide_released(outs, s)
        else:
            self._decide_onset(outs, s)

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
        """The waiting word start leaves, before the packet that ended its wait; like every
        released packet, not over a silent guest face."""
        lead_in, self._lead_in_onset = list(self._lead_in), None
        self._lead_in.clear()
        for s in lead_in:
            if accepted and self._vetoed(s):
                out = Out(s.t, bytes(len(s.pcm)), False, "silenced_guest_silent")
            elif accepted:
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
        """Rule 1 per packet: while Trend plays only the guest's barge-in passes."""
        th = self.thresholds
        not_trend = s.trend_voice is None or s.trend_voice < th.trend_match
        # With a voiceprint the voice must not be another: the guest's own barge-in scores
        # 0.5-0.6 against Trend's echo (live logs 2026-11-11), so a match is not required.
        guest_voice = not self.voiceprint_ready or (
            s.guest_voice is not None and s.guest_voice > th.voice_reject
        )
        # With a voiceprint, a voice scored as the guest's passes on lips that are not still
        # (user decision 2026-11-19, direction 2; see `_guest_lips`).
        lips = self._high_asd(s) or (
            self.voiceprint_ready and guest_voice and self._guest_lips(s, s.guest_voice)
        )
        if lips and not_trend and guest_voice:
            self._accept(outs, s, "kept_barge_in")
        else:
            self._silence(outs, s, "silenced_echo")

    def _decide_onset(self, outs: list[Out], s: Signals) -> None:
        """The onset is held until the first decisive evidence, at most `HOLD_MAX_PACKETS`.

        Released on a voice match, or on `confirm_packets` packets of high guest ASD with nobody
        else talking that rule 1 lets out (`_echo`): with a voiceprint, packets Trend played over
        count only once the onset has a voice score that is not a reject, so a barge-in waits for
        it (live lip test 16:56:57: lips over Trend's voice gave high ASD; echo safety outranks
        barge-in delay). The guest's words after Trend stopped may release the onset on ASD; each
        packet Trend played over then leaves only if it passes rule 1 (`_barge_in_passes`),
        otherwise as `silenced_echo`. Dropped on a voice reject or on `_VETO_PACKETS` consecutive
        silent-face vetoes. An overlap during the hold sends the held audio and the packet to
        rules 5/6. The wait ends as `_hold_limit` says (`_settle`).
        """
        matches = self._matches(s)
        rejects = self._rejects(s)
        # A still face in the pause after the words does not drop a barge-in that waits for its
        # voice score; elsewhere such vetoes still end the onset (they separate two phrases).
        veto = self._vetoed(s) and not (self._paused(s) and self._awaiting_score())
        if (
            not s.playing
            and s.guest_visible
            and not veto
            and s.others_talking
            and (self._high_asd(s) or (self._known and not (matches or rejects)))
        ):
            self._overlap_held(outs, s)
            return
        self._hold(s)
        self._vetoes = self._vetoes + 1 if veto else 0
        if self._vetoes >= _VETO_PACKETS:
            self._drop(outs, "silenced_echo" if s.playing else "silenced_guest_silent")
        elif matches and not veto and not self._trend(s):
            if s.playing:
                self._release(outs, "kept_barge_in")
            else:
                self._release(outs, "kept_voice" if s.guest_visible else "kept_voice_hidden")
        elif rejects:
            self._drop(outs, "silenced_echo" if s.playing else "silenced_other_voice")
        elif self._confirmations() >= self.thresholds.confirm_packets:
            self._release(outs, "kept_barge_in" if s.playing else "kept_asd")
        else:
            self._hold_limit(outs)

    def _decide_released(self, outs: list[Out], s: Signals) -> None:
        """After the release every packet is checked on its own (rule 1 while Trend plays).

        A silent guest face is silence (`_SILENT_FACE_END_PACKETS` in a row end the utterance), a
        voice reject is silence and ends the utterance, another face talking goes to rules 5/6,
        and a hidden guest passes on a voice match only.
        """
        if s.playing:
            self._decide_playing(outs, s)
            return
        if not s.guest_visible:
            self._silent_face = 0
            if self._matches(s):
                self._accept(outs, s, "kept_voice_hidden")
            else:
                self._silence(outs, s, "silenced_hidden_unknown")
            return
        if self._vetoed(s):
            reason = "silenced_overlap" if s.others_talking else "silenced_guest_silent"
            self._silence(outs, s, reason)
            self._silent_face += 1
            if self._silent_face >= _SILENT_FACE_END_PACKETS:
                self._end_state()  # the guest's turn is over: the next speech is a new onset
            return
        self._silent_face = 0
        if s.others_talking and self._high_asd(s):
            self._overlap(outs, s)
        elif self._rejects(s):
            self._silence(outs, s, "silenced_other_voice")
            self._end_state()  # the next speech is a new onset
        elif s.others_talking:  # an uncertain voice in an overlap
            self._overlap(outs, s)
        else:
            self._accept(outs, s, "kept_confirmed")

    def _overlap_held(self, outs: list[Out], s: Signals) -> None:
        """Rule 5/6 for the held onset and this overlapped packet, in order. A held packet Trend
        played over that fails rule 1 (`_barge_in_passes`) leaves as `silenced_echo`, as on a
        release: Trend's own voice never reaches the mix or the separator."""
        scored = self._onset_score()
        held = [*self._held, s]
        self._held.clear()
        self._confirmed = True
        self._vetoes = 0
        for h in held:
            if h.playing and not self._barge_in_passes(h, scored):
                self._silence(outs, h, "silenced_echo")
            else:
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

    def _overlap(self, outs: list[Out], s: Signals) -> None:
        self._release_lead_in(outs, accepted=False)  # a word start is not separated
        if not self.tse_ready:  # rule 6: the mix on high guest ASD, otherwise silence
            if self._other_voice(s):
                self._silence(outs, s, "silenced_other_voice")
            elif self._high_asd(s):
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
        spoke and the voice heard is not another's (`_other_voice`), silence elsewhere. A joined non-overlap packet keeps its own decision, with the
        separated audio when it was accepted."""
        ok = pcm is not None and len(pcm) == sum(len(s.pcm) for s in stretch.signals)
        outs, start = [], 0
        for s, own in zip(stretch.signals, stretch.own, strict=True):
            part = pcm[start : start + len(s.pcm)] if ok and pcm is not None else b""
            start += len(s.pcm)
            if ok and (own is None or own.accepted):
                outs.append(Out(s.t, part, True, "separated"))
            elif own is not None:
                outs.append(own)
            elif self._other_voice(s):
                outs.append(Out(s.t, bytes(len(s.pcm)), False, "silenced_other_voice"))
            elif self._high_asd(s):
                outs.append(Out(s.t, s.pcm, True, "kept_mix_tse_failed"))
            else:
                outs.append(Out(s.t, bytes(len(s.pcm)), False, "silenced_overlap"))
        return outs

    def _other_voice(self, s: Signals) -> bool:
        """The unseparated mix scores as somebody else's voice (`guest_voice <= voice_reject`):
        it may not leave as the mix, whatever the guest's face does (final review 2026-11-16,
        gate-113718-32: a companion's words over the guest's moving lips, ASD 0.76-0.98, voice
        0.04-0.21)."""
        return s.guest_voice is not None and s.guest_voice <= self.thresholds.voice_reject

    def _high_asd(self, s: Signals) -> bool:
        return s.guest_asd is not None and s.guest_asd >= self.thresholds.asd_accept

    def _matches(self, s: Signals) -> bool:
        """With a voiceprint: the voice heard is the guest's."""
        return (
            self._known
            and s.guest_voice is not None
            and s.guest_voice >= self.thresholds.voice_match
        )

    def _rejects(self, s: Signals) -> bool:
        """With a voiceprint: the voice heard is somebody else's."""
        return (
            self._known
            and s.guest_voice is not None
            and s.guest_voice <= self.thresholds.voice_reject
        )

    def _echo(self, h: Signals) -> bool:
        """A held packet rule 1 keeps out: Trend's own voice or, with a voiceprint, a packet Trend
        played over while the onset has no voice score yet (a reject would have dropped it)."""
        return self._trend(h) or (
            self._known
            and h.playing
            and not any(x.speech and x.guest_voice is not None for x in self._held)
        )

    def _confirmations(self) -> int:
        """Held speech of high guest ASD that may leave, with nobody else talking."""
        return sum(
            1
            for h in self._held
            if h.speech and self._high_asd(h) and not self._echo(h) and not h.others_talking
        )

    def _lips_moved(self) -> bool:
        """The undecided onset may leave: one held packet that may leave had high guest ASD, none
        had a silent guest face, a voice reject or another face talking."""
        speech = [h for h in self._held if h.speech]
        return any(self._high_asd(h) and not self._echo(h) for h in speech) and not any(
            self._vetoed(h) or self._rejects(h) or h.others_talking for h in speech
        )

    def _settle(self, outs: list[Out], reason: str) -> None:
        """The wait of an undecided onset ends: released when the guest's lips moved."""
        if self._lips_moved():
            self._release(outs, reason)
        else:
            self._drop(outs, "silenced_unconfirmed")

    def _hold(self, s: Signals) -> None:
        self._close_stretch()  # a held packet is not overlap: an open stretch is over
        self._held.append(s)

    def _evidence(self, h: Signals) -> bool:
        """A held packet the onset can be decided on: speech with a guest ASD value that rule 1
        lets out (a barge-in with a voiceprint has none before its voice score)."""
        return h.speech and h.guest_asd is not None and not self._echo(h)

    def _hold_limit(self, outs: list[Out]) -> None:
        """`HOLD_MAX_PACKETS` count from the first held packet with evidence; before any, the onset
        waits as the old core did (controller ruling 2026-11-16: no case worse than before), the
        oldest packet beyond `HOLD_WAIT_MAX_PACKETS` leaving as silence."""
        first = next((i for i, h in enumerate(self._held) if self._evidence(h)), None)
        if first is None:
            if len(self._held) > HOLD_WAIT_MAX_PACKETS:
                self._silence(outs, self._held.popleft(), "silenced_hold_limit")
        elif len(self._held) - first > HOLD_MAX_PACKETS:
            self._settle(outs, "kept_hold_limit")

    def _barge_in_passes(self, h: Signals, scored: float | None) -> bool:
        """Rule 1 for a held packet Trend played over: not Trend's voice and high guest ASD; with a
        voiceprint, also an onset voice score above `voice_reject` (`scored`). Once that score
        says the guest, moving lips (`asd_lips`) under heard words suffice when the packet
        does not sound more like Trend than the guest (user decision 2026-11-19, direction 2;
        `_guest_lips`).
        """
        if self._trend(h):
            return False
        if not self._known:
            return self._high_asd(h)
        return scored is not None and (self._high_asd(h) or self._guest_lips(h, scored))

    def _guest_lips(self, h: Signals, score: float) -> bool:
        """Under a voice scored as the guest's (`score` of at least `voice_lips`): words the VAD
        hears, lips that move (ASD of at least `asd_lips`), and a voice not more like Trend's.
        Replayed logs 2026-11-19: ASD 0.30-0.38 under VAD below 0.5 was Trend's echo tail."""
        return (
            score >= self.thresholds.voice_lips
            and h.guest_asd is not None
            and h.guest_asd >= self.thresholds.asd_lips
            and not self._paused(h)
            and (h.trend_voice is None or h.trend_voice < score)
        )

    def _onset_score(self) -> float | None:
        """The held onset's best guest voice score above `voice_reject`, if any."""
        scores = [
            h.guest_voice
            for h in self._held
            if h.speech
            and h.guest_voice is not None
            and h.guest_voice > self.thresholds.voice_reject
        ]
        return max(scores) if scores else None

    def _awaiting_score(self) -> bool:
        """With a voiceprint, the held onset has packets Trend played over and no voice score."""
        return (
            self._known
            and any(h.playing for h in self._held)
            and not any(h.speech and h.guest_voice is not None for h in self._held)
        )

    def _paused(self, s: Signals) -> bool:
        """The VAD hears (almost) nothing: the pause after the words."""
        return s.vad is not None and s.vad < _PAUSE_VAD

    def _release(self, outs: list[Out], reason: str) -> None:
        """The held onset leaves from its first word. A held packet that fails the per-packet
        checks leaves as silence: a pause, a packet Trend played over that fails rule 1
        (`_barge_in_passes`), a silent guest face, or a companion over a guest face without high
        ASD or a voice match (rule 6)."""
        scored = self._onset_score()
        for h in self._held:
            if not h.speech:  # a pause held inside the phrase
                self._silence(outs, h, "silenced_no_voice")
            elif h.playing and not self._barge_in_passes(h, scored):
                self._silence(outs, h, "silenced_echo")
            elif h.others_talking and not (self._high_asd(h) or self._matches(h)):
                self._silence(outs, h, "silenced_overlap")
            elif self._vetoed(h):
                self._silence(outs, h, "silenced_guest_silent")
            else:
                self._accept(outs, h, reason)
        self._held.clear()
        self._confirmed = True
        self._vetoes = 0
        self._silent_face = 0

    def _drop(self, outs: list[Out], reason: str) -> None:
        for held in self._held:
            self._silence(outs, held, reason if held.speech else "silenced_no_voice")
        self._held.clear()
        self._vetoes = 0
        self._gap = 0

    def _end_utterance(self, outs: list[Out]) -> None:
        if self._held:
            self._settle(outs, "kept_phrase_end")
        self._end_state()

    def _end_state(self) -> None:
        self._confirmed = False
        self._vetoes = 0
        self._gap = 0
        self._silent_face = 0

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
