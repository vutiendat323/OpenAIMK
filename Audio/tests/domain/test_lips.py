"""LipCrops: the current guest's last 3 s of 112x112 grey face crops."""

import threading

import numpy as np
import pytest

from audio.domain.lips import CROP_SIDE, LipCrops

STEP = 0.04


def crop(value: int) -> np.ndarray:
    return np.full((CROP_SIDE, CROP_SIDE), value, np.uint8)


def fill(lips: LipCrops, t0: float, count: int, *, track: int = 1, skip=()) -> None:
    """Crops at 25 Hz from *t0*; the value of each is its index (mod 256)."""
    for i in range(count):
        if i not in skip:
            lips.add(track, t0 + i * STEP, crop(i % 256))


def test_other_tracks_are_dropped():
    lips = LipCrops()
    lips.set_track(1)
    lips.add(2, 1.0, crop(7))
    assert lips.coverage(1.0, 1.4) == 0.0
    lips.add(1, 1.0, crop(7))
    assert lips.coverage(0.98, 1.02) == 1.0


def test_crops_are_dropped_without_a_track():
    lips = LipCrops()
    lips.add(1, 1.0, crop(7))
    assert lips.coverage(0.98, 1.02) == 0.0


def test_a_new_track_clears():
    lips = LipCrops()
    lips.set_track(1)
    fill(lips, 0.0, 25)
    assert lips.coverage(0.0, 1.0) == 1.0
    lips.set_track(1)  # the same track keeps its crops
    assert lips.coverage(0.0, 1.0) == 1.0
    lips.set_track(2)
    assert lips.coverage(0.0, 1.0) == 0.0
    lips.set_track(1)
    assert lips.coverage(0.0, 1.0) == 0.0
    lips.set_track(1)
    fill(lips, 0.0, 25)
    lips.set_track(None)
    assert lips.coverage(0.0, 1.0) == 0.0


def test_crops_older_than_history_are_pruned():
    lips = LipCrops(history_s=3.0)
    lips.set_track(1)
    fill(lips, 0.0, 126)  # 0.00 .. 5.00 s
    assert lips.coverage(0.0, 1.0) == 0.0
    assert lips.coverage(1.8, 1.9) == 0.0
    assert lips.coverage(2.2, 5.0) == 1.0
    assert len(lips._crops) <= 76


def test_window_needs_ninety_percent_of_bins():
    # A run of m missing crops leaves m - 2 bins without one within 40 ms.
    span = (0.0, 2.0)  # 50 bins, centred at 0.02 + 0.04 k
    for missing, expected in ((7, 0.9), (8, 0.88)):
        lips = LipCrops()
        lips.set_track(1)
        skip = set(range(20, 20 + missing))
        for i in range(50):
            if i not in skip:
                lips.add(1, 0.02 + i * STEP, crop(i))
        assert lips.coverage(*span) == pytest.approx(expected)
        window = lips.window(*span)
        if missing == 7:
            assert window is not None
            assert window.shape == (50, CROP_SIDE, CROP_SIDE)
            assert window.dtype == np.uint8
        else:
            assert window is None
    assert lips.window(*span, min_coverage=0.85) is not None


def test_uncovered_bins_take_their_nearest_crop():
    lips = LipCrops()
    lips.set_track(1)
    skip = set(range(20, 27))  # bins 22..24 have no crop within 40 ms
    for i in range(50):
        if i not in skip:
            lips.add(1, 0.02 + i * STEP, crop(i))
    window = lips.window(0.0, 2.0)
    assert window is not None
    assert window[22, 0, 0] == 19  # nearer to crop 19 than to crop 27
    assert window[24, 0, 0] == 27
    assert window[30, 0, 0] == 30


def test_window_picks_the_nearest_crop_per_bin():
    lips = LipCrops()
    lips.set_track(1)
    # A 12.5 Hz camera: one crop per two bins, each a little off its bin centre.
    for i in range(13):
        lips.add(1, 10.0 + i * 0.08 + 0.01, crop(i))
    window = lips.window(10.0, 10.96)  # 24 bins, centres 10.02, 10.06, 10.10 ...
    assert window is not None
    assert window.shape == (24, CROP_SIDE, CROP_SIDE)
    values = window[:, 0, 0].tolist()
    # Crop i sits at 10.01 + 0.08 i. Bin 0 (10.02) is nearest crop 0 (10.01); bin 1
    # (10.06) is nearest crop 1 (10.09); bin 2 (10.10) crop 1; bin 23 (10.94) crop 12.
    assert values[0] == 0
    assert values[1] == 1
    assert values[2] == 1
    assert values[23] == 12
    assert values == sorted(values)  # time never runs backwards


def test_the_window_does_not_alias_the_stored_crops():
    lips = LipCrops()
    lips.set_track(1)
    source = crop(5)
    lips.add(1, 1.02, source)
    source[:] = 9  # the caller reuses its buffer
    window = lips.window(1.0, 1.04, min_coverage=0.0)
    assert window is not None and window.shape == (1, CROP_SIDE, CROP_SIDE)
    assert int(window[0, 0, 0]) == 5
    window[:] = 1
    again = lips.window(1.0, 1.04, min_coverage=0.0)
    assert again is not None and int(again[0, 0, 0]) == 5


def test_stale_crops_do_not_cover_a_new_span():
    lips = LipCrops()
    lips.set_track(1)
    fill(lips, 8.0, 51)  # up to t = 10.0
    assert lips.coverage(8.0, 10.0) > 0.9
    assert lips.coverage(12.0, 15.0) == 0.0
    assert lips.window(12.0, 15.0) is None


def test_backward_clock_clears():
    lips = LipCrops()
    lips.set_track(1)
    fill(lips, 100.0, 50)
    assert lips.coverage(100.0, 101.0) == 1.0
    lips.add(1, 5.0, crop(1))  # Visual restarted: its clock is far behind
    assert lips.coverage(100.0, 101.0) == 0.0
    assert lips.coverage(4.98, 5.02) == 1.0
    lips.add(1, 5.0, crop(2))  # an equal timestamp counts as backward, as AVBuffer
    assert len(lips._crops) == 1


def test_clear_empties_the_buffer_but_keeps_the_track():
    lips = LipCrops()
    lips.set_track(1)
    fill(lips, 0.0, 25)
    lips.clear()
    assert lips.coverage(0.0, 1.0) == 0.0
    fill(lips, 0.0, 25)
    assert lips.coverage(0.0, 1.0) == 1.0


def test_an_empty_or_inverted_span_has_no_coverage():
    lips = LipCrops()
    lips.set_track(1)
    fill(lips, 0.0, 25)
    assert lips.coverage(0.5, 0.5) == 0.0
    assert lips.coverage(0.6, 0.5) == 0.0
    assert lips.window(0.5, 0.5) is None
    assert lips.window(0.0, 1.0, min_coverage=0.0) is not None


def test_a_crop_of_the_wrong_shape_is_refused():
    lips = LipCrops()
    lips.set_track(1)
    with pytest.raises(ValueError):
        lips.add(1, 1.0, np.zeros((64, 64), np.uint8))


def test_concurrent_adds_and_reads_do_not_break():
    lips = LipCrops()
    lips.set_track(1)
    stop = threading.Event()
    errors: list[BaseException] = []

    def reader():
        try:
            while not stop.is_set():
                window = lips.window(0.0, 2.0, min_coverage=0.0)
                assert window is None or window.shape == (50, CROP_SIDE, CROP_SIDE)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    thread = threading.Thread(target=reader)
    thread.start()
    for i in range(500):
        lips.add(1, i * 0.01, crop(i % 256))
    stop.set()
    thread.join()
    assert not errors
