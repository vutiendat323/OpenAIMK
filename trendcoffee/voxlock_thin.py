"""Always-On VoxLock v2 + Thin Gate for the nearby kiosk guest (`TREND_VOICE_GATE=voxlock_thin`).

Designed for the "khách đứng gần" scenario where hard onset holds, binary VAD cut-offs, and
raw-mix CAM++ rejections chop real Vietnamese words:

- Phase 1 (0..3 s before enrolment): 0 ms hold continuous passthrough while passively collecting
  3.0 s of clean solo guest speech (`guest_asd >= 0.70`, not playing, no other face talking, and
  Silero VAD speech when loaded — Silero is NEVER used to drop/zero forwarded audio).
- Phase 2 (after 3 s enrolment): Always-On contiguous 40 ms causal VoxLock v2 streaming with
  1 look-ahead packet (40 ms >= 24 ms OLA lag; ~9 ms GPU per 40 ms packet on RTX 3060).
- Only three lightweight guards:
  1. Distance grace (`DISTANCE_GRACE_S = 1.2 s`): transient track loss never cuts speech.
  2. Playback barge-in (`kept_barge_in`): only on audible guest speech (`>= -34 dBFS`, `asd >= 0.70`).
  3. Soft still-face leak guard: `-20 dB` attenuation only after `1.0 s` of continuous
     `guest_asd <= 0.15` while another face is talking (never hard-zero, never solo oblique cuts).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import statistics
import sys
import time
from array import array
from collections import deque
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .gate_console import GateConsole, TargetAudioMonitor
from .gate_fade import EdgeFader
from .voice_gate import PACKET_BYTES, VALID_PACKET_BYTES

logger = logging.getLogger("trendcoffee.voxlock_thin")

SAMPLE_RATE = 16000
ENROL_S = 3.0
ENROL_BYTES = int(ENROL_S * SAMPLE_RATE * 2)  # 96_000 bytes = 48_000 int16 samples
ENROL_MIN_ASD = 0.70
ENROL_MIN_DBFS = -36.0
ENROL_VAD_MIN = 0.30
DISTANCE_GRACE_S = 1.2
STILL_FACE_GRACE_S = 1.0
STILL_FACE_ASD_MAX = 0.15
STILL_FACE_GAIN = 0.10  # -20 dB soft attenuation
ACTIVE_OUT_DBFS = -42.0
BARGE_OUT_DBFS = -34.0
PRE_ENROL_ACTIVE_DBFS = -28.0
ASD_WAIT_S = 0.04
TSE_TIMEOUT_S = 0.5
HISTORY_S = 2.0
NEAR_FACE_M = 0.8
MOUTH_ACTIVE = 0.50
ASD_LIPS = 0.50


@dataclass
class _Staged:
    pcm: bytes
    span: Any
    t: float
    arrival: float
    playing: bool
    rms: float
    vad_prob: float | None
    guest_asd: float | None
    guest_visible: bool
    others_talking: bool


class ThinVoxLockSession:
    """One guest's Always-On VoxLock v2 session with minimal, non-chopping guards."""

    def __init__(
        self,
        owner: int | None,
        bridge: Any,
        faces: Any,
        separator: Any,
        on_pcm: Callable[[bytes, bool, str], Awaitable[None]],
        on_decision: Callable[[dict], None],
        *,
        vad: Any = None,
        log_dir: Path | None = None,
        monitor: TargetAudioMonitor | None = None,
        tse_pool: ThreadPoolExecutor | None = None,
        stay_m: float | None = None,
        packet_bytes: int = PACKET_BYTES,
    ) -> None:
        self.owner = owner
        self.bridge = bridge
        self.faces = faces
        self.separator = separator
        self.vad = vad
        self._base_vad_hangover = getattr(vad, "hangover_packets", None)
        self.on_pcm = on_pcm
        self.on_decision = on_decision
        self._log_dir = log_dir
        self.stay_m = stay_m
        self._owns_tse_pool = tse_pool is None
        self._tse_pool = tse_pool or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="thin-tse"
        )
        self.gate = SimpleNamespace(voiceprint_ready=False, tse_ready=False, owner=owner)
        self._fader = EdgeFader()
        self._inbox: asyncio.Queue[tuple[bytes, Any, float, bool]] = asyncio.Queue()
        self._playing = False
        self._seen_packet = False
        self._last_t = -math.inf
        self._last_near_t: float | None = None
        self._enrolled: list[bytes] = []
        self._enrolled_bytes = 0
        self._enrol_complete = False
        self._enroll_audio: Any = None
        self._voxlock_ready = False
        self._staged: _Staged | None = None
        self._contiguous = False
        self._still_run = 0
        self._tse_ms: list[float] = []
        self._tse_ok = 0
        self._tse_total = 0
        self._tasks: set[asyncio.Task] = set()
        self._runner: asyncio.Task | None = None
        self._log = None
        self.console = GateConsole(self, monitor)
        bridge.console = self.console
        self._configure_packet_size(packet_bytes)

    def _configure_packet_size(self, packet_bytes: int) -> None:
        self._packet_bytes = packet_bytes
        self._packet_s = (packet_bytes // 2) / SAMPLE_RATE
        packet_ms = round(self._packet_s * 1000)
        scale = max(1, round(80 / packet_ms))
        self._still_face_packets = max(1, round(STILL_FACE_GRACE_S / self._packet_s))
        self._history: deque[bytes] = deque(maxlen=max(1, round(HISTORY_S / self._packet_s)))
        if self.vad is not None and isinstance(self._base_vad_hangover, int):
            self.vad.hangover_packets = self._base_vad_hangover * scale

    @property
    def playing(self) -> bool:
        return self._playing

    @property
    def enrolled_s(self) -> float:
        return self._enrolled_bytes / (2 * SAMPLE_RATE)

    def playback(self, playing: bool) -> None:
        self._playing = playing

    def set_owner(self, track_id: int | None) -> None:
        self.owner = track_id
        self.gate.owner = track_id
        self._contiguous = False
        self._still_run = 0
        if track_id is not None:
            self._last_near_t = None
        self.bridge.pin(track_id)

    def media_missing(self, now: float) -> list[str]:
        missing = []
        if not self.bridge.ready:
            missing.append("asd_bridge_not_ready")
        if not self.faces.fresh(now, max_age=1.0):
            missing.append("faces_stale")
        elif self.faces.anchor(now, NEAR_FACE_M) is None:
            missing.append("no_live_face_within_0.8m")
        if self._runner is None or self._runner.done():
            missing.append("gate_tasks_stopped")
        return missing

    async def start(self) -> None:
        if self.vad is not None and hasattr(self.vad, "reset"):
            self.vad.reset()
        self._open_log()
        await self.bridge.start()
        self.bridge.pin(self.owner)
        self._runner = self._spawn(self._run(), "voxlock_thin_run")

    def push_audio(self, pcm: bytes) -> None:
        if len(pcm) not in VALID_PACKET_BYTES:
            return
        if not self._seen_packet:
            self._seen_packet = True
            if len(pcm) != self._packet_bytes:
                self._configure_packet_size(len(pcm))
        elif len(pcm) != self._packet_bytes:
            return
        span = self.bridge.offer(pcm, SAMPLE_RATE, 1)
        self._inbox.put_nowait((pcm, span, time.monotonic(), self._playing))
        try:
            self.console.audio(pcm)
        except Exception:  # noqa: BLE001 - telemetry must not stop audio
            logger.exception("voxlock_thin console audio failed")

    async def close(self) -> None:
        tasks = [t for t in (self._runner, *self._tasks) if t is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.to_thread(self.console.close)
        self._runner = None
        self._tasks.clear()
        self._staged = None
        self._contiguous = False
        if self._owns_tse_pool:
            self._tse_pool.shutdown(wait=False, cancel_futures=True)
            if hasattr(self.separator, "clear_session"):
                self.separator.clear_session()
        elif hasattr(self.separator, "clear_session"):
            with contextlib.suppress(RuntimeError):
                self._tse_pool.submit(self.separator.clear_session)
        p50 = round(statistics.median(self._tse_ms), 1) if self._tse_ms else 0.0
        print(
            f"[voxlock_thin] calls {self._tse_total} (ok {self._tse_ok}, p50 {p50} ms); "
            f"enrolled {self.enrolled_s:.2f} s",
            file=sys.stderr,
            flush=True,
        )
        if self._log is not None:
            self._log.close()
            self._log = None
        await self.bridge.close()

    # Main loop ---------------------------------------------------------------------------------

    async def _run(self) -> None:
        while True:
            pcm, span, arrival, playing = await self._inbox.get()
            await self._step(pcm, span, arrival, playing)

    async def _step(self, pcm: bytes, span: Any, arrival: float, playing: bool) -> None:
        rms = _rms_dbfs(pcm)
        if self.vad is not None:
            vad_speech = bool(self.vad.packet(pcm))
            raw_prob = getattr(self.vad, "last_probability", None)
            vad_prob = None if raw_prob is None else float(raw_prob)
        else:
            vad_speech, vad_prob = any(pcm), None

        owner = self.owner
        bridge_flushed = not getattr(self.bridge, "_pending", b"")
        if (
            owner is not None
            and self._inbox.empty()
            and bridge_flushed
            and (vad_speech or not self._voxlock_ready)
        ):
            await self.bridge.wait_for_evidence(
                self.faces, span.start, span.end, timeout=ASD_WAIT_S, track_id=owner
            )
            owner = self.owner

        guest_asd, guest_visible, owner_near, others_talking = self._face_signals(owner, span)
        if self._last_near_t is None and owner is not None:
            self._last_near_t = span.start
        if owner_near or (self.stay_m is None and owner is not None):
            self._last_near_t = span.start
        outside = owner is None or (
            self.stay_m is not None
            and self._last_near_t is not None
            and (span.start - self._last_near_t) > DISTANCE_GRACE_S
        )

        self._maybe_enrol(
            pcm,
            rms=rms,
            owner_near=owner_near,
            playing=playing,
            others_talking=others_talking,
            guest_asd=guest_asd,
            vad_speech=vad_speech,
            vad_prob=vad_prob,
        )

        t = max(span.start, self._last_t + 1e-6)
        self._last_t = t

        if outside:
            if self._staged is not None:
                await self._flush_staged_silence()
            self._contiguous = False
            self._still_run = 0
            out_pcm = self._fader.shape(t, bytes(len(pcm)), False, None)
            await self._emit_packet(
                out_pcm,
                t=t,
                arrival=arrival,
                accepted=False,
                reason="silenced_outside_range",
                rms=rms,
                out_rms=-96.0,
                vad_prob=vad_prob,
                guest_asd=guest_asd,
                guest_visible=guest_visible,
                others_talking=others_talking,
                playing=playing,
                tse_kind=None,
                tse_ms=None,
            )
            return

        if not self._voxlock_ready:
            self._history.append(pcm)
            if (
                playing
                and guest_asd is not None
                and guest_asd >= ENROL_MIN_ASD
                and (vad_speech or rms >= PRE_ENROL_ACTIVE_DBFS)
            ):
                accepted, reason = True, "kept_barge_in"
            elif not playing and (
                vad_speech
                or (guest_asd is not None and guest_asd >= ASD_LIPS)
                or rms >= PRE_ENROL_ACTIVE_DBFS
            ):
                accepted, reason = True, "thin_pre_enrol"
            else:
                accepted, reason = False, "thin_idle"
            if accepted:
                out_pcm = self._fader.shape(t, pcm, True, pcm)
            else:
                out_pcm = pcm
                self._fader.passthrough(t, self._packet_s)
            await self._emit_packet(
                out_pcm,
                t=t,
                arrival=arrival,
                accepted=accepted,
                reason=reason,
                rms=rms,
                out_rms=rms,
                vad_prob=vad_prob,
                guest_asd=guest_asd,
                guest_visible=guest_visible,
                others_talking=others_talking,
                playing=playing,
                tse_kind=None,
                tse_ms=None,
            )
            return

        current = _Staged(
            pcm=pcm,
            span=span,
            t=t,
            arrival=arrival,
            playing=playing,
            rms=rms,
            vad_prob=vad_prob,
            guest_asd=guest_asd,
            guest_visible=guest_visible,
            others_talking=others_talking,
        )
        if self._staged is not None:
            await self._process_staged(lookahead=current)
        self._staged = current

    async def _flush_staged_silence(self) -> None:
        staged = self._staged
        self._staged = None
        if staged is None:
            return
        out_pcm = self._fader.shape(staged.t, bytes(len(staged.pcm)), False, None)
        await self._emit_packet(
            out_pcm,
            t=staged.t,
            arrival=staged.arrival,
            accepted=False,
            reason="silenced_outside_range",
            rms=staged.rms,
            out_rms=-96.0,
            vad_prob=staged.vad_prob,
            guest_asd=staged.guest_asd,
            guest_visible=staged.guest_visible,
            others_talking=staged.others_talking,
            playing=staged.playing,
            tse_kind=None,
            tse_ms=None,
        )

    async def _process_staged(self, *, lookahead: _Staged) -> None:
        import numpy as np

        staged = self._staged
        assert staged is not None
        arr = np.frombuffer(staged.pcm, dtype="<i2").astype(np.float32) / 32768.0
        la = np.frombuffer(lookahead.pcm, dtype="<i2").astype(np.float32) / 32768.0
        ctx = None
        if not self._contiguous:
            context_s = float(getattr(self.separator, "context_s", 0.48))
            ctx_bytes = b"".join(self._history)[-int(context_s * SAMPLE_RATE) * 2 :]
            ctx = np.frombuffer(ctx_bytes, dtype="<i2").astype(np.float32) / 32768.0
        contiguous = self._contiguous
        self._tse_total += 1
        started = time.monotonic()
        fallback = False

        def call() -> Any:
            return self.separator.separate_stream(
                arr, la, self._enroll_audio, context=ctx, contiguous=contiguous
            )

        try:
            future = asyncio.get_running_loop().run_in_executor(self._tse_pool, call)
            out = await asyncio.wait_for(future, TSE_TIMEOUT_S)
            part = np.asarray(out, dtype=np.float32).reshape(-1)
            if len(part) != len(arr) or not np.isfinite(part).all():
                raise ValueError("non-finite or mis-sized VoxLock output")
            out_pcm = np.clip(np.round(part * 32768.0), -32768, 32767).astype("<i2").tobytes()
            self._contiguous = True
            self._tse_ok += 1
            tse_ms = round((time.monotonic() - started) * 1000, 2)
            self._tse_ms.append(tse_ms)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - fall back to raw packet, never drop speech
            logger.warning(
                "voxlock_thin separation failed (%s: %s); falling back", type(error).__name__, error
            )
            self._contiguous = False
            out_pcm = staged.pcm
            fallback = True
            tse_ms = round((time.monotonic() - started) * 1000, 2)

        eff_asd = self._refresh_asd(staged, lookahead)
        if (
            staged.guest_visible
            and eff_asd is not None
            and eff_asd <= STILL_FACE_ASD_MAX
            and staged.others_talking
        ):
            self._still_run += 1
        else:
            self._still_run = 0
        if self._still_run >= self._still_face_packets:
            out_pcm = _scale_pcm(out_pcm, STILL_FACE_GAIN)

        out_rms = _rms_dbfs(out_pcm)
        if (
            staged.playing
            and out_rms >= BARGE_OUT_DBFS
            and eff_asd is not None
            and eff_asd >= ENROL_MIN_ASD
        ):
            accepted, reason = True, "kept_barge_in"
        elif out_rms >= ACTIVE_OUT_DBFS:
            accepted = True
            reason = "voxlock_fallback" if fallback else "voxlock_stream"
        else:
            accepted, reason = False, "thin_idle"

        if accepted:
            shaped = self._fader.shape(staged.t, out_pcm, True, out_pcm)
        else:
            shaped = out_pcm
            self._fader.passthrough(staged.t, self._packet_s)

        self._history.append(staged.pcm)
        await self._emit_packet(
            shaped,
            t=staged.t,
            arrival=staged.arrival,
            accepted=accepted,
            reason=reason,
            rms=staged.rms,
            out_rms=out_rms,
            vad_prob=staged.vad_prob,
            guest_asd=eff_asd,
            guest_visible=staged.guest_visible,
            others_talking=staged.others_talking,
            playing=staged.playing,
            tse_kind=None if fallback else "voxlock",
            tse_ms=tse_ms,
        )

    # Enrolment ---------------------------------------------------------------------------------

    def _maybe_enrol(
        self,
        pcm: bytes,
        *,
        rms: float,
        owner_near: bool,
        playing: bool,
        others_talking: bool,
        guest_asd: float | None,
        vad_speech: bool,
        vad_prob: float | None,
    ) -> None:
        if self._enrol_complete or self.separator is None:
            return
        vad_ok = (
            self.vad is None or vad_speech or (vad_prob is not None and vad_prob >= ENROL_VAD_MIN)
        )
        if (
            owner_near
            and not playing
            and not others_talking
            and guest_asd is not None
            and guest_asd >= ENROL_MIN_ASD
            and rms >= ENROL_MIN_DBFS
            and vad_ok
        ):
            self._enrolled.append(pcm)
            self._enrolled_bytes += len(pcm)
            if self._enrolled_bytes >= ENROL_BYTES:
                self._enrol_complete = True
                raw = b"".join(self._enrolled)[-ENROL_BYTES:]
                self._spawn(self._prewarm(raw), "voxlock_thin_prewarm")

    async def _prewarm(self, raw_enrolment: bytes) -> None:
        import numpy as np

        enroll = np.frombuffer(raw_enrolment, dtype="<i2").astype(np.float32) / 32768.0
        self._enroll_audio = enroll
        try:
            if hasattr(self.separator, "prepare_enrolment"):
                await asyncio.get_running_loop().run_in_executor(
                    self._tse_pool, self.separator.prepare_enrolment, enroll
                )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - retry on next separation if needed
            logger.exception("voxlock_thin enrolment pre-warm failed")
            return
        self._voxlock_ready = True
        self.gate.tse_ready = True
        self.gate.voiceprint_ready = True

    # Vision evidence ---------------------------------------------------------------------------

    def _face_signals(self, owner: int | None, span: Any) -> tuple[float | None, bool, bool, bool]:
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
        owner_near = False
        others_talking = False
        limit = self.stay_m
        if fresh:
            for track in self.faces.tracks_at(span.start):
                tid = track.get("track_id")
                if tid is None:
                    continue
                dist = track.get("distance_m")
                if tid == owner:
                    if limit is None:
                        owner_near = bool(guest_visible)
                    else:
                        owner_near = (
                            type(dist) in (int, float)
                            and 0 < dist < limit
                            and self.faces.present(tid, t0, t1)
                        )
                    continue
                asd = None
                if stream_id is not None and span.stream_id == stream_id:
                    asd = self.faces.active_speaker(
                        tid, span.start, span.end, stream_id=stream_id, now=now
                    )
                    if asd is None and self._packet_s < 0.08:
                        asd = self.faces.active_speaker(
                            tid,
                            span.start - self._packet_s,
                            span.end - self._packet_s,
                            stream_id=stream_id,
                            now=now,
                        )
                if asd is None:
                    mouth = self.faces.mouth(tid, t0, t1)
                    talking = mouth is not None and mouth >= MOUTH_ACTIVE
                else:
                    talking = asd >= ASD_LIPS
                others_talking |= talking
        if owner is not None and limit is None:
            owner_near = bool(guest_visible)
        return guest_asd, bool(guest_visible), owner_near, others_talking

    def _refresh_asd(self, staged: _Staged, lookahead: _Staged) -> float | None:
        owner, stream_id = self.owner, self.bridge.stream_id
        now = time.time()
        scores: list[float] = []
        if owner is not None and stream_id is not None:
            for sp in (staged.span, lookahead.span):
                if sp.stream_id != stream_id:
                    continue
                with contextlib.suppress(Exception):
                    val = self.faces.active_speaker(
                        owner, sp.start, sp.end, stream_id=stream_id, now=now
                    )
                    if val is not None:
                        scores.append(val)
        if scores:
            return max(scores)
        fallbacks = [a for a in (staged.guest_asd, lookahead.guest_asd) if a is not None]
        return max(fallbacks) if fallbacks else None

    # Output & logging --------------------------------------------------------------------------

    async def _emit_packet(
        self,
        pcm: bytes,
        *,
        t: float,
        arrival: float,
        accepted: bool,
        reason: str,
        rms: float,
        out_rms: float,
        vad_prob: float | None,
        guest_asd: float | None,
        guest_visible: bool,
        others_talking: bool,
        playing: bool,
        tse_kind: str | None,
        tse_ms: float | None,
    ) -> None:
        await self.on_pcm(pcm, accepted, reason)
        try:
            self.console.forwarded(pcm, accepted)
        except Exception:  # noqa: BLE001 - monitor must not stop audio
            logger.exception("voxlock_thin monitor playback failed")
        if not accepted and reason == "thin_idle":
            return
        record = {
            "t": round(t, 3),
            "owner": self.owner,
            "reason": reason,
            "accepted": accepted,
            "rms_dbfs": rms,
            "out_rms_dbfs": out_rms,
            "vad": _round(vad_prob),
            "guest_asd": _round(guest_asd),
            "guest_visible": guest_visible,
            "others_talking": others_talking,
            "playing": playing,
            "tse_ready": self._voxlock_ready,
            "tse_kind": tse_kind,
            "tse_ms": tse_ms,
            "enrolled_s": round(self.enrolled_s, 2),
            "delay_ms": round((time.monotonic() - arrival) * 1000, 1),
        }
        if self._log is not None:
            try:
                self._log.write(json.dumps(record) + "\n")
                self._log.flush()
            except OSError:
                logger.exception("voxlock_thin log write failed")
                self._log = None
        try:
            self.console.decided(record)
        except Exception:  # noqa: BLE001 - telemetry must not stop audio
            logger.exception("voxlock_thin console decision failed")
        self.on_decision(record)

    def _open_log(self) -> None:
        if self._log_dir is None:
            return
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%H%M%S")
            self._log = (self._log_dir / f"thin-{stamp}-{self.owner}.jsonl").open("a")
        except OSError:
            logger.exception("voxlock_thin log open failed")

    def _spawn(self, coroutine: Awaitable[Any], name: str) -> asyncio.Task:
        task = asyncio.get_running_loop().create_task(coroutine, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.error("voxlock_thin task %s failed", task.get_name(), exc_info=task.exception())


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def _scale_pcm(pcm: bytes, gain: float) -> bytes:
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    for i, s in enumerate(samples):
        samples[i] = max(-32768, min(32767, round(s * gain)))
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


def _rms_dbfs(pcm: bytes) -> float:
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return -96.0
    mean = sum(x * x for x in samples) / len(samples)
    return round(max(-96.0, 10 * math.log10(max(mean, 1e-12) / 32768.0**2)), 1)
