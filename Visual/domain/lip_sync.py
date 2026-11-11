"""Lip-sync confidence: do the lips of a face and the audio move together?

A lip-sync model gives one feature vector per 0.2 s position of the face video and one per
position of the audio. Audio that belongs to the face is close to it at the camera-to-microphone
offset of the device and far at every other offset; audio from somebody else is equally far
everywhere. The confidence is that contrast (SyncNet's own measure, read near the known offset).
"""

from __future__ import annotations

import numpy as np

MAX_SHIFT = 10  # offsets compared, in 40 ms frames on each side
SPAN = 2  # frames around the device offset that still count as in sync


def confidence(lip: np.ndarray, aud: np.ndarray, *, offset: int) -> float:
    """Median distance over all offsets minus the best distance near `offset`.

    `lip[i]` and `aud[j]` are the features of positions i and j (25 per second); at offset o lip
    position i is compared with audio position i - o. Each offset averages only the positions
    both sides have.
    """
    n = min(len(lip), len(aud))
    if n <= 2 * MAX_SHIFT:
        raise ValueError(f"need more than {2 * MAX_SHIFT} positions, got {n}")
    if abs(offset) + SPAN > MAX_SHIFT:
        raise ValueError(f"offset {offset} is outside the compared range")
    lip, aud = np.asarray(lip[:n], np.float32), np.asarray(aud[:n], np.float32)
    mean = {}
    for o in range(-MAX_SHIFT, MAX_SHIFT + 1):
        i = np.arange(max(0, o), min(n, n + o))
        mean[o] = float(np.linalg.norm(lip[i] - aud[i - o], axis=1).mean())
    near = min(mean[o] for o in range(offset - SPAN, offset + SPAN + 1))
    return float(np.median(list(mean.values())) - near)
