"""Face-ID 2026-11-25: the track loop publishes each active track's embedding gallery and
drops lost galleries when the kiosk's session ends."""

import time

import numpy as np

from tests.application.test_pipeline import _cfg, _Faces
from Visual.application.state import SharedState
from Visual.application.track_faces import _track_loop
from Visual.infrastructure.faces.bytetrack import ByteTrack


class _Embedder:
    def extract(self, frame, boxes, landmarks=None):
        v = np.array([1.0, 0.0, 0.0], np.float32)
        return [v for _ in boxes]


class _RecordingTracker(ByteTrack):
    def __init__(self):
        super().__init__(15, 0.5, 0.3, 0.5, 0.7, resume_thresh=0.8)
        self.forgets = 0

    def forget_lost(self):
        self.forgets += 1
        super().forget_lost()


def _run_loop(state, tracker, until, seconds=3.0):
    import threading

    thread = threading.Thread(target=_track_loop,
                              args=(state, _cfg(), _Faces(), tracker, _Embedder()), daemon=True)
    thread.start()
    deadline = time.monotonic() + seconds
    try:
        while time.monotonic() < deadline and not until():
            time.sleep(0.02)
    finally:
        state.running = False
        thread.join(timeout=2.0)
    return until()


def test_shared_state_hands_out_a_published_embedding():
    state = SharedState()
    v = np.array([0.0, 1.0, 0.0], np.float32)
    state.publish_embeddings({7: (v, 4)})
    centroid, count = state.embedding(7)
    np.testing.assert_allclose(centroid, v) and None
    assert count == 4 and state.embedding(8) is None


def test_face_forget_is_taken_once():
    state = SharedState()
    assert state.take_face_forget() is False
    state.request_face_forget()
    assert state.take_face_forget() is True
    assert state.take_face_forget() is False


def test_the_track_loop_publishes_active_galleries():
    state = SharedState()
    state.put_frame(np.zeros((480, 640, 3), np.uint8))
    tracker = _RecordingTracker()
    assert _run_loop(state, tracker, lambda: any(
        state.embedding(t.id) is not None for t in tracker.active_tracks))


def test_face_forget_reaches_the_tracker():
    state = SharedState()
    state.put_frame(np.zeros((480, 640, 3), np.uint8))
    state.request_face_forget()
    tracker = _RecordingTracker()
    assert _run_loop(state, tracker, lambda: tracker.forgets == 1)


def test_resumes_reach_the_console_telemetry():
    from tests.presentation.test_ws_server import _cfg as ws_cfg
    from Visual.presentation.ws_server import VisionWSServer

    state = SharedState()
    state.put_frame(np.zeros((4, 4, 3), np.uint8))
    state.face_resumes = 3
    event = VisionWSServer(state, host="127.0.0.1", port=9876, cfg=ws_cfg())._monitor_event()
    assert event["resumes"] == 3


def test_the_track_loop_prints_each_new_face_in_numbers(capsys):
    state = SharedState()
    state.put_frame(np.zeros((480, 640, 3), np.uint8))
    tracker = _RecordingTracker()
    assert _run_loop(state, tracker, lambda: any(
        state.embedding(t.id) is not None for t in tracker.active_tracks))
    lines = [line for line in capsys.readouterr().out.splitlines() if "new face" in line]
    assert len(lines) == 1
    assert lines[0].startswith("[track] ") and "resumed=no" in lines[0]
    assert "lost=none" in lines[0] and "kept=none" in lines[0]
