"""Fusion evidence logs and Trend's own voiceprint (user request 2026-11-11).

Root causes found on 2026-11-11: av_worker never configured logging, so the Audio library's
INFO lines (speaker_lock, speaker_identity, separated) were dropped (0 in 3.2M log lines); and
the gate was built without a bot voiceprint, so Trend's echo was known only after a slot had
been heard for 2 s mostly during playback.
"""

import asyncio
import base64
import json
import math
import os
import subprocess
import sys
from array import array
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _tone(seconds, rate, level=8000):
    count = int(seconds * rate)
    return array(
        "h", (int(level * math.sin(2 * math.pi * 220 * i / rate)) for i in range(count))
    ).tobytes()


def test_worker_logs_audio_library_info_to_stderr_never_to_the_protocol_pipe():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import logging
import trendcoffee.av_worker as worker
worker.configure_logging()
logging.getLogger('audio.application.stream').info('speaker_lock lock epoch=1 track=7')
logging.getLogger('nemo.collections').info('model chatter')
""",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    assert result.stdout == ""
    assert "speaker_lock lock epoch=1 track=7" in result.stderr
    assert "model chatter" not in result.stderr


def test_worker_builds_trends_voiceprint_from_this_sessions_bot_audio():
    python = Path(os.environ.get("TREND_AV_PYTHON", ROOT / "Visual/.venv/bin/python"))
    if not python.is_file():
        pytest.skip("Kiosk perception Python environment needed")
    result = subprocess.run(
        [
            str(python),
            "-B",
            "-c",
            """
import asyncio, base64, json, math, sys
from array import array
import numpy as np
import trendcoffee.av_worker as module

embedded = []

class Embedder:
    def embed(self, pcm):
        embedded.append(len(pcm))
        return np.ones(4, dtype=np.float32)

def tone(seconds, rate=16000):
    n = int(seconds * rate)
    return array('h', (int(8000 * math.sin(2 * math.pi * 220 * i / rate)) for i in range(n))).tobytes()

async def run():
    worker = module.Worker()
    worker.embedder = Embedder()
    worker.generation = 3
    worker.new_bot_voice()
    steps = [worker.bot_voiceprint() is None]
    data = base64.b64encode(tone(1.5)).decode('ascii')
    message = {'type': 'bot_audio', 'sample_rate': 16000, 'data': data}
    await worker.command({**message, 'generation': 2})  # a past guest
    await worker.command({**message, 'generation': 3})
    steps.append(worker.bot_voiceprint() is None)  # 1.5 s is not enough
    await worker.command({**message, 'generation': 3})
    for _ in range(200):
        if worker.bot_voiceprint() is not None:
            break
        await asyncio.sleep(0.01)
    steps.append(worker.bot_voiceprint() is not None)
    worker.new_bot_voice()  # the next guest may have another voice
    steps.append(worker.bot_voiceprint() is None)
    print(json.dumps({'steps': steps, 'embedded': embedded}), file=sys.__stdout__)

asyncio.run(run())
""",
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": f"{ROOT / 'Audio/src'}{os.pathsep}{ROOT}"},
    )
    assert result.returncode == 0, result.stderr[-2000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report == {"steps": [True, True, True, True], "embedded": [48000]}


def test_fusion_process_sends_bot_audio_in_bounded_frames_and_never_blocks():
    from trendcoffee.av_transport import FusionProcess

    async def run():
        fusion = FusionProcess(ROOT, None)
        sent = []

        async def write(message):
            sent.append(message)

        fusion._write = write
        buffered = SimpleNamespace(size=0)
        fusion.process = SimpleNamespace(
            returncode=None,
            stdin=SimpleNamespace(
                transport=SimpleNamespace(get_write_buffer_size=lambda: buffered.size)
            ),
        )
        pcm = _tone(1.0, 48000)
        await fusion.bot_audio(pcm, 48000)
        assert sent == []  # no session
        fusion.generation = 5
        await fusion.bot_audio(pcm, 48000)
        assert {m["type"] for m in sent} == {"bot_audio"}
        assert {m["generation"] for m in sent} == {5}
        assert {m["sample_rate"] for m in sent} == {48000}
        chunks = [base64.b64decode(m["data"]) for m in sent]
        assert b"".join(chunks) == pcm
        assert max(len(json.dumps(m)) for m in sent) < 65536
        sent.clear()
        buffered.size = 70000  # microphone audio is waiting: Trend's voiceprint can wait
        await fusion.bot_audio(pcm, 48000)
        assert sent == []

    asyncio.run(run())


def test_kiosk_offers_only_audible_trend_speech_up_to_a_cap_per_guest(svc):
    from test_kiosk_runtime import FakeCodex

    from trendcoffee.kiosk import BOT_VOICE_SECONDS, InteractionHost

    class Fusion:
        def __init__(self):
            self.bot = []

        async def bot_audio(self, pcm, rate):
            self.bot.append((len(pcm), rate))

        async def end(self):
            pass

        async def close(self):
            pass

    def payload(pcm):
        return {
            "data": base64.b64encode(pcm).decode("ascii"),
            "sampleRate": 48000,
            "numChannels": 1,
        }

    async def run():
        fusion = Fusion()
        host = InteractionHost(svc, codex=FakeCodex(), fusion=fusion)
        host.active, host.voice_active = True, True
        await host._assistant_audio(payload(bytes(9600)))  # quiet frames are not Trend's voice
        assert fusion.bot == []
        for _ in range(5):
            await host._assistant_audio(payload(_tone(1.0, 48000)))
        offered = sum(size for size, _ in fusion.bot)
        assert offered == int(BOT_VOICE_SECONDS * 48000) * 2
        assert {rate for _, rate in fusion.bot} == {48000}
        await host.end("next_guest")
        await host._initialize_guest(True)  # a new guest: Trend's voice may have changed
        host.voice_active = True
        before = len(fusion.bot)
        await host._assistant_audio(payload(_tone(0.5, 48000)))
        assert len(fusion.bot) == before + 1
        await host.close()

    asyncio.run(run())


def test_without_a_voice_session_trends_audio_is_not_offered(svc):
    from test_kiosk_runtime import FakeCodex

    from trendcoffee.kiosk import InteractionHost

    class Fusion:
        bot = []

        async def bot_audio(self, pcm, rate):
            self.bot.append(pcm)

        async def close(self):
            pass

    async def run():
        fusion = Fusion()
        host = InteractionHost(svc, codex=FakeCodex(), fusion=fusion)
        host.active, host.voice_active = True, False
        pcm = _tone(0.5, 48000)
        await host._assistant_audio(
            {"data": base64.b64encode(pcm).decode("ascii"), "sampleRate": 48000, "numChannels": 1}
        )
        assert fusion.bot == []
        await host.close()

    asyncio.run(run())


def test_the_greeting_clip_also_feeds_trends_voiceprint(svc):
    from test_kiosk_runtime import FakeCodex

    from trendcoffee.kiosk import InteractionHost

    class Fusion:
        def __init__(self):
            self.bot = []

        async def bot_audio(self, pcm, rate):
            self.bot.append(len(pcm))

        async def close(self):
            pass

    async def run():
        fusion = Fusion()
        host = InteractionHost(svc, codex=FakeCodex(), fusion=fusion)
        host.active, host.voice_active = True, True
        pcm = _tone(1.0, 48000)
        clip = {
            "data": base64.b64encode(pcm).decode("ascii"),
            "sampleRate": 48000,
            "numChannels": 1,
        }
        announced = host._announce({"text": "Xin chào", "audio": clip})
        assert announced["audio"] == clip  # no server speaker: the browser plays it
        for _ in range(50):
            if fusion.bot:
                break
            await asyncio.sleep(0.01)
        assert fusion.bot == [len(pcm)]
        await host.close()

    asyncio.run(run())
