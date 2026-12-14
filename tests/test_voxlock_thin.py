"""Tests for Always-On VoxLock v2 + Thin Gate (`TREND_VOICE_GATE=voxlock_thin`)."""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]

PREAMBLE = """
import asyncio, json, sys
import numpy as np
from audio.domain.evidence import AudioSpan
from trendcoffee.voxlock_thin import ThinVoxLockSession


def packet40(value):
    return np.full(640, value, dtype='<i2').tobytes()


class Bridge:
    def __init__(self):
        self.pins = []
        self.ready = True
        self.stream_id = 's1'
        self.clock = 1000.0
        self.closed = False

    def offer(self, audio, rate, channels):
        start = self.clock
        self.clock += len(audio) / (rate * 2)
        return AudioSpan(start, self.clock, self.stream_id)

    def pin(self, track):
        self.pins.append(track)

    async def wait_for_evidence(self, faces, t0, t1, *, timeout, track_id=None):
        await asyncio.sleep(0)

    async def start(self):
        pass

    async def close(self):
        self.closed = True


class Faces:
    def __init__(self, asd=0.9, dist=0.6, visible=True, other_asd=None):
        self.asd = asd
        self.dist = dist
        self.visible = visible
        self.other_asd = other_asd

    def fresh(self, now, max_age=1.0):
        return True

    def present(self, track, t0, t1):
        if track == 7:
            return self.visible
        return self.other_asd is not None

    def tracks_at(self, t):
        tracks = []
        if self.visible:
            tracks.append({'track_id': 7, 'distance_m': self.dist})
        if self.other_asd is not None:
            tracks.append({'track_id': 3, 'distance_m': 0.8})
        return tracks

    def mouth(self, track, t0, t1):
        return self.other_asd if track == 3 else 0.2

    def active_speaker(self, track, t0, t1, *, stream_id, now):
        if stream_id != 's1':
            return None
        if track == 7:
            return self.asd if self.visible else None
        if track == 3:
            return self.other_asd
        return None

    def anchor(self, t, max_m):
        return 7 if self.visible and self.dist <= max_m else None


class FakeVad:
    def __init__(self):
        self.hangover_packets = 3
        self.last_probability = 0.0
        self.resets = 0
        self.next_result = (False, 0.001)

    def reset(self):
        self.resets += 1

    def packet(self, pcm):
        sp, prob = self.next_result
        self.last_probability = prob
        return sp


class FakeVoxLock:
    context_s = 0.48
    stream_hop_packets = 1
    stream_lookahead_samples = 384

    def __init__(self, *, out_amp=0.20, fail_on=None):
        self.prepared = []
        self.calls = []
        self.cleared = 0
        self.out_amp = out_amp
        self.fail_on = set(fail_on or ())

    def prepare_enrolment(self, enroll):
        self.prepared.append(len(enroll))

    def separate_stream(self, stretch, lookahead, enroll, *, context=None, contiguous=False):
        idx = len(self.calls)
        self.calls.append({
            'len': len(stretch),
            'la': len(lookahead),
            'has_ctx': context is not None and len(context) > 0,
            'contiguous': contiguous,
        })
        if idx in self.fail_on:
            raise RuntimeError('transient_onnx_error')
        return np.full(len(stretch), self.out_amp, dtype=np.float32)

    def clear_session(self):
        self.cleared += 1


async def until(predicate, timeout=3.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            return False
        await asyncio.sleep(0.005)
    return True


def report(payload):
    print('REPORT:' + json.dumps(payload))
"""


def _run(body: str) -> dict:
    python = ROOT / "Visual/.venv/bin/python"
    env = {
        **os.environ,
        "PYTHONPATH": f"{ROOT / 'Audio/src'}{os.pathsep}{ROOT}",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
    }
    proc = subprocess.run(
        [str(python), "-c", PREAMBLE + body],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = [line for line in proc.stdout.splitlines() if line.startswith("REPORT:")]
    assert lines, f"no REPORT line in stdout={proc.stdout!r} stderr={proc.stderr!r}"
    return json.loads(lines[-1].removeprefix("REPORT:"))


def test_voxlock_thin_pre_enrolment_passes_audio_without_vad_cutoff_and_enrols_clean_speech():
    report = _run(
        """
async def run():
    outs, decs = [], []
    vad = FakeVad()
    faces = Faces(asd=0.90)
    sep = FakeVoxLock()

    async def on_pcm(pcm, accepted, reason):
        outs.append((int(np.frombuffer(pcm, dtype='<i2')[-1]), accepted, reason))

    s = ThinVoxLockSession(
        owner=7, bridge=Bridge(), faces=faces, separator=sep,
        on_pcm=on_pcm, on_decision=decs.append, vad=vad, stay_m=1.0,
    )
    await s.start()
    # Even when Silero says False (e.g. soft/unvoiced speech at -24 dBFS), audio is NEVER zeroed!
    vad.next_result = (False, 0.12)
    for _ in range(5):
        s.push_audio(packet40(2000))
        await until(lambda: s._inbox.empty())
    enrolled_on_vad_false = s.enrolled_s
    # Café noise with vad=False never enrols either, but still forwards smoothly (no hard zero).
    faces.asd = 0.05
    for _ in range(5):
        s.push_audio(packet40(500))
        await until(lambda: s._inbox.empty())
    # Real solo speech with vad=True enrols cleanly.
    faces.asd = 0.90
    vad.next_result = (True, 0.95)
    for _ in range(10):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    enrolled_after = round(s.enrolled_s, 2)
    hangover = vad.hangover_packets
    await s.close()
    report({
        'outs_nonzero': all(v != 0 for v, _, _ in outs),
        'first_reasons': [r for _, _, r in outs[:10]],
        'enrolled_on_vad_false': enrolled_on_vad_false,
        'enrolled_after': enrolled_after,
        'hangover': hangover,
    })

asyncio.run(run())
"""
    )
    assert report["outs_nonzero"] is True
    assert report["first_reasons"][:5] == ["thin_pre_enrol"] * 5
    assert report["first_reasons"][5:10] == ["thin_idle"] * 5
    assert report["enrolled_on_vad_false"] == 0.0
    assert report["enrolled_after"] == 0.4
    assert report["hangover"] == 6


def test_voxlock_thin_distance_grace_tolerates_transient_dropout_and_silences_sustained_leave():
    report = _run(
        """
async def run():
    outs = []
    faces = Faces(asd=0.90, dist=0.6)
    sep = FakeVoxLock()

    async def on_pcm(pcm, accepted, reason):
        outs.append((bool(any(pcm)), accepted, reason))

    s = ThinVoxLockSession(
        owner=7, bridge=Bridge(), faces=faces, separator=sep,
        on_pcm=on_pcm, on_decision=lambda d: None, stay_m=1.0,
    )
    await s.start()
    # 5 packets near (0.20 s)
    for _ in range(5):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    # Transient track loss for 20 packets (0.80 s < 1.2 s grace) -> must NOT silence!
    faces.visible = False
    for _ in range(20):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    after_transient = list(outs)
    # Sustained leave for 20 more packets (total 1.60 s > 1.2 s) -> silences cleanly.
    for _ in range(20):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    await s.close()
    report({
        'transient_silenced': sum(1 for _, _, r in after_transient if r == 'silenced_outside_range'),
        'sustained_silenced': sum(1 for _, _, r in outs if r == 'silenced_outside_range'),
    })

asyncio.run(run())
"""
    )
    assert report["transient_silenced"] == 0
    assert report["sustained_silenced"] >= 8


def test_voxlock_thin_switches_to_contiguous_40ms_streaming_and_recovers_from_error():
    report = _run(
        """
async def run():
    outs = []
    faces = Faces(asd=0.92, dist=0.6)
    vad = FakeVad()
    vad.next_result = (True, 0.95)
    sep = FakeVoxLock(out_amp=0.25, fail_on={2})

    async def on_pcm(pcm, accepted, reason):
        outs.append((accepted, reason))

    s = ThinVoxLockSession(
        owner=7, bridge=Bridge(), faces=faces, separator=sep,
        on_pcm=on_pcm, on_decision=lambda d: None, vad=vad, stay_m=1.0,
    )
    await s.start()
    # 75 x 40 ms = 3.0 s enrolment -> pre-warms VoxLock and flips _voxlock_ready=True
    for _ in range(75):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    ready = await until(lambda: s._voxlock_ready)
    # Push 5 more packets -> 4 streaming calls (1 packet look-ahead staged)
    for _ in range(5):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    await s.close()
    report({
        'ready': ready,
        'prepared': sep.prepared,
        'calls': sep.calls,
        'tail_reasons': [r for _, r in outs[-4:]],
        'cleared': sep.cleared,
    })

asyncio.run(run())
"""
    )
    assert report["ready"] is True
    assert report["prepared"] == [48000]
    calls = report["calls"]
    assert len(calls) == 4
    assert calls[0] == {"len": 640, "la": 640, "has_ctx": True, "contiguous": False}
    assert calls[1] == {"len": 640, "la": 640, "has_ctx": False, "contiguous": True}
    assert calls[2]["contiguous"] is True  # raises -> resets contiguous
    assert calls[3] == {"len": 640, "la": 640, "has_ctx": True, "contiguous": False}
    assert report["tail_reasons"] == [
        "voxlock_stream",
        "voxlock_stream",
        "voxlock_fallback",
        "voxlock_stream",
    ]
    assert report["cleared"] == 1


def test_voxlock_thin_playback_barge_in_only_fires_on_audible_guest_speech():
    report = _run(
        """
async def run():
    outs = []
    faces = Faces(asd=0.92, dist=0.6)
    sep = FakeVoxLock(out_amp=0.0005)  # -66 dBFS: VoxLock crushed Trend speaker bleed

    async def on_pcm(pcm, accepted, reason):
        outs.append((accepted, reason))

    s = ThinVoxLockSession(
        owner=7, bridge=Bridge(), faces=faces, separator=sep,
        on_pcm=on_pcm, on_decision=lambda d: None, stay_m=1.0,
    )
    await s.start()
    for _ in range(75):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    await until(lambda: s._voxlock_ready)

    # During playback with crushed echo (-66 dBFS), must emit thin_idle (NOT kept_barge_in!).
    s.playback(True)
    for _ in range(3):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    echo_outs = list(outs[-2:])

    # When guest speaks audibly through VoxLock (-12 dBFS) with asd>=0.70 -> kept_barge_in!
    sep.out_amp = 0.25
    for _ in range(2):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    barge_out = outs[-1]
    await s.close()
    report({'echo_outs': echo_outs, 'barge_out': barge_out})

asyncio.run(run())
"""
    )
    assert report["echo_outs"] == [[False, "thin_idle"], [False, "thin_idle"]]
    assert report["barge_out"] == [True, "kept_barge_in"]


def test_voxlock_thin_soft_still_face_guard_only_attenuates_long_bystander_overlap():
    report = _run(
        """
async def run():
    peaks = []
    faces = Faces(asd=0.92, dist=0.6, other_asd=None)
    sep = FakeVoxLock(out_amp=0.25)

    async def on_pcm(pcm, accepted, reason):
        arr = np.frombuffer(pcm, dtype='<i2')
        peaks.append(int(np.max(np.abs(arr))))

    s = ThinVoxLockSession(
        owner=7, bridge=Bridge(), faces=faces, separator=sep,
        on_pcm=on_pcm, on_decision=lambda d: None, stay_m=1.0,
    )
    await s.start()
    for _ in range(75):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    await until(lambda: s._voxlock_ready)

    # 1. Solo guest with oblique face (asd=0.05, other_asd=None) for 30 packets (1.2 s):
    #    must NEVER be attenuated!
    faces.asd = 0.05
    faces.other_asd = None
    for _ in range(30):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    solo_oblique_peak = peaks[-1]

    # 2. Bystander talking (other_asd=0.90) while guest face still (asd=0.05) for 28 packets (>1.0 s):
    #    softly attenuated by 0.10 (-20 dB), still non-zero!
    faces.other_asd = 0.90
    for _ in range(28):
        s.push_audio(packet40(3000))
        await until(lambda: s._inbox.empty())
    bystander_peak = peaks[-1]
    await s.close()
    report({'solo_oblique_peak': solo_oblique_peak, 'bystander_peak': bystander_peak})

asyncio.run(run())
"""
    )
    assert report["solo_oblique_peak"] > 7000
    assert 600 < report["bystander_peak"] < 1000


def test_av_worker_voxlock_thin_mode_loads_only_silero_and_voxlock(monkeypatch):
    stdout = sys.stdout
    try:
        worker_module = importlib.import_module("trendcoffee.av_worker")
    finally:
        sys.stdout = stdout

    built = []

    def model(name):
        def build(*args, **kwargs):
            built.append(name)
            return SimpleNamespace(name=name, args=args, kwargs=kwargs)

        return build

    audio = ModuleType("audio")
    audio.__file__ = str(worker_module.ROOT / "Audio/src/audio/__init__.py")
    fakes = {
        "audio": audio,
        "torch": SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True)),
        "audio.infrastructure": ModuleType("audio.infrastructure"),
        "audio.infrastructure.tse": ModuleType("audio.infrastructure.tse"),
        "audio.infrastructure.tse.voxlock_separator": SimpleNamespace(
            VoxLockSeparator=model("voxlock")
        ),
        "trendcoffee.vad": SimpleNamespace(SileroVad=model("silero")),
    }
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)

    from trendcoffee import gate_session

    warmed = []
    monkeypatch.setattr(gate_session, "tse_executor", lambda *seps: warmed.append(seps) or "pool")
    monkeypatch.setattr(worker_module, "check_manifest", lambda checkpoint: True)
    monkeypatch.setenv("TREND_VOICE_GATE", "voxlock_thin")
    monkeypatch.delenv("TREND_GATE_VAD", raising=False)

    assert worker_module.voice_gate_mode() == "voxlock_thin"
    worker = worker_module.Worker()
    worker.load()
    assert sorted(built) == ["silero", "voxlock"]
    assert worker.diarizer is None
    assert worker.embedder is None
    assert worker.av_separator is None
    assert worker.separator.name == "voxlock"
    assert worker.vad.name == "silero"
    assert warmed == [(worker.separator,)]
