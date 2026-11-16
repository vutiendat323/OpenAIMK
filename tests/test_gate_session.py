"""GateSession drives the voice gate from the perception adapters (fakes here: no models, no GPU).

The assertions run in the kiosk perception environment (numpy and the Audio adapters), through a
subprocess, as in tests/test_fusion_bot_voice.py.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

PREAMBLE = """
import asyncio, json, sys, threading
import numpy as np
from audio.domain.evidence import AudioSpan
from trendcoffee import gate_session as module
from trendcoffee.gate_session import GateSession

LOOP_THREAD = threading.current_thread()


def packet(value):
    return np.full(1280, value, dtype='<i2').tobytes()


class Bridge:
    def __init__(self):
        self.pins = []
        self.waits = 0
        self.ready = True
        self.stream_id = 's1'
        self.clock = 1000.0
        self.started = self.closed = False

    def offer(self, audio, rate, channels):
        start = self.clock
        self.clock += len(audio) / (rate * 2)
        return AudioSpan(start, self.clock, self.stream_id)

    def pin(self, track):
        self.pins.append(track)

    async def wait_for_evidence(self, faces, t0, t1, *, timeout, track_id=None):
        self.waits += 1
        await asyncio.sleep(0)

    async def start(self):
        self.started = True

    async def close(self):
        self.closed = True


class Faces:
    def __init__(self, asd=0.9, others_mouth=None, visible=True):
        self.asd, self.others_mouth, self.visible = asd, others_mouth, visible

    def fresh(self, now, max_age=1.0):
        return True

    def present(self, track, t0, t1):
        return self.visible and track == 7

    def tracks_at(self, t):
        return [{'track_id': 7}, {'track_id': 3}]

    def mouth(self, track, t0, t1):
        return self.others_mouth if track == 3 else 0.2

    def active_speaker(self, track, t0, t1, *, stream_id, now):
        return self.asd if track == 7 and stream_id == 's1' else None

    def anchor(self, t, max_m):
        return 7

    sync = None  # (window end, confidence) of Vision's lip-sync model

    def lip_sync(self, track, *, stream_id, now):
        return self.sync if track == 7 and stream_id == 's1' else None


class Vad:
    last_probability = 0.0

    def packet(self, pcm):
        self.last_probability = 0.9 if any(pcm) else 0.0  # digital silence is no word start
        return any(pcm)

    def reset(self):
        self.last_probability = 0.0


class Embedder:
    def __init__(self):
        self.calls = []

    def embed(self, pcm):
        self.calls.append((pcm.dtype.name, len(pcm)))
        return np.ones(4, dtype=np.float32)


class Separator:
    def __init__(self):
        self.calls = []

    def separate(self, mix, enroll):
        self.calls.append({
            'off_loop': threading.current_thread() is not LOOP_THREAD,
            'mix': mix.copy(),
            'enroll': enroll.copy(),
        })
        return mix * 0.5


def session(faces=None, log_dir=None, owner=7):
    outs, decisions = [], []

    async def on_pcm(pcm, accepted, reason):
        outs.append((pcm, accepted, reason))

    s = GateSession(
        owner=owner,
        bridge=Bridge(),
        faces=faces or Faces(),
        vad=Vad(),
        embedder=Embedder(),
        separator=Separator(),
        trend_voiceprint=lambda: None,
        on_pcm=on_pcm,
        on_decision=decisions.append,
        log_dir=log_dir,
    )
    return s, outs, decisions


async def until(condition, timeout=3.0):
    for _ in range(int(timeout / 0.01)):
        if condition():
            return True
        await asyncio.sleep(0.01)
    return condition()


def report(value):
    print(json.dumps(value), file=sys.__stdout__)
"""


def _run(body, *args):
    python = Path(os.environ.get("TREND_AV_PYTHON", ROOT / "Visual/.venv/bin/python"))
    if not python.is_file():
        pytest.skip("Kiosk perception Python environment needed")
    result = subprocess.run(
        [str(python), "-B", "-c", PREAMBLE + body, *map(str, args)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": f"{ROOT / 'Audio/src'}{os.pathsep}{ROOT}"},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_gate_session_imports_without_numpy():
    # The root environment has no numpy; av_worker must still import modules that name it.
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import sys; sys.modules['numpy'] = None; import trendcoffee.gate_session",
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_asd_is_pinned_to_the_owner_and_follows_a_new_owner():
    report = _run(
        """
async def run():
    s, outs, decisions = session()
    await s.start()
    after_start = list(s.bridge.pins)
    s.push_audio(packet(5))  # held: the guest's face has not confirmed it yet
    await until(lambda: s._inbox.empty() and s._pending)
    s.set_owner(9)
    after_change = list(s.bridge.pins)
    await until(lambda: decisions)
    await s.close()
    report({'start': after_start, 'change': after_change, 'started': s.bridge.started,
            'closed': s.bridge.closed, 'outs': [(any(p), a, r) for p, a, r in outs],
            'decisions': [(d['reason'], d['accepted'], d['late']) for d in decisions]})

asyncio.run(run())
"""
    )
    assert report["start"][-1] == 7
    assert report["change"][-1] == 9
    assert report["started"] is True and report["closed"] is True
    # The previous owner's held audio leaves late as silence: logged, not handed to on_pcm.
    assert report["outs"] == []
    assert report["decisions"] == [["silenced_owner_changed", False, True]]


def test_signals_come_from_the_adapters():
    report = _run(
        """
async def run():
    s, outs, decisions = session(Faces(asd=0.9, others_mouth=0.8))
    await s.start()
    s.push_audio(packet(100))
    s.push_audio(packet(0))  # the utterance ends, so the held packet is decided
    await until(lambda: outs and decisions)  # its late silence is logged, not handed on
    await s.close()
    report({'decisions': decisions, 'outs': len(outs)})

asyncio.run(run())
"""
    )
    assert len(report["decisions"]) == 1  # only speech packets are decision records
    record = report["decisions"][0]
    assert record["guest_asd"] == 0.9
    assert record["guest_visible"] is True
    assert record["others_talking"] is True
    assert record["playing"] is False
    assert record["vad"] == 0.9


def test_asd_wait_is_skipped_when_packets_queue_up():
    report = _run(
        """
async def run():
    s, outs, _ = session()
    await s.start()
    for value in (1, 2, 3):
        s.push_audio(packet(value))  # all three are queued before the loop runs
    await until(lambda: len(outs) >= 3)
    await s.close()
    report({'waits': s.bridge.waits, 'outs': len(outs)})

asyncio.run(run())
"""
    )
    assert report["outs"] == 3
    assert report["waits"] <= 1


def test_enrolment_sets_voiceprint_then_tse_ready():
    report = _run(
        """
async def run():
    s, outs, _ = session()
    await s.start()
    for i in range(19):
        s.push_audio(packet(i + 1))
    await until(lambda: s.gate.voiceprint_ready)
    first = [s.gate.voiceprint_ready, s.gate.tse_ready]
    for i in range(19):
        s.push_audio(packet(i + 1))
    await until(lambda: s.gate.tse_ready)
    second = [s.gate.voiceprint_ready, s.gate.tse_ready]
    embeds = list(s.embedder.calls)
    await s.close()

    playing, playing_outs, _ = session()
    await playing.start()
    playing.playback(True)
    for i in range(40):
        playing.push_audio(packet(i + 1))
    await until(lambda: len(playing_outs) >= 40)
    await playing.close()

    overlap, overlap_outs, _ = session(Faces(others_mouth=0.8))
    await overlap.start()
    for i in range(40):
        overlap.push_audio(packet(i + 1))
    await until(lambda: len(overlap_outs) >= 40)
    await overlap.close()
    report({
        'first': first,
        'second': second,
        'embeds': embeds,
        'playing': [playing.enrolled_s, playing.gate.voiceprint_ready, playing_outs.__len__()],
        'overlap': [overlap.enrolled_s, overlap.gate.voiceprint_ready, overlap_outs.__len__()],
    })

asyncio.run(run())
"""
    )
    assert report["first"] == [True, False]
    assert report["second"] == [True, True]
    # The voiceprint learns from the enrolled audio as TitaNet's int16 input.
    assert ["int16", 19 * 1280] in report["embeds"]
    assert report["playing"] == [0, False, 40]
    assert report["overlap"] == [0, False, 40]


def test_tse_runs_off_the_event_loop_and_its_result_is_forwarded():
    report = _run(
        """
async def run():
    faces = Faces()
    s, outs, _ = session(faces)
    await s.start()
    raw = []
    for i in range(38):  # enrolment: 3.04 s of clear solo guest speech
        raw.append(packet(i + 1))
        s.push_audio(raw[-1])
    await until(lambda: s.gate.voiceprint_ready and s.gate.tse_ready and len(outs) >= 38)
    faces.others_mouth = 0.8  # a companion starts talking over the guest
    raw.append(packet(0))  # a pause: the next utterance is judged with the voiceprint
    s.push_audio(raw[-1])  # (its silence pays back the released onset's delay: no out)
    stretch = []
    for i in range(12):
        stretch.append(packet(1000 + 2 * i))  # even: halving is exact
        s.push_audio(stretch[-1])
    await until(lambda: len(outs) >= 50)
    await s.close()
    call = s.separator.calls[0]
    context = np.frombuffer(b''.join(raw), dtype='<i2')[-int(module.TSE_CONTEXT_S * 16000):]
    expected = np.frombuffer(b''.join(stretch), dtype='<i2') // 2
    tail = outs[38:]
    report({
        'calls': len(s.separator.calls),
        'off_loop': call['off_loop'],
        'mix_len': len(call['mix']),
        'mix_dtype': call['mix'].dtype.name,
        'context_matches': bool(np.allclose(call['mix'][:len(context)] * 32768, context)),
        'stretch_matches': bool(np.allclose(call['mix'][len(context):] * 32768,
                                            np.frombuffer(b''.join(stretch), dtype='<i2'))),
        'enroll_len': len(call['enroll']),
        'enroll_dtype': call['enroll'].dtype.name,
        'reasons': [reason for _, _, reason in tail],
        'separated_audio': bool(np.array_equal(
            np.frombuffer(b''.join(pcm for pcm, _, _ in tail), dtype='<i2'), expected)),
    })

asyncio.run(run())
"""
    )
    assert report["calls"] == 1
    assert report["off_loop"] is True
    assert report["mix_dtype"] == "float32"
    assert report["mix_len"] == 24000 + 12 * 1280
    assert report["context_matches"] is True
    assert report["stretch_matches"] is True
    assert report["enroll_len"] == 48000
    assert report["enroll_dtype"] == "float32"
    assert report["reasons"] == ["separated"] * 12
    assert report["separated_audio"] is True


def test_the_separator_sets_its_own_context_length():
    # MossFormer2 sees the newest 2 s: 1.04 s of context before the 0.96 s stretch.
    report = _run(
        """
async def run():
    faces = Faces()
    s, outs, _ = session(faces)
    s.separator.context_s = 1.04
    await s.start()
    raw = []
    for i in range(38):
        raw.append(packet(i + 1))
        s.push_audio(raw[-1])
    await until(lambda: s.gate.voiceprint_ready and s.gate.tse_ready and len(outs) >= 38)
    faces.others_mouth = 0.8
    raw.append(packet(0))
    s.push_audio(raw[-1])
    stretch = []
    for i in range(12):
        stretch.append(packet(1000 + 2 * i))
        s.push_audio(stretch[-1])
    await until(lambda: len(outs) >= 50)
    await s.close()
    call = s.separator.calls[0]
    context = np.frombuffer(b''.join(raw), dtype='<i2')[-16640:]
    expected = np.frombuffer(b''.join(stretch), dtype='<i2') // 2
    report({
        'mix_len': len(call['mix']),
        'context_matches': bool(np.allclose(call['mix'][:16640] * 32768, context)),
        'reasons': [reason for _, _, reason in outs[38:]],
        'separated_audio': bool(np.array_equal(
            np.frombuffer(b''.join(pcm for pcm, _, _ in outs[38:]), dtype='<i2'), expected)),
    })

asyncio.run(run())
"""
    )
    assert report["mix_len"] == 16640 + 12 * 1280
    assert report["context_matches"] is True
    assert report["reasons"] == ["separated"] * 12
    assert report["separated_audio"] is True


@pytest.mark.parametrize("failure", ["raises", "slow", "nan"])
def test_a_failed_or_late_separation_releases_the_stretch_as_the_mix(failure):
    # "nan": a non-finite separation is a failure, not accepted silence (final review 2026-11-16).
    report = _run(
        """
import time

class Broken(Separator):
    def separate(self, mix, enroll):
        raise RuntimeError('cuda')

class Slow(Separator):
    def separate(self, mix, enroll):
        time.sleep(0.3)
        return mix

class NaNs(Separator):
    def separate(self, mix, enroll):
        out = mix.copy()
        out[-100] = np.nan
        return out

async def run():
    faces = Faces()
    s, outs, _ = session(faces)
    s.separator = {'slow': Slow, 'nan': NaNs}.get(sys.argv[1], Broken)()
    module.TSE_TIMEOUT_S = 0.05
    await s.start()
    for i in range(38):
        s.push_audio(packet(i + 1))
    await until(lambda: s.gate.voiceprint_ready and s.gate.tse_ready and len(outs) >= 38)
    faces.others_mouth = 0.8
    s.push_audio(packet(0))
    for i in range(12):
        s.push_audio(packet(1000 + i))
    await until(lambda: len(outs) >= 50)
    await s.close()
    report({
        'reasons': [reason for _, _, reason in outs[38:]],
        'errors': [call['error'] for call in s.tse_calls],
    })

asyncio.run(run())
""",
        failure,
    )
    assert report["reasons"] == ["kept_mix_tse_failed"] * 12
    if failure == "nan":
        assert report["errors"] == ["ValueError"]


def test_the_shared_tse_thread_is_warmed_on_itself_and_outlives_each_guest():
    # 2026-11-13: BSRNN's first call on a new thread took ~940 ms (then ~255 ms), and every guest
    # got a new TSE thread, so each guest's first separation ran into the 1.2 s timeout or the
    # gate's 1.12 s give-up and the overlap left as the raw mix. One warmed thread now serves
    # all guests; each guest's TSE calls are timed and summarised when it leaves.
    report, stderr = _run_with_stderr(
        """
class Named(Separator):
    def separate(self, mix, enroll):
        self.calls.append({'thread': threading.current_thread().name,
                           'off_loop': threading.current_thread() is not LOOP_THREAD,
                           'mix': mix.copy(), 'enroll': enroll.copy()})
        return mix * 0.5


async def run():
    separator = Named()
    pool = module.tse_executor(separator)
    warm = [c['thread'] for c in separator.calls]
    faces = Faces()
    outs = []

    async def on_pcm(pcm, accepted, reason):
        outs.append(reason)

    s = GateSession(owner=7, bridge=Bridge(), faces=faces, vad=Vad(), embedder=Embedder(),
                    separator=separator, trend_voiceprint=lambda: None, on_pcm=on_pcm,
                    on_decision=lambda record: None, log_dir=None, tse_pool=pool)
    await s.start()
    for i in range(38):
        s.push_audio(packet(i + 1))
    await until(lambda: s.gate.tse_ready and len(outs) >= 38)
    faces.others_mouth = 0.8
    s.push_audio(packet(0))
    for i in range(12):
        s.push_audio(packet(1000 + 2 * i))
    await until(lambda: len(outs) >= 50)
    calls = list(s.tse_calls)
    await s.close()
    still_running = pool.submit(lambda: 'alive').result(timeout=2)
    report({'warm': warm, 'threads': [c['thread'] for c in separator.calls],
            'calls': calls, 'reasons': outs[38:], 'alive': still_running})

asyncio.run(run())
"""
    )
    assert len(report["warm"]) == 1 and report["warm"][0].startswith("gate-tse")
    assert len(set(report["threads"])) == 1  # warm-up and the guest's call share one thread
    assert report["reasons"] == ["separated"] * 12
    assert report["alive"] == "alive"  # the guest leaving does not stop the shared thread
    [call] = report["calls"]
    assert call["ok"] is True and call["ms"] >= 0 and call["wait_ms"] >= 0
    summary = [x for x in stderr.splitlines() if "TSE calls" in x]
    assert len(summary) == 1 and "1 (ok 1, failed 0)" in summary[0]


def test_decision_log_has_numbers_only_and_keeps_30_files(tmp_path):
    report = _run(
        """
async def run():
    log_dir = __import__('pathlib').Path(sys.argv[1])
    s, outs, decisions = session(Faces(asd=0.9, others_mouth=0.8), log_dir=log_dir)
    await s.start()
    for i in range(6):
        s.push_audio(packet(i + 1))
    s.push_audio(packet(0))
    await until(lambda: len(decisions) >= 6)
    await s.close()
    files = sorted(log_dir.glob('gate-*.jsonl'))
    lines = [json.loads(line) for line in files[0].read_text().splitlines()]
    for _ in range(31):
        other, _, _ = session(log_dir=log_dir)
        await other.start()
        await other.close()
    report({
        'name': files[0].name,
        'lines': lines,
        'decisions': decisions,
        'files': len(list(log_dir.glob('gate-*.jsonl'))),
    })

asyncio.run(run())
""",
        tmp_path,
    )
    keys = {
        "t",
        "reason",
        "accepted",
        "vad",
        "guest_asd",
        "guest_visible",
        "others_talking",
        "playing",
        "guest_voice",
        "trend_voice",
        "delay_ms",
        "late",
    }
    assert report["name"].startswith("gate-") and report["name"].endswith("-7.jsonl")
    assert len(report["lines"]) == 6

    def leaves(value):  # the onset trace nests numbers; nothing else may
        if isinstance(value, dict):
            return [x for v in value.values() for x in leaves(v)]
        if isinstance(value, list):
            return [x for v in value for x in leaves(v)]
        return [value]

    for line in report["lines"]:
        assert keys <= set(line)
        assert set(line.get("onset", {})) <= {"pre", "missed"}
        for value in leaves(line):
            assert value is None or isinstance(value, (bool, int, float, str))
            assert not isinstance(value, str) or len(value) <= 40
        assert line["delay_ms"] >= 0
    assert report["decisions"] == report["lines"]
    assert report["files"] == 30


CAPTURE_KEYS = {"t", "pcm", "guest_asd", "guest_visible", "others_talking", "playing"}


def test_capture_is_off_by_default_and_writes_nothing(tmp_path):
    report = _run(
        """
import os
os.environ.pop('TREND_VOICE_GATE_CAPTURE', None)

async def run():
    log_dir = __import__('pathlib').Path(sys.argv[1])
    s, outs, decisions = session(log_dir=log_dir)
    await s.start()
    for i in range(3):
        s.push_audio(packet(i + 1))
    await until(lambda: s._inbox.empty())
    await s.close()
    report({'capture': [p.name for p in log_dir.glob('capture-*')]})

asyncio.run(run())
""",
        tmp_path,
    )
    assert report["capture"] == []


def test_capture_on_writes_one_numeric_line_per_packet_and_warns(tmp_path):
    python = Path(os.environ.get("TREND_AV_PYTHON", ROOT / "Visual/.venv/bin/python"))
    if not python.is_file():
        pytest.skip("Kiosk perception Python environment needed")
    body = (
        PREAMBLE
        + """
import os
os.environ['TREND_VOICE_GATE_CAPTURE'] = '1'

async def run():
    log_dir = __import__('pathlib').Path(sys.argv[1])
    s, outs, decisions = session(Faces(asd=0.9, others_mouth=0.8), log_dir=log_dir)
    await s.start()
    for i in range(3):
        s.push_audio(packet(i + 1))
    await until(lambda: s._inbox.empty() and not s._pending)
    await s.close()
    files = sorted(log_dir.glob('capture-*.jsonl'))
    report({
        'names': [f.name for f in files],
        'lines': [json.loads(line) for line in files[0].read_text().splitlines()],
    })

asyncio.run(run())
"""
    )
    result = subprocess.run(
        [str(python), "-B", "-c", body, str(tmp_path)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": f"{ROOT / 'Audio/src'}{os.pathsep}{ROOT}"},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert len(report["names"]) == 1
    assert report["names"][0].startswith("capture-") and report["names"][0].endswith(".jsonl")
    assert len(report["lines"]) == 3
    import base64

    for i, line in enumerate(report["lines"]):
        assert set(line) == CAPTURE_KEYS
        assert isinstance(line["t"], float)
        assert base64.b64decode(line["pcm"]) == (i + 1).to_bytes(2, "little") * 1280
        assert line["guest_asd"] == 0.9
        assert line["guest_visible"] is True
        assert line["others_talking"] is True
        assert line["playing"] is False
    warnings = [x for x in result.stderr.splitlines() if "capture" in x.lower()]
    assert len(warnings) == 1


def test_late_silence_is_logged_but_not_handed_to_on_pcm(tmp_path):
    # Issue 1/6: an utterance that never confirms leaves late as silence. It must not reach the
    # native input (that would add a backlog) but the decision log keeps it, marked late.
    report = _run(
        """
async def run():
    log_dir = __import__('pathlib').Path(sys.argv[1])
    s, outs, decisions = session(Faces(asd=0.5), log_dir=log_dir)
    await s.start()
    for i in range(3):
        s.push_audio(packet(i + 1))  # held: the guest's face never confirms it
    s.push_audio(packet(0))  # the utterance ends undecided
    await until(lambda: len(decisions) >= 3 and outs)
    await asyncio.sleep(0.05)
    await s.close()
    files = list(log_dir.glob('gate-*.jsonl'))
    lines = [json.loads(x) for f in files for x in f.read_text().splitlines()]
    report({'outs': [(any(p), a, r) for p, a, r in outs], 'decisions': decisions, 'lines': lines})

asyncio.run(run())
""",
        tmp_path,
    )
    assert report["outs"] == [[False, False, "silenced_no_voice"]]  # only the on-time pause
    assert [d["reason"] for d in report["decisions"]] == ["silenced_unconfirmed"] * 3
    assert all(d["late"] is True and d["accepted"] is False for d in report["decisions"])
    assert report["lines"] == report["decisions"]


TELEMETRY_BRIDGE = """
class TelemetryBridge(Bridge):
    asd_late = 2
    asd_age_ms = [40.0]

    def __init__(self):
        super().__init__()
        self.console = None
        self.snapshots = []

    def offer_telemetry(self, snapshot):
        self.snapshots.append(json.loads(json.dumps(snapshot, allow_nan=False)))


class Monitor:
    def __init__(self):
        self.enabled = False
        self.pushed = []
        self.closed = False

    def set_enabled(self, value):
        self.enabled = value

    def push(self, pcm, accepted):
        self.pushed.append((any(pcm), accepted))

    def snapshot(self):
        return {'enabled': self.enabled, 'status': 'waiting' if self.enabled else 'off',
                'error': None}

    def close(self):
        self.closed = True


def telemetry_session(faces=None, monitor=None):
    outs, decisions = [], []

    async def on_pcm(pcm, accepted, reason):
        outs.append((pcm, accepted, reason))

    s = GateSession(
        owner=7,
        bridge=TelemetryBridge(),
        faces=faces or Faces(),
        vad=Vad(),
        embedder=Embedder(),
        separator=Separator(),
        trend_voiceprint=lambda: None,
        on_pcm=on_pcm,
        on_decision=decisions.append,
        log_dir=None,
        monitor=monitor,
    )
    return s, outs, decisions
"""


def test_the_operator_console_gets_numbers_only_telemetry_from_the_gate():
    # 2026-11-13: with TREND_VOICE_GATE=gate the Visual console's audio monitor, verdict and
    # target lock stayed "waiting" all session: only Fusion's SpeakerStream fed that console.
    report = _run(
        TELEMETRY_BRIDGE
        + """
async def run():
    s, outs, decisions = telemetry_session(Faces(asd=0.95))
    attached = s.bridge.console is s.console
    await s.start()
    for _ in range(4):
        s.push_audio(packet(3000))
    s.push_audio(packet(0))
    await until(lambda: decisions and s.bridge.snapshots
                and s.bridge.snapshots[-1]['verdict'] is not None)
    s.console.publish(force=True)
    await s.close()
    report({'attached': attached, 'last': s.bridge.snapshots[-1],
            'loudest': max(x['audio']['rms_dbfs'] for x in s.bridge.snapshots)})

asyncio.run(run())
"""
    )
    assert report["attached"] is True  # the bridge announces the console to Visual
    last = report["last"]
    audio = last["audio"]
    assert report["loudest"] > -96.0  # the speech packets moved the level meter
    assert audio["rms_dbfs"] == -96.0  # the last packet was silence
    assert audio["raw_rms_dbfs"] == audio["rms_dbfs"]
    assert isinstance(audio["ts"], float) and audio["waveform"]
    assert last["verdict"] in ("ACCEPT", "REJECT", "UNCERTAIN")
    assert isinstance(last["verdict_ts"], float)
    assert last["evidence"]["reason"].startswith(("kept_", "silenced_"))
    assert last["locked"] is True and last["lock_state"] == "LOCKED"
    assert last["target_track"] == 7
    assert last["identity"] == "gate"
    assert last["voice_ready"] is False and last["tse_ready"] is False
    assert last["bot_speaking"] is False
    assert last["asd_late"] == 2 and last["asd_age_ms"] == 40.0
    assert last["target_audio_monitor"] is None  # no player in this session
    assert last["settings"] == {} and last["bounds"] == {}
    assert "pcm" not in json.dumps(last)


def test_the_monitor_hears_only_what_reaches_trend_and_stops_with_the_session():
    report = _run(
        TELEMETRY_BRIDGE
        + """
async def run():
    monitor = Monitor()
    s, outs, decisions = telemetry_session(Faces(asd=0.95), monitor=monitor)
    await s.start()
    s.console.tune('target_audio_monitor', True)
    for _ in range(4):
        s.push_audio(packet(3000))
    s.push_audio(packet(0))
    await until(lambda: len(monitor.pushed) >= len(outs) >= 2)
    s.console.publish(force=True)
    snapshot = s.bridge.snapshots[-1]['target_audio_monitor']
    await s.close()
    report({'pushed': monitor.pushed, 'outs': [(any(p), a) for p, a, _ in outs],
            'snapshot': snapshot, 'closed': monitor.closed})

asyncio.run(run())
"""
    )
    assert report["pushed"] == report["outs"]  # exactly the audio handed to the native voice
    assert report["snapshot"]["enabled"] is True
    assert report["closed"] is True  # the privacy boundary: playback ends with the guest


STEPPER = """
def stepper(s, faces):
    # Steps packets one by one on a contiguous 80 ms clock; each packet's lip-sync window ends
    # with it. Returns what the gate core saw and what enrolment saw for every packet.
    clock = [1000.0]
    seen, enrol = [], []
    core_step, core_enroll = s.gate.step, s.gate.may_enroll

    def watch_step(signals):
        seen.append(signals.guest_sync)
        return core_step(signals)

    def watch_enroll(signals, **kw):
        enrol.append(signals.guest_sync)
        return core_enroll(signals, **kw)

    s.gate.step, s.gate.may_enroll = watch_step, watch_enroll

    async def step(value, playing=False, confidence=1.0):
        start = clock[0]
        clock[0] += 0.08
        faces.sync = (clock[0], confidence)
        await s._step(packet(value), AudioSpan(start, clock[0], 's1'), 0.0, playing)
        return seen[-1]

    return step, seen, enrol
"""


def test_a_lip_sync_window_reaching_into_trends_playback_still_scores_enrolment_only():
    # The gate core reads the lip-sync score only to enrol the voiceprint (`may_enroll`), so the
    # session scores a fresh window with enough speech whatever the phrase onset or the end of
    # Trend's playback inside it; only freshness and the speech share make it no score.
    report = _run(
        STEPPER
        + """
async def run():
    faces = Faces(asd=0.95)
    s, outs, decisions = session(faces)
    await s.start()
    step, seen, enrol = stepper(s, faces)
    trend = [await step(3000, playing=True) for _ in range(24)]  # Trend speaking: echo is speech
    guest = [await step(3000, confidence=4.0) for _ in range(24)]  # the guest answers at once
    for _ in range(5):
        await step(0)  # a pause longer than a phrase gap (4 packets)
    after_pause = [await step(3000, confidence=2.0) for _ in range(6)]  # a new phrase
    # A window ending after the packet or more than SYNC_FRESH_S before it is no score.
    spans = []
    for end_offset in (0.2, -0.7):
        start = 1000.0 + 0.08 * 60
        faces.sync = (start + 0.08 + end_offset, 4.0)
        await s._step(packet(3000), AudioSpan(start, start + 0.08, 's1'), 0.0, False)
        spans.append(seen[-1])
    # A window of mostly pause (speech share below 70 %) is no score, but is still logged.
    for _ in range(20):
        await step(0)
    quiet = await step(0, confidence=3.0)
    await s.close()
    report({'trend': trend, 'guest': guest, 'after_pause': after_pause, 'enrol': enrol,
            'seen': seen, 'spans': spans, 'quiet': quiet})

asyncio.run(run())
"""
    )
    assert report["trend"] == [1.0] * 24  # playback does not change the score
    assert report["guest"] == [4.0] * 24  # no phrase-onset or playback-end rule
    assert report["after_pause"] == [2.0] * 6
    assert report["spans"] == [None, None]
    assert report["quiet"] is None
    assert report["enrol"][: len(report["seen"])] == report["seen"]  # one score for both


def test_a_word_start_the_vad_missed_is_traced_on_the_first_speech_packet():
    # The log holds only speech packets, so a word whose start Silero scored below 0.5 left no
    # trace: its first syllable went to Trend as silence. The first speech packet of a run now
    # carries the packets just before it (VAD probability and level, numbers only).
    report = _run(
        """
class MissingVad(Vad):
    def packet(self, pcm):
        value = int(np.frombuffer(pcm, dtype='<i2')[0])
        self.last_probability = 0.3 if value == 2000 else (0.9 if value else 0.05)
        return value not in (0, 2000)


async def run():
    s, outs, decisions = session(Faces(asd=0.95))
    s.vad = MissingVad()
    await s.start()
    for value in (0, 0, 0, 2000, 2000, 3000, 3000, 3000, 0, 0, 0, 0, 0, 0, 3000, 3000, 0):
        s.push_audio(packet(value))
    await until(lambda: len([d for d in decisions if d['reason'] != 'kept_lead_in']) >= 5)
    await asyncio.sleep(0.05)
    await s.close()
    report({'decisions': decisions, 'outs': [(int(np.frombuffer(p, dtype='<i2')[0]), a, r)
                                             for p, a, r in outs]})

asyncio.run(run())
"""
    )
    # The two packets the VAD scored 0.3 leave with the utterance (user decision 2026-11-16).
    lead_in = report["decisions"][:2]
    assert [[d["reason"], d["accepted"], d["vad"]] for d in lead_in] == [
        ["kept_lead_in", True, 0.3]
    ] * 2
    assert [o for o in report["outs"] if o[0] == 2000] == [[2000, True, "kept_lead_in"]] * 2
    speech = [d for d in report["decisions"] if d["reason"] != "kept_lead_in"]
    first, second = speech[0], speech[3]
    assert all(isinstance(d["rms_dbfs"], float) for d in report["decisions"])
    # The VAD's own speech decision is logged: the offline replay need not re-derive it.
    assert [d["speech"] for d in lead_in] == [False, False]
    assert all(d["speech"] is True for d in speech)
    onset = first["onset"]
    assert [p["vad"] for p in onset["pre"]] == [0.05, 0.05, 0.3, 0.3]  # newest last, at most 4
    assert onset["pre"][-1]["rms_dbfs"] > -40.0
    assert onset["missed"] is True  # speech-level sound just before the VAD said speech
    assert "onset" not in speech[1]  # only the first packet of a run
    assert second["onset"]["missed"] is False  # quiet before it: nothing was missed
    assert len(second["onset"]["pre"]) == 4


def test_the_tse_timeout_fits_inside_the_cores_wait_cap():
    # Issue 2: a BSRNN call that runs this long has already been given up by the core
    # (TSE_MAX_WAIT_PACKETS of 80 ms ≈ 1.12 s); 2.0 s left the single TSE thread busy for nothing.
    from trendcoffee import gate_session

    assert gate_session.TSE_TIMEOUT_S == 1.2


def _run_with_stderr(body, *args):
    python = Path(os.environ.get("TREND_AV_PYTHON", ROOT / "Visual/.venv/bin/python"))
    if not python.is_file():
        pytest.skip("Kiosk perception Python environment needed")
    result = subprocess.run(
        [str(python), "-B", "-c", PREAMBLE + body, *map(str, args)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": f"{ROOT / 'Audio/src'}{os.pathsep}{ROOT}"},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    return json.loads(result.stdout.strip().splitlines()[-1]), result.stderr


def test_a_capture_file_is_private_and_only_the_newest_12_are_kept(tmp_path):
    # Issue 5: raw microphone audio, owner-only (0600); older captures are pruned.
    report, _ = _run_with_stderr(
        """
import os, time
os.environ['TREND_VOICE_GATE_CAPTURE'] = '1'

async def run():
    log_dir = __import__('pathlib').Path(sys.argv[1])
    log_dir.mkdir(parents=True, exist_ok=True)
    for i in range(15):  # captures left behind by earlier runs, oldest first
        old = log_dir / f'capture-0000{i:02d}.jsonl'
        old.write_text('')
        os.utime(old, ns=(1_000_000_000 * (i + 1),) * 2)
    s, outs, decisions = session(log_dir=log_dir)
    await s.start()
    await s.close()
    files = sorted(log_dir.glob('capture-*.jsonl'), key=lambda p: p.stat().st_mtime_ns)
    report({
        'count': len(files),
        'newest_mode': oct(files[-1].stat().st_mode & 0o777),
        'kept_old': [f.name for f in files[:-1]],
    })

asyncio.run(run())
""",
        tmp_path,
    )
    assert report["newest_mode"] == "0o600"
    assert report["count"] == 12
    assert report["kept_old"] == [f"capture-0000{i:02d}.jsonl" for i in range(4, 15)]


def test_a_worker_captures_at_most_12_sessions(tmp_path):
    report, stderr = _run_with_stderr(
        """
import os
os.environ['TREND_VOICE_GATE_CAPTURE'] = '1'

async def run():
    log_dir = __import__('pathlib').Path(sys.argv[1])
    capturing = []
    for i in range(14):
        s, outs, decisions = session(log_dir=log_dir)
        await s.start()
        capturing.append(s._capture is not None)
        await s.close()
    report({'capturing': capturing, 'files': len(list(log_dir.glob('capture-*.jsonl')))})

asyncio.run(run())
""",
        tmp_path,
    )
    assert report["capturing"] == [True] * 12 + [False] * 2
    assert report["files"] == 12
    notes = [x for x in stderr.splitlines() if "capture" in x.lower() and "limit" in x.lower()]
    assert len(notes) == 1


def test_a_voice_score_needs_a_second_of_speech_and_survives_a_short_pause():
    # Live logs 2026-11-11: a score on 0.32 s of speech rejects the guest's own voice 22 % of the
    # time, and VAD cuts a sentence into runs shorter than a second.
    report = _run(
        """
from trendcoffee.voice_gate import PHRASE_GAP_PACKETS

async def run():
    s, outs, decisions = session(Faces(asd=0.5))  # never confirmed: nothing is enrolled
    await s.start()
    sent = 0

    async def push(values):
        nonlocal sent
        for v in values:
            s.push_audio(packet(v))
        sent += len(values)
        await until(lambda: s._inbox.empty() and s._last_t > -1e9 and not s._embedding)
        await asyncio.sleep(0.05)

    await push([5] * 11)
    after_11 = list(s.embedder.calls)
    await push([5])
    after_12 = list(s.embedder.calls)
    await push([0] * PHRASE_GAP_PACKETS + [5] * 4)  # a pause inside the phrase
    after_pause = list(s.embedder.calls)
    await push([0] * (PHRASE_GAP_PACKETS + 1) + [5] * 11)  # the phrase ended: a new window
    after_end = list(s.embedder.calls)
    await s.close()
    report({'after_11': after_11, 'after_12': after_12, 'after_pause': after_pause,
            'after_end': after_end})

asyncio.run(run())
"""
    )
    assert report["after_11"] == []
    assert report["after_12"] == [["int16", 12 * 1280]]
    assert report["after_pause"] == [["int16", 12 * 1280], ["int16", 16000]]
    assert report["after_end"] == report["after_pause"]


def test_the_voice_score_carries_over_a_short_pause_but_not_into_a_new_phrase():
    report = _run(
        """
from trendcoffee.voice_gate import PHRASE_GAP_PACKETS

async def run():
    s, outs, decisions = session()
    await s.start()

    async def push(values):
        for v in values:
            s.push_audio(packet(v))
        await until(lambda: s._inbox.empty() and not s._embedding)
        await asyncio.sleep(0.05)

    await push([5] * 19)  # enrols the voiceprint; the phrase has a voice score
    await until(lambda: s.gate.voiceprint_ready)
    await push([0] * PHRASE_GAP_PACKETS)
    before = len(decisions)
    await push([5])
    await until(lambda: len(decisions) > before)
    same_phrase = decisions[-1]['guest_voice']
    await push([0] * (PHRASE_GAP_PACKETS + 1))
    before = len(decisions)
    await push([5] + [0] * (PHRASE_GAP_PACKETS + 1))
    await until(lambda: len(decisions) > before)
    new_phrase = decisions[-1]['guest_voice']
    await s.close()
    report({'same_phrase': same_phrase, 'new_phrase': new_phrase})

asyncio.run(run())
"""
    )
    assert report["same_phrase"] == 1.0
    assert report["new_phrase"] is None


BY_CONTENT = """
class ByContent:
    # One voice per audio level: quiet audio and loud audio embed to orthogonal vectors.
    calls = []

    def embed(self, pcm):
        loud = float(np.abs(pcm).mean()) > 50
        return np.array([0, 1, 0, 0] if loud else [1, 0, 0, 0], dtype=np.float32)
"""


def test_enrolment_chunks_from_two_voices_discard_the_voiceprint():
    # The first chunk may be somebody else's voice over the guest's moving lips.
    report = _run(
        BY_CONTENT
        + """
async def run():
    s, outs, _ = session()
    s.embedder = ByContent()
    await s.start()
    for i in range(19):
        s.push_audio(packet(10))
    await until(lambda: s.gate.voiceprint_ready)
    first = s.gate.voiceprint_ready
    for i in range(19):
        s.push_audio(packet(100))
    await until(lambda: not s.gate.voiceprint_ready)
    await until(lambda: s._inbox.empty())
    await s.close()
    report({'first': first, 'ready': [s.gate.voiceprint_ready, s.gate.tse_ready],
            'enrolled_s': s.enrolled_s, 'resets': getattr(s, 'enrol_resets', None)})

asyncio.run(run())
"""
    )
    assert report["first"] is True
    assert report["ready"] == [False, False]
    assert report["enrolled_s"] == 0
    assert report["resets"] == 1


def test_the_enrolled_voice_over_a_silent_guest_face_discards_the_voiceprint():
    # A voiceprint that matches while the guest's face is clearly silent is somebody else's.
    report = _run(
        """
async def run():
    s, outs, decisions = session()
    await s.start()
    for i in range(19):
        s.push_audio(packet(5))
    await until(lambda: s.gate.voiceprint_ready and s._inbox.empty())
    first = s.gate.voiceprint_ready
    s.faces.asd = 0.1  # the guest's face is silent; the enrolled voice keeps talking
    for i in range(11):
        s.push_audio(packet(5))
    await until(lambda: s._inbox.empty())
    after_11 = s.gate.voiceprint_ready
    s.push_audio(packet(5))
    await until(lambda: not s.gate.voiceprint_ready)
    await s.close()
    report({'first': first, 'after_11': after_11, 'ready': s.gate.voiceprint_ready,
            'enrolled_s': s.enrolled_s, 'resets': getattr(s, 'enrol_resets', None)})

asyncio.run(run())
"""
    )
    assert report["first"] is True and report["after_11"] is True
    assert report["ready"] is False
    assert report["enrolled_s"] == 0
    assert report["resets"] == 1


def test_the_decision_log_carries_the_lip_sync_confidence_of_mostly_spoken_windows():
    # Shadow step (2026-11-11): the confidence is logged, it does not decide yet. A 1.52 s window
    # with speech in less than 70 % of it says little about the speech, so it is not a score.
    report = _run(
        """
async def run():
    out = {}
    for name, quiet in (('spoken', 0), ('mostly_quiet', 10)):
        s, outs, decisions = session()
        await s.start()
        s.faces.sync = (1000.0 + (quiet + 19 - quiet) * 0.08, 4.2) if not quiet else (1000.0 + 19 * 0.08, 4.2)
        for i in range(19):
            s.push_audio(packet(0 if i < quiet else 5))
        await until(lambda: s._inbox.empty())
        await s.close()  # held packets leave as decisions
        await asyncio.sleep(0)
        last = [d for d in decisions if d['t'] >= 1000.0 + 18 * 0.08 - 1e-6][-1] if decisions else None
        first = decisions[0] if decisions else None
        out[name] = {'last': None if last is None else [last['guest_sync'], last['sync_raw']],
                     'first': None if first is None else [first['guest_sync'], first['sync_raw']],
                     'n': len(decisions)}
    report(out)

asyncio.run(run())
"""
    )
    assert report["spoken"]["last"] == [4.2, 4.2]
    assert report["spoken"]["first"] == [None, 4.2]  # not usable: the window ends after this packet
    assert report["mostly_quiet"]["last"] == [None, 4.2]


def test_once_lip_sync_runs_the_voiceprint_learns_only_from_good_lip_sync():
    report = _run(
        """
async def run():
    out = {}
    for name, sync in (('no_lip_sync', None), ('low', 1.0), ('good', 4.0)):
        s, outs, decisions = session()
        s.faces.lip_sync = lambda track, *, stream_id, now: (
            None if sync is None else (s._last_t + 0.08, sync))
        await s.start()
        for i in range(40):
            s.push_audio(packet(5))
        await until(lambda: s._inbox.empty())
        await asyncio.sleep(0.2)
        out[name] = [s.gate.voiceprint_ready, round(s.enrolled_s, 2)]
        await s.close()
    report(out)

asyncio.run(run())
"""
    )
    assert report["no_lip_sync"][0] is True  # lip sync off: enrolment as before
    assert report["low"] == [False, 0]
    assert report["good"][0] is True
