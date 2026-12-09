"""Camera selection: C920 first, then the configured index, then any camera."""

import cv2
import numpy as np
import pytest

from Visual.domain.geometry import _FACE_MODEL, face_distance
from Visual.infrastructure import camera as camera_mod
from Visual.infrastructure.camera import camera_candidates, open_camera


def _by_id(tmp_path, *names):
    for name in names:
        (tmp_path / name).write_text("")
    return str(tmp_path)


def test_c920_first_then_configured_index_then_others(tmp_path, monkeypatch):
    monkeypatch.delenv("VISION_CAMERA_PATH", raising=False)
    monkeypatch.delenv("VISION_CAMERA_INDEX", raising=False)
    by_id = _by_id(
        tmp_path,
        "usb-SunplusIT_Inc_HD_Webcam-video-index0",
        "usb-SunplusIT_Inc_HD_Webcam-video-index1",
        "usb-046d_HD_Pro_Webcam_C920_BD67D6EF-video-index0",
        "usb-046d_HD_Pro_Webcam_C920_BD67D6EF-video-index1",
    )
    assert camera_candidates(0, by_id) == [
        f"{by_id}/usb-046d_HD_Pro_Webcam_C920_BD67D6EF-video-index0",
        0,
        f"{by_id}/usb-SunplusIT_Inc_HD_Webcam-video-index0",
    ]


def test_without_c920_falls_back_to_configured_index(tmp_path, monkeypatch):
    monkeypatch.delenv("VISION_CAMERA_PATH", raising=False)
    monkeypatch.delenv("VISION_CAMERA_INDEX", raising=False)
    assert camera_candidates(0, str(tmp_path)) == [0]


def test_env_override_pins_one_camera(tmp_path, monkeypatch):
    by_id = _by_id(tmp_path, "usb-046d_HD_Pro_Webcam_C920_X-video-index0")
    monkeypatch.setenv("VISION_CAMERA_INDEX", "4")
    assert camera_candidates(0, by_id) == [4]
    monkeypatch.setenv("VISION_CAMERA_PATH", "/dev/video7")
    assert camera_candidates(0, by_id) == ["/dev/video7"]


def test_open_camera_requests_mjpg_before_dimensions_and_30fps(monkeypatch):
    monkeypatch.setattr(camera_mod, "camera_candidates", lambda _cid: ["/dev/video0"])
    calls = []

    class FakeCapture:
        def __init__(self, dev, api):
            calls.append(("open", dev, api))

        def isOpened(self):
            return True

        def set(self, prop, value):
            calls.append(("set", prop, value))
            return True

        def read(self):
            return True, np.zeros((480, 864, 3), dtype=np.uint8)

        def release(self):
            calls.append(("release",))

    monkeypatch.setattr(camera_mod.cv2, "VideoCapture", FakeCapture)
    cap = open_camera(0, 864, 480)
    assert isinstance(cap, FakeCapture)
    assert calls == [
        ("open", "/dev/video0", cv2.CAP_V4L2),
        ("set", cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG")),
        ("set", cv2.CAP_PROP_FRAME_WIDTH, 864),
        ("set", cv2.CAP_PROP_FRAME_HEIGHT, 480),
        ("set", cv2.CAP_PROP_FPS, 30),
    ]


def test_open_camera_falls_back_when_mjpg_read_fails(monkeypatch):
    monkeypatch.setattr(camera_mod, "camera_candidates", lambda _cid: ["/dev/video0"])
    opens = []

    class FakeCapture:
        def __init__(self, dev, api):
            self.props = []
            self.released = False
            opens.append(self)

        def isOpened(self):
            return True

        def set(self, prop, value):
            self.props.append((prop, value))
            return True

        def read(self):
            has_fourcc = any(prop == cv2.CAP_PROP_FOURCC for prop, _ in self.props)
            if has_fourcc:
                return False, None
            return True, np.zeros((480, 864, 3), dtype=np.uint8)

        def release(self):
            self.released = True

    monkeypatch.setattr(camera_mod.cv2, "VideoCapture", FakeCapture)
    cap = open_camera(0, 864, 480)
    assert len(opens) == 2
    assert opens[0].released is True
    assert cap is opens[1]
    assert opens[1].props == [
        (cv2.CAP_PROP_FRAME_WIDTH, 864),
        (cv2.CAP_PROP_FRAME_HEIGHT, 480),
        (cv2.CAP_PROP_FPS, 30),
    ]


def test_open_camera_skips_second_attempt_when_device_does_not_open(monkeypatch):
    monkeypatch.setattr(camera_mod, "camera_candidates", lambda _cid: ["/dev/video9"])
    opens = []

    class ClosedCapture:
        def __init__(self, dev, api):
            self.released = False
            opens.append(self)

        def isOpened(self):
            return False

        def release(self):
            self.released = True

    monkeypatch.setattr(camera_mod.cv2, "VideoCapture", ClosedCapture)
    with pytest.raises(RuntimeError, match="/dev/video9"):
        open_camera(0, 864, 480)
    assert len(opens) == 1
    assert opens[0].released is True


def test_kiosk_visual_config_preserves_distance_scale_across_864x480_widescreen(tmp_path):
    from trendcoffee.visual_worker import visual_config

    cfg = visual_config({}, tmp_path)
    assert (cfg.camera_width, cfg.camera_height) == (864, 480)
    assert cfg.intrinsics == (500.0, 500.0, 432.0, 240.0)
    assert cfg.canonical_to_real_scale == pytest.approx(0.5)

    old_k = np.array([[500.0, 0.0, 320.0], [0.0, 500.0, 240.0], [0.0, 0.0, 1.0]])
    new_k = np.array([[cfg.camera_fx, 0.0, cfg.camera_cx],
                      [0.0, cfg.camera_fy, cfg.camera_cy],
                      [0.0, 0.0, 1.0]])

    def project(matrix, dx, z=0.7):
        pts = (_FACE_MODEL + [dx, 0.0, z]) @ matrix.T
        return [(float(x / w), float(y / w)) for x, y, w in pts]

    old_center = face_distance(project(old_k, dx=0.0), old_k, cfg.face_ipd_m)
    new_center = face_distance(project(new_k, dx=0.0), new_k, cfg.face_ipd_m)
    assert new_center == pytest.approx(old_center, abs=1e-3)

    # At dx = +0.46 m and z = 0.70 m, x ≈ 432 + 500*(0.46/0.70) ≈ 760 px: outside 640x480,
    # inside 864x480, and PnP still measures the true 0.70 m depth.
    wide_pts = project(new_k, dx=0.46, z=0.7)
    assert all(640.0 < x < 864.0 for x, _ in wide_pts)
    assert face_distance(wide_pts, new_k, cfg.face_ipd_m) == pytest.approx(0.7, abs=1e-2)
