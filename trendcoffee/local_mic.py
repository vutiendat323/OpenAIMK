"""Direct PipeWire/PulseAudio microphone capture for the kiosk server.

Reads 16 kHz mono PCM16 in 40 ms (1280-byte) packets directly from the
configured source (default ``easyeffects_source``) so the kiosk browser never
needs to capture or upload microphone audio over WebSocket.

PipeWire-Pulse's ``parec -d <name>`` silently falls back to the system default
source if ``<name>`` does not exist. To prevent quietly capturing raw,
unprocessed microphone audio when Easy Effects is down, this module verifies
that the exact source name exists via ``pactl list short sources`` before
spawning ``parec`` and periodically while streaming, stopping capture
immediately if the source disappears.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path

DEFAULT_LOCAL_MIC_SOURCE = "easyeffects_source"
SAMPLE_RATE = 16000
CHANNELS = 1
PACKET_MS = 40
PACKET_SAMPLES = SAMPLE_RATE * PACKET_MS // 1000  # 640
PACKET_BYTES = PACKET_SAMPLES * 2  # 1280 bytes (s16le mono)

_LOGGER = logging.getLogger(__name__)


def configured_local_mic_source(environ: dict[str, str] | None = None) -> str:
    env = os.environ if environ is None else environ
    value = env.get("TREND_LOCAL_MIC_SOURCE", "").strip()
    return value or DEFAULT_LOCAL_MIC_SOURCE


def pipewire_environment(environ: dict[str, str] | None = None) -> dict[str, str]:
    """Ensure PipeWire/PulseAudio user runtime dir is set when running headless."""
    env = dict(os.environ if environ is None else environ)
    if not env.get("XDG_RUNTIME_DIR"):
        candidate = Path(f"/run/user/{os.getuid()}")
        if candidate.is_dir():
            env["XDG_RUNTIME_DIR"] = str(candidate)
    return env


def parse_pactl_sources(output: str) -> set[str]:
    """Return exact source names from ``pactl list short sources`` output."""
    names: set[str] = set()
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            names.add(parts[1])
    return names


async def _terminate_process(proc) -> None:
    if proc is None or proc.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=1.5)
    except (TimeoutError, ProcessLookupError):
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), timeout=1.0)


async def source_present(
    source: str,
    *,
    env: dict[str, str] | None = None,
    timeout: float = 2.0,
) -> tuple[bool, str | None]:
    """Check whether ``source`` currently exists in PipeWire/PulseAudio."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "pactl",
            "list",
            "short",
            "sources",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=pipewire_environment(env),
        )
    except FileNotFoundError:
        return False, "pactl_missing"
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        await _terminate_process(proc)
        return False, "pipewire_timeout"
    if proc.returncode != 0:
        return False, "pipewire_unavailable"
    names = parse_pactl_sources(stdout.decode("utf-8", errors="replace"))
    if source not in names:
        return False, "source_missing"
    return True, None


async def spawn_parec(
    source: str,
    *,
    sample_rate: int = SAMPLE_RATE,
    channels: int = CHANNELS,
    packet_ms: int = PACKET_MS,
    env: dict[str, str] | None = None,
):
    """Spawn ``parec`` streaming raw s16le PCM on stdout."""
    return await asyncio.create_subprocess_exec(
        "parec",
        "-d",
        source,
        "--format=s16le",
        f"--rate={sample_rate}",
        f"--channels={channels}",
        f"--latency-msec={packet_ms}",
        f"--process-time-msec={packet_ms}",
        "--client-name=trendcoffee-kiosk",
        "--stream-name=local-mic",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=pipewire_environment(env),
    )


class LocalMicrophone:
    """Async continuous reader for the kiosk server's local PipeWire microphone."""

    def __init__(
        self,
        source: str | None = None,
        *,
        packet_bytes: int = PACKET_BYTES,
        check_interval: float = 2.0,
        retry_delay: float = 1.0,
        max_retry_delay: float = 5.0,
        probe: Callable[[str], Awaitable[tuple[bool, str | None]]] | None = None,
        spawn: Callable[[str], Awaitable[object]] | None = None,
        env: dict[str, str] | None = None,
    ):
        self.source = source or configured_local_mic_source(env)
        self.packet_bytes = packet_bytes
        self.check_interval = check_interval
        self.retry_delay = retry_delay
        self.max_retry_delay = max_retry_delay
        self._env = env
        self._custom_spawn = spawn is not None
        self._probe = probe or (lambda name: source_present(name, env=self._env))
        self._spawn = spawn or (lambda name: spawn_parec(name, env=self._env))
        self.available = False
        self.error: str | None = None
        self.running = False
        self._task: asyncio.Task | None = None
        self._proc = None
        self._on_pcm: Callable[[bytes], Awaitable[None]] | None = None
        self._on_status: Callable[[bool, str | None], Awaitable[None]] | None = None
        self._last_reported: tuple[bool, str | None] | None = None

    async def check(self) -> bool:
        """Probe whether the configured local source is currently available."""
        if not self._custom_spawn and shutil.which("parec") is None:
            self.available, self.error = False, "parec_missing"
            return False
        ok, err = await self._probe(self.source)
        self.available, self.error = ok, err
        return ok

    async def _report(self, available: bool, error: str | None) -> None:
        self.available = available
        self.error = error
        state = (available, error)
        if state == self._last_reported:
            return
        self._last_reported = state
        if self._on_status is not None:
            with contextlib.suppress(Exception):
                await self._on_status(available, error)

    async def start(
        self,
        on_pcm: Callable[[bytes], Awaitable[None]],
        on_status: Callable[[bool, str | None], Awaitable[None]] | None = None,
    ) -> None:
        await self.stop()
        self._on_pcm = on_pcm
        self._on_status = on_status
        self._last_reported = None
        self.running = True
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self.running = False
        task, self._task = self._task, None
        proc, self._proc = self._proc, None
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.terminate()
        try:
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        finally:
            await _terminate_process(proc)
            rem, self._proc = self._proc, None
            await _terminate_process(rem)
            self._on_pcm = None
            self._on_status = None

    async def _run(self) -> None:
        backoff = self.retry_delay
        try:
            while self.running:
                if not self._custom_spawn and shutil.which("parec") is None:
                    await self._report(False, "parec_missing")
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, self.max_retry_delay)
                    continue

                ok, err = await self._probe(self.source)
                if not ok:
                    await self._report(False, err or "source_missing")
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, self.max_retry_delay)
                    continue

                try:
                    proc = await self._spawn(self.source)
                except FileNotFoundError:
                    await self._report(False, "parec_missing")
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, self.max_retry_delay)
                    continue
                except OSError:
                    await self._report(False, "spawn_failed")
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, self.max_retry_delay)
                    continue

                self._proc = proc
                lost_reason: list[str] = []

                async def watch_source() -> None:
                    while self.running and proc.returncode is None:
                        await asyncio.sleep(self.check_interval)
                        still_ok, watch_err = await self._probe(self.source)
                        if not still_ok:
                            lost_reason.append(watch_err or "source_missing")
                            _LOGGER.warning(
                                "Local microphone source %s disappeared (%s); stopping capture",
                                self.source,
                                lost_reason[-1],
                            )
                            await _terminate_process(proc)
                            return

                watcher = asyncio.create_task(watch_source())
                try:
                    stdout = proc.stdout
                    if stdout is None:
                        await self._report(False, "stdout_missing")
                    else:
                        while self.running:
                            pcm = await stdout.readexactly(self.packet_bytes)
                            backoff = self.retry_delay
                            await self._report(True, None)
                            if self._on_pcm is not None:
                                await self._on_pcm(pcm)
                except asyncio.IncompleteReadError:
                    if self.running:
                        reason = lost_reason[-1] if lost_reason else "stream_eof"
                        await self._report(False, reason)
                except OSError:
                    if self.running:
                        reason = lost_reason[-1] if lost_reason else "read_error"
                        await self._report(False, reason)
                finally:
                    watcher.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await watcher
                    await _terminate_process(proc)
                    if self._proc is proc:
                        self._proc = None

                if self.running:
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, self.max_retry_delay)
        finally:
            proc, self._proc = self._proc, None
            await _terminate_process(proc)
