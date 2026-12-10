"""The Visual operator console's voice half for the kiosk voice gate (`TREND_VOICE_GATE=gate`).

Visual's console shows the microphone level, the gate's verdict, the guest lock and a staff
toggle that plays the gate's output on this machine. Only Fusion's `SpeakerStream` fed it until
2026-11-13, so in gate mode it stayed "waiting" all session. `GateConsole` publishes the same
snapshot shape from `GateSession`: numbers and labels only, never PCM. `TargetAudioMonitor`
plays exactly what the gate hands to the native voice, off by default and for one guest only.

numpy is imported lazily: the root environment imports this module without it.
"""

from __future__ import annotations

import contextlib
import logging
import math
import os
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any

logger = logging.getLogger(__name__)

PUBLISH_EVERY_S = 0.1  # the console redraws at most this often
PLAYING_FOR_S = 1.0  # accepted audio this recent counts as "playing"
SINK_ENV = "TREND_TARGET_AUDIO_SINK"  # a PulseAudio/PipeWire sink, e.g. headphones
# Staff-facing refusal (the console translates it): without a sink the default one is the kiosk
# speaker, where the guest hears their own voice late and the microphone hears it again.
NO_HEADPHONES = "Plug in headphones and set TREND_TARGET_AUDIO_SINK first."
# A kept packet's evidence, in the console's own labels (asd = "Audio + face", voice = voiceprint).
EVIDENCE = {
    "kept_asd": "asd",
    "kept_asd_short": "asd",  # decision logs before 2026-11-16
    "kept_hold_limit": "asd",
    "kept_phrase_end": "asd",
    "kept_barge_in": "asd",
    "kept_solo_fast": "asd",
    "kept_solo_barge": "asd",
    "kept_voice": "voice",
    "kept_confirmed": "voice",
    "kept_mix_tse_failed": "voice",
}


class TargetAudioMonitor:
    """Staff-only local playback of the audio the gate forwards to Trend.

    Off by default; one instance serves one guest and `close()` ends it (privacy boundary).
    `set_enabled` runs off the event loop (the bridge calls it in a thread); `push` runs on it
    and never blocks: a packet the player cannot take at once is dropped.

    Played through the machine's speakers the guest's voice reaches the microphone again, so
    it plays only on headphones: without `TREND_TARGET_AUDIO_SINK` it refuses (`NO_HEADPHONES`).
    """

    def __init__(
        self,
        *,
        sink: str | None = None,
        spawn: Callable[..., Any] = subprocess.Popen,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.sink = sink if sink is not None else (os.environ.get(SINK_ENV, "").strip() or None)
        self._spawn = spawn
        self._clock = clock
        self._lock = threading.Lock()
        self._player: Any = None
        self.enabled = False
        self.error: str | None = None
        self._heard_at = -math.inf

    def argv(self) -> list[str]:
        argv = [
            "pacat",
            "--playback",
            "--raw",
            "--format=s16le",
            "--rate=16000",
            "--channels=1",
            "--latency-msec=100",
            "--client-name=trend-target-audio",
        ]
        if self.sink:
            argv.append(f"--device={self.sink}")
        return argv

    def set_enabled(self, value: bool) -> None:
        with self._lock:
            if not value:
                self._stop()
                self.error = None
                return
            if self._player is not None and self._player.poll() is None:
                return
            if self.sink is None:  # the default sink is the kiosk speaker: never play there
                self.enabled, self.error = False, NO_HEADPHONES
                raise ValueError(NO_HEADPHONES)
            try:
                player = self._spawn(
                    self.argv(),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except (OSError, ValueError) as error:
                self.enabled, self.error = False, f"player unavailable: {type(error).__name__}"
                raise ValueError("Local playback unavailable") from error
            with contextlib.suppress(AttributeError, OSError, ValueError):
                os.set_blocking(player.stdin.fileno(), False)
            self._player, self.enabled, self.error = player, True, None
            self._heard_at = -math.inf

    def push(self, pcm: bytes, accepted: bool) -> None:
        player = self._player
        if not self.enabled or player is None:
            return
        if player.poll() is not None:
            self._failed("player exited")
            return
        try:
            player.stdin.write(pcm)
            player.stdin.flush()
        except BlockingIOError:
            return  # the player is behind: this packet is not heard, the next may be
        except (OSError, ValueError):
            self._failed("player stopped")
            return
        if accepted and any(pcm):
            self._heard_at = self._clock()

    def snapshot(self) -> dict:
        if self.error is not None and not self.enabled:
            status = "error"
        elif not self.enabled:
            status = "off"
        elif self._clock() - self._heard_at <= PLAYING_FOR_S:
            status = "playing"
        else:
            status = "waiting"
        return {"enabled": self.enabled, "status": status, "error": self.error}

    def close(self) -> None:
        with self._lock:
            self._stop()

    def _failed(self, why: str) -> None:
        with self._lock:
            self._stop()
            self.error = why

    def _stop(self) -> None:
        player, self._player = self._player, None
        self.enabled = False
        if player is None:
            return
        with contextlib.suppress(OSError, ValueError):
            player.stdin.close()
        with contextlib.suppress(OSError):
            player.terminate()
        try:
            player.wait(timeout=1)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                player.kill()


class GateConsole:
    """What the Visual console reads from one `GateSession`, published through its ASD bridge.

    The bridge announces a console to Visual when its `console` attribute is set, sends each
    `offer_telemetry` snapshot, and routes the console's commands to `tune`/`values`/`save`.
    """

    def __init__(
        self,
        session: Any,
        monitor: TargetAudioMonitor | None = None,
        *,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.session = session
        self.target_audio_monitor = monitor
        self._clock = clock
        self._monotonic = monotonic
        self._next_publish = 0.0
        self._levels: dict = {"rms_dbfs": -96.0, "peak": 0.0, "waveform": []}
        self._wave: deque[float] = deque(maxlen=128)
        self._audio_at: float | None = None
        self._record: dict | None = None
        self._verdict_at: float | None = None
        self._speech = 0
        self._with_asd = 0
        self._silenced = 0
        self._echo = 0

    # Observations --------------------------------------------------------------------------

    def audio(self, pcm: bytes) -> None:
        """One microphone packet as it arrived (before the gate)."""
        from audio.domain.signal import audio_levels

        self._levels = audio_levels(pcm)
        self._wave.extend(self._levels["waveform"])
        self._audio_at = self._clock()
        self.publish()

    def decided(self, record: dict) -> None:
        """One decided speech packet: the gate's numbers-only decision record."""
        self._record = record
        self._verdict_at = self._clock()
        self._speech += 1
        self._with_asd += record.get("guest_asd") is not None
        if not record.get("accepted"):
            self._silenced += 1
            self._echo += record.get("reason") == "silenced_echo"
        self.publish()

    def forwarded(self, pcm: bytes, accepted: bool) -> None:
        """Audio handed to the native voice: the only audio the monitor plays."""
        if self.target_audio_monitor is not None:
            self.target_audio_monitor.push(pcm, accepted)

    # Console commands ----------------------------------------------------------------------

    def tune(self, key: str, value: Any) -> dict:
        if key != "target_audio_monitor":
            raise ValueError("The kiosk voice gate has no live settings")
        if type(value) is not bool or self.target_audio_monitor is None:
            raise ValueError("Target audio monitor requires ON or OFF and an active session")
        self.target_audio_monitor.set_enabled(value)
        return {"key": key, "value": self.target_audio_monitor.enabled}

    def values(self) -> dict:
        return {}

    def save(self, values: Mapping[str, float]) -> None:
        raise ValueError("The kiosk voice gate has no settings to save")

    # Snapshot ------------------------------------------------------------------------------

    def snapshot(self) -> dict:
        session, record = self.session, self._record or {}
        reason = record.get("reason")
        if record.get("accepted"):
            verdict = "ACCEPT"
        elif reason == "silenced_uncertain":
            verdict = "UNCERTAIN"
        elif reason is not None:
            verdict = "REJECT"
        else:
            verdict = None
        bridge = session.bridge
        ages = getattr(bridge, "asd_age_ms", None) or []
        monitor = self.target_audio_monitor
        audio = {
            **self._levels,
            "waveform": list(self._wave),
            "ts": self._audio_at,
            "raw_rms_dbfs": self._levels.get("rms_dbfs"),
        }
        owner = session.owner
        return {
            "ts": self._clock(),
            "target_audio_monitor": monitor.snapshot() if monitor is not None else None,
            "audio": audio,
            "enhancer_requested": "none",
            "enhancer_effective": "none",
            "identity": "gate",
            "verdict": verdict,
            "verdict_ts": self._verdict_at,
            "evidence": (
                {"source": EVIDENCE.get(reason, reason), "reason": reason} if reason else {}
            ),
            "locked": owner is not None,
            "lock_state": "LOCKED" if owner is not None else "NONE",
            "target_track": owner,
            "target_slots": [],
            "voice_ready": bool(session.gate.voiceprint_ready),
            "voice_similarity": record.get("guest_voice"),
            "overlap": bool(record.get("others_talking")),
            "bot_speaking": bool(session.playing),
            # The gate silences everything but the guest before the native voice's STT.
            "stt_mask": True,
            "tse_ready": bool(session.gate.tse_ready),
            "stt_masked_no_verdict_frames": self._silenced,
            "asd_effective_use": self._with_asd / self._speech if self._speech else None,
            "asd_late": getattr(bridge, "asd_late", 0),
            "asd_age_ms": ages[-1] if ages else None,
            "bargein_blocked": 0,
            "echo_rejects": self._echo,
            "settings": {},
            "bounds": {},
        }

    def publish(self, *, force: bool = False) -> None:
        offer = getattr(self.session.bridge, "offer_telemetry", None)
        if offer is None:
            return
        now = self._monotonic()
        if force or now >= self._next_publish:
            self._next_publish = now + PUBLISH_EVERY_S
            offer(self.snapshot())

    def close(self) -> None:
        if self.target_audio_monitor is not None:
            self.target_audio_monitor.close()
