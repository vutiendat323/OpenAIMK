"""Active-speaker domain types and the bounded audio/video window buffer.

``AsdWindow``/``AsdResult`` are the typed values that cross into the model
provider and back.  ``AVBuffer`` is the thread-safe hand-off: it accumulates
80 ms audio packets and 30 Hz face crops for the one currently selected
track, assembles the newest complete 1 s/25-crop window on demand, and holds
the latest published result.  It never touches the model.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

PACKET_SECS = 0.080
PACKET_SAMPLES = 1280
WINDOW_SECS = 1.0
WINDOW_SAMPLES = 16000
NUM_BINS = 25
BIN_STEP_SECS = 0.04
BIN_OFFSET_SECS = 0.02
NEAREST_TOLERANCE_SECS = 0.08
CONTINUITY_TOLERANCE_SECS = 0.020
HISTORY_SECS = 3.0
RESULT_VALID_SECS = 2.0  # window support end (audio_t0 + 1.0) + 1.0 grace
MAX_EXTRA_TRACKS = 2
SYNC_PACKETS = 19  # one lip-sync window: 1.52 s of audio ...
SYNC_SAMPLES = SYNC_PACKETS * PACKET_SAMPLES
SYNC_FRAMES = 38  # ... and its 25 Hz colour face views
SYNC_EVERY_PACKETS = 3  # a new lip-sync window at most every 0.24 s
SYNC_VALID_SECS = 2.0  # a confidence older than this past its window end is stale

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AsdWindow:
    stream_id: str
    track_id: int
    audio_t0: float
    pcm16: np.ndarray
    crops: np.ndarray


@dataclass(frozen=True)
class AsdResult:
    stream_id: str
    track_id: int
    audio_t0: float
    probabilities: np.ndarray


@dataclass(frozen=True)
class SyncWindow:
    stream_id: str
    track_id: int
    end: float  # audio time the window ends at
    pcm16: np.ndarray  # (SYNC_SAMPLES,) int16
    views: np.ndarray  # (SYNC_FRAMES, 224, 224, 3) uint8 colour face views


@dataclass(frozen=True)
class LipSync:
    stream_id: str
    track_id: int
    end: float
    confidence: float


def _match_crops(
    crops: list[tuple[float, np.ndarray]], audio_t0: float, offset_secs: float
) -> np.ndarray | None:
    """Align 25 x 40 ms bins to nearest crops within NEAREST_TOLERANCE_SECS."""
    if not crops:
        return None
    crop_ts = [ts for ts, _ in crops]
    crops_out = []
    for k in range(NUM_BINS):
        center = audio_t0 + offset_secs + BIN_OFFSET_SECS + BIN_STEP_SECS * k
        idx = min(range(len(crop_ts)), key=lambda i: abs(crop_ts[i] - center))
        if abs(crop_ts[idx] - center) > NEAREST_TOLERANCE_SECS:
            return None
        crops_out.append(crops[idx][1])
    return np.stack(crops_out)


class AVBuffer:
    """Bounded audio/video state for one active stream's selected track.

    One packet-rate audio history and one camera-rate crop history, both
    pruned to 3 s.  ``next_window`` returns copies, so a worker can run
    inference outside this lock; it never mutates or blocks on the model.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stream_id: str | None = None
        self._track_id: int | None = None
        self._audio: list[tuple[int, float, np.ndarray]] = []  # (seq, t0, samples)
        self._next_seq: int | None = None
        self._next_t0: float | None = None
        self._crops: list[tuple[float, np.ndarray]] = []  # (ts, crop)
        self._views: list[tuple[float, np.ndarray]] = []  # (ts, colour face view)
        self._sync_issued: float | None = None  # end of the lip-sync window in flight
        self._sync_end: float | None = None  # end of the newest lip-sync window issued
        self._sync: LipSync | None = None
        self._last_window_end: float | None = None
        self._result: AsdResult | None = None
        self._extra_crops: dict[int, list[tuple[float, np.ndarray]]] = {}
        self._extra_last_window_end: dict[int, float] = {}
        self._extra_issued_t0: dict[int, float] = {}
        self._extra_results: dict[int, AsdResult] = {}
        # The audio_t0 of the one window currently issued -- single-worker
        # contract (Task 3): a worker takes the latest window, infers
        # outside this lock, then publishes; a newer next_window() call
        # supersedes an older, still in-flight one by moving this token, so
        # only that newer window's own result can ever land. Any reset
        # (gap, track change, start/stop_stream) clears it to None, which no
        # real result ever matches -- this is what makes "a reset discards
        # late results" hold even across a backward clock step, where a
        # simple floor on audio_t0 could not (the new, correct audio_t0 can
        # be smaller than the stale one).
        self._issued_t0: float | None = None
        # Protocol v2: the backend's locked customer. While set, the track
        # loop crops only this track, even when another face is nearer.
        self._pinned: int | None = None
        # Wakes the ASD worker when audio or a crop arrives, instead of a
        # fixed 80 ms hop. Shares the buffer lock.
        self._input = threading.Condition(self._lock)
        self._publish_listener: Callable[[AsdResult], None] | None = None
        self._crop_listener: Callable[[int, float, np.ndarray], None] | None = None

    @property
    def active(self) -> bool:
        with self._lock:
            return self._stream_id is not None

    def start_stream(self, stream_id: str) -> None:
        with self._lock:
            self._stream_id = stream_id
            self._reset_locked()

    def stop_stream(self, stream_id: str) -> None:
        with self._lock:
            if stream_id != self._stream_id:
                return
            self._stream_id = None
            self._reset_locked()

    def _clear_extra_track_locked(self, track_id: int) -> None:
        self._extra_crops.pop(track_id, None)
        self._extra_last_window_end.pop(track_id, None)
        self._extra_issued_t0.pop(track_id, None)
        self._extra_results.pop(track_id, None)

    def _clear_all_extra_locked(self) -> None:
        self._extra_crops.clear()
        self._extra_last_window_end.clear()
        self._extra_issued_t0.clear()
        self._extra_results.clear()

    def _reset_locked(self) -> None:
        self._track_id = None
        self._audio.clear()
        self._next_seq = None
        self._next_t0 = None
        self._crops.clear()
        self._last_window_end = None
        self._result = None
        self._issued_t0 = None
        self._pinned = None
        self._clear_all_extra_locked()
        self._reset_sync_locked()

    def _reset_sync_locked(self) -> None:
        self._views.clear()
        self._sync_issued = self._sync_end = self._sync = None

    def select_track(self, track_id: int | None) -> None:
        with self._lock:
            if track_id == self._track_id:
                return
            self._track_id = track_id
            self._crops.clear()
            self._reset_sync_locked()
            self._result = None
            self._issued_t0 = None  # a reset: any window in flight for the
            # track we're leaving must not land as this one's result.
            if track_id is None:
                self._clear_all_extra_locked()
            else:
                self._clear_extra_track_locked(track_id)

    @property
    def pinned_track(self) -> int | None:
        with self._lock:
            return self._pinned

    def pin_track(self, track_id: int | None) -> None:
        """Hold ASD on one track (the backend's locked customer); None releases it."""
        with self._lock:
            self._pinned = track_id
        if track_id is not None:
            self.select_track(track_id)

    def wait_for_input(self, timeout: float) -> None:
        """Block until audio or a crop arrives, or *timeout* seconds pass."""
        with self._input:
            self._input.wait(timeout)

    def set_publish_listener(self, listener: Callable[[AsdResult], None] | None) -> None:
        """Called with each published result, on the publishing thread."""
        self._publish_listener = listener

    def set_crop_listener(
        self, listener: Callable[[int, float, np.ndarray], None] | None
    ) -> None:
        """Called with (track_id, ts, crop) for each stored crop of the selected track.

        Runs on the pushing (track loop) thread, outside the buffer lock; the
        crop is the stored copy and must not be modified.  A raising listener
        is logged and never reaches the caller.
        """
        self._crop_listener = listener

    def push_audio(self, stream_id: str, seq: int, t0: float, pcm16: np.ndarray) -> bool:
        """Accept one 80 ms int16 packet for the current stream.

        Contiguous means seq == previous seq + 1 and the timestamp is within
        20 ms of the previous packet's expected end.  A gap clears history
        and the current result and starts fresh from this packet; the caller
        gets False either way (rejected, or accepted but as a reset).
        """
        with self._lock:
            if (stream_id != self._stream_id or pcm16.shape != (PACKET_SAMPLES,)
                    or pcm16.dtype != np.int16):
                return False
            contiguous = (
                self._next_seq is not None
                and seq == self._next_seq
                and self._next_t0 is not None
                and abs(t0 - self._next_t0) <= CONTINUITY_TOLERANCE_SECS
            )
            if not contiguous:
                self._audio.clear()
                self._sync_issued = self._sync_end = self._sync = None
                self._result = None
                self._last_window_end = None
                self._issued_t0 = None  # a reset: discard any in-flight window
                self._extra_results.clear()
                self._extra_last_window_end.clear()
                self._extra_issued_t0.clear()
            self._audio.append((seq, t0, np.array(pcm16, dtype=np.int16, copy=True)))
            self._next_seq = seq + 1
            self._next_t0 = t0 + PACKET_SECS
            self._prune_audio_locked()
            self._input.notify_all()
            return contiguous

    def _prune_audio_locked(self) -> None:
        if not self._audio:
            return
        cutoff = self._audio[-1][1] + PACKET_SECS - HISTORY_SECS
        while len(self._audio) > 1 and self._audio[0][1] + PACKET_SECS <= cutoff:
            self._audio.pop(0)

    # True on a buffer that also takes the 224x224 colour face view of each crop (a lip-sync
    # model is loaded, or the operator's capture); the tracker then offers it through push_colour.
    wants_colour = False

    def push_colour(self, track_id: int, ts: float, view: np.ndarray) -> None:
        """Keeps the selected track's colour face views for the lip-sync window."""
        if view is None or not self.wants_colour:
            return
        with self._lock:
            if self._track_id is None or track_id != self._track_id:
                return
            if self._views and ts <= self._views[-1][0]:
                self._views.clear()  # a backward camera-clock step, as in push_crop
            self._views.append((ts, np.array(view, dtype=np.uint8, copy=True)))
            cutoff = ts - HISTORY_SECS
            while len(self._views) > 1 and self._views[0][0] <= cutoff:
                self._views.pop(0)

    def sync_window(self, *, offset_secs: float, now: float) -> SyncWindow | None:
        """The newest 1.52 s of audio with its 38 colour views, or None.

        Same view rule as `next_window`: each 40 ms bin takes the nearest view, within 80 ms.
        A new window is issued at most every `SYNC_EVERY_PACKETS` packets.
        """
        with self._lock:
            if self._stream_id is None or self._track_id is None or not self._views:
                return None
            if len(self._audio) < SYNC_PACKETS:
                return None
            end = self._audio[-1][1] + PACKET_SECS
            if (self._sync_end is not None
                    and end < self._sync_end + SYNC_EVERY_PACKETS * PACKET_SECS - 1e-3):
                return None
            start = end - SYNC_PACKETS * PACKET_SECS
            stamps = [ts for ts, _ in self._views]
            views = []
            for k in range(SYNC_FRAMES):
                center = start + offset_secs + BIN_OFFSET_SECS + BIN_STEP_SECS * k
                idx = min(range(len(stamps)), key=lambda i: abs(stamps[i] - center))
                if abs(stamps[idx] - center) > NEAREST_TOLERANCE_SECS:
                    return None
                views.append(self._views[idx][1])
            pcm = np.concatenate([p for _, _, p in self._audio[-SYNC_PACKETS:]])
            self._sync_end = self._sync_issued = end
            return SyncWindow(self._stream_id, self._track_id, end, pcm, np.stack(views))

    def publish_sync(self, window: SyncWindow, confidence: float) -> bool:
        """Stores the confidence of the window issued last; a reset since then drops it."""
        with self._lock:
            if (window.stream_id != self._stream_id or window.track_id != self._track_id
                    or window.end != self._sync_issued):
                return False
            self._sync = LipSync(window.stream_id, window.track_id, window.end, float(confidence))
            return True

    def latest_sync(self, now: float) -> LipSync | None:
        with self._lock:
            if self._sync is None or now > self._sync.end + SYNC_VALID_SECS:
                return None
            return self._sync

    def push_crop(self, track_id: int, ts: float, crop: np.ndarray) -> None:
        with self._lock:
            if self._track_id is None or track_id != self._track_id:
                return
            if self._crops and ts <= self._crops[-1][0]:
                # A backward camera-clock step: the ordering pruning relies
                # on no longer holds, so start over rather than risk an
                # unsorted, unbounded history.
                self._crops.clear()
            stored = np.array(crop, dtype=np.uint8, copy=True)
            self._crops.append((ts, stored))
            self._input.notify_all()
            cutoff = ts - HISTORY_SECS
            while len(self._crops) > 1 and self._crops[0][0] <= cutoff:
                self._crops.pop(0)
            listener = self._crop_listener
        if listener is not None:
            try:
                listener(track_id, ts, stored)
            except Exception:  # a listener must never stop the track loop
                _log.exception("ASD crop listener failed")

    def push_extra_crop(self, track_id: int, ts: float, crop: np.ndarray) -> None:
        """Store one grayscale crop for a nearby non-primary track (at most MAX_EXTRA_TRACKS)."""
        with self._lock:
            if self._stream_id is None or track_id == self._track_id:
                return
            stale = [tid for tid, c in self._extra_crops.items()
                     if not c or c[-1][0] <= ts - HISTORY_SECS]
            for tid in stale:
                self._clear_extra_track_locked(tid)
            if track_id not in self._extra_crops and len(self._extra_crops) >= MAX_EXTRA_TRACKS:
                oldest_tid = min(self._extra_crops, key=lambda tid: self._extra_crops[tid][-1][0])
                if ts - self._extra_crops[oldest_tid][-1][0] <= NEAREST_TOLERANCE_SECS:
                    return
                self._clear_extra_track_locked(oldest_tid)
            crops = self._extra_crops.setdefault(track_id, [])
            if crops and ts <= crops[-1][0]:
                crops.clear()
            stored = np.array(crop, dtype=np.uint8, copy=True)
            crops.append((ts, stored))
            cutoff = ts - HISTORY_SECS
            while len(crops) > 1 and crops[0][0] <= cutoff:
                crops.pop(0)

    def next_window(self, *, offset_secs: float, now: float) -> AsdWindow | None:
        """The newest complete 1 s audio window with 25 matching crops, or None.

        Bin *k* is centered at ``audio_t0 + offset_secs + 0.02 + 0.04*k`` and
        must land within 80 ms of a real crop timestamp; a duplicate nearest
        crop is fine, a miss means no window.  Never returns the same
        (unchanged) audio end twice.
        """
        with self._lock:
            if self._stream_id is None or self._track_id is None or not self._audio:
                return None
            total_samples = sum(len(pcm) for _, _, pcm in self._audio)
            if total_samples < WINDOW_SAMPLES:
                return None
            end = self._audio[-1][1] + PACKET_SECS
            if self._last_window_end is not None and end <= self._last_window_end:
                return None
            if not self._crops:
                return None
            audio_t0 = end - WINDOW_SECS
            pcm = np.concatenate([p for _, _, p in self._audio])[-WINDOW_SAMPLES:]

            crops_stacked = _match_crops(self._crops, audio_t0, offset_secs)
            if crops_stacked is None:
                return None

            self._last_window_end = end
            # This is now the one issued window: only a result computed from
            # exactly this audio_t0 may publish. Calling next_window again
            # before that result arrives moves the token, so a newer take
            # supersedes an older, still in-flight one (the single-worker
            # contract Task 3's worker relies on: take one window, infer
            # outside this lock, publish -- never queue more than one).
            self._issued_t0 = audio_t0
            return AsdWindow(
                self._stream_id, self._track_id, audio_t0,
                pcm.copy(), crops_stacked,
            )

    def extra_windows(
        self, primary: AsdWindow, *, offset_secs: float, now: float
    ) -> list[AsdWindow]:
        """Matching 1 s crop windows for nearby non-primary tracks on *primary*'s audio."""
        with self._lock:
            if (self._stream_id is None or primary.stream_id != self._stream_id
                    or self._issued_t0 != primary.audio_t0):
                return []
            end = primary.audio_t0 + WINDOW_SECS
            windows: list[AsdWindow] = []
            for tid, crops in sorted(self._extra_crops.items()):
                if tid == self._track_id:
                    continue
                last_end = self._extra_last_window_end.get(tid)
                if last_end is not None and end <= last_end:
                    continue
                crops_stacked = _match_crops(crops, primary.audio_t0, offset_secs)
                if crops_stacked is None:
                    continue
                self._extra_last_window_end[tid] = end
                self._extra_issued_t0[tid] = primary.audio_t0
                windows.append(
                    AsdWindow(
                        primary.stream_id, tid, primary.audio_t0,
                        primary.pcm16, crops_stacked,
                    )
                )
                if len(windows) >= MAX_EXTRA_TRACKS:
                    break
            return windows

    def publish(self, result: AsdResult) -> bool:
        with self._lock:
            if (result.stream_id != self._stream_id or result.track_id != self._track_id
                    or result.audio_t0 != self._issued_t0):
                return False
            self._result = result
            listener = self._publish_listener
        if listener is not None:
            try:
                listener(result)
            except Exception:  # a listener must never stop the ASD worker
                _log.exception("ASD publish listener failed")
        return True

    def publish_extra(self, result: AsdResult) -> bool:
        """Store and broadcast an ASD result computed for a nearby non-primary track."""
        with self._lock:
            if (result.stream_id != self._stream_id
                    or result.track_id == self._track_id
                    or self._extra_issued_t0.get(result.track_id) != result.audio_t0):
                return False
            self._extra_results[result.track_id] = result
            listener = self._publish_listener
        if listener is not None:
            try:
                listener(result)
            except Exception:  # a listener must never stop the ASD worker
                _log.exception("ASD publish listener failed")
        return True

    def latest_result(self, now: float) -> AsdResult | None:
        with self._lock:
            if self._result is None or now > self._result.audio_t0 + RESULT_VALID_SECS:
                return None
            return self._result

    def latest_extra_results(self, now: float) -> list[AsdResult]:
        """All still-fresh ASD results for nearby non-primary tracks, ordered by track_id."""
        with self._lock:
            stale = [tid for tid, res in self._extra_results.items()
                     if now > res.audio_t0 + RESULT_VALID_SECS]
            for tid in stale:
                del self._extra_results[tid]
            return [self._extra_results[tid] for tid in sorted(self._extra_results)]
