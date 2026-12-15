"""Continuous VoxLock v2 streaming for voxlock_native and voxlock_thin.

Designed for the "khách đứng gần" scenario where hard onset holds, binary VAD cut-offs, and
raw-mix CAM++ rejections chop real Vietnamese words:

- Phase 1 (before enrolment): 0 ms hold continuous passthrough while passively collecting
  3.0 s of clean solo guest speech (`guest_asd >= 0.70`, not playing, no other face talking, and
  Silero VAD speech when loaded — Silero is NEVER used to drop/zero forwarded audio).
- Phase 2 (after 3 s enrolment): Always-On contiguous 40 ms causal VoxLock v2 streaming with
  1 look-ahead packet (40 ms >= 24 ms OLA lag; ~9 ms GPU per 40 ms packet on RTX 3060).
  VoxLock carries its own hidden and cell states across contiguous packets, including silence.
- voxlock_native delegates turns to Realtime. Only the enrolment samples wait for vision.
- voxlock_thin adds local activity detection, edge fades and two guards:
  1. Distance grace (`DISTANCE_GRACE_S = 1.2 s`): transient track loss never cuts speech.
  2. Playback barge-in (`kept_barge_in`): only on audible guest speech (`>= -34 dBFS`, `asd >= 0.70`).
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
from collections import Counter, deque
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
ACTIVE_OUT_DBFS = -42.0
BARGE_OUT_DBFS = -34.0
PRE_ENROL_ACTIVE_DBFS = -28.0
ASD_WAIT_S = 0.04
TSE_TIMEOUT_S = 0.5
HISTORY_S = 2.0
NEAR_FACE_M = 0.8
MOUTH_ACTIVE = 0.50
ASD_LIPS = 0.50
# Audio-visual selective rescue for VoxLock LSTM suppression traps on onset/barge-in:
# probes a cloned _warm_state when Light-ASD confirms solo owner speech while
# continuous VoxLock is crushing loud input; commits only if fresh VoxLock recovers speech.
RESCUE_MIN_ASD = 0.70
RESCUE_MIN_IN_DBFS = -28.0
RESCUE_MAX_OUT_DBFS = -28.0
RESCUE_SUPPRESS_DB = 14.0
RESCUE_COOLDOWN_S = 0.48
DENOISE_QUEUE_MAX = 4  # bounded 2-stage buffer (4 * 40 ms = 160 ms) between CPU & GPU lanes
DENOISE_WARMUP_BYTES = 1280  # 40 ms = 640 samples (4 * 160-sample STFT hops)


def denoise_executor(denoiser: Any) -> ThreadPoolExecutor:
    """One dedicated CPU thread for a stateful denoiser, warmed on itself and shared across guests."""
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice-denoise")
    started = time.monotonic()

    def warm() -> None:
        if hasattr(denoiser, "denoise_pcm16"):
            denoiser.denoise_pcm16(bytes(DENOISE_WARMUP_BYTES))
        if hasattr(denoiser, "reset"):
            denoiser.reset()

    pool.submit(warm).result()
    print(
        f"[voxlock_thin] Denoiser thread warmed in {(time.monotonic() - started) * 1000:.0f} ms "
        f"({type(denoiser).__name__})",
        file=sys.stderr,
        flush=True,
    )
    return pool


@dataclass
class _Staged:
    pcm: bytes
    span: Any
    t: float
    arrival: float
    playing: bool
    rms: float
    vad_prob: float | None = None
    guest_asd: float | None = None
    guest_visible: bool = False
    others_talking: bool = False
    raw_rms: float | None = None
    denoise_ms: float | None = None


class ThinVoxLockSession:
    """One guest's Always-On VoxLock v2 session with minimal, non-chopping guards."""

    def __init__(
        self,
        owner: int | None,
        bridge: Any,
        faces: Any,
        separator: Any,
        on_pcm: Callable[[bytes, bool | None, str], Awaitable[None]],
        on_decision: Callable[[dict], None],
        *,
        vad: Any = None,
        denoiser: Any = None,
        native_turns: bool = False,
        log_dir: Path | None = None,
        monitor: TargetAudioMonitor | None = None,
        tse_pool: ThreadPoolExecutor | None = None,
        denoise_pool: ThreadPoolExecutor | None = None,
        stay_m: float | None = None,
        packet_bytes: int = PACKET_BYTES,
    ) -> None:
        self.owner = owner
        self.bridge = bridge
        self.faces = faces
        self.separator = separator
        self.denoiser = denoiser
        self.native_turns = native_turns
        self.vad = None if native_turns else vad
        self._base_vad_hangover = getattr(self.vad, "hangover_packets", None)
        self.on_pcm = on_pcm
        self.on_decision = on_decision
        self._log_dir = log_dir
        self.stay_m = stay_m
        self._owns_tse_pool = tse_pool is None
        self._tse_pool = tse_pool or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="thin-tse"
        )
        if denoiser is not None:
            self._owns_denoise_pool = denoise_pool is None
            self._denoise_pool: ThreadPoolExecutor | None = denoise_pool or ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="thin-denoise"
            )
        else:
            self._owns_denoise_pool = False
            self._denoise_pool = None
        self.gate = SimpleNamespace(voiceprint_ready=False, tse_ready=False, owner=owner)
        if not native_turns:
            self._fader = EdgeFader()
        self._enrol_candidates: deque[tuple[_Staged, dict]] = deque()
        self._enrol_counts: Counter[str] = Counter()
        self._inbox: asyncio.Queue[tuple[bytes, Any, float, bool]] = asyncio.Queue()
        self._denoised_q: asyncio.Queue[tuple[bytes, Any, float, bool, float, float | None]] = (
            asyncio.Queue(maxsize=DENOISE_QUEUE_MAX)
        )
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
        self._tse_ms: list[float] = []
        self._tse_ok = 0
        self._tse_total = 0
        self._tse_rescues = 0
        self._last_rescue_t = -math.inf
        self._denoise_ms: list[float] = []
        self._tasks: set[asyncio.Task] = set()
        self._denoise_runner: asyncio.Task | None = None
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
        if track_id != self.owner:
            self._skip_pending("owner_changed")
        self.owner = track_id
        self.gate.owner = track_id
        if not self.native_turns:
            self._contiguous = False
        if track_id is not None:
            self._last_near_t = None
        self.bridge.pin(track_id)

    def media_missing(self, now: float) -> list[str]:
        missing = []
        if not self.native_turns and not self.bridge.ready:
            missing.append("asd_bridge_not_ready")
        if not self.faces.fresh(now, max_age=1.0):
            missing.append("faces_stale")
        elif self.faces.anchor(now, NEAR_FACE_M) is None:
            missing.append("no_live_face_within_0.8m")
        runners = (
            (self._runner, self._denoise_runner) if self.denoiser is not None else (self._runner,)
        )
        if any(task is None or task.done() for task in runners):
            missing.append("gate_tasks_stopped")
        return missing

    async def start(self) -> None:
        if self.vad is not None and hasattr(self.vad, "reset"):
            self.vad.reset()
        if self.denoiser is not None and hasattr(self.denoiser, "reset"):
            assert self._denoise_pool is not None
            await asyncio.get_running_loop().run_in_executor(
                self._denoise_pool, self.denoiser.reset
            )
        self._open_log()
        await self.bridge.start()
        self.bridge.pin(self.owner)
        if self.denoiser is not None:
            self._denoise_runner = self._spawn(self._run_denoise(), "voxlock_thin_denoise")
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
        # Ordered teardown: stop Stage 1 producer before Stage 2 consumer and background tasks.
        if self._denoise_runner is not None:
            self._denoise_runner.cancel()
            await asyncio.gather(self._denoise_runner, return_exceptions=True)
            self._denoise_runner = None
        tasks = list(dict.fromkeys(t for t in (self._runner, *self._tasks) if t is not None))
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.to_thread(self.console.close)
        self._runner = None
        self._tasks.clear()
        self._skip_pending("session_closed")
        self._staged = None
        self._contiguous = False
        while not self._denoised_q.empty():
            self._denoised_q.get_nowait()
        if self._denoise_pool is not None:
            if self.denoiser is not None and hasattr(self.denoiser, "reset"):
                with contextlib.suppress(RuntimeError, TimeoutError):
                    await asyncio.wait_for(
                        asyncio.get_running_loop().run_in_executor(
                            self._denoise_pool, self.denoiser.reset
                        ),
                        TSE_TIMEOUT_S,
                    )
            if self._owns_denoise_pool:
                self._denoise_pool.shutdown(wait=False, cancel_futures=True)
        if self._owns_tse_pool:
            if hasattr(self.separator, "clear_session"):
                with contextlib.suppress(RuntimeError, TimeoutError):
                    await asyncio.wait_for(
                        asyncio.get_running_loop().run_in_executor(
                            self._tse_pool, self.separator.clear_session
                        ),
                        TSE_TIMEOUT_S,
                    )
            self._tse_pool.shutdown(wait=False, cancel_futures=True)
        else:
            if hasattr(self.separator, "clear_session"):
                with contextlib.suppress(RuntimeError):
                    self._tse_pool.submit(self.separator.clear_session)
        p50 = round(statistics.median(self._tse_ms), 1) if self._tse_ms else 0.0
        denoise_info = (
            f"; denoise p50 {round(statistics.median(self._denoise_ms), 1)} ms"
            if self._denoise_ms
            else ""
        )
        print(
            f"[voxlock_{'native' if self.native_turns else 'thin'}] "
            f"calls {self._tse_total} (ok {self._tse_ok}, rescues {self._tse_rescues}, "
            f"p50 {p50} ms){denoise_info}; enrolled {self.enrolled_s:.2f} s",
            file=sys.stderr,
            flush=True,
        )
        if self._enrol_counts:
            print(
                f"[voxlock_native] enrolment {dict(self._enrol_counts)}",
                file=sys.stderr,
                flush=True,
            )
        if self._log is not None:
            self._log.close()
            self._log = None
        await self.bridge.close()

    # Main loop ---------------------------------------------------------------------------------

    async def _run_denoise(self) -> None:
        """Stage 1 (CPU lane): denoise incoming raw packets into the bounded inter-stage queue."""
        while True:
            pcm, span, arrival, playing = await self._inbox.get()
            raw_rms = _rms_dbfs(pcm)
            cleaned, denoise_ms = await self._denoise(pcm)
            await self._denoised_q.put((cleaned, span, arrival, playing, raw_rms, denoise_ms))

    async def _run(self) -> None:
        """Stage 2 (GPU lane): consume denoised packets (or raw inbox when no denoiser is set)."""
        if self.denoiser is not None:
            while True:
                pcm, span, arrival, playing, raw_rms, denoise_ms = await self._denoised_q.get()
                await self._step_denoised(
                    pcm, span, arrival, playing, raw_rms=raw_rms, denoise_ms=denoise_ms
                )
        while True:
            pcm, span, arrival, playing = await self._inbox.get()
            raw_rms = _rms_dbfs(pcm)
            await self._step_denoised(pcm, span, arrival, playing, raw_rms=raw_rms, denoise_ms=None)

    async def _denoise(self, pcm: bytes) -> tuple[bytes, float | None]:
        if self.denoiser is None:
            return pcm, None
        pool = self._denoise_pool
        assert pool is not None
        started = time.monotonic()
        try:
            future = asyncio.get_running_loop().run_in_executor(
                pool, self.denoiser.denoise_pcm16, pcm
            )
            cleaned = await asyncio.wait_for(future, TSE_TIMEOUT_S)
            if not isinstance(cleaned, (bytes, bytearray)) or len(cleaned) != len(pcm):
                raise ValueError("mis-sized denoiser output")
            elapsed = round((time.monotonic() - started) * 1000, 2)
            self._denoise_ms.append(elapsed)
            return bytes(cleaned), elapsed
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - fall back to raw packet, never stop audio
            logger.warning(
                "DPDFNet denoise failed (%s: %s); falling back to raw packet",
                type(error).__name__,
                error,
            )
            return pcm, None

    async def _step(self, pcm: bytes, span: Any, arrival: float, playing: bool) -> None:
        raw_rms = _rms_dbfs(pcm)
        pcm, denoise_ms = await self._denoise(pcm)
        await self._step_denoised(
            pcm, span, arrival, playing, raw_rms=raw_rms, denoise_ms=denoise_ms
        )

    async def _step_denoised(
        self,
        pcm: bytes,
        span: Any,
        arrival: float,
        playing: bool,
        *,
        raw_rms: float,
        denoise_ms: float | None,
    ) -> None:
        rms = _rms_dbfs(pcm)
        if self.native_turns:
            await self._step_native(
                _Staged(
                    pcm,
                    span,
                    span.start,
                    arrival,
                    playing,
                    rms,
                    raw_rms=raw_rms,
                    denoise_ms=denoise_ms,
                )
            )
            return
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
            and self._denoised_q.empty()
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
                raw_rms=raw_rms,
                denoise_ms=denoise_ms,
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
            raw_rms=raw_rms,
            denoise_ms=denoise_ms,
        )
        if self._staged is not None:
            await self._process_staged(lookahead=current)
        self._staged = current

    async def _step_native(self, current: _Staged) -> None:
        """Forward every packet. Only VoxLock needs a packet of lookahead."""
        guest_asd = guest_visible = others_talking = None
        if self._voxlock_ready:
            packet, self._staged = self._staged, current
            if packet is None:
                return
            out, out_rms, fallback, elapsed = await self._separate(packet, current)
            reason = "voxlock_fallback" if fallback else "voxlock_stream"
            # Vision is diagnostic only once the native stream is enrolled.
            try:
                guest_asd, guest_visible, _, others_talking = self._face_signals(
                    self.owner, packet.span
                )
            except Exception:  # noqa: BLE001 - telemetry must not interrupt audio
                logger.debug("VoxLock face telemetry unavailable", exc_info=True)
            if not fallback:
                (
                    out,
                    out_rms,
                    rescued,
                    extra_ms,
                    guest_asd,
                    others_talking,
                ) = await self._maybe_rescue(
                    packet,
                    current,
                    out,
                    out_rms,
                    guest_asd=guest_asd,
                    others_talking=others_talking,
                )
                if rescued:
                    reason = "voxlock_rescue"
                    elapsed = round(elapsed + extra_ms, 2)
        else:
            packet = current
            out, elapsed, reason = packet.pcm, None, "native_pre_enrol"
            out_rms = packet.rms

        self._history.append(packet.pcm)
        await self._emit_packet(
            out,
            t=packet.t,
            arrival=packet.arrival,
            accepted=None,  # No local speech verdict or guest activity timer update.
            reason=reason,
            rms=packet.rms,
            out_rms=out_rms,
            vad_prob=None,
            guest_asd=guest_asd,
            guest_visible=guest_visible,
            others_talking=others_talking,
            playing=packet.playing,
            tse_kind="voxlock" if reason in ("voxlock_stream", "voxlock_rescue") else None,
            tse_ms=elapsed,
            enrol_candidate=packet if reason == "native_pre_enrol" else None,
            raw_rms=packet.raw_rms,
            denoise_ms=packet.denoise_ms,
        )

    def _collect_native_enrolment(self, packet: _Staged, record: dict) -> None:
        from audio.domain.evidence import ASD_REREAD_LAG_SECS

        if self._enrol_complete or self.owner is None:
            reason = "enrol_complete" if self._enrol_complete else "no_owner"
            self._log_enrolment(record, "skipped", [reason])
            return
        # Only the disk row waits with its sample. PCM and live telemetry already went out.
        self._enrol_candidates.append((packet, record))
        if len(self._enrol_candidates) <= round(ASD_REREAD_LAG_SECS / self._packet_s):
            return
        sample, original = self._enrol_candidates.popleft()
        evidence = {}
        asd, visible, near, others = self._face_signals(self.owner, sample.span, evidence)
        reasons = self._maybe_enrol(
            sample.pcm,
            rms=sample.rms,
            owner_near=near,
            near_reason=evidence.pop("near_reason", "owner_not_near"),
            playing=sample.playing,
            others_talking=others,
            guest_asd=asd,
            vad_speech=False,
            vad_prob=None,
        )
        ages = getattr(self.bridge, "asd_age_ms", None)
        self._log_enrolment(
            original,
            "rejected" if reasons else "selected",
            reasons,
            **evidence,
            guest_asd=float(asd) if asd is not None else None,
            min_asd=ENROL_MIN_ASD,
            min_rms_dbfs=ENROL_MIN_DBFS,
            guest_visible=visible,
            owner_near=near,
            stay_m=self.stay_m,
            others_talking=others,
            latest_asd_latency_ms=round(ages[-1], 1) if ages else None,
            decision_delay_ms=round((time.monotonic() - sample.arrival) * 1000, 1),
        )
        if self._enrol_complete:
            self._skip_pending("enrol_complete")

    def _skip_pending(self, reason: str) -> None:
        while self._enrol_candidates:
            _, record = self._enrol_candidates.popleft()
            self._log_enrolment(record, "skipped", [reason])

    def _log_enrolment(self, record: dict, status: str, reasons: list[str], **evidence) -> None:
        self._enrol_counts[status] += 1
        self._enrol_counts.update(reasons)
        decision = {
            "status": status,
            "reasons": reasons,
            "enrolled_s": round(self.enrolled_s, 2),
            **evidence,
        }
        self._write_log({**record, "enrolment": decision})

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

    async def _separate(
        self, staged: _Staged, lookahead: _Staged
    ) -> tuple[bytes, float, bool, float]:
        import numpy as np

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
                "VoxLock separation failed (%s: %s); falling back", type(error).__name__, error
            )
            self._contiguous = False
            out_pcm = staged.pcm
            fallback = True
            tse_ms = round((time.monotonic() - started) * 1000, 2)

        out_rms = staged.rms if fallback else _rms_dbfs(out_pcm)
        return out_pcm, out_rms, fallback, tse_ms

    async def _maybe_rescue(
        self,
        staged: _Staged,
        lookahead: _Staged,
        out_pcm: bytes,
        out_rms: float,
        *,
        guest_asd: float | None = None,
        others_talking: bool | None = None,
    ) -> tuple[bytes, float, bool, float, float | None, bool | None]:
        """Unstick VoxLock's causal LSTM when visual ASD proves solo owner speech is crushed."""
        if (
            self.owner is None
            or not hasattr(self.separator, "rescue_stream")
            or staged.rms < RESCUE_MIN_IN_DBFS
            or out_rms > RESCUE_MAX_OUT_DBFS
            or out_rms > staged.rms - RESCUE_SUPPRESS_DB
            or (staged.t - self._last_rescue_t) < RESCUE_COOLDOWN_S
        ):
            return out_pcm, out_rms, False, 0.0, guest_asd, others_talking

        if guest_asd is None or others_talking is None:
            sig_asd, _, _, sig_others = self._face_signals(self.owner, staged.span)
            if guest_asd is None:
                guest_asd = sig_asd
            if others_talking is None:
                others_talking = sig_others
        if guest_asd is None:
            guest_asd = self._refresh_asd(staged, lookahead)
        if guest_asd is None or guest_asd < RESCUE_MIN_ASD or others_talking:
            return out_pcm, out_rms, False, 0.0, guest_asd, others_talking

        import numpy as np

        arr = np.frombuffer(staged.pcm, dtype="<i2").astype(np.float32) / 32768.0
        la = np.frombuffer(lookahead.pcm, dtype="<i2").astype(np.float32) / 32768.0
        cur = np.frombuffer(out_pcm, dtype="<i2").astype(np.float32) / 32768.0
        started = time.monotonic()

        def call() -> Any:
            return self.separator.rescue_stream(arr, la, self._enroll_audio, current_out=cur)

        try:
            future = asyncio.get_running_loop().run_in_executor(self._tse_pool, call)
            rescued_arr, committed = await asyncio.wait_for(future, TSE_TIMEOUT_S)
            extra_ms = round((time.monotonic() - started) * 1000, 2)
            if not committed:
                return out_pcm, out_rms, False, extra_ms, guest_asd, others_talking
            part = np.asarray(rescued_arr, dtype=np.float32).reshape(-1)
            if len(part) != len(arr) or not np.isfinite(part).all():
                return out_pcm, out_rms, False, extra_ms, guest_asd, others_talking
            rescued_pcm = np.clip(np.round(part * 32768.0), -32768, 32767).astype("<i2").tobytes()
            rescued_rms = _rms_dbfs(rescued_pcm)
            self._contiguous = True
            self._tse_rescues += 1
            self._last_rescue_t = staged.t
            logger.info(
                "VoxLock rescue at t=%.3f (asd=%.2f in=%.1f out=%.1f->%.1f dBFS, +%.1f ms)",
                staged.t,
                guest_asd,
                staged.rms,
                out_rms,
                rescued_rms,
                extra_ms,
            )
            return rescued_pcm, rescued_rms, True, extra_ms, guest_asd, others_talking
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - never break audio stream on rescue error
            logger.warning("VoxLock rescue failed (%s: %s)", type(error).__name__, error)
            return out_pcm, out_rms, False, 0.0, guest_asd, others_talking

    async def _process_staged(self, *, lookahead: _Staged) -> None:
        staged = self._staged
        assert staged is not None
        out_pcm, out_rms, fallback, tse_ms = await self._separate(staged, lookahead)
        eff_asd = self._refresh_asd(staged, lookahead)
        rescued = False
        if not fallback:
            out_pcm, out_rms, rescued, extra_ms, eff_asd, _ = await self._maybe_rescue(
                staged,
                lookahead,
                out_pcm,
                out_rms,
                guest_asd=eff_asd,
                others_talking=staged.others_talking,
            )
            if rescued:
                tse_ms = round(tse_ms + extra_ms, 2)
        if (
            staged.playing
            and out_rms >= BARGE_OUT_DBFS
            and eff_asd is not None
            and eff_asd >= ENROL_MIN_ASD
        ):
            accepted, reason = True, "kept_barge_in"
        elif out_rms >= ACTIVE_OUT_DBFS:
            accepted = True
            if rescued:
                reason = "voxlock_rescue"
            else:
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
            raw_rms=staged.raw_rms,
            denoise_ms=staged.denoise_ms,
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
        near_reason: str = "owner_not_near",
    ) -> list[str]:
        if self._enrol_complete or self.separator is None:
            return ["enrol_complete" if self._enrol_complete else "separator_missing"]
        # Use the same predicates for selection and diagnosis, including concurrent failures.
        reasons = []
        if not owner_near:
            reasons.append(near_reason)
        if playing:
            reasons.append("playing")
        if others_talking:
            reasons.append("others_talking")
        if guest_asd is None:
            reasons.append("asd_missing")
        elif not (guest_asd >= ENROL_MIN_ASD):
            reasons.append("asd_low")
        if not (rms >= ENROL_MIN_DBFS):
            reasons.append("rms_low")
        vad_ok = (
            self.vad is None or vad_speech or (vad_prob is not None and vad_prob >= ENROL_VAD_MIN)
        )
        if not vad_ok:
            reasons.append("vad_low")
        if reasons:
            return reasons
        self._enrolled.append(pcm)
        self._enrolled_bytes += len(pcm)
        if self._enrolled_bytes >= ENROL_BYTES:
            self._enrol_complete = True
            raw = b"".join(self._enrolled)[-ENROL_BYTES:]
            self._spawn(self._prewarm(raw), "voxlock_thin_prewarm")
        return reasons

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
        except Exception:  # noqa: BLE001 - keep the live audio flowing
            logger.exception("VoxLock enrolment pre-warm failed")
            if self.native_turns:
                # A failed embedding must not leave an entire session in passthrough.
                self._enroll_audio = None
                self._enrolled.clear()
                self._enrolled_bytes = 0
                self._enrol_complete = False
            return
        self._voxlock_ready = True
        self.gate.tse_ready = True
        self.gate.voiceprint_ready = True

    # Vision evidence ---------------------------------------------------------------------------

    def _face_signals(
        self, owner: int | None, span: Any, evidence: dict | None = None
    ) -> tuple[float | None, bool, bool, bool]:
        from audio.domain.evidence import VISION_WINDOW_SECS

        now = time.time()
        t0, t1 = span.start - VISION_WINDOW_SECS, span.end + VISION_WINDOW_SECS
        stream_id = self.bridge.stream_id
        guest_asd = None
        asd_source = "no_stream" if stream_id is None else "stream_mismatch"
        if owner is not None and stream_id is not None and span.stream_id == stream_id:
            guest_asd = self.faces.active_speaker(
                owner, span.start, span.end, stream_id=stream_id, now=now
            )
            asd_source = "current_packet" if guest_asd is not None else "missing"
            if guest_asd is None and self._packet_s < 0.08:
                guest_asd = self.faces.active_speaker(
                    owner,
                    span.start - self._packet_s,
                    span.end - self._packet_s,
                    stream_id=stream_id,
                    now=now,
                )
                if guest_asd is not None:
                    asd_source = "previous_packet"
        fresh = self.faces.fresh(now)
        guest_visible = owner is not None and fresh and self.faces.present(owner, t0, t1)
        owner_near = False
        owner_tracked = False
        distance = None
        others_talking = False
        other_mouth_active = False
        limit = self.stay_m
        if fresh:
            for track in self.faces.tracks_at(span.start):
                tid = track.get("track_id")
                if tid is None:
                    continue
                dist = track.get("distance_m")
                if tid == owner:
                    owner_tracked = True
                    valid = type(dist) in (int, float) and 0 < dist < math.inf
                    distance = dist if valid else None
                    if limit is not None:
                        owner_near = distance is not None and distance < limit and guest_visible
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
                    other_mouth_active |= mouth is not None and mouth >= MOUTH_ACTIVE
                elif asd >= ASD_LIPS:
                    others_talking = True
                    if evidence is not None:
                        evidence.setdefault("other_speech_sources", []).append("asd")
        # In native mode a bystander's mouth movement alone cannot veto the nearby guest.
        if not self.native_turns:
            others_talking |= other_mouth_active
        if owner is not None and limit is None:
            owner_near = bool(guest_visible)
        if evidence is not None:
            if not owner_near:
                if not fresh:
                    evidence["near_reason"] = "faces_stale"
                elif not guest_visible:
                    evidence["near_reason"] = "owner_not_visible"
                elif not owner_tracked:
                    evidence["near_reason"] = "owner_track_missing"
                elif distance is None:
                    evidence["near_reason"] = "distance_unknown"
                else:
                    evidence["near_reason"] = "outside_range"
            evidence.update(
                faces_fresh=fresh,
                owner_tracked=owner_tracked,
                distance_m=distance,
                asd_source=asd_source,
                other_mouth_active=other_mouth_active,
            )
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
        accepted: bool | None,
        reason: str,
        rms: float,
        out_rms: float,
        vad_prob: float | None,
        guest_asd: float | None,
        guest_visible: bool | None,
        others_talking: bool | None,
        playing: bool,
        tse_kind: str | None,
        tse_ms: float | None,
        enrol_candidate: _Staged | None = None,
        raw_rms: float | None = None,
        denoise_ms: float | None = None,
    ) -> None:
        await self.on_pcm(pcm, accepted, reason)
        try:
            self.console.forwarded(pcm, accepted is not False)
        except Exception:  # noqa: BLE001 - monitor must not stop audio
            logger.exception("voxlock_thin monitor playback failed")
        if reason == "thin_idle":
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
        if denoise_ms is not None:
            record["raw_rms_dbfs"] = raw_rms
            record["denoise_ms"] = denoise_ms
        if enrol_candidate is None:
            self._write_log(record)
        try:
            if accepted is not None:
                self.console.decided(record)
        except Exception:  # noqa: BLE001 - telemetry must not stop audio
            logger.exception("voxlock_thin console decision failed")
        self.on_decision(record)
        if enrol_candidate is not None:
            self._collect_native_enrolment(enrol_candidate, record)

    def _write_log(self, record: dict) -> None:
        if self._log is not None:
            try:
                self._log.write(json.dumps(record) + "\n")
                self._log.flush()
            except (OSError, TypeError, ValueError):
                logger.exception("voxlock_thin log write failed")
                self._log = None

    def _open_log(self) -> None:
        if self._log_dir is None:
            return
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%H%M%S")
            mode = "native" if self.native_turns else "thin"
            self._log = (self._log_dir / f"{mode}-{stamp}-{self.owner}.jsonl").open("a")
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


def _rms_dbfs(pcm: bytes) -> float:
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return -96.0
    mean = sum(x * x for x in samples) / len(samples)
    return round(max(-96.0, 10 * math.log10(max(mean, 1e-12) / 32768.0**2)), 1)
