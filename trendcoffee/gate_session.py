"""Drives the kiosk voice gate for one phiên phục vụ from the existing perception adapters.

Per 80 ms microphone packet it builds the gate's `Signals` (PCM activity, the guest's pinned ASD, guest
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
    VALID_PACKET_BYTES,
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
ONSET_PRE_PACKETS = 4  # non-speech packets traced before the first speech packet of a run
ONSET_SPEECH_DBFS = -38.0  # speech level on the kiosk C920 (room -44..-53 dBFS, speech -18..-30)
ONSET_NEAR_DB = 10.0
ENROL_MIN_DBFS = -50.0  # keep muted audio out of enrolment and voice matching
NOISE_FLOOR_PACKETS = 50  # 4 s of silent-face room audio used to track ambient noise
NOISE_FLOOR_MIN_PACKETS = 4  # samples needed before raising CAM++ floor above ENROL_MIN_DBFS
NOISE_FLOOR_MAX_DBFS = -32.0  # cap room floor so loud café AGC never starves guest enrolment
NOISE_FLOOR_QUANTILE = 0.6  # slightly above median to tolerate Easy Effects compressor ripple
NOISE_MARGIN_DB = 3.0  # SNR margin above room floor when VAD is absent
VAD_LIP_MIN = 0.15  # Silero floor for soft mid-turn / high-ASD guest speech
OPEN_TURN_UNVOICED_DBFS = -26.0  # keep unvoiced consonants mid-turn while guest lips move
ENROL_VAD_MIN_DBFS = -35.0  # enrolment & CAM++ RMS floor when Silero VAD confirms real speech


def packet_activity(pcm: bytes, playing: bool) -> tuple[bool, float]:
    """Treat nonzero PCM as a candidate, even for very quiet speakers.

    While the kiosk plays, quiet residual audio must not start a local interruption.
    The input level for enrolment is checked separately from audio forwarding.
    """
    rms = _rms_dbfs(pcm)
    return any(pcm) and (not playing or rms >= ONSET_SPEECH_DBFS), rms


@dataclass
class _Pending:
    """A stepped packet whose `Out` has not been handed to `on_pcm` yet."""

    signals: Signals
    arrival: float  # time.monotonic() in push_audio
    owner: int | None
    onset: dict | None = None  # first speech packet of a run: the packets just before it
    coverage: float | None = None  # crops over the newest LIPS_RECENT_S (None: AV off)
    av_skip: str | None = None  # why AV did not serve the TSE request of this packet
    voice_min_dbfs: float | None = None  # effective CAM++ / enrolment floor for this packet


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
        stay_m: float | None = None,
        thresholds: Thresholds | None = None,
        min_score_packets: int = MIN_SCORE_PACKETS,
        embed_every_packets: int = EMBED_EVERY_PACKETS,
        packet_bytes: int = PACKET_BYTES,
        vad: Any = None,
    ) -> None:
        self.owner = owner
        self.stay_m = stay_m  # kiosk snapshot, absent for standalone gate replays
        self.bridge = bridge
        self.faces = faces
        self.embedder = embedder
        self.separator = separator
        self.vad = vad
        self._base_vad_hangover = getattr(vad, "hangover_packets", None)
        self._min_speech_dbfs = min_speech_dbfs
        self._base_min_score_packets = min_score_packets
        self._base_embed_every_packets = embed_every_packets
        self._packet_bytes = packet_bytes
        self._seen_packet = False
        # The lip-conditioned separator (AV-MossFormer2) and the guest's face crops (memory only,
        # never logged, written or captured). `av_off` says why AV does not serve (None: it may).
        self.av_separator = av_separator
        self.crops = crops
        self.av_off: str | None = (
            "not_loaded" if av_separator is None else "no_crops" if crops is None else None
        )
        self.clock_max_s = 0.0  # the largest |span.end - time.time()| this guest
        self._crops_from: tuple[int, float] | None = None  # bridge crop counter at start
        self.on_pcm = on_pcm
        self.on_decision = on_decision
        self.log_dir = log_dir
        self.gate = (
            VoiceGate(
                thresholds=thresholds,
                av_after_enrol=av_after_enrol,
                solo_fast=solo_fast,
            )
            if thresholds is not None
            else VoiceGate(av_after_enrol=av_after_enrol, solo_fast=solo_fast)
        )
        self.dropped = 0  # silent packets dropped to pay back released packets' delay
        self._fader = EdgeFader()  # smooths the forwarded audio where the gate opens and closes
        self._inbox: asyncio.Queue[tuple[bytes, Any, float, bool]] = asyncio.Queue()
        self._outbox: asyncio.Queue[Out] = asyncio.Queue()
        self._pending: deque[_Pending] = deque()
        self._in_speech = False
        self._last_t = -math.inf
        self._playing = False
        # Voice scores: the current phrase's newest second of speech and its newest embedding.
        # A phrase runs on through pauses of up to PHRASE_GAP_PACKETS, as in the gate core.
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
        self._quiet = 0  # consecutive packets without speech
        self._recent: Any = None
        self._recent_win_len = 0  # packet count of the window that produced `_recent`
        self._recent_short = False  # `_recent` came from < MIN_SCORE_PACKETS (< ~1 s)
        self._recent_played = False  # `_recent`'s window included `playing=True` audio
        self._embedding = False
        # Monotonic packet counter & streaming separator continuity tracking (e.g. VoxLock v2).
        self._packet_seq = 0
        self._voxlock_next_seq: int | None = None
        self._voxlock_enrol_gen = -1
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
        self._configure_packet_size(packet_bytes)

    def _configure_packet_size(self, packet_bytes: int) -> None:
        """Configure buffers, packet-count thresholds and VoiceGate for 40 ms or 80 ms packets."""
        self._packet_bytes = packet_bytes
        packet_samples = packet_bytes // 2
        self._packet_s = packet_samples / SAMPLE_RATE
        packet_ms = round(self._packet_s * 1000)
        scale = max(1, round(80 / packet_ms))
        self._scale = scale
        self._min_score_packets = self._base_min_score_packets * scale
        self._embed_every_packets = self._base_embed_every_packets * scale
        self._full_score_packets = MIN_SCORE_PACKETS * scale
        self._phrase_gap_packets = PHRASE_GAP_PACKETS * scale
        self._contradiction_packets = CONTRADICTION_PACKETS * scale
        self._clock_packets = CLOCK_PACKETS * scale
        self._noise_floor_min_packets = NOISE_FLOOR_MIN_PACKETS * scale
        win_max = math.ceil(EMBED_WINDOW_S * SAMPLE_RATE * 2 / packet_bytes)
        self._window: deque[bytes] = deque(maxlen=win_max)
        self._window_asd: deque[float | None] = deque(maxlen=win_max)
        self._window_t: deque[float] = deque(maxlen=win_max)
        self._window_playing: deque[bool] = deque(maxlen=win_max)
        self._history: deque[bytes] = deque(maxlen=HISTORY_PACKETS * scale)
        self._history_spans: deque[Any] = deque(maxlen=HISTORY_PACKETS * scale)
        self._history_seqs: deque[int] = deque(maxlen=HISTORY_PACKETS * scale)
        self._pre_onset: deque[float] = deque(maxlen=ONSET_PRE_PACKETS * scale)
        self._noise_floor: deque[float] = deque(maxlen=NOISE_FLOOR_PACKETS * scale)
        self._clock: deque[float] = deque(maxlen=self._clock_packets)
        enrolled_hop = getattr(self.separator, "stream_hop_packets", None)
        la_samples = int(getattr(self.separator, "stream_lookahead_samples", 0) or 0)
        enrolled_la = math.ceil(la_samples / packet_samples) if la_samples > 0 else 0
        self.gate.set_packet_ms(
            packet_ms,
            enrolled_hop_packets=enrolled_hop,
            enrolled_lookahead_packets=enrolled_la,
        )
        if self.vad is not None and isinstance(self._base_vad_hangover, int):
            self.vad.hangover_packets = self._base_vad_hangover * scale

    @property
    def enrolled_s(self) -> float:
        return self._enrolled_bytes / (2 * SAMPLE_RATE)

    async def start(self) -> None:
        self.gate.reset(self.owner)
        if self.vad is not None and hasattr(self.vad, "reset"):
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
        if len(pcm) not in VALID_PACKET_BYTES:
            return
        if not self._seen_packet:
            self._seen_packet = True
            if len(pcm) != self._packet_bytes:
                self._configure_packet_size(len(pcm))
        elif len(pcm) != self._packet_bytes:
            return
        span = self.bridge.offer(pcm, SAMPLE_RATE, 1)
        self._check_clock(span.end - time.time())  # wall clock, not `arrival` (monotonic)
        arrival = time.monotonic()
        self._inbox.put_nowait((pcm, span, arrival, self._playing))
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
        if len(self._clock) < self._clock_packets:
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
        """Trend is speaking now."""
        return self._playing

    def playback(self, playing: bool) -> None:
        self._playing = playing

    def set_owner(self, track_id: int | None) -> None:
        """The guest has a new track: ASD and the crops follow it (the previous guest's crops are
        dropped), held audio is silenced, enrolment stays."""
        self.owner = track_id
        self._contradictions = 0
        self._voxlock_next_seq = None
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
        self._voxlock_next_seq = None
        if self._owns_tse_pool:
            self._tse_pool.shutdown(wait=False, cancel_futures=True)
            if hasattr(self.separator, "clear_session"):
                self.separator.clear_session()
        elif hasattr(self.separator, "clear_session"):
            with contextlib.suppress(RuntimeError):
                self._tse_pool.submit(self.separator.clear_session)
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
        pcm_speech, rms = packet_activity(pcm, playing)
        if self.vad is not None:
            vad_speech = bool(self.vad.packet(pcm))
            raw_prob = getattr(self.vad, "last_probability", None)
            vad_prob = None if raw_prob is None else float(raw_prob)
            p = 0.0 if vad_prob is None else vad_prob
            candidate_speech = (
                vad_speech
                or p >= VAD_LIP_MIN
                or (self.gate.turn_open and rms >= OPEN_TURN_UNVOICED_DBFS)
            )
        else:
            vad_speech, vad_prob, p, candidate_speech = pcm_speech, None, 0.0, pcm_speech
        owner = self.gate.owner
        bridge_flushed = not getattr(self.bridge, "_pending", b"")
        if candidate_speech and owner is not None and self._inbox.empty() and bridge_flushed:
            # Waiting is worth it only while nothing queues behind this packet and the bridge has
            # already sent this packet's audio to Vision (avoids odd-40ms packet stalls).
            await self.bridge.wait_for_evidence(
                self.faces, span.start, span.end, timeout=ASD_WAIT_S, track_id=owner
            )
            owner = self.gate.owner
        guest_asd, guest_visible, others_talking, others_near, scope = self._face_signals(
            owner, span
        )
        if scope == "outside":
            # Even the solo ambient path, fade tail and future TSE context must be silent.
            pcm = bytes(len(pcm))
        if self.vad is None:
            speech = pcm_speech
        elif playing:
            speech = bool(vad_speech and any(pcm) and rms >= ONSET_SPEECH_DBFS)
        else:
            th = self.gate.thresholds
            speech = bool(
                any(pcm)
                and (
                    vad_speech
                    or (guest_asd is not None and guest_asd >= th.asd_accept and p >= VAD_LIP_MIN)
                    or (
                        self.gate.turn_open
                        and guest_asd is not None
                        and guest_asd >= th.asd_lips
                        and (p >= VAD_LIP_MIN or rms >= OPEN_TURN_UNVOICED_DBFS)
                    )
                )
            )
        self._observe_noise(
            pcm,
            rms,
            scope=scope,
            guest_asd=guest_asd,
            others_talking=others_talking,
            playing=playing,
            vad_speech=vad_speech,
        )
        voice_min_dbfs = self._voice_min_dbfs()
        score_floor = (
            None
            if voice_min_dbfs is None
            else (
                min(voice_min_dbfs, ENROL_VAD_MIN_DBFS)
                if (self.vad is not None and vad_speech)
                else voice_min_dbfs
            )
        )
        silent_playback = (
            playing and guest_asd is not None and guest_asd <= self.gate.thresholds.asd_reject
        )
        voice_speech = (
            speech
            and scope == "owner"
            and not silent_playback
            and (
                self.vad is None
                or vad_speech
                or (guest_asd is not None and guest_asd >= self.gate.thresholds.asd_accept)
            )
        )
        t = max(span.start, self._last_t + 1e-6)  # strictly increasing: Outs are matched by t
        (
            guest_voice,
            voice_fresh,
            voice_silent_face,
            voice_from,
            voice_lips,
            voice_short,
            voice_played,
        ) = self._voice_scores(
            pcm,
            voice_speech,
            guest_asd,
            t,
            rms=rms,
            playing=playing,
            min_dbfs=score_floor,
        )
        onset = self._trace_onset(speech, rms)
        coverage = None
        if self.av_off is None and self.crops is not None:
            coverage = self.crops.coverage(span.end - LIPS_RECENT_S, span.end)
        self._last_t = t
        signals = Signals(
            t=t,
            pcm=pcm,
            speech=speech,
            guest_asd=guest_asd,
            guest_visible=guest_visible,
            others_talking=others_talking,
            playing=playing,
            guest_voice=guest_voice,
            voice_fresh=voice_fresh,
            voice_silent_face=voice_silent_face,
            voice_from=voice_from,
            voice_lips=voice_lips,
            rms_dbfs=rms,
            vad=vad_prob,
            lips=coverage is not None and coverage >= CROPS_MIN_COVERAGE,
            voice_short=voice_short,
            voice_played=voice_played,
            others_near=others_near,
            scope=scope,
        )
        self._record(signals)
        self._history.append(bytes(len(pcm)) if scope == "group" else pcm)
        self._history_spans.append(span)
        self._history_seqs.append(self._packet_seq)
        self._packet_seq += 1
        self._pending.append(
            _Pending(signals, arrival, owner, onset, coverage, voice_min_dbfs=score_floor)
        )
        self._emit(self.gate.step(signals))  # before any `separated` Outs a request may release
        if (
            self.gate.may_enroll(signals)
            and (self.vad is None or vad_speech)
            and (score_floor is None or rms >= score_floor)
        ):
            self._enrol(pcm)
        if self.gate.contradicts_voiceprint(signals):
            self._contradictions += 1
            if self._contradictions >= self._contradiction_packets:
                self._reset_enrolment("it matches while the guest's face is silent")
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
    ) -> tuple[float | None, bool, bool, bool, str]:
        from audio.domain.evidence import VISION_WINDOW_SECS

        now = time.time()
        t0, t1 = span.start - VISION_WINDOW_SECS, span.end + VISION_WINDOW_SECS
        stream_id = self.bridge.stream_id
        guest_asd = None
        if owner is not None and stream_id is not None and span.stream_id == stream_id:
            guest_asd = self.faces.active_speaker(
                owner, span.start, span.end, stream_id=stream_id, now=now
            )
            if guest_asd is None and self._packet_s < 0.08:
                guest_asd = self.faces.active_speaker(
                    owner,
                    span.start - self._packet_s,
                    span.end - self._packet_s,
                    stream_id=stream_id,
                    now=now,
                )
        fresh = self.faces.fresh(now)
        guest_visible = owner is not None and fresh and self.faces.present(owner, t0, t1)
        others_talking = False
        others_near = False
        owner_near = group_speaking = far_speaking = far_present = False
        limit = self.stay_m
        if limit is not None and (
            owner is None or not fresh or stream_id is None or span.stream_id != stream_id
        ):
            return guest_asd, False, False, False, "outside"
        speaking = guest_asd is not None and guest_asd >= self.gate.thresholds.asd_lips
        if fresh:
            for track in self.faces.tracks_at(span.start):
                other = track.get("track_id")
                if other is None or (limit is None and other == owner):
                    continue
                dist = track.get("distance_m")
                if limit is None:
                    near = dist is None or dist <= OTHER_NEAR_M
                else:
                    # Same strict boundary as PresencePolicy._near. The worker already
                    # filters non-live tracks. A stale/unknown range is not permission.
                    near = (
                        type(dist) in (int, float)
                        and 0 < dist < limit
                        and self.faces.present(other, t0, t1)
                    )
                if other == owner:
                    owner_near = near
                    if guest_asd is None:
                        mouth = self.faces.mouth(other, t0, t1)
                        speaking = mouth is not None and mouth >= MOUTH_ACTIVE
                    continue
                others_near |= near
                far_present |= not near
                asd = None
                if limit is not None:
                    asd = self.faces.active_speaker(
                        other, span.start, span.end, stream_id=stream_id, now=now
                    )
                    if asd is None and self._packet_s < 0.08:
                        asd = self.faces.active_speaker(
                            other,
                            span.start - self._packet_s,
                            span.end - self._packet_s,
                            stream_id=stream_id,
                            now=now,
                        )
                if asd is None:
                    mouth = self.faces.mouth(other, t0, t1)
                    talking = mouth is not None and mouth >= MOUTH_ACTIVE
                else:
                    talking = asd >= self.gate.thresholds.asd_lips
                if talking:
                    others_talking = True
                    group_speaking |= near
                    far_speaking |= not near
        scope = "owner"
        if limit is not None:
            if far_speaking or (not owner_near and speaking):
                scope = "isolate" if owner_near and speaking else "outside"
            elif group_speaking:
                scope = "group"
            elif not owner_near or (far_present and not speaking):
                # Solo pass-through must not admit an unattributed voice in a mixed scene.
                scope = "outside"
        return guest_asd, bool(guest_visible), others_talking, others_near, scope

    def _trace_onset(self, speech: bool, rms: float) -> dict | None:
        """Keep only levels for the few packets before a new run."""
        onset = None
        if speech and not self._in_speech:
            onset = {
                "pre": [{"rms_dbfs": level} for level in self._pre_onset],
                "missed": any(
                    level >= max(ONSET_SPEECH_DBFS, rms - ONSET_NEAR_DB)
                    for level in self._pre_onset
                ),
            }
        if not speech:
            self._pre_onset.append(rms)
        self._in_speech = speech
        return onset

    # Voice scores ------------------------------------------------------------------------------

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

    def _observe_noise(
        self,
        pcm: bytes,
        rms: float,
        *,
        scope: str,
        guest_asd: float | None,
        others_talking: bool,
        playing: bool,
        vad_speech: bool = False,
    ) -> None:
        """Track stationary room noise while the owner's face is silent."""
        if (
            self._min_speech_dbfs is None
            or playing
            or (self.vad is not None and vad_speech)
            or scope != "owner"
            or others_talking
            or guest_asd is None
            or guest_asd > self.gate.thresholds.asd_reject
            or not any(pcm)
            or not math.isfinite(rms)
            or rms > NOISE_FLOOR_MAX_DBFS
        ):
            return
        self._noise_floor.append(rms)

    def _voice_min_dbfs(self) -> float | None:
        """Effective minimum RMS (dBFS) for CAM++ scoring and enrolment."""
        if self._min_speech_dbfs is None:
            return None
        if len(self._noise_floor) < self._noise_floor_min_packets:
            return self._min_speech_dbfs
        ordered = sorted(self._noise_floor)
        floor = ordered[int((len(ordered) - 1) * NOISE_FLOOR_QUANTILE)]
        return max(self._min_speech_dbfs, floor + NOISE_MARGIN_DB)

    def _voice_scores(
        self,
        pcm: bytes,
        speech: bool,
        guest_asd: float | None = None,
        t: float = 0.0,
        *,
        rms: float | None = None,
        playing: bool = False,
        min_dbfs: float | None = None,
    ) -> tuple[float | None, bool, bool, float | None, float | None, bool, bool]:
        """(guest voice, fresh, silent face, from, lips, short, played): the score of the phrase's
        newest embedding, whether it was taken mostly on this speech run's audio
        (`Signals.voice_fresh`), whether every packet of its window had the guest's silent face,
        ASD at or under `asd_reject` (`Signals.voice_silent_face`), the `t` of its window's oldest
        packet (`Signals.voice_from`), the share of its window's packets with moving lips, ASD above
        `asd_reject` (`Signals.voice_lips`), whether the window was shorter than `MIN_SCORE_PACKETS`
        (`Signals.voice_short`), and whether it included `playing=True` audio
        (`Signals.voice_played`)."""
        floor = self._voice_min_dbfs() if min_dbfs is None else min_dbfs
        if not speech or (rms is not None and floor is not None and rms < floor):
            self._run_packets = 0
            self._quiet += 1
            if self._quiet > self._phrase_gap_packets and self._speech_packets:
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
            short = win_len < self._full_score_packets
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
        self._voxlock_next_seq = None
        if hasattr(self.separator, "clear_session"):
            with contextlib.suppress(RuntimeError):
                self._tse_pool.submit(self.separator.clear_session)
        elif hasattr(self.separator, "reset_stream"):
            with contextlib.suppress(RuntimeError):
                self._tse_pool.submit(self.separator.reset_stream)
        self.enrol_resets += 1
        logger.warning("voice gate voiceprint discarded: %s", why)
        self._update_enrolment()

    def _update_enrolment(self) -> None:
        voiceprint_ready = self._voiceprint is not None
        tse_ready = self.separator is not None and self._enrolled_bytes >= ENROL_S * SAMPLE_RATE * 2
        was_tse_ready = self.gate.tse_ready
        if (voiceprint_ready, tse_ready) != (self.gate.voiceprint_ready, self.gate.tse_ready):
            self.gate.set_enrolment(voiceprint_ready, tse_ready)
        if tse_ready and not was_tse_ready and hasattr(self.separator, "prepare_enrolment"):
            enrolment = b"".join(self._enrolled)[-int(ENROL_S * SAMPLE_RATE) * 2 :]
            self._spawn(self._prewarm_separator(enrolment, self._enrolment), "gate_tse_prewarm")

    async def _prewarm_separator(self, enrolment: bytes, generation: int) -> None:
        """Warm the causal separator's enrolment + LSTM state off-loop once 3 s are collected."""
        import numpy as np

        if generation != self._enrolment:
            return
        enroll = np.frombuffer(enrolment, dtype="<i2").astype(np.float32) / 32768.0
        try:
            await asyncio.get_running_loop().run_in_executor(
                self._tse_pool, self.separator.prepare_enrolment, enroll
            )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - first separation call will retry prepare_enrolment
            logger.exception("voice gate TSE enrolment pre-warm failed")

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
        lookahead_arr = context_arr = None
        lookahead_spans: list[Any] | None = None
        contiguous = False
        orig_asds: list[float | None] = []
        enrolled = self.gate.tse_ready
        try:
            history = list(self._history)
            spans = list(self._history_spans)
            seqs = list(self._history_seqs)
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
            elif enrolled and hasattr(self.separator, "separate_stream"):
                kind = getattr(self.separator, "tse_kind", "voxlock")
                la_end = min(len(history), end + request.lookahead)
                lookahead_bytes = b"".join(history[end:la_end])
                lookahead_spans = spans[end:la_end]
                start_seq = seqs[end - n]
                contiguous = (
                    start_seq == self._voxlock_next_seq
                    and self._voxlock_enrol_gen == self._enrolment
                )
                la_bytes_needed = (
                    int(getattr(self.separator, "stream_lookahead_samples", 0) or 0) * 2
                )
                self._voxlock_next_seq = (
                    seqs[end - 1] + 1 if len(lookahead_bytes) >= la_bytes_needed else None
                )
                self._voxlock_enrol_gen = self._enrolment
                context_s = getattr(self.separator, "context_s", TSE_CONTEXT_S)
                if not contiguous:
                    ctx_bytes = b"".join(history[: end - n])[-int(context_s * SAMPLE_RATE) * 2 :]
                    context_arr = np.frombuffer(ctx_bytes, dtype="<i2").astype(np.float32) / 32768.0
                mix = np.frombuffer(stretch, dtype="<i2").astype(np.float32) / 32768.0
                lookahead_arr = (
                    np.frombuffer(lookahead_bytes, dtype="<i2").astype(np.float32) / 32768.0
                )
                lips, skip = None, 0
                pkt_by_id = {id(e.signals.pcm): e.signals.guest_asd for e in self._pending}
                orig_asds = [pkt_by_id.get(id(p)) for p in request.packets]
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
                lookahead=lookahead_arr,
                context=context_arr,
                contiguous=contiguous,
                orig_asds=orig_asds,
                lookahead_spans=lookahead_spans,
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
        av_la = int(round(av.lookahead_packets * 0.08 / self._packet_s))
        if request.lookahead != av_la or last > len(history):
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
        *,
        lookahead: Any = None,
        context: Any = None,
        contiguous: bool = False,
        orig_asds: list[float | None] | None = None,
        lookahead_spans: list[Any] | None = None,
    ) -> None:
        import numpy as np

        pcm = None
        submitted = time.monotonic()
        began: list[float] = []  # when the TSE thread took the call (queue wait before it)
        streaming = (
            kind != "av" and lookahead is not None and hasattr(self.separator, "separate_stream")
        )

        def call() -> Any:
            began.append(time.monotonic())
            if kind == "av":  # returns the stretch only
                return self.av_separator.separate(mix, lips, enroll, skip, n)
            if streaming:
                return self.separator.separate_stream(
                    mix, lookahead, enroll, context=context, contiguous=contiguous
                )
            return self.separator.separate(mix, enroll)

        error_name = None
        try:
            future = asyncio.get_running_loop().run_in_executor(self._tse_pool, call)
            out = await asyncio.wait_for(future, TSE_TIMEOUT_S)
            part = np.asarray(out, dtype=np.float32)
            part = part.reshape(-1) if (kind == "av" or streaming) else part[skip : skip + n]
            if not np.isfinite(part).all():  # NaN survives np.clip and casts to garbage
                raise ValueError("non-finite separation")
            pcm = np.clip(np.round(part * 32768.0), -32768, 32767).astype("<i2").tobytes()
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - the stretch leaves as the mix instead
            error_name = type(error).__name__
            if streaming:
                self._voxlock_next_seq = None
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
        elif (
            streaming
            and getattr(self.separator, "still_face_check", False)
            and pcm is not None
            and pcm.strip(b"\0")
        ):
            asd = self._refresh_asd(spans, orig_asds or [], lookahead_spans=lookahead_spans)
        # AV given the enrolment checked its own voice (pick ③); causal separators like VoxLock
        # also set `voice_checked=True` so raw-mix CAM++ rejects never drop separated guest speech
        # while Light-ASD still_face_check blocks silent-face leakage.
        voice_checked = (kind == "av" and enroll is not None) or (
            streaming and bool(getattr(self.separator, "voice_checked", False))
        )
        self._emit(self.gate.separated(request_id, pcm, kind, asd, voice_checked))
        for next_request in self.gate.take_tse_requests():
            self._request_tse(next_request)

    def _refresh_asd(
        self,
        spans: list[Any],
        fallback: list[float | None],
        *,
        lookahead_spans: list[Any] | None = None,
    ) -> list[float | None]:
        """Non-blocking fresh ASD lookup across each span and its streaming look-ahead."""
        owner, stream_id = self.gate.owner, self.bridge.stream_id
        now = time.time()
        extra = lookahead_spans or ()
        out: list[float | None] = []
        for i, span in enumerate(spans):
            scores: list[float] = []
            if owner is not None and stream_id is not None:
                for sp in (span, *extra):
                    if sp.stream_id != stream_id:
                        continue
                    with contextlib.suppress(Exception):
                        val = self.faces.active_speaker(
                            owner, sp.start, sp.end, stream_id=stream_id, now=now
                        )
                        if val is not None:
                            scores.append(val)
            if scores:
                out.append(max(scores))
            elif i < len(fallback):
                out.append(fallback[i])
            else:
                out.append(None)
        return out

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
                original = (
                    pending.signals.pcm
                    if pending is not None and pending.signals.scope == "owner"
                    else None
                )
                if not out.accepted and any(out.pcm):
                    pcm = out.pcm
                    self._fader.passthrough(out.t, len(out.pcm) / 32000.0)
                else:
                    pcm = self._fader.shape(out.t, out.pcm, out.accepted, original)
                await self.on_pcm(pcm, out.accepted, out.reason)
                try:
                    self.console.forwarded(pcm, out.accepted)
                except Exception:  # noqa: BLE001 - staff playback must not stop the audio
                    logger.exception("voice gate monitor playback failed")
            # Also report buffered word starts that left with the utterance.
            if pending is not None and (
                out.accepted or (pending.signals.speech and out.reason != "silenced_no_voice")
            ):
                self._decided(out, pending, handed)

    def _decided(self, out: Out, pending: _Pending, handed: float) -> None:
        s = pending.signals
        record = {
            "t": round(out.t, 3),
            "owner": pending.owner,
            "reason": out.reason,
            "accepted": out.accepted,
            "speech": s.speech,  # Silero VAD / PCM speech decision, retained for offline replay
            "vad": _round(s.vad),
            "guest_asd": _round(s.guest_asd),
            "guest_visible": s.guest_visible,
            "others_talking": s.others_talking,
            "others_near": s.others_near,
            "voice_scope": s.scope,
            "playing": s.playing,
            "guest_voice": _round(s.guest_voice),
            # the score was taken mostly on this speech run's audio / over the guest's silent face;
            # a stale reject drops or cuts the run only when it was not taken over a silent face
            "voice_fresh": s.voice_fresh,
            "voice_silent_face": s.voice_silent_face,
            "voice_from": _round(s.voice_from),  # the score's window: a match vouches from here
            # its share over moving lips: under one half a reject waits on a moving-lips onset
            "voice_lips": _round(s.voice_lips),
            "voice_short": s.voice_short,
            "voice_played": s.voice_played,
            "voiceprint_ready": self.gate.voiceprint_ready,
            "tse_ready": self.gate.tse_ready,
            "enrol_resets": self.enrol_resets,
            "delay_ms": round(max(0.0, handed - pending.arrival) * 1000.0, 1),
            "late": out.late,  # held or queued: its delay is not the live delay
            "dropped": self.dropped,
            "rms_dbfs": s.rms_dbfs,
            "voice_min_dbfs": (
                None if pending.voice_min_dbfs is None else round(pending.voice_min_dbfs, 1)
            ),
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
        if self.stay_m is not None:
            line["voice_scope"] = s.scope
            line["others_near"] = s.others_near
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
