"""Kiosk voice gate: decides per 80 ms microphone packet which audio reaches the assistant.

Pure decision core (standard library only). A driver feeds one `Signals` per packet and forwards
the returned `Out` list in order; a packet that is not accepted is returned as silence of the same
length. See docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md and, for the reduced
decision rules, docs/superpowers/specs/2026-11-16-voice-gate-reduction-design.md.

One set of rules before and after the guest's voiceprint exists (before it, the voice conditions
are simply absent; an utterance keeps the phase it started in):

- Rule 1, echo: while Trend plays the camera decides — high guest ASD (`asd_accept`), an open
  utterance continuing while lips move (`asd_lips`) under heard words, or up to `ASD_LAG_PACKETS`
  of heard words ramping directly into high guest ASD.
- Onset: each utterance is held until the first decisive evidence: a voice match or
  `confirm_packets` packets of high guest ASD with nobody else talking release it; a voice reject
  or `_VETO_PACKETS` silent-face vetoes drop it. The hold limit `HOLD_MAX_PACKETS` (0.48 s) counts
  from the first held packet with evidence (a guest ASD value). Before any evidence the onset waits
  as the old core did, the oldest packet beyond `HOLD_WAIT_MAX_PACKETS` (1.9 s) leaving as
  `silenced_hold_limit`. At the hold limit, or when the phrase ends undecided, it is released if
  one held packet had high guest ASD and none a veto, a voice reject or another face talking,
  otherwise dropped (`silenced_unconfirmed`). On a release a held packet Trend played over leaves
  only if it passes rule 1, otherwise as `silenced_echo`. With a voiceprint a pause of up to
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

Lip sync (SyncNet) takes part only in `may_enroll`: no lip-sync window short enough for these
decisions separated the guest's lips from lips moving over another voice (2026-11-16).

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

Word start before the VAD onset (user decision 2026-11-16): Silero can score a word's first
syllable under its threshold, and that audio left as silence ("Thanh toán" heard as "Toán"). Up to
`LEAD_IN_PACKETS` non-speech packets with VAD probability >= `lead_vad`, while Trend is silent,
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
PHRASE_GAP_PACKETS = 4  # pause (≤0.32 s) that does not end a phrase: VAD cuts sentences into runs
_TSE_JOIN_PACKETS = 2  # non-overlap packets an open stretch absorbs; the next one closes it
_VETO_PACKETS = 2  # consecutive explicit vetoes (visible guest, low ASD) that drop a held onset
_SILENT_FACE_END_PACKETS = 4  # consecutive silent-face packets that end a released utterance
# Silent-face packets right after kept audio that still leave while the VAD hears words: the
# mouth closes or holds still on a word's last vowel before the sound ends (2026-12-08, live
# 13:29:31 "trà lê": ASD 0.16-0.045 under VAD 1.00 at -21..-32 dBFS cut "lê"). At most 0.32 s.
TAIL_PACKETS = 4
# A packet the VAD still counts as speech (hangover) but hears below this is the pause after the
# words: a still face there is no veto (live 2026-11-19 16:17:46: two such vetoes dropped a held
# barge-in one packet before its voice score came).
_PAUSE_VAD = 0.5
# Non-speech packets kept before a VAD onset (0.16 s). Live 2026-11-14: the two "Toán" turns had
# VAD 0.04-0.24 in the two packets before the onset; 3+ packets back is mostly room sound.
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
# Cooldown after Trend stops playing (0.32 s): keep silent-face onset lag tight (`ASD_LAG_PACKETS`)
# so post-playback echo tails drop quickly instead of holding 480 ms and flushing as kept_hold_limit.
PLAYBACK_COOLDOWN_PACKETS = 4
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
# Sustained solo moving lips (no playback, no overlap, no veto/reject) that confirm an
# oblique-angle utterance at _settle even when Light-ASD stays in 0.50-0.69 (< asd_accept).
SUSTAINED_LIPS_MIN_PACKETS = 4
SUSTAINED_LIPS_MOVING_PACKETS = 3
# Extra hold packets (160 ms) when the latest held packet already shows strong moving lips
# (>= asd_sustained_peak) under heard words, preventing premature drop 80 ms before high ASD
# (live gate-083305-6 @626..633).
RISING_ASD_WAIT_PACKETS = 2
# Maximum barge-in ramp length (240 ms) when Light-ASD is climbing across 3 packets into
# high guest ASD (`>= asd_accept`) during playback (live gate-083305-6 @112, @560, @630).
BARGE_RAMP_MAX_PACKETS = 3
# Minimum per-packet ASD rise required for a 3rd-back barge-in packet to stay in the ramp,
# excluding flat/noisy echo floors (e.g. 0.10 -> 0.11).
BARGE_RAMP_MIN_STEP = 0.05
# Above-echo floor and max 1-packet ASD wobble for a 3-packet barge-in ramp that still climbs
# cleanly into high ASD (live gate-090838-18 @96..99: 0.227 -> 0.149 -> 0.297 -> 0.812).
BARGE_RAMP_WOBBLE_MIN_ASD = 0.20
BARGE_RAMP_WOBBLE_DIP = 0.10
# Sharp 3-packet barge-in surge from low lagged ASD directly into an unmistakable peak
# (live gate-130455-100 @178..181 "Dừng lại giùm tôi": 0.090 -> 0.078 -> 0.409 -> 0.976):
# rescues packet 0 only when packet 2 clears `BARGE_SURGE_MID_ASD` (0.35) and the opening
# packet hits `BARGE_SURGE_PEAK_ASD` (0.90), keeping low-peak echo `[0.10, 0.11, 0.55, 0.85]` out.
BARGE_SURGE_MID_ASD = 0.35
BARGE_SURGE_PEAK_ASD = 0.90
BARGE_SURGE_MIN_JUMP = 0.20
# Solo Pass-Through / Multi-Face Gate (`solo_fast=True`):
# - Mute an off-camera bystander after 6 consecutive speech packets (480 ms) of hard-silent guest
#   face (`<= asd_hard_reject`) without a voice match.
# - Mute sustained speaker echo while Trend plays after 2 lagged speech packets (160 ms) of
#   hard-silent guest face (`<= asd_hard_reject`).
# - Hold strict multi-face gating for 19 packets (~1.52 s) after a nearby/talking 2nd face leaves.
SOLO_FAST_SILENT_MUTE_PACKETS = 6
SOLO_FAST_PLAY_ECHO_PACKETS = 2
MULTI_FACE_HOLD_PACKETS = 19
_BARGE_CONFIRM_REASONS = frozenset({"kept_asd", "kept_confirmed", "kept_voice"})
_BARGE_UPGRADE_REASONS = frozenset(
    {"kept_asd", "kept_confirmed", "kept_voice", "kept_lead_in", "kept_phrase_end"}
)
# Max Light-ASD quantization jitter across one consecutive playing=True packet pair inside a
# play-end ramp (live gate-090838-18 @157..160: 0.485 -> 0.478 -> 0.582 -> 0.887).
PLAY_END_RAMP_JITTER = 0.02
# Extended active-lips barge-in ramp (up to 400 ms) when every packet between onset and high ASD
# has active lips (>= BARGE_ACTIVE_RAMP_MIN_ASD, just above asd_reject) and climbs into >= asd_lips
# (live gate-094835-36 @95..100 and gate-105544-68 @124..129).
BARGE_ACTIVE_RAMP_MAX_PACKETS = 5
BARGE_ACTIVE_RAMP_MIN_ASD = 0.31
# Solo-only rising-lips wait floor (strictly above flat 0.50 plateaus): hold up to
# RISING_ASD_WAIT_PACKETS past HOLD_MAX_PACKETS when one of the last 2 solo packets reached this
# and the latest packet is non-vetoed (live gate-101220-50 @83..90: 0.527 -> 0.578 -> 0.431 -> 0.769).
SOLO_RISING_ASD_WAIT_MIN = 0.55


@dataclass(frozen=True)
class Thresholds:
    asd_accept: float = 0.7
    asd_reject: float = 0.3
    # Lips that keep moving on an already-open turn while Trend plays (`_open_lips`).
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
    # Lip-sync confidence (SyncNet) under which the guest's face is not the voice heard; used by
    # `may_enroll` only. User decision 2026-11-12, 2.5 (was 3.0, which cut parts of a guest's long
    # talk scored 2-3). Staff capture 2026-11-11 at 2.5: keeps 99 % of guest speech, rejects 90 %
    # of silent mouthing over other speech.
    sync_accept: float = 2.5
    # VAD probability of a non-speech packet that may be a word's start (Silero's threshold is
    # 0.5). Kiosk Silero on 60 labelled clips: "VAD >= 0.03, at most 2 packets" leaves no word
    # start over 80 ms lost at -50 dBFS room noise (2 of 240 at -30 dBFS).
    lead_vad: float = 0.03
    # Hard silent-face veto floor: at or under this, even a strong fresh solo voice match cannot
    # override the silent face (`contradicts_voiceprint` still applies). Between `asd_hard_reject`
    # and `asd_reject` (oblique / side-profile face), a fresh solo `voice_match` may confirm.
    asd_hard_reject: float = 0.12
    # Minimum guest ASD on a `playing=True` packet to join a strictly-rising solo onset ramp
    # across `playing=True -> False` (`_play_end_ramp_passes` / `_transfer_ramp`): sits above
    # low-ASD playback tails (0.40) and captures live 1-2 packet onset ramps (0.465-0.695).
    asd_play_ramp: float = 0.45
    # Minimum peak guest ASD required for sustained solo moving lips (`_sustained_moving_lips`).
    asd_sustained_peak: float = 0.6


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
    # Lip-sync confidence of the guest's face for the last 1.52 s (Vision's SyncNet), when that
    # window is mostly speech; None when there is no such score (short phrase, model off). Read by
    # `may_enroll` only.
    guest_sync: float | None = None
    vad: float | None = None  # Silero's speech probability of the packet; None: not known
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
    # Vision's fresh lip-sync window was mostly pause: a phrase too short for a score. Only then
    # may a packet without a score enrol (review of D, 2026-12-05); a stale or failed read blocks.
    sync_short_phrase: bool = False
    # Usable face crops of the owner now: a stretch with such a packet waits for the look-ahead,
    # so the lip-conditioned separator may serve it (the driver still checks the crops' coverage).
    lips: bool = False
    # Cosine similarity of the newest phrase embedding against Trend's own voiceprint (None when
    # unavailable); used alongside `playing` / `_after_play` to silence strong Trend echo tails.
    bot_voice: float | None = None
    # The voice score's window was shorter than a full 1 s scoring window (`MIN_SCORE_PACKETS`,
    # e.g. CAM++ 0.48 s): fast for voice_match, silent-face reject, and 2-person overlap, but
    # too noisy to reject or launch TSE on solo moving lips (`_unreliable_solo_reject`).
    voice_short: bool = False
    # The voice score's window included `playing=True` audio (Trend's speaker bleed mixed into
    # a barge-in): must not reject or launch TSE on the solo continuation right after playback.
    voice_played: bool = False
    # Solo non-speech packet with speech-level audio (>= LOUD_ONSET_DBFS) while Trend is silent
    # and nobody else talks: may buffer in `_lead_in` even when Silero VAD scores < `lead_vad`
    # (unvoiced Vietnamese consonants like "th-", "ch-", "tr-", "đ-").
    loud_onset: bool = False
    # Loud low-VAD barge-in onset rescued by the driver (`playing=True`, `rms >= LOUD_ONSET_DBFS`,
    # `vad >= lead_vad`, `guest_asd >= asd_lips`): exempt from `_paused` so it can ramp into high ASD.
    barge_onset: bool = False
    # Non-speech packet during Trend's playback with speech-level audio (`rms >= BARGE_LEAD_DBFS`
    # or `vad >= lead_vad` with `rms >= ONSET_SPEECH_DBFS`, solo): buffers passively in
    # `_barge_lead` (at most `LEAD_IN_PACKETS` = 160 ms) and leaves as `kept_barge_in` ONLY when
    # a confirmed barge-in follows immediately; otherwise drops silently as `silenced_no_voice`.
    barge_lead: bool = False
    # Another live face stands near the kiosk (within `OTHER_NEAR_M`, even while not yet moving
    # their mouth): holds strict fail-closed gating instead of `solo_fast` pass-through.
    others_near: bool = False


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
        echo_gate: bool = True,
    ) -> None:
        self.thresholds = thresholds
        self.av_after_enrol = av_after_enrol
        self.solo_fast = solo_fast
        self.echo_gate = echo_gate
        self.owner: int | None = None
        self.voiceprint_ready = False
        self.tse_ready = False
        self._held: deque[Signals] = deque()
        self._confirmed = False  # the open utterance has been released
        self._known = False  # the open utterance is judged with the guest voiceprint
        self._vetoes = 0  # consecutive explicit vetoes in a held onset
        self._play_vetoes = 0  # consecutive `playing=True` explicit vetoes in a held onset
        self._gap = 0  # pause packets held since the last speech packet of an onset
        self._silent_face = 0  # consecutive explicit vetoes since the release
        self._kept_last = False  # the last decided packet left as kept audio (`_tail`)
        # Before the voiceprint, a barge-in the camera opened over Trend (`_decide`).
        self._barge_open = False
        # Consecutive 0.45-0.49 active-speech dips allowed on an already-open barge-in (max 1).
        self._barge_dip = 0
        # Before the voiceprint: the latest playing packets (at most `ASD_LAG_PACKETS`) that leave
        # with the next high-ASD packet over Trend, Light-ASD's ramp-up (`_decide`).
        self._ramp: deque[Signals] = deque()
        # Guest ASD of the most recent consecutive `playing=True, speech=True` packet that left
        # immediately before the head of `_held` / `_ramp`, or None after silence / non-playing.
        self._play_prev_asd: float | None = None
        self._debt = 0  # packets the native input still has queued (one plays per step)
        self._queue: deque[Out | _Stretch] = deque()  # outputs waiting behind a TSE stretch
        self._open: _Stretch | None = None  # the stretch still collecting overlapped packets
        self._next_request_id = 1  # never reset, so a stale result cannot match a new request
        self._step_t: float | None = None  # the packet being stepped: its Out is on time
        self._lead_in: deque[Signals] = deque()  # non-speech packets that may be a word's start
        self._lead_in_onset: float | None = None  # t of the speech packet that follows them
        self._barge_lead: deque[Signals] = deque()  # playing pre-roll before a barge-in
        self._barge_lead_onset: float | None = None  # t of the playing speech packet after them
        self._barge_lead_budget: int = LEAD_IN_PACKETS
        self._after_play = 0  # cooldown packets after `playing=True` for post-playback echo tails
        self._solo_silent_run = 0
        self._solo_muted = False
        self._solo_play_silent = 0
        self._multi_cooldown = 0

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
        self._end_state()
        self._debt = 0
        self._queue.clear()  # with it the requests still waiting to be sent
        self._open = None
        self._lead_in.clear()
        self._lead_in_onset = None
        self._barge_lead.clear()
        self._barge_lead_onset = None
        self._barge_lead_budget = LEAD_IN_PACKETS
        self._ramp.clear()
        self._play_prev_asd = None
        self._after_play = 0
        self._solo_silent_run = 0
        self._solo_muted = False
        self._solo_play_silent = 0
        self._multi_cooldown = 0

    def set_owner(self, owner: int | None) -> list[Out]:
        if owner == self.owner:
            return []
        outs: list[Out] = []
        self._release_lead_in(outs, accepted=False)
        self._release_barge_lead(outs, accepted=False)
        for entry in self._queue:  # the previous guest's waiting audio leaves as silence
            for w in entry.signals if isinstance(entry, _Stretch) else [entry]:
                if isinstance(w, Signals) or w.accepted:
                    w = Out(w.t, bytes(len(w.pcm)), False, "silenced_owner_changed")
                self._send(outs, w)
        self._queue.clear()  # with it the requests still waiting for their look-ahead
        self._open = None
        while self._ramp:
            self._silence(outs, self._ramp.popleft(), "silenced_owner_changed")
        for held in self._held:
            self._silence(outs, held, "silenced_owner_changed")
        self._held.clear()
        self._play_prev_asd = None
        self._solo_silent_run = 0
        self._solo_muted = False
        self._solo_play_silent = 0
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
        if self.echo_gate and s.playing:
            self._after_play = PLAYBACK_COOLDOWN_PACKETS
        elif self._after_play > 0:
            self._after_play -= 1
        if s.others_talking or s.others_near:
            self._multi_cooldown = MULTI_FACE_HOLD_PACKETS
        elif self._multi_cooldown > 0:
            self._multi_cooldown -= 1
        if not s.playing or (
            s.guest_asd is not None and s.guest_asd > self.thresholds.asd_hard_reject
        ):
            self._solo_play_silent = 0
        try:
            if not self.echo_gate and not (self.owner is not None and self._can_solo_fast(s)):
                self._decide(
                    outs, replace(s, playing=False, barge_onset=False, barge_lead=False)
                )
            else:
                self._decide(outs, s)
            self._give_up_waiting(outs)
            if not self.echo_gate and real_playing and outs:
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

    def _can_solo_fast(self, s: Signals) -> bool:
        return (
            self.solo_fast
            and self.owner is not None
            and s.guest_visible
            and not s.others_talking
            and not s.others_near
            and self._multi_cooldown == 0
            and not self._held
            and not self._ramp
            and not self._lead_in
            and not self._barge_lead
            and self._open is None
            and not self._queue
        )

    def _decide_solo_fast(self, outs: list[Out], s: Signals) -> None:
        """Solo Pass-Through mode: zero-hold continuous audio while only the guest is visible,
        keeping local barge-in stop on high ASD, muting sustained hard-silent echo during playback,
        and muting off-camera speakers via prolonged hard-silent face or CAM++ voice_reject."""
        if not s.speech:
            self._solo_silent_run = 0
            self._solo_muted = False
            self._play_prev_asd = None
            if self._confirmed:
                self._gap += 1
                if self._gap >= PHRASE_GAP_PACKETS or (s.playing and self.echo_gate):
                    self._end_state()
            self._kept_last = False
            self._send(outs, Out(s.t, s.pcm, False, "silenced_no_voice"))
            return
        self._gap = 0
        if not self._confirmed:
            self._known = self.voiceprint_ready
        if s.playing:
            dip = (self._barge_open or self._confirmed) and self._open_lips_dip(s)
            goes_on = (self._barge_open or self._confirmed) and (self._open_lips(s) or dip)
            if goes_on or self._high_asd(s):
                self._barge_open = True
                self._confirmed = True
                self._barge_dip = 1 if (dip and not self._high_asd(s)) else 0
                self._play_prev_asd = s.guest_asd
                self._solo_play_silent = 0
                self._solo_silent_run = 0
                self._solo_muted = False
                self._accept(outs, s, "kept_barge_in")
                return
            if self.echo_gate:
                if self._is_bot_echo(s):
                    self._play_prev_asd = s.guest_asd
                    self._silence(outs, s, "silenced_echo")
                    return
                if s.guest_asd is not None and s.guest_asd <= self.thresholds.asd_hard_reject:
                    self._solo_play_silent += 1
                    if self._solo_play_silent > SOLO_FAST_PLAY_ECHO_PACKETS:
                        self._play_prev_asd = s.guest_asd
                        self._silence(outs, s, "silenced_echo")
                        return
            self._play_prev_asd = s.guest_asd
            self._accept(outs, s, "kept_solo_barge")
            return
        self._barge_open = False
        self._barge_dip = 0
        self._play_prev_asd = None
        stale_solo = self._high_asd(s) and not s.voice_fresh
        rejects_here = (
            self._rejects(s)
            and not self._stale_silent_face(s)
            and not self._reject_off_lips(s)
            and not self._lip_sync_confirmed(s)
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
            if self._solo_silent_run >= SOLO_FAST_SILENT_MUTE_PACKETS or self._solo_muted:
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
            self._release_ramp(outs, accepted=False)  # a pause: no barge-in followed
            if self._held and all(h.playing and self._vetoed(h) for h in self._held):
                # Pure rolling echo tail over a silent face: drop at the pause so it neither
                # holds across silence nor blocks lead-in of the guest's next solo word.
                self._drop(outs, "silenced_echo")
            if not self._held:
                self._play_prev_asd = None
            if self._known and self._held and self._gap < PHRASE_GAP_PACKETS:
                # A short pause inside a phrase waits with the held onset (VAD cuts sentences
                # into runs shorter than the audio a voice score needs).
                self._gap += 1
                self._hold(s)
                self._hold_limit(outs)
                return
            if (
                self._confirmed
                and not s.playing
                and self._open is None
                and not self._queue
                and self._known == self.voiceprint_ready
                and self._gap < PHRASE_GAP_PACKETS
            ):
                # Keep a released solo turn open across a short VAD dip (<= 0.32 s) while still
                # returning clean silence (or buffering a word-start lead-in) to the realtime VAD.
                self._gap += 1
                self._buffer_or_silence(outs, s)
                return
            self._end_utterance(outs)
            self._play_prev_asd = None
            self._buffer_or_silence(outs, s)
            return
        if self._lead_in and self._lead_in_onset is None:
            if s.playing:  # Trend's playback started: its echo is no word start
                self._release_lead_in(outs, accepted=False)
            else:
                self._lead_in_onset = s.t
        if self._barge_lead and self._barge_lead_onset is None:
            if (
                s.playing
                and not s.others_talking
                and not self._confirmed
                and not self._barge_open
            ):
                self._barge_lead_onset = s.t
            else:
                self._release_barge_lead(outs, accepted=False)
        if (
            self._confirmed
            and self._gap > 0
            and not s.playing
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
        if s.playing and not self._known:
            # Rule 1 per packet before the voiceprint. A turn the camera opened goes on while the
            # lips are not still (`_open_lips`, owner 2026-12-07, as with a voiceprint); any other
            # packet ends the open utterance first, in order (2026-12-08: ending it on every packet
            # cut the barge-in's last syllable at ASD 0.53-0.69).
            dip = (self._barge_open or self._confirmed) and self._open_lips_dip(s)
            goes_on = (self._barge_open or self._confirmed) and (self._open_lips(s) or dip)
            if not goes_on:
                self._end_utterance(outs)
            if goes_on or self._high_asd(s):
                # Up to `ASD_LAG_PACKETS` (or `BARGE_RAMP_MAX_PACKETS` when strictly rising) heard
                # words right before the lips' first high score over Trend are Light-ASD's ramp-up,
                # kept as with a voiceprint (`_barge_in_passes`).
                self._release_ramp(outs, accepted=True, peak_asd=s.guest_asd)
                self._accept(outs, s, "kept_barge_in")
                self._barge_open = True
                self._barge_dip = 1 if (dip and not self._high_asd(s)) else 0
                self._play_prev_asd = s.guest_asd
            elif not self._paused(s) and not self._is_bot_echo(s):
                self._barge_dip = 0
                self._ramp.append(s)  # no on-time Out: the native input plays its own silence
                limit = (
                    BARGE_RAMP_MAX_PACKETS
                    if len(self._ramp) == BARGE_RAMP_MAX_PACKETS
                    and (
                        self._ramp_is_strictly_rising(list(self._ramp))
                        or self._ramp_has_surge(list(self._ramp))
                    )
                    else ASD_LAG_PACKETS
                )
                while len(self._ramp) > limit:
                    old = self._ramp.popleft()
                    self._play_prev_asd = old.guest_asd
                    self._silence(outs, old, "silenced_echo")
            else:
                self._barge_dip = 0
                self._release_ramp(outs, accepted=False)
                self._play_prev_asd = s.guest_asd
                self._silence(outs, s, "silenced_echo")
            return
        # Trend silent (keep a strictly-rising solo onset ramp across `playing=True -> False`),
        # or the voiceprint judges the turn.
        if self._ramp:
            if not s.playing and not self._confirmed and not self._held and not s.others_talking:
                self._transfer_ramp(outs, s)
            else:
                self._release_ramp(outs, accepted=False)
        self._barge_open = False  # Trend silent, or the voiceprint judges the turn
        if self._confirmed:
            self._decide_released(outs, s)
        else:
            self._decide_onset(outs, s)

    def _buffer_or_silence(self, outs: list[Out], s: Signals) -> None:
        if self._may_lead_in(s):
            self._release_barge_lead(outs, accepted=False)
            self._lead_in.append(s)  # no on-time Out: the native input plays its own silence
            if len(self._lead_in) > LEAD_IN_PACKETS:
                old = self._lead_in.popleft()
                self._send(outs, Out(old.t, bytes(len(old.pcm)), False, "silenced_no_voice"))
            return
        if self._may_barge_lead(s):
            self._release_lead_in(outs, accepted=False)
            self._barge_lead.append(s)  # no on-time Out: the native input plays its own silence
            if len(self._barge_lead) > LEAD_IN_PACKETS:
                old = self._barge_lead.popleft()
                self._send(outs, Out(old.t, bytes(len(old.pcm)), False, "silenced_no_voice"))
            return
        self._release_lead_in(outs, accepted=False)
        self._release_barge_lead(outs, accepted=False)
        self._silence(outs, s, "silenced_no_voice")

    def _may_lead_in(self, s: Signals) -> bool:
        return (
            ((s.vad is not None and s.vad >= self.thresholds.lead_vad) or s.loud_onset)
            and not s.playing
            and not s.others_talking
            and not self._held
            and self._open is None
            and not self._queue
        )

    def _may_barge_lead(self, s: Signals) -> bool:
        return (
            s.barge_lead
            and s.playing
            and s.guest_visible
            and not s.others_talking
            and not self._confirmed
            and not self._barge_open
            and not self._held
            and not self._ramp
            and self._open is None
            and not self._queue
            and not self._is_bot_echo(s)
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

    def _release_barge_lead(
        self, outs: list[Out], *, accepted: bool, max_keep: int = LEAD_IN_PACKETS
    ) -> None:
        """Flush waiting playing pre-roll packets in microphone order, keeping at most `max_keep`
        newest packets as `kept_barge_in` only when a confirmed barge-in immediately follows."""
        lead, self._barge_lead_onset = list(self._barge_lead), None
        self._barge_lead.clear()
        self._barge_lead_budget = LEAD_IN_PACKETS
        keep_from = len(lead) - min(len(lead), max(0, max_keep)) if accepted else len(lead)
        for i, b in enumerate(lead):
            if i >= keep_from:
                out = Out(b.t, b.pcm, True, "kept_barge_in")
            else:
                out = Out(b.t, bytes(len(b.pcm)), False, "silenced_no_voice")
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

    def may_enroll(self, s: Signals, *, lip_sync_running: bool = False) -> bool:
        """True for clear solo guest speech: the only audio the voiceprint may learn from.

        While lip sync is running a packet with a lip-sync score below `sync_accept` may not
        enrol: ASD alone is high when the guest's lips move over somebody else's voice. A packet
        without a score because the phrase is too short for SyncNet's 1.52 s window
        (`sync_short_phrase`) enrols on ASD (owner's picks 2026-12-05: 12 of 19 sessions got a
        voiceprint instead of 7, before this narrowing); a stale or failed read still blocks. The
        voiceprint's own checks (two voices among its chunks, the enrolled voice over a silent
        face) remain.
        """
        if lip_sync_running and (
            (s.guest_sync is None and not s.sync_short_phrase)  # stale or failed: no evidence
            or (s.guest_sync is not None and s.guest_sync < self.thresholds.sync_accept)
        ):
            return False
        return (
            s.speech
            and s.guest_visible
            and not s.others_talking
            and not s.playing
            and not self._is_bot_echo(s)
            and not (self.voiceprint_ready and self._other_voice(s))
            and (s.vad is None or s.vad >= 0.5)
            and s.guest_asd is not None
            and s.guest_asd >= self.thresholds.asd_accept
        )

    def _is_bot_echo(self, s: Signals) -> bool:
        """Strong bot-voiceprint match during playback or its cooldown over non-high guest ASD."""
        return (
            (s.playing or self._after_play > 0)
            and not self._high_asd(s)
            and s.bot_voice is not None
            and s.bot_voice >= self.thresholds.voice_match
            and (s.guest_voice is None or s.bot_voice > s.guest_voice + 0.12)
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

    def contradicts_speaking_guest(self, s: Signals) -> bool:
        """The visible guest speaks solo with confirmed lip sync (SyncNet >= sync_accept) while
        fresh voice scores reject the stored voiceprint: the voiceprint belongs to someone else."""
        return (
            self.voiceprint_ready
            and s.speech
            and s.voice_fresh
            and not s.voice_short
            and not s.voice_played
            and self._lip_sync_confirmed(s)
            and self._other_voice(s)
        )

    def _decide_playing(self, outs: list[Out], s: Signals) -> None:
        """Rule 1 per packet: while Trend plays the camera decides (owner 2026-12-07)."""
        dip = self._confirmed and self._open_lips_dip(s)
        if self._high_asd(s) or (self._confirmed and (self._open_lips(s) or dip)):
            self._barge_dip = 1 if (dip and not self._high_asd(s)) else 0
            self._play_prev_asd = s.guest_asd
            self._accept(outs, s, "kept_barge_in")
        else:
            self._barge_dip = 0
            self._play_prev_asd = s.guest_asd
            self._silence(outs, s, "silenced_echo")

    def _decide_onset(self, outs: list[Out], s: Signals) -> None:
        """The onset is held until the first decisive evidence, at most `HOLD_MAX_PACKETS`.

        Released on a voice match, or on `confirm_packets` packets of high guest ASD with nobody
        else talking. On release, each packet Trend played over leaves only if it passes rule 1
        (`_barge_in_passes`), otherwise as `silenced_echo`. Dropped on a voice reject or on
        `_VETO_PACKETS` consecutive silent-face vetoes. An overlap during the hold sends the held
        audio and the packet to rules 5/6. The wait ends as `_hold_limit` says (`_settle`).
        """
        matches = self._matches(s)
        lip_sync_ok = self._lip_sync_confirmed(s)
        onset_synced = lip_sync_ok or any(self._lip_sync_confirmed(h) for h in self._held)
        stale_synced_solo = (
            onset_synced
            and not s.voice_fresh
            and not s.others_talking
            and self._high_asd(s)
        )
        off_lips = self._reject_off_lips(s) and not lip_sync_ok
        # A reject does not cut words Trend plays over: the camera decides there (2026-12-07).
        rejects = (
            self._rejects(s)
            and not s.playing
            and not self._stale_silent_face(s)
            and not off_lips
            and not lip_sync_ok
            and not stale_synced_solo
            and not self._unreliable_solo_reject(s)
        )
        veto = self._vetoed(s) and not self._soft_voice_override(s)
        if (
            not s.playing
            and s.guest_visible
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
        if not s.playing and not self._held:
            self._play_prev_asd = None
        self._hold(s)
        if self._is_bot_echo(s):
            self._drop(outs, "silenced_echo")
            return
        pending_soft = self._pending_soft_voice(s)
        self._vetoes = self._vetoes if pending_soft else (self._vetoes + 1 if veto else 0)
        self._play_vetoes = self._play_vetoes + 1 if (s.playing and veto) else 0
        # A silent face over the guest's own words may be the ASD lagging (ONSET_ASD_LAG_PACKETS);
        # with another face talking or around Trend's playback it uses the shorter ASD_LAG_PACKETS.
        lag = (
            0
            if s.playing and self._play_vetoes >= _VETO_PACKETS
            else ASD_LAG_PACKETS
            if s.playing or s.others_talking or self._after_play > 0 or any(h.playing for h in self._held)
            else ONSET_ASD_LAG_PACKETS
        )
        if s.playing and self._play_vetoes >= _VETO_PACKETS:
            # Keep a rolling ASD_LAG_PACKETS (160 ms) tail (or BARGE_RAMP_MAX_PACKETS = 240 ms when
            # ASD is strictly rising across 3 packets) of silent-face playing packets so a guest
            # jumping in mid-echo does not lose their first syllable; older packets leave at once.
            keep = (
                BARGE_RAMP_MAX_PACKETS
                if len(self._held) >= BARGE_RAMP_MAX_PACKETS
                and self._ramp_is_strictly_rising(list(self._held))
                else ASD_LAG_PACKETS
            )
            while len(self._held) > keep:
                old = self._held.popleft()
                if old.playing and old.speech:
                    self._play_prev_asd = old.guest_asd
                why = (
                    "silenced_no_voice"
                    if not old.speech
                    else "silenced_echo"
                    if old.playing
                    else "silenced_guest_silent"
                )
                self._silence(outs, old, why)
            self._vetoes = len(self._held)
            self._play_vetoes = sum(
                1 for h in self._held if h.playing and h.speech and self._vetoed(h)
            )
        elif self._vetoes >= _VETO_PACKETS + lag:
            self._drop(outs, "silenced_echo" if s.playing else "silenced_guest_silent")
        elif matches and not veto:
            if s.playing:
                self._release(outs, "kept_barge_in")
            else:
                self._release(outs, "kept_voice" if s.guest_visible else "kept_voice_hidden")
        elif rejects:
            self._drop(outs, "silenced_echo" if s.playing else "silenced_other_voice")
        elif off_lips:  # waits for a score over the guest's own words, at most to the hold limit
            self._hold_limit(outs)
        elif (
            (s.playing and self._high_asd(s) and not s.others_talking)
            or self._confirmations() >= self.thresholds.confirm_packets
        ):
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
        self._play_prev_asd = None
        if self._is_bot_echo(s):
            self._silence(outs, s, "silenced_echo")
            self._end_state()
            return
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
            if self._silent_face >= _SILENT_FACE_END_PACKETS:
                self._end_state()  # the guest's turn is over: the next speech is a new onset
            return
        self._silent_face = 0
        stale_solo = not s.others_talking and self._high_asd(s) and not s.voice_fresh
        rejects_here = (
            self._rejects(s)
            and not self._stale_silent_face(s)
            and not self._reject_off_lips(s)
            and not self._lip_sync_confirmed(s)
            and not stale_solo
            and not self._unreliable_solo_reject(s)
        )
        if s.others_talking and (self._high_asd(s) or self._overlap_lips_tse(s)):
            self._overlap(outs, s)
        elif rejects_here and s.voice_fresh and self._high_asd(s) and self.tse_ready:
            self._overlap(outs, s)
        elif rejects_here:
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
        held = [*self._held, s]
        self._held.clear()
        self._confirmed = True
        self._vetoes = 0
        self._play_vetoes = 0
        for i, h in enumerate(held):
            prev_asd = (
                self._play_prev_asd
                if i == 0
                else (held[i - 1].guest_asd if held[i - 1].speech else None)
            )
            if h.playing and not self._barge_in_passes(h, held[i + 1 :], prev_asd=prev_asd):
                self._silence(outs, h, "silenced_echo")
            else:
                self._overlap(outs, h)
        last = held[-1] if held else None
        self._play_prev_asd = (
            last.guest_asd if last is not None and last.playing and last.speech else None
        )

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
            and not s.playing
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
            and not s.playing
            and not s.others_talking
            and s.voice_fresh
            and s.voice_short
            and s.guest_voice is not None
            and s.guest_voice >= self.thresholds.voice_solo_match
            and s.guest_asd is not None
            and s.guest_asd > self.thresholds.asd_hard_reject
        )

    def _lagged_veto(self, s: Signals, after: list[Signals]) -> bool:
        """`_vetoed`, allowing for the ASD lag at an onset: a packet Trend did not play over is no
        veto when one of the next `ONSET_ASD_LAG_PACKETS` packets (`after`, in order) shows moving
        lips."""
        if not self._vetoed(s):
            return False
        if s.playing:
            return True  # echo safety: Trend's playback keeps the packet's own ASD
        th = self.thresholds
        return not any(
            x.guest_asd is not None and x.guest_asd > th.asd_reject
            for x in after[:ONSET_ASD_LAG_PACKETS]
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
        if not s.guest_visible or s.guest_asd is not None or s.playing:
            return False
        th = self.thresholds
        scored = next((x.guest_asd for x in after if x.speech and x.guest_asd is not None), None)
        if scored is None or scored > th.asd_reject:
            return False
        return not any(
            x.guest_asd is not None and x.guest_asd > th.asd_reject
            for x in after[:ONSET_ASD_LAG_PACKETS]
        )

    def _overlap(self, outs: list[Out], s: Signals) -> None:
        self._release_lead_in(outs, accepted=False)  # a word start is not separated
        self._release_barge_lead(outs, accepted=False)  # a barge-in pre-roll is not separated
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
        if len(self._open.signals) >= TSE_HOP_PACKETS:
            self._close_stretch()

    def _close_stretch(self) -> None:
        stretch = self._open
        if stretch is None:
            return
        self._open = None
        stretch.request_id = self._next_request_id
        self._next_request_id += 1
        # Its request leaves from `take_tse_requests`, one at a time. Only the lip-conditioned
        # separator reads the look-ahead: once TSE enrolment exists (unless `av_after_enrol`),
        # MossFormer2 serves at once with 0 look-ahead (~250 ms vs ~630 ms for AV + look-ahead);
        # before enrolment AV-MossFormer2 serves stretches with usable lips.
        lips = (not self.tse_ready or self.av_after_enrol) and any(
            s.lips for s in stretch.signals
        )
        stretch.lookahead = stretch.wait = LOOKAHEAD_PACKETS if lips else 0

    def _give_up_waiting(self, outs: list[Out]) -> None:
        """Too much waits behind an unanswered request: it counts as failed; its answer is stale.

        Held onset packets wait too: counted only once their onset settled (up to all of them in
        one step), the give-up came late and a release overflowed the native input (Task 6 review
        I1, 2026-12-04: 12 + 15 + 7 packets). Counted from their first step, what waits grows by
        one per step, so a release stays within `TSE_HOP_PACKETS + TSE_MAX_WAIT_PACKETS`."""
        head = self._queue[0] if self._queue else None
        if not isinstance(head, _Stretch) or head.request_id is None or head.outs is not None:
            return
        waiting = len(self._held) + sum(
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
        an unknown score counting as no moving lips. A packet Trend played over keeps its own."""
        scores = scores[: 1 if s.playing else 1 + ASD_LAG_PACKETS]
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
            if (
                s.voice_fresh
                and not s.others_talking
                and not s.playing
                and not self._vetoed(s)
            )
            else self.thresholds.voice_match
        )
        return self._known and s.guest_voice is not None and s.guest_voice >= threshold

    def _stale_silent_face(self, s: Signals) -> bool:
        """The voice score is from before this speech run, taken over the guest's silent face:
        a reject there judged somebody else, not this run (`Signals.voice_silent_face`)."""
        return not s.voice_fresh and s.voice_silent_face

    def _lip_sync_confirmed(self, s: Signals) -> bool:
        """Solo speech positively confirmed by SyncNet over moving guest lips: a borderline or
        stale voice reject must not cut it or stall it in TSE."""
        return (
            not s.playing
            and not s.others_talking
            and s.guest_visible
            and self._high_asd(s)
            and s.guest_sync is not None
            and s.guest_sync >= self.thresholds.sync_accept
        )

    def _unreliable_solo_reject(self, s: Signals) -> bool:
        """Short-window (< 1 s) or playback-contaminated voice scores are too noisy to reject
        or launch TSE when the visible guest speaks solo over moving lips."""
        return (
            (s.voice_short or s.voice_played)
            and not s.playing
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
        counts as a reject (`_lips_moved`) and the onset is dropped (2026-12-07). Narrow: Trend
        silent, nobody else talking, the guest visible; a reject heard over moving lips still drops
        (a companion over the guest's lips)."""
        return (
            self._rejects(s)
            and s.voice_lips is not None
            and s.voice_lips < VOICE_LIPS_MIN
            and not s.playing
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
        """Sustained solo moving lips (`>= 4` non-pause packets, none while Trend plays):
        either `>= 3` at/above `asd_lips` with peak `>= asd_sustained_peak`, OR `>= 2` strong
        packets `>= asd_sustained_peak` with every active packet above `asd_reject`
        (live gate-101715-55 @67..73: 0.444 -> 0.446 -> 0.628 -> 0.695)."""
        if any(h.playing for h, _ in speech):
            return False
        active = [h for h, _ in speech if not self._paused(h)]
        if len(active) < SUSTAINED_LIPS_MIN_PACKETS:
            return False
        moving = [
            h.guest_asd
            for h in active
            if h.guest_asd is not None and h.guest_asd >= self.thresholds.asd_lips
        ]
        if (
            len(moving) >= SUSTAINED_LIPS_MOVING_PACKETS
            and max(moving) >= self.thresholds.asd_sustained_peak
        ):
            return True
        strong = [
            h.guest_asd
            for h in active
            if h.guest_asd is not None and h.guest_asd >= self.thresholds.asd_sustained_peak
        ]
        return len(strong) >= 2 and all(
            h.guest_asd is not None and h.guest_asd > self.thresholds.asd_reject for h in active
        )

    def _lips_moved(self) -> bool:
        """The undecided onset may leave: one held packet had high guest ASD (or sustained solo
        moving lips), and none had a silent guest face, a voice reject or another face talking."""
        held = list(self._held)
        speech = [(h, held[i + 1 :]) for i, h in enumerate(held) if h.speech]
        synced = any(self._lip_sync_confirmed(h) for h, _ in speech)
        return (
            any(self._high_asd(h) for h, _ in speech) or self._sustained_moving_lips(speech)
        ) and not any(
            (not h.playing and self._lagged_veto(h, after))
            or (
                self._rejects(h)
                and not h.playing
                and not self._stale_silent_face(h)
                and not self._lip_sync_confirmed(h)
                and not (synced and not h.voice_fresh and not h.others_talking and self._high_asd(h))
                and not (synced and self._reject_off_lips(h))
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
        """A held packet the onset can be decided on: speech with a guest ASD value (excluding
        leading silent-face echo packets kept only as the barge-in ramp tail)."""
        return h.speech and h.guest_asd is not None and not (h.playing and self._vetoed(h))

    def _rising_asd_wait(self, s: Signals) -> bool:
        """The latest held packet already has strong moving lips (`>= asd_sustained_peak`, 0.60,
        still below `asd_accept` 0.70) under heard words, with nobody else talking and no bot echo:
        wait up to `RISING_ASD_WAIT_PACKETS` (160 ms) past `HOLD_MAX_PACKETS` for `asd_accept`
        instead of dropping the whole onset 80 ms early (live gate-083305-6 @626..633)."""
        return (
            s.speech
            and not self._paused(s)
            and not s.others_talking
            and not self._is_bot_echo(s)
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
            last.playing
            or not last.speech
            or self._paused(last)
            or last.others_talking
            or self._is_bot_echo(last)
            or self._high_asd(last)
            or last.guest_asd is None
            or last.guest_asd <= self.thresholds.asd_reject
        ):
            return False
        return any(
            h.speech
            and not h.playing
            and not self._paused(h)
            and not h.others_talking
            and h.guest_asd is not None
            and h.guest_asd >= SOLO_RISING_ASD_WAIT_MIN
            for h in list(self._held)[-2:]
        )

    def _barge_ramp_triple_ok(
        self,
        a: float | None,
        b: float | None,
        c: float | None,
        *,
        allow_active_lips: bool = False,
    ) -> bool:
        if a is None or b is None or c is None:
            return False
        return (
            (b >= a + BARGE_RAMP_MIN_STEP and c >= b + BARGE_RAMP_MIN_STEP)
            or (
                allow_active_lips
                and a > self.thresholds.asd_reject
                and b >= self.thresholds.asd_lips
                and c >= self.thresholds.asd_lips
            )
            or (
                a >= BARGE_RAMP_WOBBLE_MIN_ASD
                and b >= a - BARGE_RAMP_WOBBLE_DIP
                and c >= a + BARGE_RAMP_MIN_STEP
            )
        )

    def _ramp_is_strictly_rising(self, seq: Sequence[Signals]) -> bool:
        """True when the newest 3 packets form a valid rising barge-in ramp."""
        if len(seq) < BARGE_RAMP_MAX_PACKETS:
            return False
        return self._barge_ramp_triple_ok(
            seq[-3].guest_asd, seq[-2].guest_asd, seq[-1].guest_asd
        )

    def _barge_surge_ok(self, b: float | None, c: float | None) -> bool:
        return (
            b is not None
            and b <= self.thresholds.asd_reject
            and c is not None
            and c >= BARGE_SURGE_MID_ASD
            and c >= b + BARGE_SURGE_MIN_JUMP
        )

    def _ramp_has_surge(self, seq: Sequence[Signals]) -> bool:
        """True when the 3rd packet of a 3-packet playing ramp surges from a silent-face score
        above `BARGE_SURGE_MID_ASD`, allowing a tentative 240 ms hold that releases packet 0 only
        if the next packet hits `BARGE_SURGE_PEAK_ASD`."""
        if len(seq) < BARGE_RAMP_MAX_PACKETS:
            return False
        return not self._is_bot_echo(seq[-3]) and self._barge_surge_ok(
            seq[-2].guest_asd, seq[-1].guest_asd
        )

    def _hold_limit(self, outs: list[Out]) -> None:
        """`HOLD_MAX_PACKETS` count from the first held packet with evidence; before any, the onset
        waits as the old core did (controller ruling 2026-11-16: no case worse than before), the
        oldest packet beyond `HOLD_WAIT_MAX_PACKETS` leaving as silence."""
        first = next((i for i, h in enumerate(self._held) if self._evidence(h)), None)
        if first is None:
            if len(self._held) > HOLD_WAIT_MAX_PACKETS:
                old = self._held.popleft()
                self._play_prev_asd = old.guest_asd if old.playing and old.speech else None
                self._silence(outs, old, "silenced_hold_limit")
        elif len(self._held) - first > HOLD_MAX_PACKETS:
            if (
                self._reject_off_lips(self._held[-1])
                and len(self._held) - first <= HOLD_MAX_PACKETS + OFF_LIPS_WAIT_PACKETS
            ):
                return  # a reject of the sound before the words: the next score is near
            if (
                any(self._pending_soft_voice(h) for h in list(self._held)[-2:])
                and len(self._held) - first <= HOLD_MAX_PACKETS + SOFT_VOICE_WAIT_PACKETS
            ):
                return  # short-window solo match over oblique face: wait one embed stride for voice_match
            if (
                (self._rising_asd_wait(self._held[-1]) or self._solo_rising_asd_wait())
                and len(self._held) - first <= HOLD_MAX_PACKETS + RISING_ASD_WAIT_PACKETS
            ):
                return  # lips already rising strongly under heard words: wait up to 160 ms for >= 0.70
            self._settle(outs, "kept_hold_limit")

    def _barge_in_passes(
        self,
        h: Signals,
        after: Sequence[Signals] = (),
        prev_asd: float | None = None,
        *,
        prev_accepted: bool = False,
    ) -> bool:
        """Rule 1 for a held packet Trend played over: high guest ASD, up to `ASD_LAG_PACKETS`
        (160 ms) of heard words right before a `playing=True` high-ASD packet (or a 3rd packet
        part of a rising ramp into high ASD), or up to `BARGE_RAMP_MAX_PACKETS` of rising solo
        onset (`>= asd_play_ramp`) directly into a `playing=False` high-ASD packet across playback end."""
        if self._high_asd(h):
            return True
        if self._paused(h) or not after:
            return False
        future = [x for x in after if x.speech]
        if any(x.playing and self._high_asd(x) for x in future[:ASD_LAG_PACKETS]):
            return True
        if (
            len(future) >= BARGE_RAMP_MAX_PACKETS
            and future[2].playing
            and self._high_asd(future[2])
            and future[0].playing
            and not self._paused(future[0])
            and future[1].playing
            and not self._paused(future[1])
            and (
                self._barge_ramp_triple_ok(
                    h.guest_asd, future[0].guest_asd, future[1].guest_asd, allow_active_lips=True
                )
                or (
                    not self._is_bot_echo(h)
                    and self._barge_surge_ok(future[0].guest_asd, future[1].guest_asd)
                    and future[2].guest_asd is not None
                    and future[2].guest_asd >= BARGE_SURGE_PEAK_ASD
                )
            )
        ):
            return True
        if (
            h.guest_asd is not None
            and h.guest_asd >= BARGE_ACTIVE_RAMP_MIN_ASD
            and not self._is_bot_echo(h)
        ):
            for k in range(
                BARGE_RAMP_MAX_PACKETS, min(len(future), BARGE_ACTIVE_RAMP_MAX_PACKETS)
            ):
                target = future[k]
                if not target.playing or not self._high_asd(target):
                    continue
                bridge = future[:k]
                if (
                    all(
                        x.playing
                        and not self._paused(x)
                        and not self._is_bot_echo(x)
                        and x.guest_asd is not None
                        and x.guest_asd >= BARGE_ACTIVE_RAMP_MIN_ASD
                        for x in bridge
                    )
                    and sum(
                        1
                        for x in bridge
                        if x.guest_asd is not None and x.guest_asd >= self.thresholds.asd_lips
                    )
                    >= 2
                    and (
                        h.guest_asd >= self.thresholds.asd_sustained_peak
                        or max(x.guest_asd for x in bridge if x.guest_asd is not None)
                        >= h.guest_asd + BARGE_RAMP_MIN_STEP
                    )
                ):
                    return True
        return self._play_end_ramp_passes(
            h, after[:BARGE_RAMP_MAX_PACKETS], prev_asd, prev_accepted=prev_accepted
        )

    def _play_end_ramp_passes(
        self,
        h: Signals,
        after: Sequence[Signals],
        prev_asd: float | None,
        *,
        prev_accepted: bool = False,
    ) -> bool:
        """Solo ASD ramp across `playing=True -> False` into high guest ASD, tolerating at most
        one Light-ASD quantization jitter pair (`<= PLAY_END_RAMP_JITTER`) while `playing=True`."""
        if (
            self._is_bot_echo(h)
            or h.others_talking
            or h.guest_asd is None
            or h.guest_asd < self.thresholds.asd_play_ramp
        ):
            return False
        jitter_used = False
        peak = h.guest_asd
        if prev_asd is not None:
            if prev_accepted and h.guest_asd <= prev_asd:
                if h.guest_asd < prev_asd - PLAY_END_RAMP_JITTER:
                    return False
                jitter_used = True
                peak = prev_asd
            elif h.guest_asd <= prev_asd:
                return False
        cur = h.guest_asd
        for x in after:
            if (
                not x.speech
                or self._paused(x)
                or self._is_bot_echo(x)
                or x.others_talking
                or x.guest_asd is None
            ):
                return False
            if x.guest_asd > peak:
                cur = peak = x.guest_asd
            elif (
                not jitter_used
                and x.playing
                and x.guest_asd >= cur - PLAY_END_RAMP_JITTER
            ):
                jitter_used = True
                cur = x.guest_asd
            else:
                return False
            if not x.playing and self._high_asd(x):
                return True
        return False

    def _open_lips(self, h: Signals) -> bool:
        """An utterance the camera opened (high ASD) goes on over Trend while the guest's lips are
        not still (`asd_lips`) under heard words (owner 2026-12-07: open fast, keep it whole). The
        breath after the words (VAD under 0.5) and Trend's echo tail (ASD 0.30-0.38) stay out."""
        return (
            h.guest_asd is not None
            and h.guest_asd >= self.thresholds.asd_lips
            and not self._paused(h)
        )

    def _open_lips_dip(self, h: Signals) -> bool:
        """Single-packet active-speech hysteresis dip in `[asd_play_ramp, asd_lips)` (0.45-0.49)
        on an already-open barge-in whose previous packet had `>= asd_lips` (live gate-083305-6 @544)."""
        return (
            self._barge_dip == 0
            and self._play_prev_asd is not None
            and self._play_prev_asd >= self.thresholds.asd_lips
            and not self._is_bot_echo(h)
            and h.vad is not None
            and h.vad >= _PAUSE_VAD
            and h.guest_asd is not None
            and self.thresholds.asd_play_ramp <= h.guest_asd < self.thresholds.asd_lips
        )

    def _paused(self, s: Signals) -> bool:
        """The VAD hears (almost) nothing: the pause after the words."""
        return s.vad is not None and s.vad < _PAUSE_VAD and not s.barge_onset

    def _release(self, outs: list[Out], reason: str) -> None:
        """The held onset leaves from its first word. A held packet that fails the per-packet
        checks leaves as silence: a pause, a packet Trend played over that fails rule 1
        (`_barge_in_passes`), a silent guest face, or a companion over a guest face without high
        ASD or a voice match (rule 6). A fresh voice match vouches for the unscored packets its
        window heard (from `voice_from` to the match): they leave (re-review I-A, 2026-12-05); older
        ones, and those under a match carried from before this speech run, leave only as
        `_unscored_alone` allows (second re-review M1)."""
        held = list(self._held)
        heard = [
            (m.voice_from, m.t)
            for m in held
            if m.speech and m.voice_fresh and m.voice_from is not None and self._matches(m)
        ]
        prev_play_accepted = False
        speech_before_high = next(
            (idx for idx, h in enumerate(x for x in held if x.speech) if self._high_asd(h)),
            LEAD_IN_PACKETS,
        )
        self._barge_lead_budget = max(0, LEAD_IN_PACKETS - speech_before_high)
        try:
            for i, h in enumerate(held):
                if not h.speech:  # a pause held inside the phrase
                    prev_play_accepted = False
                    self._silence(outs, h, "silenced_no_voice")
                elif h.playing:
                    prev_asd = (
                        self._play_prev_asd
                        if i == 0
                        else (held[i - 1].guest_asd if held[i - 1].speech else None)
                    )
                    passed = self._barge_in_passes(
                        h, held[i + 1 :], prev_asd=prev_asd, prev_accepted=prev_play_accepted
                    )
                    prev_play_accepted = passed
                    if passed:
                        self._accept(outs, h, reason)
                    else:
                        self._silence(outs, h, "silenced_echo")
                elif h.others_talking and not (self._high_asd(h) or self._matches(h)):
                    prev_play_accepted = False
                    self._silence(outs, h, "silenced_overlap")
                elif self._lagged_veto(h, held[i + 1 :]) and not (
                    self._soft_voice_override(h)
                    or (
                        _heard(h, heard)
                        and not h.playing
                        and not h.others_talking
                        and (h.guest_asd is None or h.guest_asd > self.thresholds.asd_hard_reject)
                    )
                ):
                    prev_play_accepted = False
                    self._silence(outs, h, "silenced_guest_silent")
                elif not _heard(h, heard) and self._unscored_alone(h, held[i + 1 :]):
                    prev_play_accepted = False
                    self._silence(outs, h, "silenced_unscored")
                else:
                    prev_play_accepted = False
                    self._accept(outs, h, reason)
        finally:
            self._barge_lead_budget = LEAD_IN_PACKETS
        last = held[-1] if held else None
        self._play_prev_asd = (
            last.guest_asd if last is not None and last.playing and last.speech else None
        )
        self._held.clear()
        self._confirmed = True
        self._vetoes = 0
        self._play_vetoes = 0
        self._silent_face = 0

    def _drop(self, outs: list[Out], reason: str) -> None:
        held_list = list(self._held)
        for held in held_list:
            why = reason if held.speech else "silenced_no_voice"
            if held.playing and held.speech:
                why = "silenced_echo"  # Trend played over it: the log names it as echo
            self._silence(outs, held, why)
        last = held_list[-1] if held_list else None
        self._play_prev_asd = (
            last.guest_asd if last is not None and last.playing and last.speech else None
        )
        self._held.clear()
        self._vetoes = 0
        self._play_vetoes = 0
        self._gap = 0

    def _end_utterance(self, outs: list[Out]) -> None:
        if self._held:
            self._settle(outs, "kept_phrase_end")
        self._end_state()

    def _end_state(self) -> None:
        self._confirmed = False
        self._vetoes = 0
        self._play_vetoes = 0
        self._gap = 0
        self._silent_face = 0
        self._barge_open = False
        self._barge_dip = 0

    def _release_ramp(
        self, outs: list[Out], *, accepted: bool, peak_asd: float | None = None
    ) -> None:
        """The waiting ASD ramp (`_ramp`) leaves in order, as the barge-in's first words or as
        Trend's echo."""
        if (
            accepted
            and len(self._ramp) == BARGE_RAMP_MAX_PACKETS
            and not self._ramp_is_strictly_rising(list(self._ramp))
            and (peak_asd is None or peak_asd < BARGE_SURGE_PEAK_ASD)
        ):
            old = self._ramp.popleft()
            self._play_prev_asd = old.guest_asd
            self._barge_lead_budget = 0
            self._silence(outs, old, "silenced_echo")
        self._barge_lead_budget = max(0, LEAD_IN_PACKETS - len(self._ramp)) if accepted else 0
        try:
            while self._ramp:
                h = self._ramp.popleft()
                self._play_prev_asd = h.guest_asd
                if accepted:
                    self._accept(outs, h, "kept_barge_in")
                else:
                    self._silence(outs, h, "silenced_echo")
        finally:
            self._barge_lead_budget = LEAD_IN_PACKETS

    def _transfer_ramp(self, outs: list[Out], s: Signals) -> None:
        """Move up to `ASD_LAG_PACKETS` strictly-rising playback-end ramp packets into `_held`
        when the guest begins speaking solo right across `playing=True -> False`."""
        ramp = list(self._ramp)
        self._ramp.clear()
        can_follow = (
            not self._paused(s) and not self._is_bot_echo(s) and s.guest_asd is not None
        )
        keep_from = len(ramp)
        if can_follow:
            for start in range(len(ramp)):
                prev_start = self._play_prev_asd if start == 0 else ramp[start - 1].guest_asd
                cur: float | None = None
                peak: float | None = None
                jitter_used = False
                ok = True
                for j, r in enumerate(ramp[start:]):
                    if (
                        self._paused(r)
                        or self._is_bot_echo(r)
                        or r.others_talking
                        or r.guest_asd is None
                        or r.guest_asd < self.thresholds.asd_play_ramp
                    ):
                        ok = False
                        break
                    if j == 0:
                        if prev_start is not None and r.guest_asd <= prev_start:
                            ok = False
                            break
                        cur = peak = r.guest_asd
                    elif peak is not None and r.guest_asd > peak:
                        cur = peak = r.guest_asd
                    elif (
                        not jitter_used
                        and cur is not None
                        and r.guest_asd >= cur - PLAY_END_RAMP_JITTER
                    ):
                        jitter_used = True
                        cur = r.guest_asd
                    else:
                        ok = False
                        break
                if ok and peak is not None and s.guest_asd is not None and s.guest_asd > peak:
                    keep_from = start
                    break
        for old in ramp[:keep_from]:
            self._play_prev_asd = old.guest_asd
            self._silence(outs, old, "silenced_echo")
        for r in ramp[keep_from:]:
            self._hold(r)

    def _tail(self, s: Signals) -> bool:
        """A silent-face packet of a released turn that still leaves: right after kept audio
        (no break since), at most `TAIL_PACKETS`, the VAD still hearing words, nobody else talking
        and no voice reject (2026-12-08)."""
        return (
            self._kept_last
            and self._silent_face < TAIL_PACKETS
            and s.vad is not None
            and not self._paused(s)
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
        if self._barge_lead and out.t == self._barge_lead_onset:
            self._release_barge_lead(
                outs,
                accepted=out.accepted and (out.reason == "kept_barge_in" or s.playing),
                max_keep=self._barge_lead_budget,
            )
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
            # On-time silence is not sent while the native input still has audio queued; it still
            # comes back for the decision log (2026-12-08: a turn's silenced tail was invisible).
            out = replace(out, forward=False)
        if out.forward:
            self._debt += 1
        outs.append(out)


def _heard(s: Signals, windows: list[tuple[float, float]]) -> bool:
    """The packet lies in one of the (from, to) windows a fresh voice match heard."""
    return any(start - 1e-6 <= s.t <= end for start, end in windows)
