from pathlib import Path

from trendcoffee.visual_worker import asd_tensorrt_cache


def test_the_kiosk_runs_light_asd_on_tensorrt_with_a_cache_under_runtime():
    root = Path("/kiosk")
    assert asd_tensorrt_cache({}, root) == str(root / ".runtime/models/light_asd_trt")


def test_trend_asd_tensorrt_0_keeps_the_cuda_ep():
    assert asd_tensorrt_cache({"TREND_ASD_TENSORRT": "0"}, Path("/kiosk")) == ""
    assert asd_tensorrt_cache({"TREND_ASD_TENSORRT": " 0 "}, Path("/kiosk")) == ""
