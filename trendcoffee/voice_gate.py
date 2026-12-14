"""Kiosk voice gate: decides per 80 ms microphone packet which audio reaches the assistant.

Pure decision core (standard library only). A driver feeds one `Signals` per packet and forwards
the returned `Out` list in order; a packet that is not accepted is returned as silence of the same
length. See docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md and, for the reduced
decision rules, docs/superpowers/specs/2026-11-16-voice-gate-reduction-design.md.

One set of rules before and after the guest's voiceprint exists (before it, the voice conditions
are simply absent; an utterance keeps the phase it started in):

- Playback: audio is never held or muted as echo (hardware/OS AEC + Realtime handle echo);
  `playing=True` only tags confirmed guest speech (`guest_asd >= asd_accept` or confirmed
  multi-face release) as `kept_barge_in` to stop the local speaker immediately, and keeps
  playback out of guest voiceprint enrolment (`may_enroll`).
- Onset: each utterance is held until the first decisive evidence: a voice match or
  `confirm_packets` packets of high guest ASD with nobody else talking release it; a voice reject
  or `_VETO_PACKETS` silent-face vetoes drop it. The hold limit `HOLD_MAX_PACKETS` (0.48 s) counts
  from the first held packet with evidence (a guest ASD value). Before any evidence the onset waits
  as the old core did, the oldest packet beyond `HOLD_WAIT_MAX_PACKETS` (1.9 s) leaving as
  `silenced_hold_limit`. At the hold limit, or when the phrase ends undecided, it is released if
  one held packet had high guest ASD and none a veto, a voice reject or another face talking,
  otherwise dropped (`silenced_unconfirmed`). With a voiceprint a pause of up to
  `PHRASE_GAP_PACKETS` waits with the held onset; a released solo turn also stays open across a
  short pause (`<= PHRASE_GAP_PACKETS`) while returning silence.
- After the release every packet is checked on its own: a silent guest face, a voice reject (which
  ends the utterance) and a companion over a silent guest face are silence; a hidden guest passes
  only on a voice match.
- Overlap (another face talks): once TSE enrolment exists, or while the guest's lips are usable
  (`Signals.lips`, for the lip-conditioned separator), the stretch goes to target speaker
  extraction (the driver collects `take_tse_requests()` and answers with `separated()`); without
  either, or when the separation fails, the unseparated mix is forwarded on high guest ASD unless
  its voice score is a reject (`silenced_other_voice`), otherwise silence.

Every `Out` leaves in microphone order: once a TSE stretch is open or pending, later packets wait
in a queue behind it until its separated audio arrives. At most one request is in flight: a stretch
that closes meanwhile waits for it (until 2026-12-04 it left as if its separation failed), and once
`TSE_MAX_WAIT_PACKETS` wait behind an unanswered request (sent or not; held onset packets count
from their first step) the core gives it up as if its separation failed (a later answer is stale),
so a release always fits the native input queue.
An open stretch absorbs up to two non-overlap packets (a brief pause in the other face's mouth)
before it closes.

AV-MossFormer2 (2026-12-04): the lip-conditioned separator also reads the 0.48 s after a stretch,
so a stretch with usable lips sends its request once `LOOKAHEAD_PACKETS` more packets have arrived
(`TseRequest.lookahead`), before and after the TSE enrolment (owner's pick ③, 2026-12-05); a
stretch without them goes at once (to the voiceprint separator once enrolled). The AV model does
not output silence for still lips, and before the enrolment it checks no voice: an overlapped
packet of AV audio whose guest ASD (re-read from windows that end after it, or its own) shows no
moving lips, with the `ASD_LAG_PACKETS` allowance, or whose mix is another voice
(`_other_voice`), leaves as silence, enrolled or not.

An `Out` returned later than the `step` call of its own packet is `late`. Late silence has
`forward=False`: the driver logs it but does not send it on, because the native input
(`native_peer.FilteredTrack`) already played its own silence for that time and would queue the
late zeros as a backlog. Late accepted audio is forwarded; the gate counts it as debt and drops
on-time silence until the native input has caught up.

Word starts: up to `LEAD_IN_PACKETS` quiet packets marked as a possible onset, while
nobody else talks and nothing is held or queued, wait without an on-time `Out`; they leave just
before the utterance's first packet, as `kept_lead_in` when that packet is accepted and as late
silence otherwise (also before Trend's playback, an overlap or an owner change). Since the voice
gate reduction (2026-11-16) a word start over a silent visible guest face stays silence, as any
released packet does.

ASD lag (owner decisions 2026-11-30 and 2026-12-05): the guest ASD rises after the guest's words
(80-160 ms in 2026-11-30 logs; up to 0.72 s live on 2026-12-05). In an onset (and its word start)
a silent face that Trend did not play over is no veto while one of the next
`ONSET_ASD_LAG_PACKETS` packets shows moving lips, and the onset drops only after
`_VETO_PACKETS + ONSET_ASD_LAG_PACKETS` such vetoes (`ASD_LAG_PACKETS` while another face talks),
or at the hold limit. While Trend plays, each packet keeps its own ASD (echo safety). After the
release every packet is still checked on its own. A visible guest's packet with no ASD value in an
onset released without a fresh voice match leaves only when moving lips follow within
`ONSET_ASD_LAG_PACKETS` or its next scored speech packet shows them, otherwise as
`silenced_unscored` (2026-12-05).
"""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from itertools import islice

PACKET_BYTES = 2560  # 80 ms of 16 kHz mono 16-bit PCM
VALID_PACKET_BYTES = (1280, 2560)  # 40 ms or 80 ms of 16 kHz mono 16-bit PCM
PACKET_S = 0.08
# At most 0.48 s of an undecided onset is held (was 1.9 s; 2026-11-14 logs: 28 % of kept packets
# reached Codex late, p90 0.5 s, and 14 % of speech packets were dropped unconfirmed).
HOLD_MAX_PACKETS = 6
HOLD_WAIT_MAX_PACKETS = 24  # no evidence yet: wait as long as the old core did (1.9 s)
TSE_HOP_PACKETS = 6  # 0.48 s per separation request (2026-12-08: cuts median TSE delay)
# Packets after a stretch that the lip-conditioned separator (AV-MossFormer2) reads, 0.24 s
# (2026-12-08, > ASD_REREAD_LAG_SECS 0.16 s): a stretch with usable lips sends its request once
# they have arrived, before and after the TSE enrolment (owner's pick ③, 2026-12-05).
LOOKAHEAD_PACKETS = 3
# Packets queued behind an unanswered request before it counts as failed (14 until 2026-12-04):
# the look-ahead plus the call (≈ 6 + 7) with margin. A release, one stretch and what waits behind
# it (12 + 18), stays under the native input's cap (native_peer.FilteredTrack.MAX_PENDING = 32).
TSE_MAX_WAIT_PACKETS = 18
PHRASE_GAP_PACKETS = 4  # pause (≤0.32 s) that does not end a phrase
_TSE_JOIN_PACKETS = 2  # non-overlap packets an open stretch absorbs; the next one closes it
_VETO_PACKETS = 2  # consecutive explicit vetoes (visible guest, low ASD) that drop a held onset
_SILENT_FACE_END_PACKETS = 4  # consecutive silent-face packets that end a released utterance
# Silent-face packets right after kept audio that still leave while sound remains strong: the
# mouth closes or holds still on a word's last vowel before the sound ends (2026-12-08, live
# 13:29:31 "trà lê": ASD 0.16-0.045 under VAD 1.00 at -21..-32 dBFS cut "lê"). At most 0.32 s.
TAIL_PACKETS = 4
# Do not extend the end of a word into low-level room noise over a silent face.
TAIL_MIN_DBFS = -38.0
AMBIENT_DBFS = -50.0  # pass quiet solo audio through without opening a turn
LEAD_IN_PACKETS = 2
# The guest ASD lags the guest's words (owner decision 2026-11-30): kiosk logs of 69 utterances
# gave a median ASD of 0.41 at the first packet (46 % at or under `asd_reject`) and 0.92 at
# 160 ms, and 31 % of the utterances lost 80-800 ms of their start. A silent face that Trend did
# not play over counts only when the next ASD_LAG_PACKETS packets show no moving lips either.
ASD_LAG_PACKETS = 2
# The same allowance for a held onset (its drop on silent-face vetoes and the per-packet check on
# release), longer (owner's pick 2026-12-05): live, the guest's ASD reached 0.5 within 4 packets in
# 90 % of phrases but up to 9, and 47 phrases lost their start. Replay of the day's logs with the
# pauses restored: 50 more packets kept, all followed by moving lips; a synthetic companion-then-
# guest test: other voice passing 0.5 % (1.7 % with 2), first 0.8 s of own speech 91.2 % (88.4 %).
# Worst case accepted by the owner: up to 6 packets (0.48 s) of a companion right before the
# guest's lips, with no pause, leave with the guest's words. AV's per-packet check keeps 2, and so
# does the onset drop while another face is talking (that silent face is the companion's turn).
ONSET_ASD_LAG_PACKETS = 6
# A voice reject whose window heard the guest's moving lips for less than this share heard mostly
# the sound before the guest's words (2026-12-07, gate-100757-2 10:08:54 and 10:11:53: the guest's
# first 0.3-0.4 s cut at ASD 0.86-0.999). On a packet whose lips move it waits for the next score.
VOICE_LIPS_MIN = 0.5
# How long such a reject may hold an onset past the hold limit for the next score (a score comes
# every 4 packets, one later): 10:11:53's came 2 packets after the limit. Then the reject counts:
# releasing on it leaked 0.8 s of a companion talking on while the guest's lips began to move.
OFF_LIPS_WAIT_PACKETS = 5
# How long a short-window (< 1 s) fresh solo voice score in [voice_solo_match, voice_match)
# over an oblique face (asd_hard_reject < asd <= asd_reject) may extend the hold past
# HOLD_MAX_PACKETS for the next CAM++ window (one embed stride = 4 packets = 320 ms).
SOFT_VOICE_WAIT_PACKETS = 4
# Sustained solo moving lips (no overlap, no veto/reject) that confirm an oblique-angle utterance
# at _settle even when Light-ASD stays in 0.50-0.69 (< asd_accept).
SUSTAINED_LIPS_MIN_PACKETS = 4
SUSTAINED_LIPS_MOVING_PACKETS = 3
# Extra hold packets (160 ms) when the latest held packet already shows strong moving lips
# (>= asd_sustained_peak) under heard words, preventing premature drop 80 ms before high ASD
# (live gate-083305-6 @626..633).
RISING_ASD_WAIT_PACKETS = 2
# Solo Pass-Through / Multi-Face Gate (`solo_fast=True`):
# - Mute an off-camera bystander after 6 consecutive speech packets (480 ms) of hard-silent guest
#   face (`<= asd_hard_reject`) without a voice match.
# - Hold strict multi-face gating for 19 packets (~1.52 s) after a nearby/talking 2nd face leaves.
SOLO_FAST_SILENT_MUTE_PACKETS = 6
SOFT_REJECT_PACKETS = 2  # one CAM++ update (160 ms)
MULTI_FACE_HOLD_PACKETS = 19
_BARGE_CONFIRM_REASONS = frozenset({"kept_asd", "kept_confirmed", "kept_voice"})
_BARGE_UPGRADE_REASONS = frozenset(
    {
        "kept_asd",
        "kept_confirmed",
        "kept_voice",
        "kept_hold_limit",
        "kept_lead_in",
        "kept_phrase_end",
    }
)
# Solo-only rising-lips wait floor (strictly above flat 0.50 plateaus): hold up to
# RISING_ASD_WAIT_PACKETS past HOLD_MAX_PACKETS when one of the last 2 solo packets reached this
# and the latest packet is non-vetoed (live gate-101220-50 @83..90: 0.527 -> 0.578 -> 0.431 -> 0.769).
SOLO_RISING_ASD_WAIT_MIN = 0.55


@dataclass(frozen=True)
class Thresholds:
    asd_accept: float = 0.7
    asd_reject: float = 0.3
    # Active guest lips threshold (`_sustained_moving_lips`, `_overlap_lips_tse`).
    asd_lips: float = 0.5
    voice_match: float = 0.65
    # Fresh solo guest speech while Trend is silent (2026-12-08: 1-AEC guest median 0.592,
    # 15:28:11 "1, 2, 3" had guest_asd=None and guest_voice=0.588). Overlap, stale scores,
    # playing, and contradicts_voiceprint keep voice_match (0.65).
    voice_solo_match: float = 0.57
    # 0.35 (2026-11-11 logs: guest p5 0.42, other voices ≤ 0.32) cut the guest's own short answers
    # (2026-11-12, 0.16-0.37).
    voice_reject: float = 0.25
    confirm_packets: int = 2
    # Hard silent-face veto floor: at or under this, even a strong fresh solo voice match cannot
    # override the silent face (`contradicts_voiceprint` still applies). Between `asd_hard_reject`
    # and `asd_reject` (oblique / side-profile face), a fresh solo `voice_match` may confirm.
    asd_hard_reject: float = 0.12
    # Minimum peak guest ASD required for sustained solo moving lips (`_sustained_moving_lips`).
    asd_sustained_peak: float = 0.6
    # Opt in to rechecking borderline mid-word rejects with CAM++.
    soft_reject_floor: float | None = None


@dataclass(frozen=True)
class Signals:
    t: float
    pcm: bytes
    speech: bool  # packet is a candidate for audio, independent of speech models
    guest_asd: float | None
    guest_visible: bool
    others_talking: bool
    playing: bool
    guest_voice: float | None = None
    vad: float | None = None  # historical replay metadata only, never decision evidence
    # The voice score was taken mostly on this speech run's own audio; a score from before the
    # pause (another speaker, or the guest's previous phrase) is not fresh. `voice_silent_face`:
    # it was taken over the guest's silent face, so that audio was somebody else. Such a stale
    # reject does not drop or cut the guest's run (2026-12-05: 97 onset packets); a stale reject
    # taken over moving lips still does (review: a companion over the guest's lips, chopped into
    # runs too short for a fresh score). A stale match is no evidence against the voiceprint
    # unless it was taken over the guest's silent face (`contradicts_voiceprint`).
    voice_fresh: bool = True
    voice_silent_face: bool = False
    # `t` of the oldest packet the voice score's window heard (None: no score, or a log from before
    # 2026-12-05): a match vouches only for unscored onset packets from then on (`_release`).
    voice_from: float | None = None
    # Share of the voice score's window heard over the guest's moving lips, ASD above `asd_reject`
    # (None: no score, or a log from before 2026-12-07). Under `VOICE_LIPS_MIN` the window heard
    # mostly the sound before the guest's lips moved: its reject does not judge a packet whose
    # lips move (`_reject_off_lips`).
    voice_lips: float | None = None
    # Usable face crops of the owner now: a stretch with such a packet waits for the look-ahead,
    # so the lip-conditioned separator may serve it (the driver still checks the crops' coverage).
    lips: bool = False
    # The voice score's window was shorter than a full 1 s scoring window (`MIN_SCORE_PACKETS`,
    # e.g. CAM++ 0.48 s): fast for voice_match, silent-face reject, and 2-person overlap, but
    # too noisy to reject or launch TSE on solo moving lips (`_unreliable_solo_reject`).
    voice_short: bool = False
    # The voice score's window included `playing=True` audio (Trend's speaker bleed mixed into
    # a barge-in): must not reject or launch TSE on the solo continuation right after playback.
    voice_played: bool = False
    # Another live face stands near the kiosk (within `OTHER_NEAR_M`, even while not yet moving
    # their mouth): holds strict fail-closed gating instead of `solo_fast` pass-through.
    others_near: bool = False
    # Owner policy, nearby speakers, out of range, or near/far overlap requiring TSE.
    scope: str = "owner"
    rms_dbfs: float | None = None


@dataclass(frozen=True)
class Out:
    t: float
    pcm: bytes  # silence when not accepted
    accepted: bool
    reason: str
    late: bool = False  # returned later than the `step` call of its own packet
    forward: bool = True  # False: late silence, for the decision log only
    tse_kind: str | None = None  # the separator of a `separated` packet: "av" or "voiceprint"


@dataclass(frozen=True)
class TseRequest:
    id: int
    packets: tuple[bytes, ...]
    lookahead: int = 0  # packets after the stretch the separator may read (all have arrived)


@dataclass
class _Stretch:
    """Overlapped packets in the output queue, waiting for their separated audio."""

    signals: list[Signals] = field(default_factory=list)
    own: list[Out | None] = field(default_factory=list)  # a joined packet's own decision
    joined: int = 0  # consecutive non-overlap packets at the end of the stretch
    request_id: int | None = None  # set once the stretch is closed and requested
    outs: list[Out] | None = None  # set once its separated audio (or its failure) is known
    lookahead: int = 0  # packets after the stretch its request lets the separator read
    wait: int = 0  # of those, the packets still to come before the request may leave
    sent: bool = False  # its request has gone to the driver


DEFAULT_THRESHOLDS = Thresholds()


class VoiceGate:
    def __init__(
        self,
        thresholds: Thresholds = DEFAULT_THRESHOLDS,
        *,
        av_after_enrol: bool = False,
        solo_fast: bool = False,
        packet_ms: int = 80,
        enrolled_hop_packets: int | None = None,
        enrolled_lookahead_packets: int = 0,
    ) -> None:
        self.thresholds = thresholds
        self.av_after_enrol = av_after_enrol
        self.solo_fast = solo_fast
        self.owner: int | None = None
        self.voiceprint_ready = False
        self.tse_ready = False
        self._held: deque[Signals] = deque()
        self._pending_reject: list[Signals] = []
        self._confirmed = False  # the open utterance has been released
        self._known = False  # the open utterance is judged with the guest voiceprint
        self._vetoes = 0  # consecutive explicit vetoes in a held onset
        self._gap = 0  # pause packets held since the last speech packet of an onset
        self._silent_face = 0  # consecutive explicit vetoes since the release
        self._kept_last = False  # the last decided packet left as kept audio (`_tail`)
        self._debt = 0  # packets the native input still has queued (one plays per step)
        self._queue: deque[Out | _Stretch] = deque()  # outputs waiting behind a TSE stretch
        self._open: _Stretch | None = None  # the stretch still collecting overlapped packets
        self._next_request_id = 1  # never reset, so a stale result cannot match a new request
        self._step_t: float | None = None  # the packet being stepped: its Out is on time
        self._lead_in: deque[Signals] = deque()  # non-speech packets that may be a word's start
        self._lead_in_onset: float | None = None  # t of the speech packet that follows them
        self._solo_silent_run = 0
        self._solo_muted = False
        self._multi_cooldown = 0
        self._enrolled_hop: int | None = enrolled_hop_packets
        self._enrolled_lookahead: int = enrolled_lookahead_packets
        self.set_packet_ms(
            packet_ms,
            enrolled_hop_packets=enrolled_hop_packets,
            enrolled_lookahead_packets=enrolled_lookahead_packets,
        )

    def set_packet_ms(
        self,
        packet_ms: int,
        *,
        enrolled_hop_packets: int | None = None,
        enrolled_lookahead_packets: int | None = None,
    ) -> None:
        """Scale packet-count thresholds to preserve physical durations at 40 ms or 80 ms."""
        self.packet_ms = packet_ms
        self._packet_s = packet_ms / 1000.0
        scale = max(1, round(80 / packet_ms))
        self._scale = scale
        self._hold_max = HOLD_MAX_PACKETS * scale
        self._hold_wait_max = HOLD_WAIT_MAX_PACKETS * scale
        self._tse_hop = TSE_HOP_PACKETS * scale
        self._av_lookahead = LOOKAHEAD_PACKETS * scale
        self._tse_max_wait = TSE_MAX_WAIT_PACKETS * scale
        self._phrase_gap = PHRASE_GAP_PACKETS * scale
        self._tse_join = _TSE_JOIN_PACKETS * scale
        self._veto_packets = _VETO_PACKETS * scale
        self._silent_face_end = _SILENT_FACE_END_PACKETS * scale
        self._tail_packets = TAIL_PACKETS * scale
        self._lead_in_packets = LEAD_IN_PACKETS * scale
        self._asd_lag = ASD_LAG_PACKETS * scale
        self._onset_asd_lag = ONSET_ASD_LAG_PACKETS * scale
        self._off_lips_wait = OFF_LIPS_WAIT_PACKETS * scale
        self._soft_voice_wait = SOFT_VOICE_WAIT_PACKETS * scale
        self._sustained_lips_min = SUSTAINED_LIPS_MIN_PACKETS * scale
        self._sustained_lips_moving = SUSTAINED_LIPS_MOVING_PACKETS * scale
        self._rising_asd_wait_packets = RISING_ASD_WAIT_PACKETS * scale
        self._solo_fast_silent_mute = SOLO_FAST_SILENT_MUTE_PACKETS * scale
        self._soft_reject_packets = SOFT_REJECT_PACKETS * scale
        self._multi_face_hold = MULTI_FACE_HOLD_PACKETS * scale
        self._confirm_packets = self.thresholds.confirm_packets * scale
        if enrolled_hop_packets is not None:
            self._enrolled_hop = enrolled_hop_packets
        if enrolled_lookahead_packets is not None:
            self._enrolled_lookahead = enrolled_lookahead_packets

    def _active_tse_hop(self) -> int:
        if self.tse_ready and not self.av_after_enrol and self._enrolled_hop is not None:
            return self._enrolled_hop
        return self._tse_hop

    @property
    def turn_open(self) -> bool:
        """True while a released guest utterance is still open (including across a short gap)."""
        return self._confirmed

    def reset(self, owner: int | None) -> None:
        """New guest: clears everything, including enrolment."""
        self.owner = owner
        self.voiceprint_ready = False
        self.tse_ready = False
        self._held.clear()
        self._pending_reject.clear()
        self._end_state()
        self._debt = 0
        self._queue.clear()  # with it the requests still waiting to be sent
        self._open = None
        self._lead_in.clear()
        self._lead_in_onset = None
        self._solo_silent_run = 0
        self._solo_muted = False
        self._multi_cooldown = 0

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
        self._queue.clear()  # with it the requests still waiting for their look-ahead
        self._open = None
        for pending in self._pending_reject:
            self._silence(outs, pending, "silenced_owner_changed")
        self._pending_reject.clear()
        for held in self._held:
            self._silence(outs, held, "silenced_owner_changed")
        self._held.clear()
        self._solo_silent_run = 0
        self._solo_muted = False
        self._multi_cooldown = 0
        self._end_state()
        self.owner = owner
        return outs

    def set_enrolment(self, voiceprint_ready: bool, tse_ready: bool) -> None:
        self.voiceprint_ready = voiceprint_ready
        self.tse_ready = tse_ready

    def step(self, s: Signals) -> list[Out]:
        outs: list[Out] = []
        self._step_t = s.t
        real_playing = s.playing
        if s.others_talking or s.others_near:
            self._multi_cooldown = self._multi_face_hold
        elif self._multi_cooldown > 0:
            self._multi_cooldown -= 1
        try:
            if s.scope != "owner":
                self._decide_scope(outs, s)
            elif not self._wait_for_voice(outs, s):
                # During playback a silent face followed by one ASD spike can be
                # speaker bleed. Only an already confirmed interruption may bridge it.
                if real_playing and not s.speech and any(self._vetoed(h) for h in self._held):
                    self._drop(outs, "silenced_unconfirmed")
                if self.owner is not None and self._can_solo_fast(s):
                    self._decide_solo_fast(outs, s)
                else:
                    self._decide(outs, replace(s, playing=False) if s.playing else s)
            self._give_up_waiting(outs)
            if real_playing and outs:
                confirmed_barge = self._high_asd(s) or any(
                    o.accepted and o.reason in _BARGE_CONFIRM_REASONS for o in outs
                )
                if confirmed_barge:
                    outs[:] = [
                        Out(o.t, o.pcm, True, "kept_barge_in", o.late, o.forward)
                        if o.accepted and o.reason in _BARGE_UPGRADE_REASONS
                        else o
                        for o in outs
                    ]
        finally:
            self._step_t = None
        for e in self._queue:  # a packet after a closed stretch: one of its look-ahead packets
            if isinstance(e, _Stretch) and e.wait > 0 and s.t > e.signals[-1].t:
                e.wait -= 1
        self._debt = max(0, self._debt - 1)  # the native input played one packet meanwhile
        return outs

    def _decide_scope(self, outs: list[Out], s: Signals) -> None:
        """Finish any owner onset before changing who may speak into this session."""
        for held in self._pending_reject:
            self._silence(outs, held, "silenced_other_voice")
        self._pending_reject.clear()
        keep_group = s.scope == "group" and self.owner is not None and s.speech
        owner_moving = s.guest_asd is not None and s.guest_asd >= self.thresholds.asd_lips
        if (
            keep_group
            and self._held
            and (
                owner_moving
                or any(
                    h.guest_asd is not None and h.guest_asd > self.thresholds.asd_reject
                    for h in self._held
                )
            )
        ):
            self._release_lead_in(outs, accepted=True)
            for h in self._held:
                if h.speech:
                    self._accept(outs, h, "kept_nearby")
                else:
                    self._silence(outs, h, "silenced_no_voice")
            self._held.clear()
            self._vetoes = 0
            self._close_stretch()
            self._accept(outs, s, "kept_nearby")
            self._confirmed = owner_moving
            self._kept_last = owner_moving
            self._silent_face = 0
            self._gap = 0
            return
        if keep_group and owner_moving and not self._held and self._lead_in:
            self._release_lead_in(outs, accepted=True)
        self._end_utterance(outs)
        self._release_lead_in(outs, accepted=False)
        self._kept_last = False
        if (
            s.scope == "isolate"
            and self.owner is not None
            and s.speech
            and s.guest_visible
            and (self.tse_ready or s.lips)
        ):
            self._overlap(outs, s)
            return
        self._close_stretch()
        if keep_group:
            self._accept(outs, s, "kept_nearby")
            if owner_moving:
                self._confirmed = True
                self._kept_last = True
                self._silent_face = 0
                self._gap = 0
        else:
            self._silence(
                outs, s, "silenced_no_voice" if s.scope == "group" else "silenced_outside_range"
            )

    def _wait_for_voice(self, outs: list[Out], s: Signals) -> bool:
        """Hold one borderline CAM++ window inside a confirmed word, never its onset.

        Strong Light-ASD buys time, not permission to pass another voice. Only a newer
        full window that heard the held audio can recover it. Keep TSE's first refusal
        when the strict path can separate an off-camera talker.
        """
        floor = self.thresholds.soft_reject_floor
        pending = self._pending_reject
        if floor is None or (not pending and not (self._confirmed and self._rejects(s))):
            return False
        eligible = (
            self._kept_last
            and not self._gap
            and self._open is None  # a closed request can still be ahead of us in _queue
            and not self._lead_in
            and (not self.tse_ready or self._can_solo_fast(s))
            and self.voiceprint_ready
            and s.speech
            and s.guest_visible
            and self._high_asd(s)
            and not s.others_talking
            and not s.playing
            and s.voice_fresh
            and not s.voice_short
            and not s.voice_played
            and not s.voice_silent_face
            and s.voice_from is not None
            and s.guest_voice is not None
            and not self._reject_off_lips(s)
        )
        if pending:
            first = pending[0]
            eligible = (
                eligible and 0 < s.t - first.t <= self._soft_reject_packets * self._packet_s + 1e-3
            )
            recovered = (
                eligible
                and first.voice_from < s.voice_from <= first.t
                and s.guest_voice > self.thresholds.voice_reject
            )
            if (
                eligible
                and len(pending) < self._soft_reject_packets
                and s.voice_from == first.voice_from
                and floor <= s.guest_voice <= self.thresholds.voice_reject
            ):
                pending.append(s)
                return True
            for held in pending:
                if recovered:
                    self._accept(outs, held, "kept_soft_voice")
                else:
                    self._silence(outs, held, "silenced_other_voice")
            pending.clear()
            if not recovered:
                if self._can_solo_fast(s):
                    self._solo_muted = True
                self._end_state()
            return False
        if eligible and s.guest_voice >= floor:
            pending.append(s)
            return True
        return False

    def _can_solo_fast(self, s: Signals) -> bool:
        return (
            self.solo_fast
            and self.owner is not None
            and s.guest_visible
            and not s.others_talking
            and not s.others_near
            and self._multi_cooldown == 0
            and not self._held
            and not self._lead_in
            and self._open is None
            and not self._queue
        )

    def _decide_solo_fast(self, outs: list[Out], s: Signals) -> None:
        """Solo Pass-Through mode: zero-hold continuous audio while only the guest is visible,
        triggering immediate local speaker stop (`kept_barge_in`) on high ASD during playback,
        and muting off-camera speakers via prolonged hard-silent face or CAM++ voice_reject."""
        if not s.speech or (s.rms_dbfs is not None and s.rms_dbfs < AMBIENT_DBFS):
            self._solo_silent_run = 0
            self._solo_muted = False
            if self._confirmed:
                self._gap += 1
                if self._gap >= self._phrase_gap:
                    self._end_state()
            self._kept_last = False
            self._send(outs, Out(s.t, s.pcm, False, "silenced_no_voice"))
            return
        self._gap = 0
        if not self._confirmed:
            self._known = self.voiceprint_ready
        if s.playing:
            if self._high_asd(s):
                self._confirmed = True
                self._solo_silent_run = 0
                self._solo_muted = False
                self._accept(outs, s, "kept_barge_in")
                return
            self._accept(outs, s, "kept_solo_barge")
            return
        stale_solo = self._high_asd(s) and not s.voice_fresh
        rejects_here = (
            self._rejects(s)
            and not self._stale_silent_face(s)
            and not self._reject_off_lips(s)
            and not stale_solo
            and not self._unreliable_solo_reject(s)
        )
        if rejects_here:
            self._solo_muted = True
            self._end_state()
            self._silence(outs, s, "silenced_other_voice")
            return
        matches = self._matches(s)
        hard_silent = (
            s.guest_asd is not None
            and s.guest_asd <= self.thresholds.asd_hard_reject
            and not matches
        )
        if hard_silent:
            self._solo_silent_run += 1
            if self._solo_silent_run >= self._solo_fast_silent_mute or self._solo_muted:
                self._solo_muted = True
                self._end_state()
                self._silence(outs, s, "silenced_guest_silent")
                return
        else:
            self._solo_silent_run = 0
            if (
                s.guest_asd is not None and s.guest_asd > self.thresholds.asd_reject
            ) or matches:
                self._solo_muted = False
        if self._solo_muted:
            self._silence(outs, s, "silenced_guest_silent")
            return
        self._confirmed = True
        self._accept(outs, s, "kept_solo_fast")

    def _decide(self, outs: list[Out], s: Signals) -> None:
        if self.owner is None:
            self._silence(outs, s, "silenced_no_guest")
            return
        if self._can_solo_fast(s):
            self._decide_solo_fast(outs, s)
            return
        if not s.speech:
            if self._known and self._held and self._gap < self._phrase_gap:
                # A short pause inside a phrase waits with the held onset.
                self._gap += 1
                self._hold(s)
                self._hold_limit(outs)
                return
            if (
                self._confirmed
                and self._open is None
                and not self._queue
                and self._known == self.voiceprint_ready
                and self._gap < self._phrase_gap
            ):
                # Keep a released solo turn open across a short pause (<= 0.32 s) while still
                # returning clean silence (or buffering a word-start lead-in) to the realtime VAD.
                self._gap += 1
                self._buffer_or_silence(outs, s)
                return
            self._end_utterance(outs)
            self._buffer_or_silence(outs, s)
            return
        if self._lead_in and self._lead_in_onset is None:
            self._lead_in_onset = s.t
        if (
            self._confirmed
            and self._gap > 0
            and (
                (self._vetoed(s) and not self._soft_voice_override(s))
                or (not s.guest_visible and not self._matches(s))
            )
        ):
            # After a short pause, a lagged silent face or an unmatched hidden packet falls back
            # to onset protection (`ONSET_ASD_LAG_PACKETS`) instead of an immediate released veto;
            # `_end_state()` keeps any buffered `_lead_in` attached via `_lead_in_onset`.
            self._end_state()
        self._gap = 0
        if not self._held and not self._confirmed:  # a new utterance
            self._known = self.voiceprint_ready
        if self._confirmed:
            self._decide_released(outs, s)
        else:
            self._decide_onset(outs, s)

    def _buffer_or_silence(self, outs: list[Out], s: Signals) -> None:
        if self._may_lead_in(s):
            self._lead_in.append(s)  # no on-time Out: the native input plays its own silence
            if len(self._lead_in) > self._lead_in_packets:
                old = self._lead_in.popleft()
                self._send(outs, Out(old.t, bytes(len(old.pcm)), False, "silenced_no_voice"))
            return
        self._release_lead_in(outs, accepted=False)
        self._silence(outs, s, "silenced_no_voice")

    def _may_lead_in(self, s: Signals) -> bool:
        return (
            s.rms_dbfs is not None
            and s.rms_dbfs >= AMBIENT_DBFS
            and not s.others_talking
            and not self._held
            and self._open is None
            and not self._queue
        )

    def _release_lead_in(self, outs: list[Out], *, accepted: bool) -> None:
        """The waiting word start leaves, before the packet that ended its wait; like every
        released packet, not over a silent guest face."""
        lead_in, self._lead_in_onset = list(self._lead_in), None
        self._lead_in.clear()
        held = list(self._held)
        for i, s in enumerate(lead_in):
            if accepted and self._lagged_veto(s, [*lead_in[i + 1 :], *held]):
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
        """The closed overlap stretch for the driver to separate next, if any: the oldest one,
        once its look-ahead packets have arrived and no earlier request is unanswered."""
        for e in self._queue:
            if not isinstance(e, _Stretch) or e.request_id is None or e.outs is not None:
                continue
            if e.sent or e.wait > 0:
                return []  # one at a time, in order
            e.sent = True
            return [TseRequest(e.request_id, tuple(s.pcm for s in e.signals), e.lookahead)]
        return []

    def separated(
        self,
        request_id: int,
        pcm: bytes | None,
        kind: str = "voiceprint",
        asd: Sequence[float | None] | None = None,
        voice_checked: bool = False,
    ) -> list[Out]:
        """Delivers a request's guest audio (`None` = separation failed) and releases what waits.

        `kind` names the separator (`"av"` or `"voiceprint"`). `asd`, one guest ASD per packet of
        the stretch re-read from windows that end after it, replaces the packets' own scores in
        the check of AV audio (`_separated_outs`). `voice_checked`: the AV separator checked its
        output against the TSE enrolment (pick ③). Audio of the wrong length
        counts as a failed separation, `asd` of the wrong length as not given. An unknown or stale
        request id (for example from before an owner change) returns nothing.
        """
        stretch = next(
            (e for e in self._queue if isinstance(e, _Stretch) and e.request_id == request_id),
            None,
        )
        if stretch is None or stretch.outs is not None:
            return []
        stretch.outs = self._separated_outs(stretch, pcm, kind, asd, voice_checked)
        outs: list[Out] = []
        self._flush(outs)
        return outs

    def may_enroll(self, s: Signals) -> bool:
        """True for clear solo guest speech: the only audio the voiceprint may learn from."""
        return (
            s.scope == "owner"
            and s.speech
            and s.guest_visible
            and not s.others_talking
            and not s.playing
            and not (self.voiceprint_ready and self._other_voice(s))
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
            and not self._soft_voice_override(s)
            and s.guest_voice is not None
            and s.guest_voice >= self.thresholds.voice_match
            # A match carried from the guest's previous phrase (over moving lips) is no evidence;
            # one scored over the guest's silent face is (review of D, 2026-12-05).
            and (s.voice_fresh or s.voice_silent_face)
        )

    def _decide_onset(self, outs: list[Out], s: Signals) -> None:
        """The onset is held until the first decisive evidence, at most `HOLD_MAX_PACKETS`.

        Released on a voice match, or on `confirm_packets` packets of high guest ASD with nobody
        else talking. Dropped on a voice reject or on `_VETO_PACKETS` consecutive silent-face
        vetoes. An overlap during the hold sends the held audio and the packet to rules 5/6. The
        wait ends as `_hold_limit` says (`_settle`).
        """
        matches = self._matches(s)
        off_lips = self._reject_off_lips(s)
        rejects = (
            self._rejects(s)
            and not self._stale_silent_face(s)
            and not off_lips
            and not self._unreliable_solo_reject(s)
        )
        veto = self._vetoed(s) and not self._soft_voice_override(s)
        if (
            s.guest_visible
            and not veto
            and (
                (
                    s.others_talking
                    and (
                        self._high_asd(s)
                        or self._overlap_lips_tse(s)
                        or (self._known and not (matches or rejects))
                    )
                )
                or (rejects and s.voice_fresh and self._high_asd(s) and self.tse_ready)
            )
        ):
            self._overlap_held(outs, s)
            return
        self._hold(s)
        pending_soft = self._pending_soft_voice(s)
        self._vetoes = self._vetoes if pending_soft else (self._vetoes + 1 if veto else 0)
        # A silent face over the guest's own words may be the ASD lagging (ONSET_ASD_LAG_PACKETS);
        # while another face talks it uses the shorter ASD_LAG_PACKETS.
        lag = self._asd_lag if s.others_talking else self._onset_asd_lag
        if self._vetoes >= self._veto_packets + lag:
            self._drop(outs, "silenced_guest_silent")
        elif matches and not veto:
            self._release(outs, "kept_voice" if s.guest_visible else "kept_voice_hidden")
        elif rejects:
            self._drop(outs, "silenced_other_voice")
        elif off_lips:  # waits for a score over the guest's own words, at most to the hold limit
            self._hold_limit(outs)
        elif self._confirmations() >= self._confirm_packets:
            self._release(outs, "kept_asd")
        else:
            self._hold_limit(outs)

    def _decide_released(self, outs: list[Out], s: Signals) -> None:
        """After the release every packet is checked on its own.

        A silent guest face is silence (`_SILENT_FACE_END_PACKETS` in a row end the utterance), a
        voice reject is silence and ends the utterance, another face talking goes to rules 5/6,
        and a hidden guest passes on a voice match only.
        """
        if not s.guest_visible:
            self._silent_face = 0
            if self._matches(s):
                self._accept(outs, s, "kept_voice_hidden")
            else:
                self._silence(outs, s, "silenced_hidden_unknown")
            return
        if self._vetoed(s) and not self._soft_voice_override(s):
            if self._tail(s):
                self._accept(outs, s, "kept_tail")
            else:
                reason = "silenced_overlap" if s.others_talking else "silenced_guest_silent"
                self._silence(outs, s, reason)
            self._silent_face += 1
            if self._silent_face >= self._silent_face_end:
                self._end_state()  # the guest's turn is over: the next speech is a new onset
            return
        self._silent_face = 0
        stale_solo = not s.others_talking and self._high_asd(s) and not s.voice_fresh
        rejects_here = (
            self._rejects(s)
            and not self._stale_silent_face(s)
            and not self._reject_off_lips(s)
            and not stale_solo
            and not self._unreliable_solo_reject(s)
        )
        # A CAM++ reject on the mix cannot identify the guest's separated stream.
        # Keep separating through a dip below asd_accept (gate-192330-29).
        active_lips = self.thresholds.soft_reject_floor is not None and self._overlap_lips_tse(s)
        if s.others_talking and (self._high_asd(s) or self._overlap_lips_tse(s)):
            self._overlap(outs, s)
        elif (
            rejects_here and s.voice_fresh and self.tse_ready and (self._high_asd(s) or active_lips)
        ):
            self._overlap(outs, s)
        elif rejects_here:
            self._silence(outs, s, "silenced_other_voice")
            self._end_state()  # the next speech is a new onset
        elif s.others_talking:  # an uncertain voice in an overlap
            self._overlap(outs, s)
        else:
            self._accept(outs, s, "kept_confirmed")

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

    def _soft_voice_override(self, s: Signals) -> bool:
        """Fresh solo voice_match over the soft oblique-face ASD band (`asd_hard_reject < asd <= asd_reject`)."""
        return (
            self._known
            and not s.others_talking
            and s.voice_fresh
            and s.guest_voice is not None
            and s.guest_voice >= self.thresholds.voice_match
            and s.guest_asd is not None
            and s.guest_asd > self.thresholds.asd_hard_reject
        )

    def _pending_soft_voice(self, s: Signals) -> bool:
        """Short-window (< 1 s) fresh solo voice match (`>= voice_solo_match`) in the soft
        oblique-face ASD band (`> asd_hard_reject`): wait up to `SOFT_VOICE_WAIT_PACKETS` for the
        full CAM++ window to confirm `>= voice_match` (or drop if it does not)."""
        return (
            self._known
            and s.speech
            and not s.others_talking
            and s.voice_fresh
            and s.voice_short
            and s.guest_voice is not None
            and s.guest_voice >= self.thresholds.voice_solo_match
            and s.guest_asd is not None
            and s.guest_asd > self.thresholds.asd_hard_reject
        )

    def _lagged_veto(self, s: Signals, after: list[Signals]) -> bool:
        """`_vetoed`, allowing for the ASD lag at an onset: a silent face is no veto when one of
        the next `ONSET_ASD_LAG_PACKETS` packets (`after`, in order) shows moving lips."""
        if not self._vetoed(s):
            return False
        th = self.thresholds
        return not any(
            x.guest_asd is not None and x.guest_asd > th.asd_reject
            for x in after[: self._onset_asd_lag]
        )

    def _unscored_alone(self, s: Signals, after: list[Signals]) -> bool:
        """A visible guest's packet without an ASD value whose next scored speech packet is a
        silent face, with no moving lips in the next `ONSET_ASD_LAG_PACKETS` packets: it does not
        leave with an onset without a fresh voice match (`_release`), so an unscored prefix
        before a companion's words over the silent face does not stretch the allowance (review,
        2026-12-05). Not a hard bound: a first score between `asd_reject` and `asd_accept` counts
        as moving lips, as everywhere in the gate. An unscored start followed by moving lips (the
        session's first second, before Light-ASD has a window) still waits and leaves with them
        (controller ruling 2026-11-16). A pause's score says nothing about the words around it
        (owner's pick, re-review 2026-12-05)."""
        if not s.guest_visible or s.guest_asd is not None:
            return False
        th = self.thresholds
        scored = next((x.guest_asd for x in after if x.speech and x.guest_asd is not None), None)
        if scored is None or scored > th.asd_reject:
            return False
        return not any(
            x.guest_asd is not None and x.guest_asd > th.asd_reject
            for x in after[: self._onset_asd_lag]
        )

    def _overlap(self, outs: list[Out], s: Signals) -> None:
        self._release_lead_in(outs, accepted=False)  # a word start is not separated
        if not (self.tse_ready or s.lips):  # rule 6: the mix on high guest ASD, otherwise silence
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
        if len(self._open.signals) >= self._active_tse_hop():
            self._close_stretch()

    def _close_stretch(self) -> None:
        stretch = self._open
        if stretch is None:
            return
        self._open = None
        stretch.request_id = self._next_request_id
        self._next_request_id += 1
        # Its request leaves from `take_tse_requests`, one at a time. Only the lip-conditioned
        # separator reads the AV look-ahead; causal enrolled separators (VoxLock) request their own
        # short look-ahead (1 packet = 40 ms >= 24 ms OLA lag); MossFormer2 uses 0 look-ahead.
        lips = (not self.tse_ready or self.av_after_enrol) and any(
            s.lips for s in stretch.signals
        )
        if lips:
            stretch.lookahead = stretch.wait = self._av_lookahead
        elif self.tse_ready and self._enrolled_lookahead > 0:
            stretch.lookahead = stretch.wait = self._enrolled_lookahead
        else:
            stretch.lookahead = stretch.wait = 0

    def _give_up_waiting(self, outs: list[Out]) -> None:
        """Too much waits behind an unanswered request: it counts as failed; its answer is stale.

        Held onset packets wait too: counted only once their onset settled (up to all of them in
        one step), the give-up came late and a release overflowed the native input (Task 6 review
        I1, 2026-12-04: 12 + 15 + 7 packets). Counted from their first step, what waits grows by
        one per step, so a release stays within `TSE_HOP_PACKETS + TSE_MAX_WAIT_PACKETS`."""
        head = self._queue[0] if self._queue else None
        if not isinstance(head, _Stretch) or head.request_id is None or head.outs is not None:
            return
        waiting = len(self._held) + len(self._pending_reject)
        waiting += sum(
            len(e.signals) if isinstance(e, _Stretch) else 1 for e in islice(self._queue, 1, None)
        )
        if waiting >= self._tse_max_wait:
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

    def _separated_outs(
        self,
        stretch: _Stretch,
        pcm: bytes | None,
        kind: str = "voiceprint",
        asd: Sequence[float | None] | None = None,
        voice_checked: bool = False,
    ) -> list[Out]:
        """Overlapped packets get the separated audio; on failure the mix where the guest's face
        spoke and the voice heard is not another's (`_other_voice`), silence elsewhere. A joined non-overlap packet keeps its own decision, with the
        separated audio when it was accepted.

        AV audio, i.e. any `kind` but `"voiceprint"` (controller ruling R10; final review M4, so a
        misspelt kind is checked too): an overlapped packet over a still face (`_still_face`, on
        `asd` when it holds one score per packet, else on the packets' own guest ASD) leaves as
        silence, and so does one in another voice (`_other_voice`) unless the separator
        `voice_checked` it: pick ③ (2026-12-05, acceptance.md section 6 check 5) is its 2 s voice
        check AND the still-face rule, and the mix's own score is low exactly while a companion
        talks over the guest. A joined packet was decided on its own evidence (accepted, it would
        have left as the mix): it is not checked.
        """
        ok = pcm is not None and len(pcm) == sum(len(s.pcm) for s in stretch.signals)
        check = ok and kind != "voiceprint"
        if asd is None or len(asd) != len(stretch.signals):
            asd = [s.guest_asd for s in stretch.signals]
        outs, start = [], 0
        for i, (s, own) in enumerate(zip(stretch.signals, stretch.own, strict=True)):
            part = pcm[start : start + len(s.pcm)] if ok and pcm is not None else b""
            start += len(s.pcm)
            if check and not voice_checked and own is None and self._other_voice(s):
                outs.append(Out(s.t, bytes(len(s.pcm)), False, "silenced_other_voice"))
            elif check and own is None and self._still_face(s, asd[i:]):
                outs.append(Out(s.t, bytes(len(s.pcm)), False, "silenced_overlap"))
            elif ok and (own is None or own.accepted):
                outs.append(Out(s.t, part, True, "separated", tse_kind=kind))
            elif own is not None:
                outs.append(own)
            elif s.scope == "isolate":
                outs.append(Out(s.t, bytes(len(s.pcm)), False, "silenced_outside_range"))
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

    def _still_face(self, s: Signals, scores: Sequence[float | None]) -> bool:
        """`_lagged_veto` on given scores (the packet's own first, then those of the packets after
        it in the stretch): none above `asd_reject` among its own and the next `ASD_LAG_PACKETS`,
        an unknown score counting as no moving lips."""
        scores = scores[: 1 + self._asd_lag]
        return not any(a is not None and a > self.thresholds.asd_reject for a in scores)

    def _high_asd(self, s: Signals) -> bool:
        return s.guest_asd is not None and s.guest_asd >= self.thresholds.asd_accept

    def _overlap_lips_tse(self, s: Signals) -> bool:
        """True when TSE is enrolled and the guest's lips are clearly active (`>= asd_lips`),
        routing simultaneous overlap to MossFormer2 instead of letting a raw-mix CAM++ reject
        drop mid-utterance words before separation (live gate-150238-236 15:03:58)."""
        return (
            self.tse_ready
            and s.guest_asd is not None
            and s.guest_asd >= self.thresholds.asd_lips
        )

    def _matches(self, s: Signals) -> bool:
        """With a voiceprint: the voice heard is the guest's (a carried score counts here)."""
        threshold = (
            self.thresholds.voice_solo_match
            if (s.voice_fresh and not s.others_talking and not self._vetoed(s))
            else self.thresholds.voice_match
        )
        return self._known and s.guest_voice is not None and s.guest_voice >= threshold

    def _stale_silent_face(self, s: Signals) -> bool:
        """The voice score is from before this speech run, taken over the guest's silent face:
        a reject there judged somebody else, not this run (`Signals.voice_silent_face`)."""
        return not s.voice_fresh and s.voice_silent_face

    def _unreliable_solo_reject(self, s: Signals) -> bool:
        """Short-window (< 1 s) or playback-contaminated voice scores are too noisy to reject
        or launch TSE when the visible guest speaks solo over moving lips."""
        return (
            (s.voice_short or s.voice_played)
            and not s.others_talking
            and s.guest_visible
            and s.guest_asd is not None
            and s.guest_asd > self.thresholds.asd_reject
        )

    def _reject_off_lips(self, s: Signals) -> bool:
        """A voice reject heard mostly over the guest's still face (`voice_lips` under
        `VOICE_LIPS_MIN`), on a packet whose lips move (ASD above `asd_reject`): it judged the sound
        before the guest's words, not them, so it neither drops nor cuts them and the onset waits
        for the next score, up to `OFF_LIPS_WAIT_PACKETS` past the hold limit; still unanswered, it
        counts as a reject (`_lips_moved`) and the onset is dropped (2026-12-07). Narrow: nobody
        else talking, the guest visible; a reject heard over moving lips still drops (a companion
        over the guest's lips)."""
        return (
            self._rejects(s)
            and s.voice_lips is not None
            and s.voice_lips < VOICE_LIPS_MIN
            and not s.others_talking
            and s.guest_visible
            and s.guest_asd is not None
            and s.guest_asd > self.thresholds.asd_reject
        )

    def _rejects(self, s: Signals) -> bool:
        """With a voiceprint: the voice heard is somebody else's."""
        return (
            self._known
            and s.guest_voice is not None
            and s.guest_voice <= self.thresholds.voice_reject
        )

    def _confirmations(self) -> int:
        """Held speech of high guest ASD, with nobody else talking."""
        return sum(
            1 for h in self._held if h.speech and self._high_asd(h) and not h.others_talking
        )

    def _sustained_moving_lips(self, speech: list[tuple[Signals, list[Signals]]]) -> bool:
        """Sustained solo moving lips (`>= 4` non-pause packets):
        either `>= 3` at/above `asd_lips` with peak `>= asd_sustained_peak`, OR `>= 2` strong
        packets `>= asd_sustained_peak` with every active packet above `asd_reject`
        (live gate-101715-55 @67..73: 0.444 -> 0.446 -> 0.628 -> 0.695)."""
        active = [h for h, _ in speech]
        if len(active) < self._sustained_lips_min:
            return False
        moving = [
            h.guest_asd
            for h in active
            if h.guest_asd is not None and h.guest_asd >= self.thresholds.asd_lips
        ]
        if (
            len(moving) >= self._sustained_lips_moving
            and max(moving) >= self.thresholds.asd_sustained_peak
        ):
            return True
        strong = [
            h.guest_asd
            for h in active
            if h.guest_asd is not None and h.guest_asd >= self.thresholds.asd_sustained_peak
        ]
        return len(strong) >= 2 * self._scale and all(
            h.guest_asd is not None and h.guest_asd > self.thresholds.asd_reject for h in active
        )

    def _lips_moved(self) -> bool:
        """The undecided onset may leave: one held packet had high guest ASD (or sustained solo
        moving lips), and none had a silent guest face, a voice reject or another face talking."""
        held = list(self._held)
        speech = [(h, held[i + 1 :]) for i, h in enumerate(held) if h.speech]
        return (
            any(self._high_asd(h) for h, _ in speech) or self._sustained_moving_lips(speech)
        ) and not any(
            self._lagged_veto(h, after)
            or (
                self._rejects(h)
                and not self._stale_silent_face(h)
                and not self._unreliable_solo_reject(h)
            )
            or h.others_talking
            for h, after in speech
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
        """A held packet the onset can be decided on: speech with a guest ASD value."""
        return h.speech and h.guest_asd is not None

    def _rising_asd_wait(self, s: Signals) -> bool:
        """The latest held packet already has strong moving lips (`>= asd_sustained_peak`, 0.60,
        still below `asd_accept` 0.70) under heard words, with nobody else talking: wait up to
        `RISING_ASD_WAIT_PACKETS` (160 ms) past `HOLD_MAX_PACKETS` for `asd_accept` instead of
        dropping the whole onset 80 ms early (live gate-083305-6 @626..633)."""
        return (
            s.speech
            and not s.others_talking
            and not self._high_asd(s)
            and s.guest_asd is not None
            and s.guest_asd >= self.thresholds.asd_sustained_peak
        )

    def _solo_rising_asd_wait(self) -> bool:
        """Solo-only extension: latest held packet is active, non-vetoed, below high ASD, and
        one of the last 2 non-paused solo packets already reached `SOLO_RISING_ASD_WAIT_MIN`
        (0.55, strictly above flat 0.50 plateaus; live gate-101220-50 @83..90)."""
        if not self._held:
            return False
        last = self._held[-1]
        if (
            not last.speech
            or last.others_talking
            or self._high_asd(last)
            or last.guest_asd is None
            or last.guest_asd <= self.thresholds.asd_reject
        ):
            return False
        return any(
            h.speech
            and not h.others_talking
            and h.guest_asd is not None
            and h.guest_asd >= SOLO_RISING_ASD_WAIT_MIN
            for h in list(self._held)[-2 * self._scale :]
        )

    def _hold_limit(self, outs: list[Out]) -> None:
        """`HOLD_MAX_PACKETS` count from the first held packet with evidence; before any, the onset
        waits as the old core did (controller ruling 2026-11-16: no case worse than before), the
        oldest packet beyond `HOLD_WAIT_MAX_PACKETS` leaving as silence."""
        first = next((i for i, h in enumerate(self._held) if self._evidence(h)), None)
        if first is None:
            if len(self._held) > self._hold_wait_max:
                old = self._held.popleft()
                self._silence(outs, old, "silenced_hold_limit")
        elif len(self._held) - first > self._hold_max:
            if (
                self._reject_off_lips(self._held[-1])
                and len(self._held) - first <= self._hold_max + self._off_lips_wait
            ):
                return  # a reject of the sound before the words: the next score is near
            if (
                any(self._pending_soft_voice(h) for h in list(self._held)[-2 * self._scale :])
                and len(self._held) - first <= self._hold_max + self._soft_voice_wait
            ):
                return  # short-window solo match over oblique face: wait one embed stride for voice_match
            if (
                (self._rising_asd_wait(self._held[-1]) or self._solo_rising_asd_wait())
                and len(self._held) - first <= self._hold_max + self._rising_asd_wait_packets
            ):
                return  # lips already rising strongly under heard words: wait up to 160 ms for >= 0.70
            self._settle(outs, "kept_hold_limit")

    def _release(self, outs: list[Out], reason: str) -> None:
        """The held onset leaves from its first word. A held packet that fails the per-packet
        checks leaves as silence: a pause, a silent guest face, or a companion over a guest face
        without high ASD or a voice match (rule 6). A fresh voice match vouches for the unscored
        packets its window heard (from `voice_from` to the match): they leave (re-review I-A,
        2026-12-05); older ones, and those under a match carried from before this speech run,
        leave only as `_unscored_alone` allows (second re-review M1)."""
        held = list(self._held)
        heard = [
            (m.voice_from, m.t)
            for m in held
            if m.speech and m.voice_fresh and m.voice_from is not None and self._matches(m)
        ]
        for i, h in enumerate(held):
            if not h.speech:  # a pause held inside the phrase
                self._silence(outs, h, "silenced_no_voice")
            elif h.others_talking and not (self._high_asd(h) or self._matches(h)):
                self._silence(outs, h, "silenced_overlap")
            elif self._lagged_veto(h, held[i + 1 :]) and not (
                self._soft_voice_override(h)
                or (
                    _heard(h, heard)
                    and not h.others_talking
                    and (h.guest_asd is None or h.guest_asd > self.thresholds.asd_hard_reject)
                )
            ):
                self._silence(outs, h, "silenced_guest_silent")
            elif not _heard(h, heard) and self._unscored_alone(h, held[i + 1 :]):
                self._silence(outs, h, "silenced_unscored")
            else:
                self._accept(outs, h, reason)
        self._held.clear()
        self._confirmed = True
        self._vetoes = 0
        self._silent_face = 0

    def _drop(self, outs: list[Out], reason: str) -> None:
        for held in self._held:
            why = reason if held.speech else "silenced_no_voice"
            self._silence(outs, held, why)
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

    def _tail(self, s: Signals) -> bool:
        """A silent-face packet of a released turn that still leaves: right after kept audio
        (no break since), at most `TAIL_PACKETS`, audio still at speech level, nobody else talking
        and no voice reject (2026-12-08)."""
        return (
            self._kept_last
            and self._silent_face < self._tail_packets
            and s.rms_dbfs is not None
            and s.rms_dbfs >= TAIL_MIN_DBFS
            and not s.others_talking
            and not self._rejects(s)
        )

    def _accept(self, outs: list[Out], s: Signals, reason: str) -> None:
        self._kept_last = True
        self._emit(outs, Out(s.t, s.pcm, True, reason), s)

    def _silence(self, outs: list[Out], s: Signals, reason: str) -> None:
        self._kept_last = False
        self._emit(outs, Out(s.t, bytes(len(s.pcm)), False, reason), s)

    def _emit(self, outs: list[Out], out: Out, s: Signals) -> None:
        """A non-overlap packet joins an open TSE stretch (at most two in a row) or closes it, and
        waits behind a pending one. The utterance's first packet takes the waiting word start along."""
        if self._lead_in and out.t == self._lead_in_onset:
            self._release_lead_in(outs, accepted=out.accepted)
        stretch = self._open
        if stretch is not None:
            if out.t == self._step_t and stretch.joined < self._tse_join:
                stretch.signals.append(s)
                stretch.own.append(out)
                stretch.joined += 1
                if len(stretch.signals) >= self._active_tse_hop():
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
            # On-time silence is not sent while the native input still has audio queued; it still
            # comes back for the decision log (2026-12-08: a turn's silenced tail was invisible).
            out = replace(out, forward=False)
        if out.forward:
            self._debt += 1
        outs.append(out)


def _heard(s: Signals, windows: list[tuple[float, float]]) -> bool:
    """The packet lies in one of the (from, to) windows a fresh voice match heard."""
    return any(start - 1e-6 <= s.t <= end for start, end in windows)
