"""AVBuffer: the 1.52 s lip-sync window (19 packets, 38 colour views) and its result."""

import numpy as np
import pytest

from Visual.domain.active_speaker import SYNC_FRAMES, SYNC_SAMPLES, AVBuffer


def feed(buffer, t0=100.0, packets=19, track=7, views=True, first_seq=0):
    buffer.select_track(track)
    for i in range(packets):
        buffer.push_audio("s1", first_seq + i, t0 + i * 0.08, np.full(1280, i, np.int16))
    if views:
        for k in range(int(packets * 0.08 * 15) + 1):  # the camera's 15 Hz
            buffer.push_colour(track, t0 + k / 15, np.full((224, 224, 3), k, np.uint8))


def buffer(colour=True):
    b = AVBuffer()
    b.wants_colour = colour
    b.start_stream("s1")
    return b


def test_a_sync_window_is_the_newest_19_packets_with_38_views():
    b = buffer()
    feed(b)
    w = b.sync_window(offset_secs=0.0, now=101.6)
    assert (w.stream_id, w.track_id) == ("s1", 7)
    assert w.end == pytest.approx(100.0 + 19 * 0.08)
    assert w.pcm16.shape == (SYNC_SAMPLES,) and w.pcm16.dtype == np.int16
    assert w.views.shape == (SYNC_FRAMES, 224, 224, 3) and w.views.dtype == np.uint8
    assert w.views[0, 0, 0, 0] == 0 and w.views[-1, 0, 0, 0] >= 21  # in time order


def test_no_sync_window_without_enough_audio_or_views():
    b = buffer()
    feed(b, packets=18)
    assert b.sync_window(offset_secs=0.0, now=101.5) is None
    b = buffer()
    feed(b, views=False)
    assert b.sync_window(offset_secs=0.0, now=101.6) is None


def test_the_runtime_buffer_keeps_no_views_unless_asked():
    b = buffer(colour=False)
    feed(b)
    assert b.sync_window(offset_secs=0.0, now=101.6) is None


def test_sync_windows_are_at_least_three_packets_apart():
    b = buffer()
    feed(b)
    assert b.sync_window(offset_secs=0.0, now=101.6) is not None
    for extra in range(2):
        b.push_audio("s1", 19 + extra, 100.0 + (19 + extra) * 0.08, np.zeros(1280, np.int16))
        b.push_colour(7, 101.52 + (extra + 1) / 15, np.zeros((224, 224, 3), np.uint8))
        assert b.sync_window(offset_secs=0.0, now=101.8) is None
    b.push_audio("s1", 21, 100.0 + 21 * 0.08, np.zeros(1280, np.int16))
    b.push_colour(7, 101.52 + 3 / 15, np.zeros((224, 224, 3), np.uint8))
    assert b.sync_window(offset_secs=0.0, now=101.9) is not None


def test_a_published_confidence_is_the_latest_sync_until_it_is_stale():
    b = buffer()
    feed(b)
    w = b.sync_window(offset_secs=0.0, now=101.6)
    assert b.publish_sync(w, 4.2) is True
    sync = b.latest_sync(now=101.7)
    assert (sync.stream_id, sync.track_id, sync.confidence) == ("s1", 7, 4.2)
    assert sync.end == pytest.approx(w.end)
    assert b.latest_sync(now=w.end + 2.1) is None


def test_a_result_for_another_track_or_stream_is_dropped():
    b = buffer()
    feed(b)
    w = b.sync_window(offset_secs=0.0, now=101.6)
    b.select_track(9)
    assert b.publish_sync(w, 4.2) is False and b.latest_sync(now=101.7) is None
    b = buffer()
    feed(b)
    w = b.sync_window(offset_secs=0.0, now=101.6)
    b.start_stream("s2")
    assert b.publish_sync(w, 4.2) is False and b.latest_sync(now=101.7) is None


def test_an_audio_gap_starts_the_sync_window_over():
    b = buffer()
    feed(b)
    b.push_audio("s1", 30, 105.0, np.zeros(1280, np.int16))  # a gap
    assert b.sync_window(offset_secs=0.0, now=105.1) is None
