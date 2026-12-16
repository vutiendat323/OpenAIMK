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


def test_voxlock_thin_keeps_separated_speech_when_face_evidence_lags_or_conflicts():
    report = _run(
        """
async def run():
    class Scene(Faces):
        companion_m = 0.8

        def tracks_at(self, t):
            tracks = super().tracks_at(t)
            for track in tracks:
                if track['track_id'] == 3:
                    track['distance_m'] = self.companion_m
            return tracks

        def mouth(self, track, t0, t1):
            return 0.0 if track == 7 else self.other_asd

    faces = Scene()
    sep = FakeVoxLock(out_amp=0.25)
    outputs = []

    async def on_pcm(pcm, accepted, reason):
        outputs.append((pcm, accepted, reason))

    s = ThinVoxLockSession(
        owner=7, bridge=Bridge(), faces=faces, separator=sep,
        on_pcm=on_pcm, on_decision=lambda d: None, stay_m=1.0,
    )
    await s.start()
    for _ in range(75):
        s.push_audio(packet40(3000))
    assert await until(lambda: s._voxlock_ready)
    outputs.clear()

    # The enrolled guest is still near. Hold each scene beyond the former one-second
    # attenuation delay, including a quiet-looking guest while another face talks.
    faces.asd = 0.05
    for distance, other_asd in [(0.8, None), (2.0, 0.9), (0.8, 0.9), (None, 0.9)]:
        faces.companion_m = distance
        faces.other_asd = other_asd
        expected = len(outputs) + 30
        for _ in range(30 + int(not sep.calls)):
            s.push_audio(packet40(3000))
        assert await until(lambda: len(outputs) == expected)

    await s.close()
    report({
        'unchanged': sum(pcm == packet40(8192) for pcm, _, _ in outputs),
        'kept': sum(ok and reason == 'voxlock_stream' for _, ok, reason in outputs),
        'continuous': all(c['contiguous'] for c in sep.calls[1:]),
    })

asyncio.run(run())
"""
    )
    assert report == {"unchanged": 120, "kept": 120, "continuous": True}


def test_voxlock_native_delays_only_enrolment_and_keeps_streaming_through_track_loss():
    result = _run("""
async def main():
    bridge, faces, vad = Bridge(), Faces(), FakeVad()
    separator = FakeVoxLock(out_amp=0.25)
    sent, records = [], []

    async def on_pcm(pcm, accepted, reason):
        sent.append((pcm, accepted, reason))

    def late_asd(track, t0, t1, *, stream_id, now):
        return 0.95 if bridge.clock - t1 >= 0.12 else None

    faces.active_speaker = late_asd
    bridge.wait_for_evidence = None  # a live wait would break this session
    session = ThinVoxLockSession(
        7, bridge, faces, separator, on_pcm, records.append,
        native_turns=True, vad=vad, stay_m=1.0,
    )
    await session.start()
    try:
        session.playback(True)
        session.push_audio(packet40(9000))
        assert await until(lambda: len(sent) == 1)
        session.playback(False)
        for _ in range(79):
            session.push_audio(packet40(3000))
        assert await until(lambda: session.gate.tse_ready)
        assert sent == [(packet40(9000), None, 'native_pre_enrol')] + [
            (packet40(3000), None, 'native_pre_enrol')
        ] * 79
        assert vad.resets == 0 and vad.hangover_packets == 3
        assert separator.prepared == [48000]
        assert np.all(session._enroll_audio == 3000 / 32768)

        session.playback(True)
        session.push_audio(packet40(4000))
        session.push_audio(packet40(0))
        assert await until(lambda: len(sent) == 81)
        assert sent[-1] == (packet40(8192), None, 'voxlock_stream')
        session.set_owner(None)
        faces.visible = False
        separator.out_amp = 1 / 32768
        for _ in range(150):
            session.push_audio(packet40(0))
        assert await until(lambda: len(sent) == 231)
        assert all(p == (packet40(1), None, 'voxlock_stream') for p in sent[81:])
        session.set_owner(7)
        session.push_audio(packet40(6000))
        session.push_audio(packet40(7000))
        assert await until(lambda: len(sent) == 233)
        assert all(record['accepted'] is None for record in records)
        assert all(call['contiguous'] for call in separator.calls[1:])
        report([len(separator.calls), separator.calls[0]['has_ctx']])
    finally:
        await session.close()

asyncio.run(main())
""")
    assert result == [153, True]


def test_native_enrolment_log_matches_original_audio_and_explains_every_exclusion():
    result = _run("""
import tempfile
from pathlib import Path

async def main(directory):
    bridge, faces = Bridge(), Faces()
    bridge.asd_age_ms = [23.25]
    sent, records = [], []

    async def on_pcm(pcm, accepted, reason):
        sent.append((pcm, accepted, reason))

    session = ThinVoxLockSession(
        7, bridge, faces, FakeVoxLock(), on_pcm, records.append,
        native_turns=True, stay_m=1.0, log_dir=directory,
    )
    await session.start()
    inputs = []

    async def push(value):
        inputs.append(packet40(value))
        session.push_audio(inputs[-1])
        assert await until(lambda: len(sent) == len(inputs))

    try:
        session.playback(True)
        await push(12)
        session.playback(False)
        for _ in range(3):
            await push(3000)
        assert len(records) == 4  # live telemetry does not wait for ASD either
        faces.asd, faces.dist, faces.other_asd = 0.3, 1.25, 0.8
        await push(3000)
        faces.asd, faces.dist, faces.other_asd = None, 0.6, None
        await push(3000)
        faces.asd, faces.visible = 0.95, False
        await push(3000)
        faces.visible, faces.dist = True, None
        await push(3000)
        faces.dist = 0.6
        faces.fresh = lambda *a, **kw: False
        await push(3000)
        faces.fresh = lambda *a, **kw: True
        faces.active_speaker = lambda track, t0, t1, **kw: 0.9 if t0 < 1000.19 else None
        await push(3000)
        session.set_owner(None)
        await push(3000)
        session.set_owner(7)
        await push(3000)
    finally:
        await session.close()
    rows = [json.loads(line) for line in next(directory.glob('native-*.jsonl')).read_text().splitlines()]
    assert sent == [(pcm, None, 'native_pre_enrol') for pcm in inputs]
    assert [r['t'] for r in rows] == [round(1000 + .04*i, 3) for i in range(len(inputs))]
    assert all(r['accepted'] is None and r['reason'] == 'native_pre_enrol' for r in rows)
    assert rows[0]['playing'] and rows[0]['rms_dbfs'] < -36
    assert rows[0]['owner'] == 7 and rows[10]['owner'] is None
    report([r['enrolment'] for r in rows])

with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(main(Path(tmp)))
""")
    assert result[0]["status"] == "rejected"
    assert set(result[0]["reasons"]) == {
        "outside_range",
        "playing",
        "others_talking",
        "asd_low",
        "rms_low",
    }
    assert result[0]["distance_m"] == 1.25
    assert result[0]["stay_m"] == 1.0
    assert result[0]["guest_asd"] == 0.3
    assert result[0]["other_speech_sources"] == ["asd"]
    assert result[0]["min_asd"] == 0.55 and result[0]["min_rms_dbfs"] == -36
    assert result[0]["latest_asd_latency_ms"] == 23.2
    assert result[0]["decision_delay_ms"] >= 0
    assert result[1]["reasons"] == ["asd_missing"]
    assert "owner_not_visible" in result[2]["reasons"]
    assert result[3]["reasons"] == ["distance_unknown"]
    assert result[4]["reasons"] == ["faces_stale"]
    assert result[5]["status"] == "selected" and result[5]["reasons"] == []
    assert result[5]["asd_source"] == "previous_packet"
    assert result[5]["enrolled_s"] == 0.04
    assert [r["reasons"] for r in result[6:]] == [
        *([["owner_changed"]] * 4),
        ["no_owner"],
        ["session_closed"],
    ]
    assert all(r["status"] == "skipped" for r in result[6:])


def test_native_enrolment_min_asd_threshold_boundary():
    result = _run("""
import tempfile
from pathlib import Path

class BoundaryFaces(Faces):
    def active_speaker(self, track, t0, t1, *, stream_id, now):
        if track == 7 and stream_id == 's1':
            return 0.55 if t0 < 1000.02 else 0.54
        return super().active_speaker(track, t0, t1, stream_id=stream_id, now=now)

async def main(directory):
    sent = []

    async def on_pcm(pcm, accepted, reason):
        sent.append(reason)

    session = ThinVoxLockSession(
        7, Bridge(), BoundaryFaces(), FakeVoxLock(), on_pcm, lambda record: None,
        native_turns=True, stay_m=1.0, log_dir=directory,
    )
    await session.start()
    try:
        for _ in range(6):
            session.push_audio(packet40(3000))
        assert await until(lambda: len(sent) == 6)
    finally:
        await session.close()
    rows = [json.loads(line) for line in next(directory.glob('native-*.jsonl')).read_text().splitlines()]
    report([rows[0]['enrolment'], rows[1]['enrolment']])

with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(main(Path(tmp)))
""")
    assert result[0]["status"] == "selected"
    assert result[0]["reasons"] == []
    assert result[0]["guest_asd"] == 0.55
    assert result[0]["min_asd"] == 0.55
    assert result[1]["status"] == "rejected"
    assert result[1]["reasons"] == ["asd_low"]
    assert result[1]["guest_asd"] == 0.54
    assert result[1]["min_asd"] == 0.55


def test_native_enrolment_prefers_near_guest_unless_asd_confirms_another_speaker():
    result = _run("""
import tempfile
from pathlib import Path

class Group(Faces):
    def tracks_at(self, t):
        return super().tracks_at(t) + [{'track_id': 9, 'distance_m': 1.8}]

    def mouth(self, track, t0, t1):
        return 0.99 if track == 9 else super().mouth(track, t0, t1)

async def main(directory):
    faces = Group(asd=0.99, dist=0.3, other_asd=0.50)
    sent = []
    async def on_pcm(pcm, accepted, reason):
        sent.append((pcm, accepted, reason))

    session = ThinVoxLockSession(
        7, Bridge(), faces, FakeVoxLock(), on_pcm, lambda record: None,
        native_turns=True, stay_m=1.0, log_dir=directory,
    )
    await session.start()
    try:
        # Four packets of lag. Track 9 keeps moving its mouth without an ASD score.
        for value in [5000, 4000, 3000, 3000, 3000]:
            session.push_audio(packet40(value))
        assert await until(lambda: len(sent) == 5)
        faces.other_asd, faces.dist = None, 1.2
        session.push_audio(packet40(3000))
        assert await until(lambda: len(sent) == 6)
        faces.dist = 0.3
        for _ in range(74):
            session.push_audio(packet40(3000))
        assert await until(lambda: len(sent) == 80)
        assert session.enrolled_s == 2.96 and not session.gate.tse_ready
        session.push_audio(packet40(3000))
        assert await until(lambda: session.gate.tse_ready)
        assert len(session._enroll_audio) == 48000
        assert np.all(session._enroll_audio == 3000 / 32768)
        assert sent == [(packet40(v), None, 'native_pre_enrol') for v in [5000, 4000] + [3000]*79]
    finally:
        await session.close()
    log = next(directory.glob('native-*.jsonl'))
    samples = [json.loads(line)['enrolment'] for line in log.read_text().splitlines()]
    assert all(s['other_mouth_active'] for s in samples[:77])
    assert samples[0]['other_speech_sources'] == ['asd']
    assert all(not s['others_talking'] for s in samples[1:77])
    report([samples[0]['reasons'], samples[1]['reasons'], sum(s['status']=='selected' for s in samples)])

with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(main(Path(tmp)))
""")
    assert result == [["others_talking"], ["outside_range"], 75]


def test_native_enrolment_log_finishes_pending_samples_before_streaming():
    result = _run("""
import tempfile
from pathlib import Path

async def main(directory):
    sent = []
    async def on_pcm(pcm, accepted, reason):
        sent.append(reason)

    session = ThinVoxLockSession(
        7, Bridge(), Faces(), FakeVoxLock(), on_pcm, lambda record: None,
        native_turns=True, log_dir=directory,
    )
    await session.start()
    try:
        for _ in range(79):
            session.push_audio(packet40(3000))
        assert await until(lambda: session.gate.tse_ready)
        session.push_audio(packet40(3000))
        session.push_audio(packet40(3000))
        assert await until(lambda: len(sent) == 80)
    finally:
        await session.close()
    rows = [json.loads(line) for line in next(directory.glob('native-*.jsonl')).read_text().splitlines()]
    assert [r['reason'] for r in rows] == sent
    assert 'enrolment' not in rows[-1] and rows[-1]['reason'] == 'voxlock_stream'
    samples = [r['enrolment'] for r in rows[:-1]]
    assert all(s['status'] == 'selected' for s in samples[:75])
    assert all(s['reasons'] == ['enrol_complete'] for s in samples[75:])
    report([samples[74]['enrolled_s'], len(samples)])

with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(main(Path(tmp)))
""")
    assert result == [3.0, 79]


def test_voxlock_native_keeps_raw_audio_until_ready_and_retries_after_model_errors():
    result = _run("""
async def main():
    class RetrySeparator(FakeVoxLock):
        def prepare_enrolment(self, enroll):
            super().prepare_enrolment(enroll)
            if len(self.prepared) == 1:
                raise RuntimeError('temporary embedding failure')

    separator = RetrySeparator(fail_on={0}, out_amp=0.125)
    sent = []

    async def on_pcm(pcm, accepted, reason):
        sent.append((pcm, accepted, reason))

    session = ThinVoxLockSession(
        None, Bridge(), Faces(), separator, on_pcm, lambda record: None, native_turns=True,
    )
    await session.start()
    try:
        session.push_audio(packet40(12))
        assert await until(lambda: len(sent) == 1)
        assert sent[0] == (packet40(12), None, 'native_pre_enrol')
        session.set_owner(7)
        for _ in range(79):
            session.push_audio(packet40(2000))
        assert await until(lambda: separator.prepared and session.enrolled_s == 0)
        for _ in range(79):
            session.push_audio(packet40(3000))
        assert await until(lambda: session.gate.tse_ready)
        assert len(sent) == 159
        for sample in (4000, 5000, 6000):
            session.push_audio(packet40(sample))
        assert await until(lambda: len(sent) == 161)
        assert sent[-2:] == [
            (packet40(4000), None, 'voxlock_fallback'),
            (packet40(4096), None, 'voxlock_stream'),
        ]
        report(separator.prepared)
    finally:
        await session.close()

asyncio.run(main())
""")
    assert result == [48000, 48000]


def test_av_worker_voxlock_modes_load_only_the_selected_models(monkeypatch):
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

    built.clear()
    warmed.clear()
    monkeypatch.setenv("TREND_VOICE_GATE", "voxlock_native")
    monkeypatch.setenv("TREND_GATE_VAD", "1")
    worker = worker_module.Worker()
    worker.load()
    assert worker.mode == "voxlock_native"
    assert worker.vad is None
    assert built == ["voxlock"]
    assert warmed == [(worker.separator,)]


def test_voxlock_both_modes_stream_once_per_packet_across_silence_and_asd_changes():
    result = _run("""
async def run(native):
    sent, records = [], []
    faces = Faces(asd=0.1)
    sep = FakeVoxLock(out_amp=0.001)
    async def on_pcm(pcm, accepted, reason):
        sent.append((pcm, accepted, reason))

    session = ThinVoxLockSession(7, Bridge(), faces, sep, on_pcm, records.append,
                                 native_turns=native, packet_bytes=1280)
    session._voxlock_ready = session._enrol_complete = True
    session._enroll_audio = np.zeros(48000, dtype=np.float32)
    scores = [0.1] * 150 + [0.95] * 8 + [None, 0.95, 0.95]
    try:
        for i, asd in enumerate(scores):
            faces.asd = asd
            faces.visible = asd is not None
            faces.other_asd = 0.9 if i == 159 else None
            pcm = packet40(0 if i < 149 else 5000)
            span = session.bridge.offer(pcm, 16000, 1)
            await session._step(pcm, span, 0., True)
            assert len(sep.calls) == len(sent) == i  # one lookahead packet
        assert not sep.calls[0]['contiguous']
        assert all(c['contiguous'] and not c['has_ctx'] for c in sep.calls[1:])
        assert all(c['len'] == c['la'] == 640 for c in sep.calls)
        if native:
            assert all(s == (packet40(33), None, 'voxlock_stream') for s in sent)
            assert records[149]['guest_asd'] == 0.95
            assert records[157]['guest_asd'] is None
            assert records[158]['others_talking'] is True
        return len(sent)
    finally:
        await session.close()

async def main():
    report([await run(True), await run(False)])

asyncio.run(main())
""")
    assert result == [160, 160]


def test_voxlock_native_denoiser_lifecycle_telemetry_and_fallback():
    result = _run("""
class FakeDenoiser:
    def __init__(self, *, fail_on=None):
        self.resets = 0
        self.calls = 0
        self.fail_on = fail_on

    def reset(self):
        self.resets += 1

    def denoise_pcm16(self, pcm):
        self.calls += 1
        if self.fail_on == self.calls:
            raise RuntimeError("boom")
        # Clean noisy packet (400 -> 0) while preserving loud speech (4000 -> 3800)
        arr = np.frombuffer(pcm, dtype='<i2')
        val = int(arr[0])
        out_val = 0 if abs(val) <= 500 else int(val * 0.95)
        return packet40(out_val)

async def main():
    sent, records, bridge_seen = [], [], []
    class SpyBridge(Bridge):
        def offer(self, audio, rate, channels):
            bridge_seen.append(audio)
            return super().offer(audio, rate, channels)

    bridge = SpyBridge()
    faces = Faces(asd=0.95)
    sep = FakeVoxLock(out_amp=0.1)
    den = FakeDenoiser(fail_on=3)
    async def on_pcm(pcm, accepted, reason):
        sent.append((pcm, accepted, reason))

    session = ThinVoxLockSession(
        7, bridge, faces, sep, on_pcm, records.append,
        native_turns=True, denoiser=den, packet_bytes=1280,
    )
    await session.start()
    assert den.resets == 1
    try:
        # Packet 1: quiet room noise (400 -> denoised to 0), raw stays on bridge.offer
        p_noise = packet40(400)
        p_speech = packet40(4000)
        session.push_audio(p_noise)
        session.push_audio(p_speech)
        session.push_audio(p_speech)  # call #3 fails -> falls back to raw p_speech
        for _ in range(50):
            if len(sent) >= 3:
                break
            await asyncio.sleep(0.01)
        assert len(sent) == 3
        # Bridge always receives raw post-EasyEffects audio
        assert bridge_seen == [p_noise, p_speech, p_speech]
        # Packet 1 denoised to silence, packet 2 denoised to 3800, packet 3 fell back to raw 4000
        assert sent[0][0] == packet40(0)
        assert sent[1][0] == packet40(3800)
        assert sent[2][0] == p_speech
        assert records[0]['raw_rms_dbfs'] > -45.0
        assert records[0]['rms_dbfs'] == -96.0
        assert records[0]['denoise_ms'] is not None
        assert 'denoise_ms' not in records[2]
        return {'resets_before_close': den.resets, 'calls': den.calls}
    finally:
        await session.close()
        assert den.resets == 2

report(asyncio.run(main()))
""")
    assert result == {"resets_before_close": 1, "calls": 3}


def test_denoise_executor_warms_and_resets_on_dedicated_thread():
    import threading

    from trendcoffee.voxlock_thin import DENOISE_WARMUP_BYTES, denoise_executor

    main_tid = threading.get_ident()
    events = []

    class SpyDenoiser:
        def denoise_pcm16(self, pcm: bytes) -> bytes:
            events.append(("denoise", len(pcm), threading.get_ident()))
            return pcm

        def reset(self) -> None:
            events.append(("reset", threading.get_ident()))

    pool = denoise_executor(SpyDenoiser())
    try:
        assert len(events) == 2
        assert events[0][0] == "denoise" and events[0][1] == DENOISE_WARMUP_BYTES
        assert events[1][0] == "reset"
        assert events[0][2] == events[1][1]
        assert events[0][2] != main_tid
    finally:
        pool.shutdown(wait=True)


def test_voxlock_two_stage_pipeline_nonblocking_enrolment_cpu_gpu_overlap_and_state_affinity():
    result = _run("""
import threading, time

main_tid = threading.get_ident()
enrol_entered = threading.Event()
release_enrol = threading.Event()
gpu_entered = threading.Event()
cpu_overlapped = threading.Event()

class TwoStageDenoiser:
    def __init__(self):
        self.denoise_tids = set()
        self.reset_tids = set()
        self.resets = 0
        self.calls = 0

    def reset(self):
        self.resets += 1
        self.reset_tids.add(threading.get_ident())

    def denoise_pcm16(self, pcm):
        self.calls += 1
        self.denoise_tids.add(threading.get_ident())
        if gpu_entered.is_set():
            cpu_overlapped.set()
        return pcm

class BlockingVoxLock(FakeVoxLock):
    def __init__(self):
        super().__init__(out_amp=0.20)
        self.tse_tids = set()
        self.overlap_wait_ok = False

    def prepare_enrolment(self, enroll):
        self.tse_tids.add(threading.get_ident())
        enrol_entered.set()
        release_enrol.wait(2.0)
        super().prepare_enrolment(enroll)

    def separate_stream(self, stretch, lookahead, enroll, *, context=None, contiguous=False):
        self.tse_tids.add(threading.get_ident())
        if not gpu_entered.is_set():
            gpu_entered.set()
            self.overlap_wait_ok = cpu_overlapped.wait(2.0)
        return super().separate_stream(
            stretch, lookahead, enroll, context=context, contiguous=contiguous
        )

async def main():
    sent, records = [], []
    den = TwoStageDenoiser()
    sep = BlockingVoxLock()

    async def on_pcm(pcm, accepted, reason):
        sent.append((len(pcm), reason))

    session = ThinVoxLockSession(
        7, Bridge(), Faces(asd=0.95), sep, on_pcm, records.append,
        native_turns=True, denoiser=den, packet_bytes=1280,
    )
    await session.start()
    try:
        # 1. Block prepare_enrolment on _tse_pool -> Stage 1 + Stage 2 pre-enrol must NOT stall.
        session._spawn(session._prewarm(bytes(96000)), "test_prewarm")
        for _ in range(100):
            if enrol_entered.is_set():
                break
            await asyncio.sleep(0.01)
        assert enrol_entered.is_set()

        for _ in range(3):
            session.push_audio(packet40(4000))
        for _ in range(100):
            if len(sent) >= 3:
                break
            await asyncio.sleep(0.01)
        pre_enrol_reasons = [r for _, r in sent[:3]]
        pre_enrol_denoise_ok = all(r.get("denoise_ms") is not None for r in records[:3])

        release_enrol.set()
        for _ in range(100):
            if session._voxlock_ready:
                break
            await asyncio.sleep(0.01)
        assert session._voxlock_ready

        # 2. Prove true CPU // GPU overlap: push 2 packets so Stage 2 enters separate_stream,
        # then push packet 3 while GPU is paused inside separate_stream.
        session.push_audio(packet40(4000))
        session.push_audio(packet40(4000))
        for _ in range(100):
            if gpu_entered.is_set():
                break
            await asyncio.sleep(0.01)
        assert gpu_entered.is_set()

        session.push_audio(packet40(4000))
        for _ in range(100):
            if len(sent) >= 5:
                break
            await asyncio.sleep(0.01)
        post_reasons = [r for _, r in sent[3:5]]

        # 3. Stage 1 health check: healthy while running, flagged when _denoise_runner stops.
        healthy_missing = session.media_missing(time.time())
        session._denoise_runner.cancel()
        await asyncio.gather(session._denoise_runner, return_exceptions=True)
        stopped_missing = session.media_missing(time.time())
    finally:
        release_enrol.set()
        cpu_overlapped.set()
        await session.close()

    report({
        'pre_enrol_reasons': pre_enrol_reasons,
        'pre_enrol_denoise_ok': pre_enrol_denoise_ok,
        'post_reasons': post_reasons,
        'overlap_wait_ok': sep.overlap_wait_ok,
        'distinct_threads': len(den.denoise_tids) == 1 and len(sep.tse_tids) == 1 and den.denoise_tids != sep.tse_tids,
        'reset_affinity_ok': den.resets == 2 and den.reset_tids == den.denoise_tids and main_tid not in den.reset_tids,
        'healthy_missing': healthy_missing,
        'stopped_missing': stopped_missing,
    })

asyncio.run(main())
""")
    assert result["pre_enrol_reasons"] == ["native_pre_enrol"] * 3
    assert result["pre_enrol_denoise_ok"] is True
    assert result["post_reasons"] == ["voxlock_stream"] * 2
    assert result["overlap_wait_ok"] is True
    assert result["distinct_threads"] is True
    assert result["reset_affinity_ok"] is True
    assert result["healthy_missing"] == []
    assert "gate_tasks_stopped" in result["stopped_missing"]


def test_native_enrolment_ignores_far_other_asd_and_vetoes_near_other_asd_without_blocking_live_audio():
    result = _run("""
import tempfile
from pathlib import Path

class Group(Faces):
    def __init__(self, *, asd=0.9, dist=0.5, other_asd=None, other_dist=1.8):
        super().__init__(asd=asd, dist=dist, other_asd=other_asd)
        self.other_dist = other_dist

    def tracks_at(self, t):
        tracks = []
        if self.visible:
            tracks.append({'track_id': 7, 'distance_m': self.dist})
        if self.other_asd is not None:
            tracks.append({'track_id': 3, 'distance_m': self.other_dist})
        return tracks

async def main(directory):
    faces = Group(asd=0.9, dist=0.5, other_asd=0.90, other_dist=1.8)
    sent = []

    async def on_pcm(pcm, accepted, reason):
        sent.append((pcm, accepted, reason))

    session = ThinVoxLockSession(
        7, Bridge(), faces, FakeVoxLock(), on_pcm, lambda record: None,
        native_turns=True, stay_m=1.0, log_dir=directory,
    )
    await session.start()
    try:
        # 1. Far face (>= 1.5 m) with high ASD does not veto native enrolment.
        for _ in range(5):
            session.push_audio(packet40(3000))
        assert await until(lambda: len(sent) == 5)

        # 2. Near face (< 1.5 m) with ASD >= 0.50 vetoes sample 1 but never blocks live audio.
        faces.other_dist, faces.other_asd = 1.1, 0.65
        session.push_audio(packet40(2000))
        assert await until(lambda: len(sent) == 6)

        # 3. Finish remaining 74 samples to complete 3.0 s enrolment.
        faces.other_asd = 0.20
        for _ in range(74):
            session.push_audio(packet40(3000))
        assert await until(lambda: session.gate.tse_ready)

        # 4. Once enrolled, a near speaker never blocks or silences voxlock_stream.
        faces.other_dist, faces.other_asd = 1.1, 0.90
        session.push_audio(packet40(4000))
        session.push_audio(packet40(4000))
        assert await until(lambda: any(r == 'voxlock_stream' for _, _, r in sent))
    finally:
        await session.close()

    rows = [json.loads(line) for line in next(directory.glob('native-*.jsonl')).read_text().splitlines()]
    samples = [r['enrolment'] for r in rows if 'enrolment' in r]
    stream_rows = [r for r in rows if r.get('reason') == 'voxlock_stream']
    report({
        'far_sample': samples[0],
        'near_sample': samples[1],
        'sent_during_veto': sent[5][2],
        'stream_count': len(stream_rows),
        'last_stream_reason': sent[-1][2],
    })

with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(main(Path(tmp)))
""")
    assert result["far_sample"]["status"] == "selected"
    assert result["far_sample"]["others_talking"] is False
    assert result["far_sample"]["other_asd"] == 0.9
    assert result["near_sample"]["status"] == "rejected"
    assert result["near_sample"]["reasons"] == ["others_talking"]
    assert result["near_sample"]["other_asd"] == 0.65
    assert result["sent_during_veto"] == "native_pre_enrol"
    assert result["stream_count"] >= 1
    assert result["last_stream_reason"] == "voxlock_stream"
