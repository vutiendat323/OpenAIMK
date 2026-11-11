import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / ".runtime/models/silero_vad.onnx"
GREETING = ROOT / "trendcoffee/static/voice/maple/greeting.wav"

SCRIPT = """
import json, sys, wave
import numpy as np
from scipy.signal import resample_poly
from trendcoffee.vad import SileroVad

model, greeting = sys.argv[1], sys.argv[2]
with wave.open(greeting, 'rb') as clip:
    rate = clip.getframerate()
    assert clip.getnchannels() == 1 and clip.getsampwidth() == 2
    samples = np.frombuffer(clip.readframes(clip.getnframes()), dtype=np.int16)
samples = resample_poly(samples.astype(np.float32), 16000, rate)
pcm = np.clip(samples, -32768, 32767).astype('<i2').tobytes()
packets = [pcm[i : i + 2560] for i in range(0, len(pcm) - 2559, 2560)]

vad = SileroVad(model)
speech = [vad.packet(packet) for packet in packets]
probability = vad.last_probability

# Cut the clip mid-sentence so the last packet is real speech, then go silent
# without reset: the 3-packet hangover must hold, then the gate must close.
vad.reset()
for packet in packets[:20]:
    vad.packet(packet)
last_was_speech = vad.last_probability >= vad.threshold
silence = bytes(2560)
quiet = [vad.packet(silence) for _ in range(25)]

# Reset in the middle of a hangover: nothing of the old speech may remain.
vad.reset()
for packet in packets[:20]:
    vad.packet(packet)
in_hangover = vad.packet(silence)
vad.reset()
after_reset = vad.packet(silence)
print(json.dumps({
    'packets': len(packets),
    'speech_ratio': sum(speech) / len(speech),
    'probability_is_float': isinstance(probability, float),
    'last_was_speech': last_was_speech,
    'quiet': quiet,
    'in_hangover': in_hangover,
    'after_reset': after_reset,
}))
"""


def test_silero_vad_hears_trends_greeting_and_ignores_silence():
    python = Path(os.environ.get("TREND_AV_PYTHON", ROOT / "Visual/.venv/bin/python"))
    if not python.is_file():
        pytest.skip("Kiosk perception Python environment needed")
    if not MODEL.is_file():
        pytest.skip("Silero VAD model needed at .runtime/models/silero_vad.onnx")
    greeting = GREETING
    if not greeting.is_file():
        greeting = ROOT / "frontend/public/voice/maple/greeting.wav"
    if not greeting.is_file():
        pytest.skip("Trend greeting clip needed")
    result = subprocess.run(
        [str(python), "-B", "-c", SCRIPT, str(MODEL), str(greeting)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    assert result.returncode == 0, result.stderr[-2000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report["packets"] >= 35
    assert report["speech_ratio"] >= 0.6
    assert report["probability_is_float"] is True
    assert report["last_was_speech"] is True
    assert report["quiet"] == [True] * 3 + [False] * 22
    assert report["in_hangover"] is True
    assert report["after_reset"] is False
