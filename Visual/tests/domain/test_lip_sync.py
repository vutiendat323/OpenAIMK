"""Lip-sync confidence from per-position lip and audio features (pure maths)."""

import numpy as np
import pytest

from Visual.domain.lip_sync import confidence


def _features(n=34, dim=16, seed=0):
    return np.random.default_rng(seed).normal(size=(n, dim)).astype(np.float32)


def test_audio_that_follows_the_lips_at_the_kiosk_offset_is_confident():
    lip = _features()
    aud = np.roll(lip, 1, axis=0)  # audio position i + 1 belongs to lip position i: offset -1
    assert confidence(lip, aud, offset=-1) > 3.0


def test_unrelated_audio_is_not_confident():
    assert confidence(_features(seed=0), _features(seed=1), offset=-1) < 0.5


def test_sync_far_from_the_kiosk_offset_does_not_count():
    lip = _features()
    aud = np.roll(lip, -6, axis=0)  # in sync 7 frames away from the kiosk's own offset
    assert confidence(lip, aud, offset=-1) < 0.5


def test_one_frame_of_jitter_around_the_offset_still_counts():
    lip = _features()
    assert confidence(lip, np.roll(lip, 2, axis=0), offset=-1) > 3.0
    assert confidence(lip, lip, offset=-1) > 3.0


def test_too_few_positions_give_no_answer():
    with pytest.raises(ValueError):
        confidence(_features(n=12), _features(n=12), offset=-1)
