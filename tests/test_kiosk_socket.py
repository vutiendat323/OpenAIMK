import asyncio
import contextlib
import struct
import threading
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_kiosk_runtime import FakeCodex

from trendcoffee.api import create_app
from trendcoffee.kiosk import InteractionHost


def test_controller_requires_same_origin_and_capability(svc):
    app = create_app(service=svc, kiosk_host=InteractionHost(svc, codex=FakeCodex()))
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/api/kiosk", headers={"origin": "https://evil.example"}):
                pass
        with client.websocket_connect(
            "/api/kiosk", headers={"origin": "http://testserver"}
        ) as socket:
            socket.send_json({"type": "auth", "session_token": "invalid"})
            with pytest.raises(WebSocketDisconnect):
                socket.receive_json()


def test_touch_checkout_places_shared_cart_without_confirmation(svc):
    app = create_app(service=svc, kiosk_host=InteractionHost(svc, codex=FakeCodex()))
    with TestClient(app) as client:
        token = client.post("/api/sessions").json()["session_token"]
        with client.websocket_connect(
            "/api/kiosk", headers={"origin": "http://testserver"}
        ) as socket:
            socket.send_json({"type": "auth", "session_token": token})
            assert socket.receive_json()["type"] == "status"
            socket.send_json({"id": "begin", "type": "begin"})
            session = None
            for _ in range(5):
                event = socket.receive_json()
                if event["type"] == "session":
                    session = event
                    break
            assert session and session["session_token"] != token
            gen = session["generation"]

            def command(ident, **data):
                socket.send_json({"id": ident, "generation": gen, **data})
                for _ in range(20):
                    event = socket.receive_json()
                    if event.get("id") == ident:
                        assert event["type"] == "result", event
                        return event["result"]
                raise AssertionError("No command response")

            command(
                "add",
                type="action",
                action={"type": "add", "item": {"id": "coffee"}, "quantity": 2},
            )
            command("mode", type="action", action={"type": "fulfillment", "value": "takeaway"})
            order = command("checkout", type="checkout")
            assert command("retry", type="checkout")["id"] == order["id"]
            assert order["total_vnd"] == 60000
            assert order["payment_status"] == "unverified"
            assert (
                len(
                    client.get(
                        "/api/progress",
                        headers={"Authorization": "Bearer " + session["session_token"]},
                    ).json()["orders"]
                )
                == 1
            )


@pytest.mark.parametrize("source", ["local", "device"])
def test_controller_camera_selection_reaches_host(svc, source):
    host = InteractionHost(svc, codex=FakeCodex())
    with TestClient(create_app(service=svc, kiosk_host=host)) as client:
        token = client.post("/api/sessions").json()["session_token"]
        with client.websocket_connect(
            "/api/kiosk", headers={"origin": "http://testserver"}
        ) as socket:
            socket.send_json({"type": "auth", "session_token": token, "camera_source": source})
            assert socket.receive_json()["type"] == "status"
            assert host.camera_source == source


@pytest.mark.parametrize("source", ["unknown", True, None, {}])
def test_controller_camera_selection_rejects_invalid_source(svc, source):
    host = InteractionHost(svc, codex=FakeCodex())
    with TestClient(create_app(service=svc, kiosk_host=host)) as client:
        token = client.post("/api/sessions").json()["session_token"]
        with client.websocket_connect(
            "/api/kiosk", headers={"origin": "http://testserver"}
        ) as socket:
            socket.send_json({"type": "auth", "session_token": token, "camera_source": source})
            with pytest.raises(WebSocketDisconnect):
                socket.receive_json()
        assert host.controller is None


# Live 2026-12-03 15:45:49: a touch checkout waited 3.3 s for the merchant inside the socket's
# receive loop. The microphone packets behind it came in one burst, the lip-sync clock was
# anchored on that burst, and the voice gate silenced the guest for the rest of the session.
class SlowHost(InteractionHost):
    """Its `checkout` waits for `release`, as a slow merchant does; the calls are recorded."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.seen, self.release, self.started = [], threading.Event(), threading.Event()

    async def command(self, message):
        kind = message.get("type")
        if kind == "checkout":
            self.started.set()
            for _ in range(500):
                if self.release.is_set():
                    break
                await asyncio.sleep(0.01)
            self.seen.append("checkout")
            return {}
        if kind in ("playback", "add", "broken"):
            self.seen.append(kind)
            if kind == "broken":
                raise ValueError("broken")
            return {}
        return await super().command(message)

    async def microphone(self, generation, pcm):
        self.seen.append("microphone")


@contextlib.contextmanager
def slow_socket(svc):
    host = SlowHost(svc, codex=FakeCodex())
    with TestClient(create_app(service=svc, kiosk_host=host)) as client:
        token = client.post("/api/sessions").json()["session_token"]
        with client.websocket_connect(
            "/api/kiosk", headers={"origin": "http://testserver"}
        ) as socket:
            socket.send_json({"type": "auth", "session_token": token})
            assert socket.receive_json()["type"] == "status"
            host.active = True
            try:
                yield host, socket
            finally:
                host.release.set()


def until(condition, seconds=2):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


def packet(host):
    return b"\x01" + struct.pack("<I", host.generation) + bytes(2560)


def test_the_microphone_is_read_while_a_checkout_waits_for_the_merchant(svc):
    with slow_socket(svc) as (host, socket):
        socket.send_json({"id": "pay", "type": "checkout"})
        assert host.started.wait(2)
        socket.send_bytes(packet(host))
        assert until(lambda: "microphone" in host.seen)
        assert "checkout" not in host.seen


def test_playback_is_not_held_behind_a_checkout(svc):
    # Else the gate would not know Trend is talking and would take her echo for the guest.
    with slow_socket(svc) as (host, socket):
        socket.send_json({"id": "pay", "type": "checkout"})
        assert host.started.wait(2)
        socket.send_json({"id": "play", "type": "playback", "playing": True})
        assert until(lambda: "playback" in host.seen)
        assert "checkout" not in host.seen


def test_screen_commands_keep_their_order_behind_a_checkout(svc):
    with slow_socket(svc) as (host, socket):
        socket.send_json({"id": "pay", "type": "checkout"})
        socket.send_json({"id": "more", "type": "add"})
        assert host.started.wait(2)
        assert not until(lambda: "add" in host.seen, 0.2)
        host.release.set()
        assert [socket.receive_json()["id"] for _ in range(2)] == ["pay", "more"]
        assert host.seen == ["checkout", "add"]


def test_a_checkout_finishes_when_the_browser_leaves_during_it(svc):
    # A cancelled checkout would leave an order at the merchant that the kiosk does not know.
    with slow_socket(svc) as (host, socket):
        socket.send_json({"id": "pay", "type": "checkout"})
        socket.send_json({"id": "more", "type": "add"})
        assert host.started.wait(2)
        threading.Timer(0.2, host.release.set).start()
        socket.close()
        assert until(lambda: host.controller is None)
        assert host.seen == ["checkout", "add"]  # what was sent before leaving still runs


def test_a_broken_command_still_closes_the_socket(svc):
    with slow_socket(svc) as (host, socket):
        socket.send_json({"id": "x", "type": "broken"})
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
