"""SyncNet adapter: shapes, determinism and the manifest check (random weights, CPU, no download)."""

import hashlib
import json

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from Visual.infrastructure.active_speaker.syncnet import (  # noqa: E402
    FRAMES,
    SAMPLES,
    SyncNet,
    SyncNetModel,
)


@pytest.fixture(scope="module")
def model_path(tmp_path_factory):
    torch.manual_seed(0)
    path = tmp_path_factory.mktemp("syncnet") / "syncnet.model"
    torch.save(SyncNetModel().state_dict(), path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (path.parent / "syncnet.model.json").write_text(json.dumps({"sha256": digest}))
    return str(path)


def _inputs(seed=0):
    rng = np.random.default_rng(seed)
    pcm = (rng.normal(size=SAMPLES) * 3000).astype(np.int16)
    views = rng.integers(0, 255, (FRAMES, 224, 224, 3), dtype=np.uint8)
    return pcm, views


def test_the_window_is_19_packets_and_38_frames():
    assert SAMPLES == 19 * 1280 and FRAMES == 38


def test_confidence_is_one_finite_number_and_repeats(model_path):
    net = SyncNet(model_path, device="cpu", offset_frames=-1)
    pcm, views = _inputs()
    first = net.confidence(pcm, views)
    assert isinstance(first, float) and np.isfinite(first)
    assert net.confidence(pcm, views) == pytest.approx(first, abs=1e-4)


def test_wrong_shapes_are_refused(model_path):
    net = SyncNet(model_path, device="cpu", offset_frames=-1)
    pcm, views = _inputs()
    with pytest.raises(ValueError):
        net.confidence(pcm[:-1], views)
    with pytest.raises(ValueError):
        net.confidence(pcm, views[:, :112])
    with pytest.raises(ValueError):
        net.confidence(pcm.astype(np.float32), views)


def test_weights_that_do_not_match_the_manifest_are_refused(model_path, tmp_path):
    other = tmp_path / "syncnet.model"
    other.write_bytes(open(model_path, "rb").read())
    (tmp_path / "syncnet.model.json").write_text(json.dumps({"sha256": "0" * 64}))
    with pytest.raises(ValueError):
        SyncNet(str(other), device="cpu", offset_frames=-1)
