"""Drives the kiosk voice gate for one phiên phục vụ from the existing perception adapters.

Per 80 ms microphone packet it builds the gate's `Signals` (VAD, the guest's pinned ASD, guest
visible, other faces talking, Trend playing, guest and Trend voice scores), steps `VoiceGate`,
enrols the guest's voiceprint and TSE enrolment from clear solo guest speech, answers every TSE
request (BSRNN in a worker thread, the mix on failure or timeout) and hands each `Out` to
`on_pcm` in microphone order. Each decided speech packet becomes one numbers-only decision record.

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
import sys
import time
from array import array
from collections import deque
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .gate_console import GateConsole
from .voice_gate import (
    PACKET_BYTES,
    PHRASE_GAP_PACKETS,
    Out,
    Signals,
    TseRequest,
    VoiceGate,
)

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
PLAYBACK_TAIL_S = 0.3  # Trend's echo still counts as playing this long after playback stops
ASD_WAIT_S = 0.12  # one bounded chance for the guest's ASD window to cover a speech packet
EMBED_WINDOW_S = 1.0  # voice scores use TitaNet on the newest second of the utterance
EMBED_EVERY_PACKETS = 4  # ≈0.32 s between voice-score embeddings
MIN_SCORE_PACKETS = 12  # speech a phrase needs before its first score (shorter ones mislead)
CONTRADICTION_PACKETS = 12  # enrolled-voice packets over a silent guest face that reset it
TSE_CONTEXT_S = 1.5  # earlier raw audio given to BSRNN before an overlapped stretch
TSE_TIMEOUT_S = 1.2  # ≈5× the measured 217 ms call; the core gives up at ≈1.12 s anyway
VOICEPRINT_S = 1.5  # enrolled audio that makes the guest voiceprint usable
ENROL_S = 3.0  # enrolled audio that makes the TSE enrolment (and ends enrolment)
MOUTH_ACTIVE = 0.5  # another face's mouth activity that counts as talking
LOG_KEEP = 30  # decision logs kept (one per phiên phục vụ)
HISTORY_PACKETS = 64  # raw microphone audio kept for TSE context (≈5 s)
CAPTURE_ENV = "TREND_VOICE_GATE_CAPTURE"
CAPTURE_MAX_SESSIONS = 12  # sessions one worker process records; also the capture files kept
NEAR_FACE_M = 0.8  # media readiness: a live face within this distance
SYNC_WINDOW_S = 1.52  # the lip-sync window Vision scores (19 packets)
SYNC_FRESH_S = 0.6  # a lip-sync result may end this long before the packet it is used for
SYNC_MIN_SPEECH = 0.7  # speech share of its window below which a confidence is not a score
ONSET_PRE_PACKETS = 4  # non-speech packets traced before the first speech packet of a run
ONSET_SPEECH_DBFS = -38.0  # speech level on the kiosk C920 (room -44..-53 dBFS, speech -18..-30)
ONSET_NEAR_DB = 10.0  # a pre-onset packet this close to the onset's level sounds like the word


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
        trend_voiceprint: Callable[[], Any],
        on_pcm: Callable[[bytes, bool, str], Awaitable[None]],
        on_decision: Callable[[dict], None],
        log_dir: Path | None,
        monitor: Any = None,
        tse_pool: Any = None,
    ) -> None:
        self.owner = owner
        self.bridge = bridge
        self.faces = faces
        self.vad = vad
        self.embedder = embedder
        self.separator = separator
        self.trend_voiceprint = trend_voiceprint
        self.on_pcm = on_pcm
        self.on_decision = on_decision
        self.log_dir = log_dir
        self.gate = VoiceGate()
        self.dropped = 0  # silent packets dropped to pay back released packets' delay
        self._inbox: asyncio.Queue[tuple[bytes, Any, float, bool]] = asyncio.Queue()
        self._outbox: asyncio.Queue[Out] = asyncio.Queue()
        self._pending: deque[_Pending] = deque()
        self._history: deque[bytes] = deque(maxlen=HISTORY_PACKETS)
        self._speech_log: deque[tuple[float, bool]] = deque(maxlen=HISTORY_PACKETS)
        self._lip_sync_failed = False
        self._lip_sync_seen = False  # Vision scored lip sync in this session
        # Where the current phrase began, and where Trend's latest playback ended: a lip-sync
        # window reaching back past either scored other sound, not this phrase's lips.
        self._phrase_start: float | None = None
        self._play_end: float | None = None
        self._was_playing = False
        self._non_speech_run = 0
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
        self._quiet = 0  # consecutive packets without speech
        self._recent: Any = None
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
        self.tse_calls: list[dict] = []  # this guest's separations: ok, run ms, queue wait ms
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
        self._runner = self._spawn(self._run(), "gate_session_run")
        self._forwarder = self._spawn(self._forward(), "gate_session_forward")

    def push_audio(self, pcm: bytes) -> None:
        """Offers the packet to the ASD link at once (its sample clock), then queues it."""
        if len(pcm) != PACKET_BYTES:
            return
        span = self.bridge.offer(pcm, SAMPLE_RATE, 1)
        arrival = time.monotonic()
        playing = self._playing or arrival <= self._playing_until
        self._inbox.put_nowait((pcm, span, arrival, playing))
        try:
            self.console.audio(pcm)
        except Exception:  # noqa: BLE001 - telemetry must not stop the audio
            logger.exception("voice gate console audio observation failed")

    @property
    def playing(self) -> bool:
        """Trend is speaking now, or its echo tail has not passed."""
        return self._playing or time.monotonic() <= self._playing_until

    def playback(self, playing: bool) -> None:
        if not playing and self._playing:
            self._playing_until = time.monotonic() + PLAYBACK_TAIL_S
        self._playing = playing

    def set_owner(self, track_id: int | None) -> None:
        """The guest has a new track: ASD follows it, held audio is silenced, enrolment stays."""
        self.owner = track_id
        self.bridge.pin(track_id)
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
        probability = float(getattr(self.vad, "last_probability", 0.0) or 0.0)
        owner = self.gate.owner
        if speech and owner is not None and self._inbox.empty():
            # Waiting is worth it only while nothing queues behind this packet.
            await self.bridge.wait_for_evidence(
                self.faces, span.start, span.end, timeout=ASD_WAIT_S, track_id=owner
            )
            owner = self.gate.owner
        guest_asd, guest_visible, others_talking = self._face_signals(owner, span)
        guest_voice, trend_voice = self._voice_scores(pcm, speech)
        self._speech_log.append((span.start, speech))
        self._track_phrase(span.start, speech, playing)
        rms = _rms_dbfs(pcm)
        onset = self._trace_onset(speech, probability, rms)
        guest_sync, enrol_sync, sync_raw = self._lip_sync(owner, span, playing)
        t = max(span.start, self._last_t + 1e-6)  # strictly increasing: Outs are matched by t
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
            trend_voice=trend_voice,
            guest_sync=guest_sync,
            vad=probability,  # a non-speech packet may still be a word's start (`lead_vad`)
        )
        self._record(signals)
        self._history.append(pcm)
        self._pending.append(_Pending(signals, arrival, probability, owner, sync_raw, rms, onset))
        self._emit(self.gate.step(signals))  # before any `separated` Outs a request may release
        if sync_raw is not None:
            self._lip_sync_seen = True
        # Enrolment keeps the earlier score rule (VAD speech share only), so the voiceprint
        # forms as fast as before; only the decisions use the phrase-bounded score.
        enrol_signals = replace(signals, guest_sync=enrol_sync)
        if self.gate.may_enroll(enrol_signals, lip_sync_running=self._lip_sync_seen):
            self._enrol(pcm)
        if self.gate.contradicts_voiceprint(signals):
            self._contradictions += 1
            if self._contradictions >= CONTRADICTION_PACKETS:
                self._reset_enrolment("it matches while the guest's face is silent")
        for request in self.gate.take_tse_requests():
            self._request_tse(request)

    def _face_signals(self, owner: int | None, span: Any) -> tuple[float | None, bool, bool]:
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
        if fresh:
            for track in self.faces.tracks_at(span.start):
                other = track.get("track_id")
                if other is None or other == owner:
                    continue
                mouth = self.faces.mouth(other, t0, t1)
                if mouth is not None and mouth >= MOUTH_ACTIVE:
                    others_talking = True
                    break
        return guest_asd, bool(guest_visible), others_talking

    def _track_phrase(self, t: float, speech: bool, playing: bool) -> None:
        """Phrase onsets (speech after a pause longer than a phrase gap) and playback ends."""
        if self._was_playing and not playing:
            self._play_end = t
        self._was_playing = playing
        if not speech:
            self._non_speech_run += 1
            return
        if self._phrase_start is None or self._non_speech_run > PHRASE_GAP_PACKETS:
            self._phrase_start = t
        self._non_speech_run = 0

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

    def _lip_sync(
        self, owner: int | None, span: Any, playing: bool
    ) -> tuple[float | None, float | None, float | None]:
        """(score for the decisions, score for enrolment, Vision's newest confidence).

        Enrolment score: the scored window ends at or shortly before this packet and at least
        `SYNC_MIN_SPEECH` of it is speech (a window of mostly pause says little about the voice).
        Decision score: a window reaching back past the current phrase's onset or, once Trend has
        stopped, into its playback scored that other sound against the guest's lips. Such sound
        can only lower a score, so from such a window only a score of at least `sync_accept` is
        kept (it still confirms the guest); a lower one is no score. On 2026-11-12/13 those windows
        held most of the low scores over the guest's moving lips and cut the guest's first words
        after a pause or after Trend spoke; dropping their high scores too (first version) held the
        guest's clear answer during an ASD distrust and cut it (live 19:11:37). The 2026-11-11
        staff capture that set `sync_accept` measured isolated windows of one kind each. During
        playback (barge-in) the earlier rule holds.
        """
        stream_id = self.bridge.stream_id
        if (
            self._lip_sync_failed
            or owner is None
            or stream_id is None
            or span.stream_id != stream_id
        ):
            return None, None, None
        try:
            result = self.faces.lip_sync(owner, stream_id=stream_id, now=time.time())
        except Exception:  # noqa: BLE001 - a logged-only signal must never stop the audio
            if not self._lip_sync_failed:
                self._lip_sync_failed = True
                logger.exception("voice gate lip-sync read failed; logging it stops")
            return None, None, None
        if result is None:
            return None, None, None
        end, confidence = result
        if not span.end - SYNC_FRESH_S <= end <= span.end + 1e-3:
            return None, None, confidence
        inside = [s for t, s in self._speech_log if end - SYNC_WINDOW_S - 1e-3 <= t < end - 1e-3]
        if not inside or sum(inside) / len(inside) < SYNC_MIN_SPEECH:
            return None, None, confidence
        if playing:
            return confidence, confidence, confidence
        bounds = [b for b in (self._phrase_start, self._play_end) if b is not None]
        mixed = bool(bounds) and end - SYNC_WINDOW_S < max(bounds) - 1e-3
        if mixed and confidence < self.gate.thresholds.sync_accept:
            return None, confidence, confidence
        return confidence, confidence, confidence

    # Voice scores ------------------------------------------------------------------------------

    def _voice_scores(self, pcm: bytes, speech: bool) -> tuple[float | None, float | None]:
        if not speech:
            self._quiet += 1
            if self._quiet > PHRASE_GAP_PACKETS and self._speech_packets:
                # The phrase ended; the next one may be another person: forget the old voice.
                self._utterance += 1
                self._window.clear()
                self._speech_packets = 0
                self._recent = None
            return None, None
        self._quiet = 0
        self._window.append(pcm)
        self._speech_packets += 1
        due = max(MIN_SCORE_PACKETS, self._embedded_at + EMBED_EVERY_PACKETS)
        if self._speech_packets < MIN_SCORE_PACKETS:
            self._embedded_at = 0
        elif self._speech_packets >= due and not self._embedding:
            self._embedding = True
            self._embedded_at = self._speech_packets
            recent = b"".join(self._window)[-int(EMBED_WINDOW_S * SAMPLE_RATE) * 2 :]
            self._spawn(self._embed_recent(recent, self._utterance), "gate_embed")
        if self._recent is None:
            return None, None
        return _cosine(self._recent, self._voiceprint), _cosine(
            self._recent, self.trend_voiceprint()
        )

    async def _embed_recent(self, audio: bytes, utterance: int) -> None:
        try:
            vector = await self._embed(audio)
            if vector is not None and utterance == self._utterance:
                self._recent = vector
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
        """Builds the BSRNN input now (the history moves on) and separates it off the loop."""
        import numpy as np

        try:
            history = list(self._history)
            n = len(request.packets)
            end = next(
                i
                for i in range(len(history), n - 1, -1)
                if all(a is b for a, b in zip(history[i - n : i], request.packets, strict=True))
            )
            context = b"".join(history[: end - n])[-int(TSE_CONTEXT_S * SAMPLE_RATE) * 2 :]
            stretch = b"".join(request.packets)
            mix = np.frombuffer(context + stretch, dtype="<i2").astype(np.float32) / 32768.0
            enrolment = b"".join(self._enrolled)[-int(ENROL_S * SAMPLE_RATE) * 2 :]
            enroll = np.frombuffer(enrolment, dtype="<i2").astype(np.float32) / 32768.0
        except Exception:  # noqa: BLE001 - never leave a request unanswered
            logger.exception("voice gate TSE input failed")
            self._emit(self.gate.separated(request.id, None))
            return
        self._spawn(
            self._separate(request.id, mix, enroll, len(context) // 2, len(stretch) // 2),
            "gate_tse",
        )

    async def _separate(self, request_id: int, mix: Any, enroll: Any, skip: int, n: int) -> None:
        import numpy as np

        pcm = None
        submitted = time.monotonic()
        began: list[float] = []  # when the TSE thread took the call (queue wait before it)

        def call() -> Any:
            began.append(time.monotonic())
            return self.separator.separate(mix, enroll)

        error_name = None
        try:
            future = asyncio.get_running_loop().run_in_executor(self._tse_pool, call)
            out = await asyncio.wait_for(future, TSE_TIMEOUT_S)
            part = np.asarray(out, dtype=np.float32)[skip : skip + n]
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
                    "ok": pcm is not None,
                    "ms": round((now - start) * 1000.0),
                    "wait_ms": round((start - submitted) * 1000.0),
                    "error": error_name,
                }
            )
        if error_name is not None:
            call_info = self.tse_calls[-1]
            logger.warning(
                "voice gate TSE failed after %d ms (waited %d ms for the TSE thread): %s",
                call_info["ms"] + call_info["wait_ms"],
                call_info["wait_ms"],
                error_name,
            )
        self._emit(self.gate.separated(request_id, pcm))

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
            if out.forward:
                await self.on_pcm(out.pcm, out.accepted, out.reason)
                try:
                    self.console.forwarded(out.pcm, out.accepted)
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
            "vad": round(pending.vad, 3),
            "guest_asd": _round(s.guest_asd),
            "guest_visible": s.guest_visible,
            "others_talking": s.others_talking,
            "playing": s.playing,
            "guest_voice": _round(s.guest_voice),
            "trend_voice": _round(s.trend_voice),
            "guest_sync": _round(s.guest_sync),
            "sync_raw": _round(pending.sync_raw),
            "voiceprint_ready": self.gate.voiceprint_ready,
            "tse_ready": self.gate.tse_ready,
            "enrol_resets": self.enrol_resets,
            "delay_ms": round(max(0.0, handed - pending.arrival) * 1000.0, 1),
            "late": out.late,  # held or queued: its delay is not the live delay
            "dropped": self.dropped,
            "rms_dbfs": pending.rms_dbfs,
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
        """One av-worker.log line per guest with every separation's times (numbers only)."""
        if not self.tse_calls:
            return
        ok = sum(c["ok"] for c in self.tse_calls)
        print(
            f"[gate_session] TSE calls this guest: {len(self.tse_calls)} (ok {ok}, failed "
            f"{len(self.tse_calls) - ok}); run ms: {[c['ms'] for c in self.tse_calls]}; "
            f"queue wait ms: {[c['wait_ms'] for c in self.tse_calls]}",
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


def tse_executor(separator: Any) -> ThreadPoolExecutor:
    """The worker's one TSE thread, warmed by a call on itself, shared by every guest.

    BSRNN's first call on a thread costs ~940 ms against ~255 ms after (2026-11-13, RTX 3060 with
    the kiosk running): a warm-up on another thread does not carry over, and a new thread per
    guest made each guest's first separation miss the 1.2 s timeout.
    """
    import numpy as np

    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gate-tse")
    started = time.monotonic()
    try:
        pool.submit(
            separator.separate,
            np.zeros(SAMPLE_RATE, dtype=np.float32),
            np.zeros(int(ENROL_S * SAMPLE_RATE), dtype=np.float32),
        ).result()
        print(
            f"[gate_session] TSE thread warmed in {(time.monotonic() - started) * 1000:.0f} ms",
            file=sys.stderr,
            flush=True,
        )
    except Exception:  # noqa: BLE001 - an unwarmed thread still works, only slower once
        logger.exception("voice gate TSE warm-up failed")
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
