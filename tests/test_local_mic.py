"""Tests for direct backend PipeWire microphone capture and local/remote mic selection."""

from __future__ import annotations

import asyncio
import struct
from pathlib import Path

import pytest

from trendcoffee.api import _is_loopback_host, _resolve_mic_source, create_app
from trendcoffee.kiosk import InteractionHost
from trendcoffee.local_mic import (
    DEFAULT_LOCAL_MIC_SOURCE,
    PACKET_BYTES,
    LocalMicrophone,
    configured_local_mic_source,
    parse_pactl_sources,
)
from trendcoffee.service import Service


class FakeProc:
    def __init__(self, reader: asyncio.StreamReader):
        self.stdout = reader
        self.stderr = None
        self.returncode: int | None = None
        self.terminated = False

    def terminate(self):
        self.terminated = True
        self.returncode = -15
        self.stdout.feed_eof()

    def kill(self):
        self.terminated = True
        self.returncode = -9
        self.stdout.feed_eof()

    async def wait(self):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode


class FakeFusion:
    def __init__(self):
        self.chunks: list[bytes] = []

    async def start(self):
        return True

    async def audio(self, pcm: bytes):
        self.chunks.append(pcm)

    async def end(self):
        pass

    async def close(self):
        pass


class FakeCodex:
    def __init__(self):
        self.voice = None

    async def voice_options(self):
        return ["default"]

    async def close(self):
        pass


def test_parse_pactl_sources_and_default_source_name():
    sample = (
        "58\talsa_input.usb-Generalplus_Usb_Audio_Device-00.mono-fallback\tPipeWire\ts16le 1ch 48000Hz\tRUNNING\n"
        "87\teasyeffects_source\tPipeWire\tfloat32le 2ch 48000Hz\tRUNNING\n"
    )
    names = parse_pactl_sources(sample)
    assert "easyeffects_source" in names
    assert "alsa_input.usb-Generalplus_Usb_Audio_Device-00.mono-fallback" in names
    assert configured_local_mic_source({}) == DEFAULT_LOCAL_MIC_SOURCE
    assert configured_local_mic_source({"TREND_LOCAL_MIC_SOURCE": " custom_src "}) == "custom_src"


def test_local_mic_never_spawns_when_source_is_missing():
    async def run():
        spawned = []
        statuses = []

        async def probe(name):
            return False, "source_missing"

        async def spawn(name):
            spawned.append(name)
            return FakeProc(asyncio.StreamReader())

        mic = LocalMicrophone(
            "easyeffects_source",
            probe=probe,
            spawn=spawn,
            retry_delay=0.02,
            max_retry_delay=0.05,
        )
        assert await mic.check() is False
        assert mic.error == "source_missing"

        async def on_pcm(pcm):
            pass

        async def on_status(available, error):
            statuses.append((available, error))

        await mic.start(on_pcm, on_status)
        await asyncio.sleep(0.06)
        await mic.stop()

        assert spawned == [], "parec must not spawn when easyeffects_source is missing"
        assert statuses == [(False, "source_missing")]

    asyncio.run(run())


def test_local_mic_streams_exact_packets_and_stops_if_source_disappears():
    async def run():
        present = True
        packets: list[bytes] = []
        statuses: list[tuple[bool, str | None]] = []
        procs: list[FakeProc] = []
        got_two = asyncio.Event()
        got_lost = asyncio.Event()

        async def probe(name):
            return (True, None) if present else (False, "source_missing")

        async def spawn(name):
            reader = asyncio.StreamReader()
            proc = FakeProc(reader)
            procs.append(proc)
            # Feed 2 full packets (1280 bytes each) split unevenly to verify readexactly framing.
            chunk = struct.pack("<640h", *([1200] * 640))
            reader.feed_data(chunk[:500])
            reader.feed_data(chunk[500:] + chunk)
            return proc

        mic = LocalMicrophone(
            "easyeffects_source",
            probe=probe,
            spawn=spawn,
            check_interval=0.03,
            retry_delay=0.03,
            max_retry_delay=0.05,
        )

        async def on_pcm(pcm):
            packets.append(pcm)
            if len(packets) == 2:
                got_two.set()

        async def on_status(available, error):
            statuses.append((available, error))
            if not available and error == "source_missing":
                got_lost.set()

        await mic.start(on_pcm, on_status)
        await asyncio.wait_for(got_two.wait(), timeout=1.0)
        assert len(packets) == 2
        assert all(len(p) == PACKET_BYTES for p in packets)
        assert statuses[0] == (True, None)

        # Simulate Easy Effects disappearing mid-capture: watcher must terminate parec immediately.
        present = False
        await asyncio.wait_for(got_lost.wait(), timeout=1.0)
        assert procs[0].terminated is True
        await mic.stop()

    asyncio.run(run())


def test_loopback_and_mic_source_resolution():
    assert _is_loopback_host("127.0.0.1") is True
    assert _is_loopback_host("::1") is True
    assert _is_loopback_host("::ffff:127.0.0.1") is True
    assert _is_loopback_host("localhost") is True
    assert _is_loopback_host("192.168.1.50") is False
    assert _is_loopback_host("testclient") is False
    assert _is_loopback_host(None) is False

    # Server kiosk browser (loopback + local camera) -> backend easyeffects_source.
    assert (
        _resolve_mic_source(
            "127.0.0.1",
            camera_source="local",
            requested_mic_source="local",
            local_mic_configured=True,
        )
        == "local"
    )
    # Remote LAN browser -> browser mic even if camera_source is local.
    assert (
        _resolve_mic_source(
            "192.168.1.50",
            camera_source="local",
            requested_mic_source="local",
            local_mic_configured=True,
        )
        == "browser"
    )
    # Remote laptop over SSH tunnel (loopback IP, but device camera selected) -> browser mic.
    assert (
        _resolve_mic_source(
            "127.0.0.1",
            camera_source="device",
            requested_mic_source="local",
            local_mic_configured=True,
        )
        == "browser"
    )
    # No local_mic configured -> browser mic.
    assert (
        _resolve_mic_source(
            "127.0.0.1",
            camera_source="local",
            requested_mic_source="local",
            local_mic_configured=False,
        )
        == "browser"
    )


def test_kiosk_host_local_mic_lifecycle_and_mic_level_events(tmp_path: Path):
    async def run():
        svc = Service(str(tmp_path / "trend.db"))
        token = svc.new_session()
        fusion = FakeFusion()
        events: list[dict] = []
        now = [10.0]

        async def probe(name):
            return True, None

        reader_holder: list[asyncio.StreamReader] = []

        async def spawn(name):
            reader = asyncio.StreamReader()
            reader_holder.append(reader)
            return FakeProc(reader)

        mic = LocalMicrophone(
            "easyeffects_source",
            probe=probe,
            spawn=spawn,
            check_interval=10.0,
            retry_delay=0.05,
        )
        host = InteractionHost(
            svc,
            codex=FakeCodex(),
            fusion=fusion,
            clock=lambda: now[0],
            local_mic=mic,
        )

        async def send(event):
            events.append(event)

        controller = await host.attach(
            token, send, camera_source="local", mic_source="local", require_microphone=True
        )
        assert host.mic_source == "local"
        assert events[0]["type"] == "status"
        assert events[0]["status"] == "waiting"
        assert events[1]["type"] == "microphone"
        assert events[1]["source"] == "local"
        assert events[1]["local_available"] is True

        # Wait for LocalMicrophone to spawn FakeProc.
        for _ in range(20):
            if reader_holder:
                break
            await asyncio.sleep(0.01)
        assert reader_holder

        pcm = struct.pack("<640h", *([1500] * 640))
        # Idle between guests: packets from easyeffects_source are not sent to fusion.
        reader_holder[0].feed_data(pcm)
        await asyncio.sleep(0.03)
        assert fusion.chunks == []

        # Active guest session: packets go straight to fusion and emit mic_level.
        host.active = True
        host.voice_active = True
        host.generation = 1
        now[0] = 10.2
        reader_holder[0].feed_data(pcm)
        await asyncio.sleep(0.03)
        assert len(fusion.chunks) == 1
        assert any(ev["type"] == "mic_level" and ev["rms"] == 1500 for ev in events)

        await host.detach(controller)
        assert mic.running is False
        assert host.mic_source == "browser"

    asyncio.run(run())


def test_kiosk_host_reports_visible_error_when_local_mic_missing(tmp_path: Path):
    async def run():
        svc = Service(str(tmp_path / "trend.db"))
        token = svc.new_session()
        events: list[dict] = []

        async def probe(name):
            return False, "source_missing"

        mic = LocalMicrophone(
            "easyeffects_source", probe=probe, spawn=lambda n: None, retry_delay=0.5
        )
        host = InteractionHost(svc, codex=FakeCodex(), fusion=FakeFusion(), local_mic=mic)

        async def send(event):
            events.append(event)

        controller = await host.attach(token, send, camera_source="local", mic_source="local")
        assert events[0]["type"] == "status"
        assert events[0]["status"] == "unavailable"
        assert "easyeffects_source" in events[0]["message"]
        assert events[1] == {
            "type": "microphone",
            "generation": 0,
            "source": "local",
            "local_available": False,
            "error": "source_missing",
        }
        await host.detach(controller)

    asyncio.run(run())


def test_status_endpoint_reports_local_mic_fields(tmp_path: Path):
    from fastapi.testclient import TestClient

    svc = Service(str(tmp_path / "trend.db"))

    async def probe(name):
        return True, None

    mic = LocalMicrophone("easyeffects_source", probe=probe, spawn=lambda n: None)
    host = InteractionHost(svc, codex=FakeCodex(), fusion=FakeFusion(), local_mic=mic)
    app = create_app(service=svc, kiosk_host=host)

    with TestClient(app) as client:
        data = client.get("/api/kiosk/status").json()
        assert data["enabled"] is True
        assert data["client_local"] is False  # TestClient host is "testclient"
        assert data["local_mic_configured"] is True
        assert data["local_mic_source"] == "easyeffects_source"
        assert data["local_mic_available"] is True
        assert data["local_mic_error"] is None
        assert data["mic_source"] == "browser"


def test_kiosk_socket_ignores_browser_audio_when_local_mic_owns_session(
    tmp_path: Path, monkeypatch
):
    from fastapi.testclient import TestClient

    svc = Service(str(tmp_path / "trend.db"))
    token = svc.new_session()
    fusion = FakeFusion()

    async def probe(name):
        return True, None

    async def spawn(name):
        return FakeProc(asyncio.StreamReader())

    mic = LocalMicrophone("easyeffects_source", probe=probe, spawn=spawn, check_interval=10.0)
    host = InteractionHost(svc, codex=FakeCodex(), fusion=fusion, local_mic=mic)
    # Treat TestClient as loopback for this test so backend selects local mic.
    monkeypatch.setattr("trendcoffee.api._is_loopback_host", lambda h: True)
    app = create_app(service=svc, kiosk_host=host)

    with TestClient(app) as client:
        with client.websocket_connect(
            "/api/kiosk", headers={"origin": "http://testserver"}
        ) as ws:
            ws.send_json(
                {
                    "type": "auth",
                    "session_token": token,
                    "camera_source": "local",
                    "mic_source": "local",
                }
            )
            status_ev = ws.receive_json()
            mic_ev = ws.receive_json()
            assert status_ev["type"] == "status"
            assert mic_ev["type"] == "microphone"
            assert mic_ev["source"] == "local"
            assert host.mic_source == "local"

            # Activate guest and send a stray browser binary mic packet (type=1): must be ignored.
            host.active = True
            host.voice_active = True
            host.generation = 1
            ws.send_bytes(bytes([1]) + struct.pack("<I", 1) + (b"\x01\x00" * 640))
            # Send a harmless prompt command to ensure the binary packet was processed before asserting.
            ws.send_json({"type": "activity", "id": "1", "generation": 1})
            ws.receive_json()
            assert fusion.chunks == []
            host.active = False
            host.voice_active = False
            ws.close()
            import time

            deadline = time.monotonic() + 2.0
            while (host.controller is not None or mic.running) and time.monotonic() < deadline:
                time.sleep(0.01)
            assert host.controller is None
            assert mic.running is False
