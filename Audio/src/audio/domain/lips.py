"""The current guest's recent face crops, for lip-conditioned speech separation.

Visual pushes one 112x112 grey crop per camera frame with the camera's wall-clock
timestamp (``time.time()``, the clock of the audio spans). The gate session asks for the
crops of a span of audio time. Crops live in memory only, for ``history_s`` seconds, and
are cleared when the guest (track) changes; they are never logged or written.
"""

from __future__ import annotations

import math
import threading
from collections import deque

import numpy as np

CROP_SIDE = 112
# A bin whose nearest crop is exactly one tolerance away still counts (float fuzz).
_EPSILON = 1e-9


class LipCrops:
    """The selected track's last ``history_s`` seconds of grey face crops."""

    def __init__(self, history_s: float = 3.0) -> None:
        self._history = history_s
        self._lock = threading.Lock()
        self._track: int | None = None
        self._crops: deque[tuple[float, np.ndarray]] = deque()

    def set_track(self, track_id: int | None) -> None:
        """Follow *track_id*; a different id (or None) drops every crop held."""
        with self._lock:
            if track_id != self._track:
                self._track = track_id
                self._crops.clear()

    def clear(self) -> None:
        with self._lock:
            self._crops.clear()

    def add(self, track_id: int, ts: float, crop: np.ndarray) -> None:
        """Keep one crop of the followed track; crops of other tracks are dropped."""
        if np.shape(crop) != (CROP_SIDE, CROP_SIDE):
            raise ValueError(
                f"a lip crop is {CROP_SIDE}x{CROP_SIDE}, got {np.shape(crop)}"
            )
        if not math.isfinite(ts):
            return
        with self._lock:
            if self._track is None or track_id != self._track:
                return
            if self._crops and ts <= self._crops[-1][0]:
                # A backward camera-clock step (Visual restarted): the ordering that
                # pruning and lookup rely on no longer holds, so start over.
                self._crops.clear()
            self._crops.append((float(ts), np.array(crop, dtype=np.uint8, copy=True)))
            cutoff = ts - self._history
            while len(self._crops) > 1 and self._crops[0][0] <= cutoff:
                self._crops.popleft()

    def coverage(
        self, t0: float, t1: float, *, fps: int = 25, tolerance_s: float = 0.04
    ) -> float:
        """The share of the span's bins with a crop within tolerance of their centre."""
        with self._lock:
            return self._lookup_locked(t0, t1, fps, tolerance_s)[1]

    def window(
        self,
        t0: float,
        t1: float,
        *,
        fps: int = 25,
        tolerance_s: float = 0.04,
        min_coverage: float = 0.9,
    ) -> np.ndarray | None:
        """``(round((t1 - t0) * fps), 112, 112)`` uint8 crops, one per bin, or None.

        Bin *k* is centred at ``t0 + (k + 0.5) / fps`` and takes the nearest crop. None
        when fewer than *min_coverage* of the bins have a crop within *tolerance_s*;
        past that, a bin without one takes its nearest crop all the same.
        """
        with self._lock:
            nearest, covered = self._lookup_locked(t0, t1, fps, tolerance_s)
            if nearest is None or covered < min_coverage - _EPSILON:
                return None
            return np.stack([self._crops[i][1] for i in nearest])

    def _lookup_locked(
        self, t0: float, t1: float, fps: int, tolerance_s: float
    ) -> tuple[np.ndarray | None, float]:
        bins = round((t1 - t0) * fps)
        if bins <= 0 or not self._crops:
            return None, 0.0
        stamps = np.fromiter(
            (ts for ts, _ in self._crops), np.float64, len(self._crops)
        )
        centres = t0 + (np.arange(bins) + 0.5) / fps
        right = np.clip(np.searchsorted(stamps, centres), 0, len(stamps) - 1)
        left = np.maximum(right - 1, 0)
        use_left = np.abs(stamps[left] - centres) <= np.abs(stamps[right] - centres)
        nearest = np.where(use_left, left, right)
        near_enough = np.abs(stamps[nearest] - centres) <= tolerance_s + _EPSILON
        return nearest, float(np.count_nonzero(near_enough)) / bins
