"""Camera reconnect/release lifecycle without opening hardware or loading models."""

from types import SimpleNamespace

import pytest

from trendcoffee.visual_worker import run_local_camera


def test_local_camera_retries_after_open_failure_and_dropped_capture(monkeypatch):
    from trendcoffee import visual_worker

    state = SimpleNamespace(running=True)
    cfg = SimpleNamespace(camera_id=0, camera_width=640, camera_height=480)
    attempts, frames, released = [], [], []
    clock = SimpleNamespace(value=0)
    monkeypatch.setattr(visual_worker.time, "monotonic", lambda: clock.value)
    monkeypatch.setattr(
        visual_worker.time, "sleep", lambda _: setattr(clock, "value", clock.value + 1)
    )

    class Capture:
        def __init__(self, number):
            self.number = number

        def read(self):
            if self.number == 2:
                return False, None
            state.running = False
            return True, "local-frame"

        def release(self):
            released.append(self.number)

    def open_source(*args):
        attempts.append(args)
        if len(attempts) == 1:
            raise RuntimeError("unplugged")
        return Capture(len(attempts))

    router = SimpleNamespace(local_frame=lambda frame, ts: frames.append(frame))
    run_local_camera(state, cfg, router, open_source)
    assert attempts == [(0, 640, 480)] * 3
    assert released == [2, 3]
    assert frames == ["local-frame"]


@pytest.mark.parametrize("camera_source", ["local", "device"])
def test_visual_availability_is_forwarded_once_per_source_change(svc, camera_source):
    import asyncio
    import json

    import websockets
    from test_kiosk_runtime import FakeCodex

    from trendcoffee.kiosk import InteractionHost

    async def run():
        events = []
        delivered = asyncio.Event()

        async def visual(socket):
            registration = json.loads(await socket.recv())
            assert registration["prefer_remote"] is (camera_source == "device")
            assert registration["camera_source"] == camera_source
            for available in (True, True, False):
                await socket.send(
                    json.dumps({"event": "no_person", "local_camera_available": available})
                )
            await delivered.wait()

        async def send(event):
            if event["type"] == "camera":
                events.append(event["local_available"])
                if len(events) == 2:
                    delivered.set()

        async with websockets.serve(visual, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            host = InteractionHost(svc, codex=FakeCodex(), visual_url=f"ws://127.0.0.1:{port}")
            await host.attach(svc.new_session(), send, camera_source=camera_source)
            host.start_background()
            await asyncio.wait_for(delivered.wait(), 2)
            assert events == [True, False]
            await host.close()

    asyncio.run(run())


def test_each_camera_open_sets_the_c920_exposure_controls(monkeypatch):
    """2026-11-11: in low light the C920 fell to 15 fps (dynamic frame rate on, 60 Hz anti-flicker).
    The controls are lost on replug or reboot, so every successful open sets them again."""
    from trendcoffee import visual_worker

    state = SimpleNamespace(running=True)
    cfg = SimpleNamespace(camera_id=0, camera_width=640, camera_height=480)
    clock = SimpleNamespace(value=0)
    monkeypatch.setattr(visual_worker.time, "monotonic", lambda: clock.value)
    monkeypatch.setattr(
        visual_worker.time, "sleep", lambda _: setattr(clock, "value", clock.value + 1)
    )
    events = []

    class Capture:
        def __init__(self, number):
            self.number = number

        def read(self):
            if self.number == 2:
                return False, None  # unplugged after the first open
            state.running = False
            return True, "frame"

        def release(self):
            pass

    def open_source(*args):
        events.append("open")
        if events.count("open") == 1:
            raise RuntimeError("not plugged in yet")
        return Capture(events.count("open"))

    router = SimpleNamespace(local_frame=lambda frame, ts: None)
    run_local_camera(state, cfg, router, open_source, tune=lambda: events.append("tune"))
    assert events == ["open", "open", "tune", "open", "tune"]


def test_tune_camera_sets_controls_on_the_c920_only(tmp_path):
    from trendcoffee.visual_worker import tune_camera

    for name in (
        "usb-046d_HD_Pro_Webcam_C920_ABC-video-index0",
        "usb-046d_HD_Pro_Webcam_C920_ABC-video-index1",
        "usb-Other_Camera-video-index0",
    ):
        (tmp_path / name).touch()
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["timeout"] <= 5
        return SimpleNamespace(returncode=0, stderr="")

    tune_camera(by_id_dir=str(tmp_path), run=run)
    assert calls == [
        [
            "v4l2-ctl",
            "-d",
            str(tmp_path / "usb-046d_HD_Pro_Webcam_C920_ABC-video-index0"),
            "--set-ctrl=exposure_dynamic_framerate=0,power_line_frequency=1",
        ]
    ]


@pytest.mark.parametrize(
    "failure",
    [
        FileNotFoundError("v4l2-ctl"),
        __import__("subprocess").TimeoutExpired("v4l2-ctl", 5),
        SimpleNamespace(returncode=255, stderr="VIDIOC_S_EXT_CTRLS: failed"),
    ],
)
def test_tune_camera_failure_only_warns(tmp_path, caplog, failure):
    from trendcoffee.visual_worker import tune_camera

    (tmp_path / "usb-046d_HD_Pro_Webcam_C920_ABC-video-index0").touch()

    def run(command, **kwargs):
        if isinstance(failure, BaseException):
            raise failure
        return failure

    tune_camera(by_id_dir=str(tmp_path), run=run)
    assert "C920 exposure controls not set" in caplog.text


def test_visual_config_uses_widescreen_864x480_with_centered_principal_point(tmp_path):
    from trendcoffee.visual_worker import visual_config

    cfg = visual_config({}, tmp_path, config_cls=lambda **kw: SimpleNamespace(**kw))
    assert cfg.camera_width == 864
    assert cfg.camera_height == 480
    assert cfg.camera_cx == 432.0
    assert cfg.camera_cy == 240.0
    assert cfg.use_calibration is False
    assert cfg.use_undistort is False
    assert cfg.metric3d_input_size == (308, 532)
