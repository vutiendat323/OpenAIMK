"""Face-ID 2026-11-25: the kiosk (the socket that owns the video) asks for one track's
embedding; nobody else gets one, and none ever rides the presence stream."""

import json

import numpy as np

from tests.presentation.test_remote_video import _jpeg_frame, _setup, _start
from tests.presentation.test_ws_server import _send, _Sock

VEC = np.array([0.6, 0.8, 0.0], np.float32)


def _ask(track_id=7, request_id="r1"):
    return json.dumps({"cmd": "face_embedding", "track_id": track_id, "request_id": request_id})


def _replies(sock, kind):
    return [e for e in sock.events() if e.get("event") == kind]


def test_embedding_reply_for_a_known_track():
    state, _, server = _setup()
    state.publish_embeddings({7: (VEC, 5)})
    sock = _Sock()
    _send(server, sock, json.dumps({"cmd": "video_start", "session_id": "k", "stream_id": "v1",
                                    "camera_source": "local"}), _ask())
    (reply,) = _replies(sock, "face_embedding")
    assert reply["request_id"] == "r1" and reply["track_id"] == 7 and reply["frames"] == 5
    np.testing.assert_allclose(reply["embedding"], VEC, atol=1e-5)


def test_embedding_is_null_for_an_unknown_track():
    state, _, server = _setup()
    sock = _Sock()
    _send(server, sock, json.dumps({"cmd": "video_start", "session_id": "k", "stream_id": "v1",
                                    "camera_source": "local"}), _ask(track_id=99))
    (reply,) = _replies(sock, "face_embedding")
    assert reply["embedding"] is None and reply["frames"] == 0


def test_embedding_is_null_on_the_remote_camera():
    state, _, server = _setup()
    sock = _Sock()
    _send(server, sock, _start(), _jpeg_frame())
    state.publish_embeddings({7: (VEC, 5)})
    _send(server, sock, _ask())
    (reply,) = _replies(sock, "face_embedding")
    assert reply["embedding"] is None


def test_a_socket_that_does_not_own_the_video_gets_no_embedding():
    state, _, server = _setup()
    state.publish_embeddings({7: (VEC, 5)})
    sock = _Sock()
    _send(server, sock, _ask(), json.dumps({"cmd": "face_forget"}))
    assert _replies(sock, "face_embedding") == [] and state.take_face_forget() is False


def test_face_forget_from_the_owner_reaches_the_state():
    state, _, server = _setup()
    sock = _Sock()
    _send(server, sock, json.dumps({"cmd": "video_start", "session_id": "k", "stream_id": "v1",
                                    "camera_source": "local"}), json.dumps({"cmd": "face_forget"}))
    assert _replies(sock, "face_forget") == [{"event": "face_forget", "status": "ok"}]
    assert state.take_face_forget() is True


def test_embeddings_never_ride_the_presence_stream():
    state, _, server = _setup()
    state.publish_embeddings({7: (VEC, 5)})
    assert "embedding" not in json.dumps(server._build_event())
