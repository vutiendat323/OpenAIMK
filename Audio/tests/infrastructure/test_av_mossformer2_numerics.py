"""AV-MossFormer2's vendored network in half precision (2026-12-06).

fp16 autocast first hit a device-side assert (`overlap_and_add` built its frame indices
in the signal's dtype: fp16 holds integers only up to 2048), then NaN (the FLASH
attention's relu(q.k)^2 and its sums over the whole sequence overflow fp16). Measured in
output/gpu-stack-2026-12-06/. CPU only: torch, no GPU, no weights.
"""

from __future__ import annotations

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("einops")
pytest.importorskip("rotary_embedding_torch")

from audio.infrastructure.tse.av_mossformer2 import av_mossformer2 as avm  # noqa: E402
from audio.infrastructure.tse.av_mossformer2.mossformer.utils import (  # noqa: E402
    Transformer as flash,
)


def _overlap_and_add_by_hand(frames: torch.Tensor, step: int) -> torch.Tensor:
    count, length = frames.shape[-2:]
    size = step * (count - 1) + length
    out = torch.zeros(*frames.shape[:-2], size, dtype=frames.dtype)
    for i in range(count):
        out[..., i * step : i * step + length] += frames[..., i, :]
    return out


def test_overlap_and_add_runs_on_the_signals_own_device():
    # It sent its indices to CUDA whatever the signal's device (a host copy each call).
    frames = torch.randn(1, 2, 50, 16)
    expected = _overlap_and_add_by_hand(frames, 8)
    assert torch.allclose(avm.overlap_and_add(frames, 8), expected)


def test_overlap_and_add_keeps_every_frame_in_place_in_half_precision():
    # 3000 frames of 16 samples, step 8: 3001 sub-frames, past fp16's exact 2048.
    frames = torch.rand(1, 3000, 16) - 0.5
    expected = _overlap_and_add_by_hand(frames, 8)
    got = avm.overlap_and_add(frames.half(), 8)
    assert got.dtype == torch.float16
    assert torch.allclose(got.float(), expected, atol=2e-3)


def test_the_flash_attention_runs_in_fp32_under_autocast():
    # The rest of the layer may run in half precision; the attention's sums may not.
    layer = flash.FLASH_ShareA_FFConvM(
        dim=32, group_size=16, query_key_dim=16, expansion_factor=4.0, dropout=0.0
    )
    layer.eval()
    seen = []
    original = layer.cal_attention

    def spy(*args, **kwargs):
        seen.extend(a.dtype for a in args if torch.is_tensor(a))
        return original(*args, **kwargs)

    layer.cal_attention = spy
    with torch.inference_mode(), torch.autocast("cpu", dtype=torch.bfloat16):
        out = layer(torch.randn(1, 40, 32))
    assert seen and all(dtype == torch.float32 for dtype in seen)
    assert torch.isfinite(out.float()).all()


def test_the_flash_layer_in_fp32_is_unchanged_by_the_fp32_attention():
    # Outside autocast the fp32 attention changes nothing: the same output by hand.
    torch.manual_seed(0)
    layer = flash.FLASH_ShareA_FFConvM(
        dim=32, group_size=16, query_key_dim=16, expansion_factor=4.0, dropout=0.0
    )
    layer.eval()
    x = torch.randn(1, 40, 32)
    with torch.inference_mode():
        out = layer(x)
        v, u = layer.to_hidden(x_shift := _shifted(x)).chunk(2, dim=-1)
        qk = layer.to_qk(x_shift)
        att_v, att_u = layer.cal_attention(x, *layer.qk_offset_scale(qk), v, u)
        by_hand = x + layer.to_out((att_u * v) * layer.gateActivate(att_v * u))
    assert torch.equal(out, by_hand)


def _shifted(x: torch.Tensor) -> torch.Tensor:
    x_shift, x_pass = x.chunk(2, dim=-1)
    shifted = torch.nn.functional.pad(x_shift, (0, 0, 1, -1), value=0.0)
    return torch.cat((shifted, x_pass), dim=-1)
