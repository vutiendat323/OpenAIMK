"""The video owner switches QR scanning on; a read code goes to it alone."""

import asyncio
import base64
import json
import logging

import cv2
import numpy as np

from tests.presentation.test_ws_server import _cfg, _disconnect, _send, _Sock
from Visual.application.camera_router import CameraRouter
from Visual.application.read_qr import QrScan
from Visual.application.state import SharedState
from Visual.presentation.ws_server import VisionWSServer

SECRET = "a1b2c3d4e5-secret-member-code"


class _Reader:
    def read(self, frame):
        return [SECRET]


def _setup():
    state = SharedState()
    router = CameraRouter(state, width=640, height=480, remote_hfov_deg=70.0, steady_frames=1)
    qr = QrScan(_Reader())
    server = VisionWSServer(state, host="127.0.0.1", port=9876, cfg=_cfg(), router=router, qr=qr)
    return state, qr, server


def _start(stream_id="v1"):
    return json.dumps({"cmd": "video_start", "session_id": "voice-1", "stream_id": stream_id})


def _qr_cmd(on):
    return json.dumps({"cmd": "qr_scan", "on": on})


def _one_tick(server):
    async def run():
        task = asyncio.create_task(server._qr_loop())
        await asyncio.sleep(0.25)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(run())


def _publish_local_frame(state):
    state.put_frame(np.zeros((480, 640, 3), dtype=np.uint8))


def test_only_the_video_owner_can_switch_scanning():
    _, qr, server = _setup()
    owner, other = _Sock(), _Sock()
    _send(server, owner, _start())

    _send(server, other, _qr_cmd(True))
    assert qr.on is False

    _send(server, owner, _qr_cmd(True))
    assert qr.on is True

    _send(server, owner, _qr_cmd(False))
    assert qr.on is False


def test_a_non_boolean_switch_is_ignored():
    _, qr, server = _setup()
    owner = _Sock()
    _send(server, owner, _start())

    _send(server, owner, json.dumps({"cmd": "qr_scan", "on": "yes"}))

    assert qr.on is False


def test_a_read_code_goes_to_the_owner_only():
    state, _, server = _setup()
    owner, monitor, faces = _Sock(), _Sock(), _Sock()
    _send(server, monitor, json.dumps({"cmd": "monitor"}))
    _send(server, faces, json.dumps({"cmd": "faces"}))
    _send(server, owner, _start(), _qr_cmd(True))
    _publish_local_frame(state)

    _one_tick(server)

    expected = {"event": "qr", "text": SECRET}
    assert expected in owner.events()
    assert expected not in monitor.events()
    assert expected not in faces.events()


def test_releasing_the_video_switches_scanning_off():
    _, qr, server = _setup()
    owner = _Sock()
    _send(server, owner, _start(), _qr_cmd(True))
    assert qr.on is True

    _disconnect(server, owner)

    assert qr.on is False


def test_the_text_is_never_logged(caplog):
    state, _, server = _setup()
    owner = _Sock()
    _send(server, owner, _start(), _qr_cmd(True))
    _publish_local_frame(state)

    with caplog.at_level(logging.DEBUG):
        _one_tick(server)

    assert SECRET in "".join(owner.sent)
    assert SECRET not in caplog.text


def _previews(sock):
    return [e for e in sock.events() if e.get("event") == "qr_preview"]


def _decode(jpeg_b64):
    raw = base64.b64decode(jpeg_b64, validate=True)
    assert raw[:2] == b"\xff\xd8"
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


def test_preview_frames_go_to_the_owner_only_while_scanning():
    state, qr, server = _setup()
    owner, monitor, faces = _Sock(), _Sock(), _Sock()
    _send(server, monitor, json.dumps({"cmd": "monitor"}))
    _send(server, faces, json.dumps({"cmd": "faces"}))
    _send(server, owner, _start())
    _publish_local_frame(state)

    _one_tick(server)  # scanning is still off

    assert _previews(owner) == []

    _send(server, owner, _qr_cmd(True))
    _one_tick(server)

    previews = _previews(owner)
    assert len(previews) == 1
    image = _decode(previews[0]["jpeg"])
    assert image.shape == (360, 480, 3)
    assert _previews(monitor) == []
    assert _previews(faces) == []
    kinds = [e["event"] for e in owner.events() if e["event"] in ("qr", "qr_preview")]
    assert kinds == ["qr", "qr_preview"]  # the preview follows the frame's read code


def test_no_preview_for_a_remote_frame():
    state, _, server = _setup()
    owner = _Sock()
    _send(server, owner, _start(), _qr_cmd(True))
    state.put_frame(np.zeros((480, 640, 3), dtype=np.uint8), source="remote")

    _one_tick(server)

    assert _previews(owner) == []
    assert [e for e in owner.events() if e.get("event") == "qr"] == []


def test_no_preview_after_release():
    state, _, server = _setup()
    owner = _Sock()
    _send(server, owner, _start(), _qr_cmd(True))
    _disconnect(server, owner)
    owner.sent.clear()
    _publish_local_frame(state)

    _one_tick(server)

    assert owner.sent == []


def test_preview_is_never_logged(caplog):
    state, _, server = _setup()
    owner = _Sock()
    _send(server, owner, _start(), _qr_cmd(True))
    _publish_local_frame(state)

    with caplog.at_level(logging.DEBUG):
        _one_tick(server)

    jpeg = _previews(owner)[0]["jpeg"]
    assert jpeg
    assert jpeg[:40] not in caplog.text


def test_a_failed_preview_encode_still_sends_the_codes(monkeypatch, caplog):
    state, _, server = _setup()
    owner = _Sock()
    _send(server, owner, _start(), _qr_cmd(True))
    _publish_local_frame(state)

    def broken(frame):
        raise ValueError(f"encode failed for {SECRET}")

    monkeypatch.setattr("Visual.presentation.ws_server.preview_jpeg", broken)

    with caplog.at_level(logging.DEBUG):
        _one_tick(server)

    events = owner.events()
    assert [e["text"] for e in events if e.get("event") == "qr"] == [SECRET]
    assert _previews(owner) == []
    assert "ValueError" in caplog.text
    assert SECRET not in caplog.text


def test_widescreen_local_frame_scans_edges_and_keeps_preview_undistorted():
    seen_shapes = []

    class WideReader:
        def read(self, frame):
            seen_shapes.append(frame.shape)
            return [SECRET] if int(frame[240, 800, 1]) > 200 else []

    state = SharedState()
    router = CameraRouter(state, width=864, height=480, remote_hfov_deg=70.0, steady_frames=1)
    qr = QrScan(WideReader())
    server = VisionWSServer(state, host="127.0.0.1", port=9876, cfg=_cfg(), router=router, qr=qr)
    owner = _Sock()
    _send(server, owner, _start(), _qr_cmd(True))

    frame = np.zeros((480, 864, 3), dtype=np.uint8)
    # Marker in the outer widescreen margin (x=800, outside the 640x480 centre crop).
    frame[220:260, 780:820, 1] = 255
    # Exact 120x120 white square centred at (432, 240).
    frame[180:300, 372:492] = 255
    state.put_frame(frame)

    _one_tick(server)

    assert seen_shapes == [(480, 864, 3)]
    assert {"event": "qr", "text": SECRET} in owner.events()
    preview = _decode(_previews(owner)[0]["jpeg"])
    assert preview.shape == (360, 480, 3)
    ys, xs = np.where(preview.mean(axis=2) > 128)
    square_w = int(xs.max() - xs.min() + 1)
    square_h = int(ys.max() - ys.min() + 1)
    assert abs(square_w - square_h) <= 3
