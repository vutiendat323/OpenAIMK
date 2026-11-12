"""The kiosk's Visual worker honours the operator's ASD capture switch (perception environment)."""

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

BODY = """
import json, sys
from trendcoffee.visual_worker import capture_buffer

off = capture_buffer({})
on = capture_buffer({"VISION_ASD_CAPTURE_DIR": sys.argv[1]})
print(json.dumps({"off": off is None, "on": type(on).__name__, "colour": on.wants_colour}))
"""


def test_the_capture_switch_gives_the_recording_buffer_and_is_off_by_default(tmp_path):
    python = Path(os.environ.get("TREND_AV_PYTHON", ROOT / "Visual/.venv/bin/python"))
    if not python.is_file():
        pytest.skip("Kiosk perception Python environment needed")
    target = tmp_path / "capture"
    result = subprocess.run(
        [str(python), "-B", "-c", BODY, str(target)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report == {"off": True, "on": "RecordingAVBuffer", "colour": True}
    assert target.is_dir()
