"""Five-point alignment to the ArcFace 112x112 template (Face-ID, 2026-11-25)."""

import cv2
import numpy as np

from Visual.infrastructure.faces.align import ARCFACE_DST, align_arcface


def _dots(frame, points):
    for x, y in points:
        cv2.circle(frame, (int(round(x)), int(round(y))), 2, (255, 255, 255), -1)


def _centroids(crop):
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    count, _, _, centres = cv2.connectedComponentsWithStats((gray > 100).astype(np.uint8))
    return np.array(sorted(centres[1:].tolist(), key=lambda p: (round(p[1] / 10), p[0])))


def test_align_maps_the_five_points_to_the_arcface_template():
    angle, scale, shift = np.deg2rad(12.0), 2.3, np.array([180.0, 120.0])
    rot = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    landmarks = (ARCFACE_DST @ rot.T) * scale + shift
    frame = np.zeros((480, 640, 3), np.uint8)
    _dots(frame, landmarks)

    crop = align_arcface(frame, landmarks)

    assert crop.shape == (112, 112, 3) and crop.dtype == np.uint8
    found = _centroids(crop)
    expected = np.array(sorted(ARCFACE_DST.tolist(), key=lambda p: (round(p[1] / 10), p[0])))
    assert found.shape == (5, 2)
    assert np.abs(found - expected).max() < 1.5
