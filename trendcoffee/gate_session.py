"""Drives the kiosk voice gate for one phiên phục vụ from the existing perception adapters.

Per 80 ms microphone packet it builds the gate's `Signals` (VAD, the guest's pinned ASD, guest
visible, other faces talking, Trend playing, guest and Trend voice scores), steps `VoiceGate`,
enrols the guest's voiceprint and TSE enrolment from clear solo guest speech, answers every TSE
request (AV-MossFormer2 on the guest's lip crops, with the TSE enrolment once it exists; once
enrolled the voiceprint separator takes what AV cannot; in a worker thread; the gate's failure
path on an error or timeout) and hands each `Out` to `on_pcm` in microphone order. Each
decided speech packet becomes one numbers-only decision record. Face crops stay in memory.

Runs in the Fusion worker (perception environment). numpy and `audio.*` are imported lazily so
modules that only name this one still import without them. See
docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import math
import os
import statistics
import sys
import time
from array import array
from collections import Counter, deque
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .gate_console import GateConsole
from .gate_fade import EdgeFader
from .voice_gate import (
    PACKET_BYTES,
    PHRASE_GAP_PACKETS,
    TSE_HOP_PACKETS,
    Out,
    Signals,
    Thresholds,
    TseRequest,
    VoiceGate,
)

if TYPE_CHECKING:
    from audio.domain.lips import LipCrops

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
PLAYBACK_TAIL_S = 0.15  # + SPEAKER_STOP_DELAY (0.15 s) = 0.30 s tail with AEC/DFN3 + BotVoiceprint
ASD_WAIT_S = 0.12  # one bounded chance for the guest's ASD window to cover a speech packet
EMBED_WINDOW_S = 1.0  # voice scores use TitaNet on the newest second of the utterance
EMBED_EVERY_PACKETS = 4  # ≈0.32 s between voice-score embeddings
MIN_SCORE_PACKETS = 12  # speech a phrase needs before its first score (shorter ones mislead)
CONTRADICTION_PACKETS = 12  # enrolled-voice packets over a silent guest face that reset it
TSE_CONTEXT_S = 1.5  # earlier raw audio before an overlapped stretch, unless the separator says
# The core gives an AV request up once TSE_MAX_WAIT_PACKETS wait behind it, (18 - 6 look-ahead)
# packets ≈ 0.96 s after it left: a later answer is stale. AV calls took ≈0.41 s offline but 673-795 ms
# live with Visual at 30 fps (2026-12-05); the owner accepts that latency for AV's benefit, so 0.9 s
# (ruling R11 set 0.8 s on 2026-12-04; 1.2 s before). MossFormer2 ≈0.2-0.3 s.
TSE_TIMEOUT_S = 0.9
# Clock check (ruling R5): the bridge anchors its sample clock on the wall clock, so span.end -
# time.time() stays within ≈20 ms in a healthy session (2026-12-03 bursts: +171..230 ms, and the
# bridge restarts beyond 0.25 s). A running median beyond this turns AV off for the session.
CLOCK_LIMIT_S = 0.08  # two video frames
CLOCK_PACKETS = 25  # packets in the median (2 s); judged once that many arrived
LIPS_RECENT_S = 1.0  # `Signals.lips`: crops of the newest second of audio
CROPS_MIN_COVERAGE = 0.9  # share of 40 ms bins with a crop that makes a span usable
VOICEPRINT_S = 1.5  # enrolled audio that makes the guest voiceprint usable
ENROL_S = 3.0  # enrolled audio that makes the TSE enrolment (and ends enrolment)
MOUTH_ACTIVE = 0.5  # another face's mouth activity that counts as talking
LOG_KEEP = 30  # decision logs kept (one per phiên phục vụ)
HISTORY_PACKETS = 64  # raw microphone audio kept for TSE context (≈5 s)
CAPTURE_ENV = "TREND_VOICE_GATE_CAPTURE"
CAPTURE_MAX_SESSIONS = 12  # sessions one worker process records; also the capture files kept
NEAR_FACE_M = 0.8  # media readiness: a live face within this distance
# Another live face within this distance holds strict multi-face gating instead of `solo_fast`
# pass-through, while ignoring distant seated guests in the background (> 1.5 m).
OTHER_NEAR_M = 1.5
SYNC_WINDOW_S = 1.52  # the lip-sync window Vision scores (19 packets)
SYNC_FRESH_S = 0.6  # a lip-sync result may end this long before the packet it is used for
SYNC_MIN_SPEECH = 0.7  # speech share of its window below which a confidence is not a score
ONSET_PRE_PACKETS = 4  # non-speech packets traced before the first speech packet of a run
ONSET_SPEECH_DBFS = -38.0  # speech level on the kiosk C920 (room -44..-53 dBFS, speech -18..-30)
# Strictly above the measured kiosk room-noise floor (max -35.3 dBFS across 151 pre-onset
# silence packets): loud unvoiced Vietnamese word starts Silero scores < lead_vad (0.03).
LOUD_ONSET_DBFS = -34.0
# Strictly above measured AEC speaker echo (-33..-42 dBFS in gate-112320-72 / gate-112735-75):
# passive 160 ms pre-roll catches double-talk word starts whose Silero VAD drops to 0.001
# under AEC+DFN3 (live 11:29:30.059: -28.2 dBFS, 11:23:41.017: -26.4 dBFS).
BARGE_LEAD_DBFS = -30.0
ONSET_NEAR_DB = 10.0  # a pre-onset packet this close to the onset's level sounds like the word
# Split-role VAD thresholds (2026-12-08): exclude quiet Silero hangover tails from TitaNet's 1 s
# window (`_voice_scores`), and keep audible mid-turn syllables when Silero dips below 0.5 while
# the guest's lips are moving (`turn_open`).
HANGOVER_VAD_MAX = 0.5
HANGOVER_SILENCE_DBFS = -50.0
ENROL_MIN_DBFS = HANGOVER_SILENCE_DBFS  # keep RNNoise-muted silence out of enrolment and TitaNet
OPEN_TURN_VAD_MIN = 0.15
# Loud double-talk barge-in syllables (rms >= LOUD_ONSET_DBFS, guest_asd >= asd_accept)
# whose Silero VAD dips below lead_vad under AEC/DFN3 (live gate-090838-18 09:09:36.173:
# vad=0.026, rms=-24.6 dBFS, asd>=0.86).
BARGE_LOUD_VAD_MIN = 0.01


@dataclass
class _Pending:
    """A stepped packet whose `Out` has not been handed to `on_pcm` yet."""

    signals: Signals
    arrival: float  # time.monotonic() in push_audio
    vad: float
    owner: int | None
    sync_raw: float | None = None  # Vision's newest lip-sync confidence, unfiltered
    rms_dbfs: float | None = None  # the packet's level as it arrived
    onset: dict | None = None  # first speech packet of a run: the packets just before it
    coverage: float | None = None  # crops over the newest LIPS_RECENT_S (None: AV off)
    av_skip: str | None = None  # why AV did not serve the TSE request of this packet


class GateSession:
    """One guest's voice gate. All methods run on the event loop; none of them blocks."""

    _captured_sessions = 0  # per worker process: capture stops after CAPTURE_MAX_SESSIONS
    _capture_limit_noted = False

    def __init__(
        self,
        *,
        owner: int | None,
        bridge: Any,
        faces: Any,
        vad: Any,
        embedder: Any,
        separator: Any,
        on_pcm: Callable[[bytes, bool, str], Awaitable[None]],
        on_decision: Callable[[dict], None],
        log_dir: Path | None,
        monitor: Any = None,
        tse_pool: Any = None,
        av_separator: Any = None,
        crops: LipCrops | None = None,
        min_speech_dbfs: float | None = ENROL_MIN_DBFS,
        av_after_enrol: bool = False,
        solo_fast: bool = False,
        echo_gate: bool = True,
        thresholds: Thresholds | None = None,
        min_score_packets: int = MIN_SCORE_PACKETS,
        embed_every_packets: int = EMBED_EVERY_PACKETS,
        bot_voiceprint: Callable[[], Any] | None = None,
    ) -> None:
        self.owner = owner
        self.bridge = bridge
        self.faces = faces
        self.vad = vad
        self.embedder = embedder
        self.separator = separator
        self._min_speech_dbfs = min_speech_dbfs
        self._min_score_packets = min_score_packets
        self._embed_every_packets = embed_every_packets
        self._bot_voiceprint = bot_voiceprint
        # The lip-conditioned separator (AV-MossFormer2) and the guest's face crops (memory only,
        # never logged, written or captured). `av_off` says why AV does not serve (None: it may).
        self.av_separator = av_separator
        self.crops = crops
        self.av_off: str | None = (
            "not_loaded" if av_separator is None else "no_crops" if crops is None else None
        )
        self._clock: deque[float] = deque(maxlen=CLOCK_PACKETS)
        self.clock_max_s = 0.0  # the largest |span.end - time.time()| this guest
        self._crops_from: tuple[int, float] | None = None  # bridge crop counter at start
        self.on_pcm = on_pcm
        self.on_decision = on_decision
        self.log_dir = log_dir
        self.echo_gate = echo_gate
        self.gate = (
            VoiceGate(
                thresholds=thresholds,
                av_after_enrol=av_after_enrol,
                solo_fast=solo_fast,
                echo_gate=echo_gate,
            )
            if thresholds is not None
            else VoiceGate(
                av_after_enrol=av_after_enrol, solo_fast=solo_fast, echo_gate=echo_gate
            )
        )
        self.dropped = 0  # silent packets dropped to pay back released packets' delay
        self._fader = EdgeFader()  # smooths the forwarded audio where the gate opens and closes
        self._inbox: asyncio.Queue[tuple[bytes, Any, float, bool]] = asyncio.Queue()
        self._outbox: asyncio.Queue[Out] = asyncio.Queue()
        self._pending: deque[_Pending] = deque()
        self._history: deque[bytes] = deque(maxlen=HISTORY_PACKETS)
        self._history_spans: deque[Any] = deque(maxlen=HISTORY_PACKETS)  # each one's AudioSpan
        self._speech_log: deque[tuple[float, bool]] = deque(maxlen=HISTORY_PACKETS)
        self._lip_sync_failed = False
        self._lip_sync_seen = False  # Vision scored lip sync in this session
        # VAD onset trace: (probability, level) of the latest non-speech packets.
        self._pre_onset: deque[tuple[float, float]] = deque(maxlen=ONSET_PRE_PACKETS)
        self._in_speech = False
        self._last_t = -math.inf
        self._playing = False
        self._playing_until = -math.inf
        # Voice scores: the current phrase's newest second of speech and its newest embedding.
        # A phrase runs on through pauses of up to PHRASE_GAP_PACKETS, as in the gate core.
        self._window: deque[bytes] = deque(
            maxlen=math.ceil(EMBED_WINDOW_S * SAMPLE_RATE * 2 / PACKET_BYTES)
        )
        self._utterance = 0
        self._speech_packets = 0
        self._embedded_at = 0  # speech packets of the phrase at its newest embedding
        # Freshness (2026-12-05): a speech run ends at any non-speech packet. The newest score
        # is fresh while it was taken in the current run with at least half its window on it.
        self._run_id = 0
        self._run_packets = 0  # speech packets of the current run
        # (run id, its packets in the score's window, the window heard over the guest's silent face,
        # `t` of the window's oldest packet: a match vouches for unscored packets from then on, the
        # window's share heard over the guest's moving lips: `Signals.voice_lips`)
        self._recent_run: tuple[int, int, bool, float | None, float | None] = (
            -1,
            0,
            False,
            None,
            None,
        )
        self._window_asd: deque[float | None] = deque(maxlen=self._window.maxlen)  # per packet
        self._window_t: deque[float] = deque(maxlen=self._window.maxlen)  # per packet's Signals.t
        self._window_playing: deque[bool] = deque(maxlen=self._window.maxlen)  # per packet
        self._quiet = 0  # consecutive packets without speech
        self._recent: Any = None
        self._recent_win_len = 0  # packet count of the window that produced `_recent`
        self._recent_short = False  # `_recent` came from < MIN_SCORE_PACKETS (< ~1 s)
        self._recent_played = False  # `_recent`'s window included `playing=True` audio
        self._embedding = False
        # Enrolment: clear solo guest speech, embedded in VOICEPRINT_S chunks up to ENROL_S.
        self._enrolled: list[bytes] = []
        self._enrolled_bytes = 0
        self._unembedded: list[bytes] = []
        self._voice_sum: Any = None
        self._voice_count = 0
        self._voiceprint: Any = None
        self._enrolment = 0  # generation: a chunk embedded before a reset is stale
        self._contradictions = 0
        self.enrol_resets = 0  # voiceprints discarded as not the guest's
        # The worker's shared, warmed TSE thread (`tse_executor`); a session without one makes
        # its own and pays BSRNN's slow first call on that thread (~940 ms, 2026-11-13).
        self._owns_tse_pool = tse_pool is None
        self._tse_pool = tse_pool or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="gate-tse"
        )
        # This guest's TSE requests: kind (None: answered without a call), ok, run ms, queue
        # wait ms, error, av_skip (why AV did not serve).
        self.tse_calls: list[dict] = []
        self._tasks: set[asyncio.Task] = set()
        self._runner: asyncio.Task | None = None
        self._forwarder: asyncio.Task | None = None
        self._log = None
        self._capture = None
        # The Visual console's voice half (numbers only) and its staff playback toggle. Set on
        # the bridge before it connects: the bridge announces a console only when it has one.
        self.console = GateConsole(self, monitor)
        bridge.console = self.console

    @property
    def enrolled_s(self) -> float:
        return self._enrolled_bytes / (2 * SAMPLE_RATE)

    async def start(self) -> None:
        self.gate.reset(self.owner)
        self.vad.reset()
        self._open_log()
        self._open_capture()
        await self.bridge.start()
        self.bridge.pin(self.owner)
        if self.crops is not None:
            self.crops.set_track(self.owner)
        self._crops_from = (getattr(self.bridge, "crops_received", 0), time.monotonic())
        self._runner = self._spawn(self._run(), "gate_session_run")
        self._forwarder = self._spawn(self._forward(), "gate_session_forward")

    def push_audio(self, pcm: bytes) -> None:
        """Offers the packet to the ASD link at once (its sample clock), then queues it."""
        if len(pcm) != PACKET_BYTES:
            return
        span = self.bridge.offer(pcm, SAMPLE_RATE, 1)
        self._check_clock(span.end - time.time())  # wall clock, not `arrival` (monotonic)
        arrival = time.monotonic()
        playing = self._playing or arrival <= self._playing_until
        self._inbox.put_nowait((pcm, span, arrival, playing))
        try:
            self.console.audio(pcm)
        except Exception:  # noqa: BLE001 - telemetry must not stop the audio
            logger.exception("voice gate console audio observation failed")

    def _check_clock(self, offset: float) -> None:
        """The bridge's sample clock against the wall clock: AV is off for the session when the
        running median of `CLOCK_PACKETS` offsets is beyond `CLOCK_LIMIT_S` (lips and audio would
        no longer line up). Judged once the median's window is full, so one early jitter does not
        end AV for the whole session."""
        if not math.isfinite(offset):
            return
        self.clock_max_s = max(self.clock_max_s, abs(offset))
        if self.av_off is not None:
            return
        self._clock.append(offset)
        if len(self._clock) < CLOCK_PACKETS:
            return
        median = statistics.median(self._clock)
        if abs(median) > CLOCK_LIMIT_S:
            self.av_off = "clock"
            print(
                f"[gate_session] AV-MossFormer2 off for this guest: the ASD clock is "
                f"{median * 1000:+.0f} ms from the wall clock (median of {CLOCK_PACKETS} packets, "
                f"limit {CLOCK_LIMIT_S * 1000:.0f} ms); MossFormer2 serves",
                file=sys.stderr,
                flush=True,
            )

    @property
    def playing(self) -> bool:
        """Trend is speaking now, or its echo tail has not passed."""
        return self._playing or time.monotonic() <= self._playing_until

    def playback(self, playing: bool) -> None:
        if not playing and self._playing and self.echo_gate:
            self._playing_until = time.monotonic() + PLAYBACK_TAIL_S
        self._playing = playing

    def set_owner(self, track_id: int | None) -> None:
        """The guest has a new track: ASD and the crops follow it (the previous guest's crops are
        dropped), held audio is silenced, enrolment stays."""
        self.owner = track_id
        self._contradictions = 0
        self.bridge.pin(track_id)
        if self.crops is not None:
            self.crops.set_track(track_id)
        self._emit(self.gate.set_owner(track_id))

    def media_missing(self, now: float) -> list[str]:
        """The conditions that keep the voice session from starting (empty when ready)."""
        missing = []
        if not self.bridge.ready:
            missing.append("asd_bridge_not_ready")
        if not self.faces.fresh(now, max_age=1.0):
            missing.append("faces_stale")
        elif self.faces.anchor(now, NEAR_FACE_M) is None:
            missing.append("no_live_face_within_0.8m")
        if not all(t is not None and not t.done() for t in (self._runner, self._forwarder)):
            missing.append("gate_tasks_stopped")
        return missing

    async def close(self) -> None:
        """Privacy boundary: queued and separating audio is dropped, not forwarded."""
        tasks = [t for t in (self._runner, self._forwarder, *self._tasks) if t is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        # Staff playback ends with the guest (the player is stopped off the event loop).
        await asyncio.to_thread(self.console.close)
        self._runner = self._forwarder = None
        self._tasks.clear()
        if self._owns_tse_pool:
            self._tse_pool.shutdown(wait=False, cancel_futures=True)
        # A shared pool keeps running: cancelling the tasks above cancelled this guest's
        # separations that had not started; a running one finishes and is discarded.
        if self.crops is not None:
            self.crops.clear()  # the guest's face crops end with the session
        self._report_tse()
        if self._log is not None:
            self._log.close()
            self._log = None
        if self._capture is not None:
            self._capture.close()
            self._capture = None
        await self.bridge.close()

    # Packet processing -------------------------------------------------------------------------

    async def _run(self) -> None:
        while True:
            pcm, span, arrival, playing = await self._inbox.get()
            await self._step(pcm, span, arrival, playing)

    async def _step(self, pcm: bytes, span: Any, arrival: float, playing: bool) -> None:
        speech = bool(self.vad.packet(pcm))
        raw_prob = getattr(self.vad, "last_probability", None)
        vad_prob = None if raw_prob is None else float(raw_prob)
        probability = 0.0 if vad_prob is None else vad_prob
        owner = self.gate.owner
        rms = _rms_dbfs(pcm)
        th = self.gate.thresholds
        candidate_speech = rms >= ONSET_SPEECH_DBFS and (
            probability >= th.lead_vad
            or (rms >= LOUD_ONSET_DBFS and (not playing or probability >= BARGE_LOUD_VAD_MIN))
        )
        if (speech or candidate_speech) and owner is not None and self._inbox.empty():
            # Waiting is worth it only while nothing queues behind this packet.
            await self.bridge.wait_for_evidence(
                self.faces, span.start, span.end, timeout=ASD_WAIT_S, track_id=owner
            )
            owner = self.gate.owner
        guest_asd, guest_visible, others_talking, others_near = self._face_signals(owner, span)
        t = max(span.start, self._last_t + 1e-6)  # strictly increasing: Outs are matched by t
        gate_speech = speech
        if (
            speech
            and playing
            and vad_prob is not None
            and vad_prob < HANGOVER_VAD_MAX
            and rms < ONSET_SPEECH_DBFS
        ):
            # Quiet Silero hangover while Trend starts speaking (2026-12-09 17:19:03.68:
            # vad=0.012, rms=-49.4 dBFS over residual asd=0.975) must not fire a false
            # kept_barge_in and interrupt Trend's reply.
            gate_speech = False
        if (
            not speech
            and not others_talking
            and guest_visible
            and guest_asd is not None
            and rms >= ONSET_SPEECH_DBFS
            and (
                (
                    self.gate.turn_open
                    and not playing
                    and guest_asd > th.asd_reject
                    and probability >= OPEN_TURN_VAD_MIN
                )
                or (
                    playing
                    and (
                        (
                            probability >= th.lead_vad
                            and (
                                guest_asd >= th.asd_accept
                                or (guest_asd >= th.asd_lips and rms >= LOUD_ONSET_DBFS)
                            )
                        )
                        or (
                            probability >= BARGE_LOUD_VAD_MIN
                            and guest_asd >= th.asd_accept
                            and rms >= LOUD_ONSET_DBFS
                        )
                    )
                )
            )
        ):
            gate_speech = True
        (
            guest_voice,
            voice_fresh,
            voice_silent_face,
            voice_from,
            voice_lips,
            voice_short,
            voice_played,
        ) = self._voice_scores(
            pcm, gate_speech, guest_asd, t, vad=vad_prob, rms=rms, playing=playing
        )
        bot_voice = self._bot_score(gate_speech)
        self._speech_log.append((span.start, speech))
        onset = self._trace_onset(speech, probability, rms)
        guest_sync, sync_raw, sync_short_phrase = self._lip_sync(owner, span)
        coverage = None
        if self.av_off is None and self.crops is not None:
            coverage = self.crops.coverage(span.end - LIPS_RECENT_S, span.end)
        self._last_t = t
        signals = Signals(
            t=t,
            pcm=pcm,
            speech=gate_speech,
            guest_asd=guest_asd,
            guest_visible=guest_visible,
            others_talking=others_talking,
            playing=playing,
            guest_voice=guest_voice,
            guest_sync=guest_sync,
            voice_fresh=voice_fresh,
            voice_silent_face=voice_silent_face,
            voice_from=voice_from,
            voice_lips=voice_lips,
            sync_short_phrase=sync_short_phrase,
            vad=vad_prob,  # a non-speech packet may still be a word's start (`lead_vad`)
            lips=coverage is not None and coverage >= CROPS_MIN_COVERAGE,
            bot_voice=bot_voice,
            voice_short=voice_short,
            voice_played=voice_played,
            loud_onset=(
                not gate_speech
                and (not playing or not self.echo_gate)
                and not others_talking
                and rms >= LOUD_ONSET_DBFS
            ),
            barge_onset=(
                not speech
                and gate_speech
                and playing
                and rms >= LOUD_ONSET_DBFS
            ),
            barge_lead=(
                not gate_speech
                and playing
                and guest_visible
                and not others_talking
                and (
                    rms >= BARGE_LEAD_DBFS
                    or (probability >= th.lead_vad and rms >= ONSET_SPEECH_DBFS)
                )
            ),
            others_near=others_near,
        )
        self._record(signals)
        self._history.append(pcm)
        self._history_spans.append(span)
        self._pending.append(
            _Pending(signals, arrival, probability, owner, sync_raw, rms, onset, coverage)
        )
        self._emit(self.gate.step(signals))  # before any `separated` Outs a request may release
        if sync_raw is not None:
            self._lip_sync_seen = True
        if self.gate.may_enroll(signals, lip_sync_running=self._lip_sync_seen) and (
            self._min_speech_dbfs is None or rms >= self._min_speech_dbfs
        ):
            self._enrol(pcm)
        if self.gate.contradicts_voiceprint(signals):
            self._contradictions += 1
            if self._contradictions >= CONTRADICTION_PACKETS:
                self._reset_enrolment("it matches while the guest's face is silent")
        elif self.gate.contradicts_speaking_guest(signals):
            self._contradictions += 1
            if self._contradictions >= CONTRADICTION_PACKETS:
                self._reset_enrolment("the speaking guest contradicts the voiceprint")
        elif (
            signals.voice_fresh
            and not signals.playing
            and not signals.others_talking
            and signals.guest_voice is not None
            and signals.guest_voice >= self.gate.thresholds.voice_solo_match
            and signals.guest_asd is not None
            and signals.guest_asd >= self.gate.thresholds.asd_accept
        ):
            self._contradictions = 0
        for request in self.gate.take_tse_requests():
            self._request_tse(request)

    def _face_signals(
        self, owner: int | None, span: Any
    ) -> tuple[float | None, bool, bool, bool]:
        from audio.domain.evidence import VISION_WINDOW_SECS

        now = time.time()
        t0, t1 = span.start - VISION_WINDOW_SECS, span.end + VISION_WINDOW_SECS
        stream_id = self.bridge.stream_id
        guest_asd = None
        if owner is not None and stream_id is not None and span.stream_id == stream_id:
            guest_asd = self.faces.active_speaker(
                owner, span.start, span.end, stream_id=stream_id, now=now
            )
        fresh = self.faces.fresh(now)
        guest_visible = owner is not None and fresh and self.faces.present(owner, t0, t1)
        others_talking = False
        others_near = False
        if fresh:
            for track in self.faces.tracks_at(span.start):
                other = track.get("track_id")
                if other is None or other == owner:
                    continue
                dist = track.get("distance_m")
                if dist is None or dist <= OTHER_NEAR_M:
                    others_near = True
                mouth = self.faces.mouth(other, t0, t1)
                if mouth is not None and mouth >= MOUTH_ACTIVE:
                    others_talking = True
                    if others_near:
                        break
        return guest_asd, bool(guest_visible), others_talking, others_near

    def _trace_onset(self, speech: bool, probability: float, rms: float) -> dict | None:
        """The packets just before a run's first speech packet (VAD probability and level).

        Silero can score a word's first syllable below its threshold: that audio leaves as
        silence and, being non-speech, has no decision record. `missed` flags a speech-level
        packet right before the onset (at least `ONSET_SPEECH_DBFS` and within `ONSET_NEAR_DB`
        of the onset's level). Numbers only.
        """
        onset = None
        if speech and not self._in_speech:
            onset = {
                "pre": [{"vad": round(p, 3), "rms_dbfs": level} for p, level in self._pre_onset],
                "missed": any(
                    level >= max(ONSET_SPEECH_DBFS, rms - ONSET_NEAR_DB)
                    for _, level in self._pre_onset
                ),
            }
        if not speech:
            self._pre_onset.append((probability, rms))
        self._in_speech = speech
        return onset

    def _lip_sync(self, owner: int | None, span: Any) -> tuple[float | None, float | None, bool]:
        """(enrolment score, Vision's newest confidence for the log, short phrase).

        The gate core reads the score only to enrol the voiceprint (`may_enroll`); no decision
        uses lip sync. The score is Vision's confidence when its window ends at or shortly before
        this packet and at least `SYNC_MIN_SPEECH` of the window is speech (a window of mostly
        pause says little about the voice); otherwise there is no score. "Short phrase" is that
        last case only (a fresh window, mostly pause): then a packet may enrol without a score
        (`Signals.sync_short_phrase`); a stale result, a failed read or a window over audio this
        session never heard keeps blocking it (re-review, 2026-12-05).
        """
        stream_id = self.bridge.stream_id
        if (
            self._lip_sync_failed
            or owner is None
            or stream_id is None
            or span.stream_id != stream_id
        ):
            return None, None, False
        try:
            result = self.faces.lip_sync(owner, stream_id=stream_id, now=time.time())
        except Exception:  # noqa: BLE001 - a logged-only signal must never stop the audio
            if not self._lip_sync_failed:
                self._lip_sync_failed = True
                logger.exception("voice gate lip-sync read failed; logging it stops")
            return None, None, False
        if result is None:
            return None, None, False
        end, confidence = result
        if not span.end - SYNC_FRESH_S <= end <= span.end + 1e-3:
            return None, confidence, False
        inside = [s for t, s in self._speech_log if end - SYNC_WINDOW_S - 1e-3 <= t < end - 1e-3]
        if not inside:  # a window over audio this session never heard says nothing about it
            return None, confidence, False
        if sum(inside) / len(inside) < SYNC_MIN_SPEECH:
            return None, confidence, True
        return confidence, confidence, False

    # Voice scores ------------------------------------------------------------------------------

    def _bot_score(self, speech: bool) -> float | None:
        if not speech or self._recent is None or self._bot_voiceprint is None:
            return None
        return _cosine(self._recent, self._bot_voiceprint())

    def _recent_scores(
        self,
    ) -> tuple[float | None, bool, bool, float | None, float | None, bool, bool]:
        if self._recent is None:
            return None, False, False, None, None, False, False
        run_id, on_run, silent, since, lips = self._recent_run
        win_len = self._recent_win_len or self._window.maxlen
        fresh = run_id == self._run_id and 2 * on_run >= win_len
        return (
            _cosine(self._recent, self._voiceprint),
            fresh,
            silent,
            since,
            lips,
            self._recent_short,
            self._recent_played,
        )

    def _voice_scores(
        self,
        pcm: bytes,
        speech: bool,
        guest_asd: float | None = None,
        t: float = 0.0,
        *,
        vad: float | None = None,
        rms: float | None = None,
        playing: bool = False,
    ) -> tuple[float | None, bool, bool, float | None, float | None, bool, bool]:
        """(guest voice, fresh, silent face, from, lips, short, played): the score of the phrase's
        newest embedding, whether it was taken mostly on this speech run's audio
        (`Signals.voice_fresh`), whether every packet of its window had the guest's silent face,
        ASD at or under `asd_reject` (`Signals.voice_silent_face`), the `t` of its window's oldest
        packet (`Signals.voice_from`), the share of its window's packets with moving lips, ASD above
        `asd_reject` (`Signals.voice_lips`), whether the window was shorter than `MIN_SCORE_PACKETS`
        (`Signals.voice_short`), and whether it included `playing=True` audio
        (`Signals.voice_played`)."""
        if not speech:
            self._run_packets = 0
            self._quiet += 1
            if self._quiet > PHRASE_GAP_PACKETS and self._speech_packets:
                # The phrase ended; the next one may be another person: forget the old voice.
                self._utterance += 1
                self._window.clear()
                self._window_asd.clear()
                self._window_t.clear()
                self._window_playing.clear()
                self._speech_packets = 0
                self._recent = None
                self._recent_win_len = 0
                self._recent_short = False
                self._recent_played = False
            return None, False, False, None, None, False, False
        if rms is not None and (
            (self._min_speech_dbfs is not None and rms < self._min_speech_dbfs)
            or (vad is not None and vad < HANGOVER_VAD_MAX and rms < HANGOVER_SILENCE_DBFS)
        ):
            # Silero hangover / RNNoise-muted silence: keep it out of TitaNet's 1 s window and `voice_lips`.
            return self._recent_scores()
        if self._run_packets == 0:
            self._run_id += 1
        self._run_packets += 1
        self._quiet = 0
        self._window.append(pcm)
        self._window_asd.append(guest_asd)
        self._window_t.append(t)
        self._window_playing.append(playing)
        self._speech_packets += 1
        due = max(self._min_score_packets, self._embedded_at + self._embed_every_packets)
        if self._speech_packets < self._min_score_packets:
            self._embedded_at = 0
        elif self._speech_packets >= due and not self._embedding:
            self._embedding = True
            self._embedded_at = self._speech_packets
            recent = b"".join(self._window)[-int(EMBED_WINDOW_S * SAMPLE_RATE) * 2 :]
            reject = self.gate.thresholds.asd_reject
            silent = all(a is not None and a <= reject for a in self._window_asd)
            lips = sum(a is not None and a > reject for a in self._window_asd) / len(
                self._window_asd
            )
            win_len = len(self._window)
            short = win_len < MIN_SCORE_PACKETS
            played = any(self._window_playing)
            run = (
                self._run_id,
                min(self._run_packets, win_len),
                silent,
                self._window_t[0],
                lips,
            )
            self._spawn(
                self._embed_recent(
                    recent, self._utterance, run, win_len, short=short, played=played
                ),
                "gate_embed",
            )
        return self._recent_scores()

    async def _embed_recent(
        self,
        audio: bytes,
        utterance: int,
        run: tuple[int, int, bool, float | None, float | None] = (-1, 0, False, None, None),
        win_len: int = 0,
        *,
        short: bool = False,
        played: bool = False,
    ) -> None:
        try:
            vector = await self._embed(audio)
            if vector is not None and utterance == self._utterance:
                self._recent = vector
                self._recent_run = run
                self._recent_win_len = win_len
                self._recent_short = short
                self._recent_played = played
        finally:
            self._embedding = False

    async def _embed(self, audio: bytes) -> Any:
        """A unit TitaNet embedding of int16 audio in the shared embedding thread (None: failed)."""
        import numpy as np
        from audio.application.embedding import EMBEDDING_EXECUTOR

        pcm = np.frombuffer(audio, dtype="<i2").astype(np.int16)
        try:
            vector = await asyncio.get_running_loop().run_in_executor(
                EMBEDDING_EXECUTOR, self.embedder.embed, pcm
            )
            return _unit(vector)
        except Exception:  # noqa: BLE001 - the gate runs on with ASD only
            logger.exception("voice gate embedding failed")
            return None

    # Enrolment ---------------------------------------------------------------------------------

    def _enrol(self, pcm: bytes) -> None:
        limit = ENROL_S * SAMPLE_RATE * 2
        if self._enrolled_bytes >= limit:
            return
        self._enrolled.append(pcm)
        self._unembedded.append(pcm)
        self._enrolled_bytes += len(pcm)
        chunk = sum(map(len, self._unembedded))
        if chunk >= VOICEPRINT_S * SAMPLE_RATE * 2 or self._enrolled_bytes >= limit:
            audio, self._unembedded = b"".join(self._unembedded), []
            self._spawn(self._learn(audio, self._enrolment), "gate_enrol")
        self._update_enrolment()

    async def _learn(self, audio: bytes, enrolment: int) -> None:
        vector = await self._embed(audio)
        if vector is None or enrolment != self._enrolment:
            return
        agreement = _cosine(vector, self._voiceprint)
        if agreement is not None and agreement <= self.gate.thresholds.voice_reject:
            self._reset_enrolment("its chunks are two voices")
            return
        self._voice_sum = vector if self._voice_sum is None else self._voice_sum + vector
        self._voice_count += 1
        self._voiceprint = _unit(self._voice_sum / self._voice_count)
        self._update_enrolment()

    def _reset_enrolment(self, why: str) -> None:
        """The voiceprint is not the guest's (learnt over lip movement): enrolment starts over."""
        self._enrolment += 1
        self._enrolled.clear()
        self._unembedded.clear()
        self._enrolled_bytes = 0
        self._voice_sum = None
        self._voice_count = 0
        self._voiceprint = None
        self._contradictions = 0
        self.enrol_resets += 1
        logger.warning("voice gate voiceprint discarded: %s", why)
        self._update_enrolment()

    def _update_enrolment(self) -> None:
        voiceprint_ready = self._voiceprint is not None
        tse_ready = self.separator is not None and self._enrolled_bytes >= ENROL_S * SAMPLE_RATE * 2
        if (voiceprint_ready, tse_ready) != (self.gate.voiceprint_ready, self.gate.tse_ready):
            self.gate.set_enrolment(voiceprint_ready, tse_ready)

    # Target speaker extraction -----------------------------------------------------------------

    def _request_tse(self, request: TseRequest) -> None:
        """Builds the separator's input now (the history moves on) and separates it off the loop.

        AV-MossFormer2 serves when the request carries its look-ahead (the stretch had usable
        lips) and the crops cover the window (`_av_input`): before the TSE enrolment without one
        (the core checks its audio per packet), after it with the newest 3 s of the enrolment for
        the separator's 2 s voice check as well (owner's pick ③, 2026-12-05; final review C1 had
        sent every enrolled request to the voiceprint separator). A request AV cannot serve goes
        to the voiceprint separator once enrolled, as before AV; it may name its own context
        length (MossFormer2: 1.04 s, for a 2 s window) and ignores a look-ahead the request
        carries. Before the enrolment such a request fails at once. Why AV did not serve
        (`av_skip`: av_off, no_lookahead, coverage or input_error; None when it served) goes to
        `tse_calls` and to the decision records of the request's packets (final review I2).
        """
        import numpy as np

        kind, error, enroll, av_skip = None, None, None, None
        enrolled = self.gate.tse_ready
        try:
            history = list(self._history)
            spans = list(self._history_spans)
            n = len(request.packets)
            end = next(
                i
                for i in range(len(history), n - 1, -1)
                if all(a is b for a, b in zip(history[i - n : i], request.packets, strict=True))
            )
            stretch = b"".join(request.packets)
            if enrolled:
                enrolment = b"".join(self._enrolled)[-int(ENROL_S * SAMPLE_RATE) * 2 :]
                enroll = np.frombuffer(enrolment, dtype="<i2").astype(np.float32) / 32768.0
            if self.av_off is None and enrolled and not self.gate.av_after_enrol:
                av, av_skip = None, "enrolled"
            else:
                try:
                    av, av_skip = self._av_input(request, history, spans, end, stretch)
                except Exception as e:  # noqa: BLE001 - once enrolled the voiceprint path still serves
                    logger.exception("voice gate AV input failed")
                    av, av_skip, error = None, "input_error", type(e).__name__
            if av is not None:
                mix, lips, skip = av
                kind = "av"
            elif enrolled:
                context_s = getattr(self.separator, "context_s", TSE_CONTEXT_S)
                context = b"".join(history[: end - n])[-int(context_s * SAMPLE_RATE) * 2 :]
                mix = np.frombuffer(context + stretch, dtype="<i2").astype(np.float32) / 32768.0
                lips, skip = None, len(context) // 2
                kind = "voiceprint"
        except Exception as e:  # noqa: BLE001 - never leave a request unanswered
            logger.exception("voice gate TSE input failed")
            kind, error, av_skip = None, type(e).__name__, av_skip or "input_error"
        self._note_av_skip(request, av_skip)
        if kind is None:
            self.tse_calls.append(
                {
                    "kind": None,
                    "ok": False,
                    "ms": 0,
                    "wait_ms": 0,
                    "error": error,
                    "av_skip": av_skip,
                    "voice_reject": False,
                }
            )
            self._emit(self.gate.separated(request.id, None))
            return
        self._spawn(
            self._separate(
                request.id,
                kind,
                mix,
                lips,
                enroll,
                skip,
                len(stretch) // 2,
                spans[end - n : end],
                av_skip,
            ),
            "gate_tse",
        )

    def _note_av_skip(self, request: TseRequest, av_skip: str | None) -> None:
        """The request's packets still wait behind it: their decision records name `av_skip`."""
        if av_skip is None:
            return
        packets = {id(p) for p in request.packets}
        for entry in self._pending:
            if id(entry.signals.pcm) in packets:
                entry.av_skip = av_skip

    def _av_input(
        self, request: TseRequest, history: list[bytes], spans: list[Any], end: int, stretch: bytes
    ) -> tuple[tuple[Any, Any, int] | None, str | None]:
        """((mix, lips, skip), None) for AV-MossFormer2, or (None, why it cannot serve).

        Only a request that waited for the separator's look-ahead (a stretch with usable lips,
        R13). The window is always the separator's 3 s ending at the look-ahead's end (R7): the
        earlier audio, the stretch and the look-ahead. Before the session's first sample there is
        no audio: the mix is shorter and the separator pads it with zeros, the lips there repeat
        the first crop (as the offline evaluation padded), and only the part with audio needs
        crops on `CROPS_MIN_COVERAGE` of its 40 ms bins.
        """
        import numpy as np

        av = self.av_separator
        if self.av_off is not None:
            return None, "av_off"
        last = end + request.lookahead
        if request.lookahead != av.lookahead_packets or last > len(history):
            return None, "no_lookahead"
        after = b"".join(history[end:last])
        before = b"".join(history[: end - len(request.packets)])
        earlier = min(len(before), max(0, 2 * av.window_samples - len(stretch) - len(after)))
        context = before[len(before) - earlier :]
        heard = (len(context) + len(stretch) + len(after)) // 2  # samples with audio
        frames = av.window_samples * av.fps // SAMPLE_RATE
        audio_frames = round(heard * av.fps / SAMPLE_RATE)
        t1 = spans[last - 1].end  # the look-ahead's end on the bridge's sample clock
        lips = self.crops.window(
            t1 - audio_frames / av.fps, t1, fps=av.fps, min_coverage=CROPS_MIN_COVERAGE
        )
        if lips is None or not 0 < len(lips) <= frames:
            return None, "coverage"
        if len(lips) < frames:
            lips = np.concatenate([np.repeat(lips[:1], frames - len(lips), axis=0), lips])
        mix = np.frombuffer(context + stretch + after, dtype="<i2").astype(np.float32) / 32768.0
        return (mix, lips, len(context) // 2), None

    async def _separate(
        self,
        request_id: int,
        kind: str,
        mix: Any,
        lips: Any,
        enroll: Any,
        skip: int,
        n: int,
        spans: list[Any],
        av_skip: str | None = None,
    ) -> None:
        import numpy as np

        pcm = None
        submitted = time.monotonic()
        began: list[float] = []  # when the TSE thread took the call (queue wait before it)

        def call() -> Any:
            began.append(time.monotonic())
            if kind == "av":  # returns the stretch only
                return self.av_separator.separate(mix, lips, enroll, skip, n)
            return self.separator.separate(mix, enroll)

        error_name = None
        try:
            future = asyncio.get_running_loop().run_in_executor(self._tse_pool, call)
            out = await asyncio.wait_for(future, TSE_TIMEOUT_S)
            part = np.asarray(out, dtype=np.float32)
            part = part.reshape(-1) if kind == "av" else part[skip : skip + n]
            if not np.isfinite(part).all():  # NaN survives np.clip and casts to garbage
                raise ValueError("non-finite separation")
            pcm = np.clip(np.round(part * 32768.0), -32768, 32767).astype("<i2").tobytes()
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - the stretch leaves as the mix instead
            error_name = type(error).__name__
        finally:
            now = time.monotonic()
            start = began[0] if began else now
            self.tse_calls.append(
                {
                    "kind": kind,
                    "ok": pcm is not None,
                    "ms": round((now - start) * 1000.0),
                    "wait_ms": round((start - submitted) * 1000.0),
                    "error": error_name,
                    "av_skip": av_skip,
                    # An all-zero AV answer given the enrolment: its 2 s voice check rejected the
                    # guest (rarely a near-zero scale). Those zeros leave as accepted "separated"
                    # silence, invisible in the decision records otherwise.
                    "voice_reject": (
                        kind == "av"
                        and enroll is not None
                        and pcm is not None
                        and not pcm.strip(b"\0")
                    ),
                    "enrolled": enroll is not None,
                }
            )
        if error_name is not None:
            call_info = self.tse_calls[-1]
            logger.warning(
                "voice gate TSE (%s) failed after %d ms (waited %d ms for the TSE thread): %s",
                kind,
                call_info["ms"] + call_info["wait_ms"],
                call_info["wait_ms"],
                error_name,
            )
        asd = None
        # Zeros are AV's voice check saying "not the guest": the core's check can only silence,
        # so they need no re-read, and a failed one must not turn them into the mix (review of ③).
        if kind == "av" and pcm is not None and pcm.strip(b"\0"):
            asd = self._reread_asd(spans)
            if asd is None:  # final review I1: today's failure path, not the own lag-0 scores
                pcm = None
                self.tse_calls[-1].update(ok=False, error="asd_reread")
        # Only AV given the enrolment checked its own voice (pick ③: the core then skips the mix's).
        voice_checked = kind == "av" and enroll is not None
        self._emit(self.gate.separated(request_id, pcm, kind, asd, voice_checked))

    def _reread_asd(self, spans: list[Any]) -> list[float | None] | None:
        """Each stretch packet's own guest ASD re-read from a Light-ASD window that ends after it
        (R12, `FaceTrackBuffer.active_speaker_after`), for the core's check of AV audio. None when
        the list cannot be made: the stretch then fails as before AV (final review I1)."""
        owner, stream_id = self.gate.owner, self.bridge.stream_id
        if owner is None or stream_id is None:
            return None
        try:
            return [
                self.faces.active_speaker_after(owner, span.start, span.end, stream_id=stream_id)
                if span.stream_id == stream_id
                else None
                for span in spans
            ]
        except Exception:  # noqa: BLE001 - the stretch then fails as before AV
            logger.exception("voice gate ASD re-read failed")
            return None

    # Output ------------------------------------------------------------------------------------

    def _emit(self, outs: list[Out]) -> None:
        for out in outs:
            self._outbox.put_nowait(out)

    async def _forward(self) -> None:
        """Hands Outs to on_pcm one at a time, in the order the gate returned them.

        Late silence (`forward=False`) is logged but not handed on: the native input already
        played silence for that time, and the late zeros would queue there as a backlog.
        """
        while True:
            out = await self._outbox.get()
            pending = None
            while self._pending and self._pending[0].signals.t <= out.t:
                entry = self._pending.popleft()
                if entry.signals.t == out.t:
                    pending = entry
                    break
                self.dropped += 1
            handed = time.monotonic()
            if not out.forward and not out.late:
                self.dropped += 1  # on-time silence not sent while the native input has a backlog
            if out.forward:
                # The packet's microphone audio is the source of a fade-out tail (gate_fade).
                original = pending.signals.pcm if pending is not None else None
                if not out.accepted and any(out.pcm):
                    pcm = out.pcm
                    self._fader.passthrough(out.t)
                else:
                    pcm = self._fader.shape(out.t, out.pcm, out.accepted, original)
                await self.on_pcm(pcm, out.accepted, out.reason)
                try:
                    self.console.forwarded(pcm, out.accepted)
                except Exception:  # noqa: BLE001 - staff playback must not stop the audio
                    logger.exception("voice gate monitor playback failed")
            # Speech packets, and a word start the VAD scored low that left with its utterance.
            if pending is not None and (pending.signals.speech or out.accepted):
                self._decided(out, pending, handed)

    def _decided(self, out: Out, pending: _Pending, handed: float) -> None:
        s = pending.signals
        record = {
            "t": round(out.t, 3),
            "owner": pending.owner,
            "reason": out.reason,
            "accepted": out.accepted,
            "speech": s.speech,  # the VAD's decision, for an offline replay of the core
            "vad": round(pending.vad, 3),
            "guest_asd": _round(s.guest_asd),
            "guest_visible": s.guest_visible,
            "others_talking": s.others_talking,
            "others_near": s.others_near,
            "playing": s.playing,
            "guest_voice": _round(s.guest_voice),
            "bot_voice": _round(s.bot_voice),
            # the score was taken mostly on this speech run's audio / over the guest's silent face;
            # a stale reject drops or cuts the run only when it was not taken over a silent face
            "voice_fresh": s.voice_fresh,
            "voice_silent_face": s.voice_silent_face,
            "voice_from": _round(s.voice_from),  # the score's window: a match vouches from here
            # its share over moving lips: under one half a reject waits on a moving-lips onset
            "voice_lips": _round(s.voice_lips),
            "voice_short": s.voice_short,
            "voice_played": s.voice_played,
            "guest_sync": _round(s.guest_sync),
            "sync_raw": _round(pending.sync_raw),
            # no score because Vision's fresh window was mostly pause: the packet may enrol on ASD
            "sync_short_phrase": s.sync_short_phrase,
            "voiceprint_ready": self.gate.voiceprint_ready,
            "tse_ready": self.gate.tse_ready,
            "enrol_resets": self.enrol_resets,
            "delay_ms": round(max(0.0, handed - pending.arrival) * 1000.0, 1),
            "late": out.late,  # held or queued: its delay is not the live delay
            "dropped": self.dropped,
            "rms_dbfs": pending.rms_dbfs,
            "tse_kind": out.tse_kind,  # the separator of a `separated` packet: "av", "voiceprint"
            "lips": s.lips,
            "crops_coverage": _round(pending.coverage),
            "av_off": self.av_off,  # why AV could not serve: not_loaded, no_crops, clock
            # why AV did not serve this packet's TSE request (`_request_tse`), None otherwise
            "av_skip": pending.av_skip,
        }
        if pending.onset is not None:
            record["onset"] = pending.onset
        if self._log is not None:
            try:
                self._log.write(json.dumps(record) + "\n")
            except OSError:
                logger.exception("voice gate log write failed")
        try:
            self.on_decision(record)
        except Exception:  # noqa: BLE001 - telemetry must not stop the audio
            logger.exception("voice gate decision consumer failed")
        try:
            self.console.decided(record)
        except Exception:  # noqa: BLE001 - telemetry must not stop the audio
            logger.exception("voice gate console decision failed")

    # Housekeeping ------------------------------------------------------------------------------

    def _open_log(self) -> None:
        if self.log_dir is None:
            return
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            stem = f"gate-{time.strftime('%H%M%S')}-{'none' if self.owner is None else self.owner}"
            path, n = self.log_dir / f"{stem}.jsonl", 1
            while path.exists():
                n += 1
                path = self.log_dir / f"{stem}-{n}.jsonl"
            self._log = path.open("x", encoding="utf-8", buffering=1)
            logs = sorted(
                self.log_dir.glob("gate-*.jsonl"), key=lambda p: (p.stat().st_mtime_ns, p.name)
            )
            for old in logs[: max(0, len(logs) - LOG_KEEP)]:
                if old != path:
                    with contextlib.suppress(OSError):
                        old.unlink()
        except OSError:
            logger.exception("voice gate log unavailable")

    def _open_capture(self) -> None:
        """Staff-only capture for offline tuning (`TREND_VOICE_GATE_CAPTURE=1`; off by default).

        Raw microphone audio plus the numeric face/ASD events, one line per packet, beside the
        decision logs. Needs the guest's consent, stays under git-ignored `.runtime/`, is deleted
        after use and must never run while a real guest is served (design spec, validation 2).
        Files are owner-only (0600); a worker records at most CAPTURE_MAX_SESSIONS sessions and
        only the newest CAPTURE_MAX_SESSIONS capture files are kept, in case the setting is left on.
        """
        if os.environ.get(CAPTURE_ENV, "").strip() != "1" or self.log_dir is None:
            return
        if GateSession._captured_sessions >= CAPTURE_MAX_SESSIONS:
            if not GateSession._capture_limit_noted:
                GateSession._capture_limit_noted = True
                print(
                    f"[gate_session] {CAPTURE_ENV}=1 ignored: capture limit of "
                    f"{CAPTURE_MAX_SESSIONS} sessions reached in this worker; unset it",
                    file=sys.stderr,
                    flush=True,
                )
            return
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            stem = f"capture-{time.strftime('%H%M%S')}"
            path, n = self.log_dir / f"{stem}.jsonl", 1
            while path.exists():
                n += 1
                path = self.log_dir / f"{stem}-{n}.jsonl"
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            self._capture = os.fdopen(fd, "w", encoding="utf-8", buffering=1)
        except OSError:
            logger.exception("voice gate capture unavailable")
            return
        GateSession._captured_sessions += 1
        try:
            captures = sorted(
                self.log_dir.glob("capture-*.jsonl"),
                key=lambda p: (p.stat().st_mtime_ns, p.name),
            )
            for old in captures[: max(0, len(captures) - CAPTURE_MAX_SESSIONS)]:
                if old != path:
                    old.unlink()
        except OSError:
            logger.exception("voice gate capture pruning failed")
        print(
            f"[gate_session] WARNING {CAPTURE_ENV}=1: recording microphone audio to {path}; "
            "staff testing with consent only, delete after use",
            file=sys.stderr,
            flush=True,
        )

    def _report_tse(self) -> None:
        """av-worker.log lines per guest (numbers only): every separation's kind and times, the
        requests answered without a call and how often each reason kept AV from serving; with
        the AV separator loaded, its calls, those with the enrolment and how many of them its
        voice check silenced, why it was off, the crops received per second and the clock
        check's largest offset."""
        if self.tse_calls:
            calls = [c for c in self.tse_calls if c["kind"] is not None]
            ok = sum(c["ok"] for c in calls)
            skipped = Counter(c["av_skip"] for c in self.tse_calls if c["av_skip"] is not None)
            print(
                f"[gate_session] TSE calls this guest: {len(calls)} (ok {ok}, failed "
                f"{len(calls) - ok}); kinds: {[c['kind'] for c in calls]}; "
                f"run ms: {[c['ms'] for c in calls]}; "
                f"queue wait ms: {[c['wait_ms'] for c in calls]}; "
                f"requests without a call: {len(self.tse_calls) - len(calls)}; "
                f"AV skipped: {dict(sorted(skipped.items()))}",
                file=sys.stderr,
                flush=True,
            )
        if self.av_separator is None:
            return
        av = [c for c in self.tse_calls if c["kind"] == "av"]
        enrolled = [c for c in av if c.get("enrolled")]
        crops = "n/a"
        received = getattr(self.bridge, "crops_received", None)
        if isinstance(received, int) and self._crops_from is not None:
            seconds = time.monotonic() - self._crops_from[1]
            if seconds > 0:
                crops = f"{(received - self._crops_from[0]) / seconds:.1f}/s"
        print(
            f"[gate_session] AV-MossFormer2 this guest: calls {len(av)} "
            f"(ok {sum(c['ok'] for c in av)}); with the enrolment {len(enrolled)} (voice check "
            f"silenced {sum(c['voice_reject'] for c in enrolled)}); "
            f"off: {self.av_off or 'no'}; crops {crops}; "
            f"largest clock offset {self.clock_max_s * 1000:.0f} ms",
            file=sys.stderr,
            flush=True,
        )

    def _record(self, s: Signals) -> None:
        if self._capture is None:
            return
        line = {
            "t": s.t,
            "pcm": base64.b64encode(s.pcm).decode("ascii"),
            "guest_asd": s.guest_asd,
            "guest_visible": s.guest_visible,
            "others_talking": s.others_talking,
            "playing": s.playing,
        }
        try:
            self._capture.write(json.dumps(line) + "\n")
        except OSError:
            logger.exception("voice gate capture write failed")
            with contextlib.suppress(OSError):
                self._capture.close()
            self._capture = None

    def _spawn(self, coroutine: Awaitable[None], name: str) -> asyncio.Task:
        task = asyncio.get_running_loop().create_task(coroutine, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.error("voice gate task %s failed", task.get_name(), exc_info=task.exception())


def tse_executor(*separators: Any) -> ThreadPoolExecutor:
    """The worker's one TSE thread, warmed by a call per separator on itself, shared by every guest.

    BSRNN's first call on a thread costs ~940 ms against ~255 ms after (2026-11-13, RTX 3060 with
    the kiosk running): a warm-up on another thread does not carry over, and a new thread per
    guest made each guest's first separation miss the TSE timeout (0.8 s). The lip-conditioned
    separator (AV-MossFormer2, told by its `lookahead_packets`) is called with its own shape:
    a 3 s mix, 75 crops, no enrolment, and a full `TSE_HOP_PACKETS` stretch ending
    `lookahead_packets` before the window's end.
    """
    import numpy as np

    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gate-tse")
    packet_samples = PACKET_BYTES // 2
    for separator in separators:
        if hasattr(separator, "lookahead_packets"):
            hop_samples = TSE_HOP_PACKETS * packet_samples
            skip_samples = (
                3 * SAMPLE_RATE - (TSE_HOP_PACKETS + separator.lookahead_packets) * packet_samples
            )
            call = (
                separator.separate,
                np.zeros(3 * SAMPLE_RATE, dtype=np.float32),
                np.zeros((75, 112, 112), dtype=np.uint8),
                None,
                skip_samples,
                hop_samples,
            )
        else:
            call = (
                separator.separate,
                np.zeros(SAMPLE_RATE, dtype=np.float32),
                np.zeros(int(ENROL_S * SAMPLE_RATE), dtype=np.float32),
            )
        started = time.monotonic()
        try:
            pool.submit(*call).result()
            print(
                f"[gate_session] TSE thread warmed in {(time.monotonic() - started) * 1000:.0f} ms"
                f" ({type(separator).__name__})",
                file=sys.stderr,
                flush=True,
            )
        except Exception:  # noqa: BLE001 - an unwarmed thread still works, only slower once
            logger.exception("voice gate TSE warm-up failed (%s)", type(separator).__name__)
    return pool


def _unit(vector: Any) -> Any:
    import numpy as np

    array = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(array))
    if not math.isfinite(norm) or norm == 0.0:
        raise ValueError("embedding_must_be_finite_and_nonzero")
    return array / norm


def _cosine(a: Any, b: Any) -> float | None:
    if a is None or b is None:
        return None
    import numpy as np

    b = np.asarray(b, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(b))
    if b.shape != a.shape or not math.isfinite(norm) or norm == 0.0:
        return None
    return float(np.dot(a, b) / norm)


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def _rms_dbfs(pcm: bytes) -> float:
    """Level of a little-endian int16 packet in dBFS (floor -96), without numpy."""
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return -96.0
    mean = sum(x * x for x in samples) / len(samples)
    return round(max(-96.0, 10 * math.log10(max(mean, 1e-12) / 32768.0**2)), 1)
