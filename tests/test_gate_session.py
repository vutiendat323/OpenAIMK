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
        self.reread = asd  # a packet's ASD re-read once its AV separation is back
        self.rereads = []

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

    def active_speaker_after(self, track, t0, t1, *, stream_id):
        self.rereads.append((track, t0, t1, stream_id))
        return self.reread if track == 7 and stream_id == 's1' else None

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


def session(faces=None, log_dir=None, owner=7, solo_fast=False, echo_gate=True):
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
        on_pcm=on_pcm,
        on_decision=decisions.append,
        log_dir=log_dir,
        min_speech_dbfs=None,
        solo_fast=solo_fast,
        echo_gate=echo_gate,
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
    for i in range(6):
        stretch.append(packet(1000 + 2 * i))  # even: halving is exact
        s.push_audio(stretch[-1])
    await until(lambda: len(outs) >= 44)
    await s.close()
    call = s.separator.calls[0]
    context = np.frombuffer(b''.join(raw), dtype='<i2')[-int(module.TSE_CONTEXT_S * 16000):]
    expected = np.frombuffer(b''.join(stretch), dtype='<i2') // 2
    from trendcoffee.gate_fade import fade_in  # the stretch follows a gap: it fades in (5 ms)
    expected = np.frombuffer(fade_in(expected[:1280].tobytes()) + expected[1280:].tobytes(),
                             dtype='<i2')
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
    assert report["mix_len"] == 24000 + 6 * 1280
    assert report["context_matches"] is True
    assert report["stretch_matches"] is True
    assert report["enroll_len"] == 48000
    assert report["enroll_dtype"] == "float32"
    assert report["reasons"] == ["separated"] * 6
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
    for i in range(6):
        stretch.append(packet(1000 + 2 * i))
        s.push_audio(stretch[-1])
    await until(lambda: len(outs) >= 44)
    await s.close()
    call = s.separator.calls[0]
    context = np.frombuffer(b''.join(raw), dtype='<i2')[-16640:]
    expected = np.frombuffer(b''.join(stretch), dtype='<i2') // 2
    from trendcoffee.gate_fade import fade_in  # the stretch follows a gap: it fades in (5 ms)
    expected = np.frombuffer(fade_in(expected[:1280].tobytes()) + expected[1280:].tobytes(),
                             dtype='<i2')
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
    assert report["mix_len"] == 16640 + 6 * 1280
    assert report["context_matches"] is True
    assert report["reasons"] == ["separated"] * 6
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
    for i in range(6):
        s.push_audio(packet(1000 + i))
    await until(lambda: len(outs) >= 44)
    await s.close()
    report({
        'reasons': [reason for _, _, reason in outs[38:]],
        'errors': [call['error'] for call in s.tse_calls],
    })

asyncio.run(run())
""",
        failure,
    )
    assert report["reasons"] == ["kept_mix_tse_failed"] * 6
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
                    separator=separator, on_pcm=on_pcm,
                    on_decision=lambda record: None, log_dir=None, tse_pool=pool,
                    min_speech_dbfs=None)
    await s.start()
    for i in range(38):
        s.push_audio(packet(i + 1))
    await until(lambda: s.gate.tse_ready and len(outs) >= 38)
    faces.others_mouth = 0.8
    s.push_audio(packet(0))
    for i in range(6):
        s.push_audio(packet(1000 + 2 * i))
    await until(lambda: len(outs) >= 44)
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
    assert report["reasons"] == ["separated"] * 6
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


def test_the_forwarded_audio_fades_in_where_the_gate_opens():
    # 2026-12-07: the first kept packet of an utterance starts from silence without a click
    # (gate_fade.EdgeFader); the rest of the packet and the packets after it are untouched.
    report = _run(
        """
async def run():
    s, outs, decisions = session(Faces(asd=0.9))
    await s.start()
    for _ in range(4):
        s.push_audio(packet(1000))
    s.push_audio(packet(0))  # the utterance ends
    await until(lambda: sum(1 for _, a, _ in outs if a) >= 4)
    await s.close()
    kept = [np.frombuffer(p, dtype='<i2') for p, a, _ in outs if a]
    report({'sizes': sorted({len(p) for p, _, _ in outs}),
            'first_start': int(kept[0][0]), 'first_rest': sorted(set(kept[0][80:].tolist())),
            'later': [sorted(set(k.tolist())) for k in kept[1:]]})

asyncio.run(run())
"""
    )
    assert report["sizes"] == [2560]
    assert abs(report["first_start"]) < 10  # faded in from silence
    assert report["first_rest"] == [1000]
    assert report["later"] == [[1000]] * 3  # contiguous kept packets pass unchanged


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
    # A packet's last sample names it: its first 5 ms may fade in where the gate opens.
    report({'decisions': decisions, 'outs': [(int(np.frombuffer(p, dtype='<i2')[-1]), a, r)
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
    # Issue 2: a call that runs this long has already been given up by the core; 2.0 s left the
    # single TSE thread busy for nothing. Since 2026-12-04 an AV request leaves after its
    # LOOKAHEAD_PACKETS and the core gives it up once TSE_MAX_WAIT_PACKETS wait behind it:
    # (18 - 6) packets of 80 ms ≈ 0.96 s after it left (ruling R11).
    from trendcoffee import gate_session, voice_gate

    # Owner, 2026-12-05: live AV calls took 673-795 ms (offline 410 ms); accept that latency for
    # AV's benefit rather than lose answers at 0.8 s. 0.9 s still leaves the core's 0.96 s.
    assert gate_session.TSE_TIMEOUT_S == 0.9
    stale_after = (voice_gate.TSE_MAX_WAIT_PACKETS - voice_gate.LOOKAHEAD_PACKETS) * 0.08
    assert gate_session.TSE_TIMEOUT_S < stale_after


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


def test_a_score_from_before_the_pause_is_carried_but_not_fresh():
    # The score survives a short pause (above) for matches; it is fresh only once it was taken
    # mostly (at least half its 1 s window) on the current speech run's own audio.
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

    def last():
        return [decisions[-1]['guest_voice'], decisions[-1]['voice_fresh']]

    await push([5] * 19)  # enrols the voiceprint; the phrase has a voice score
    await until(lambda: s.gate.voiceprint_ready)
    await push([5])
    first_run = last()
    await push([0] * PHRASE_GAP_PACKETS + [5])
    after_pause = last()
    await push([5] * 4)  # an embedding with 4 packets of this run in its window
    four = last()
    await push([5] * 4)  # with 8 of them: more than half the window
    await push([5])  # a packet stepped after that embedding arrived
    eight = last()
    await s.close()
    report({'first_run': first_run, 'after_pause': after_pause, 'four': four, 'eight': eight})

asyncio.run(run())
"""
    )
    assert report["first_run"] == [1.0, True]
    assert report["after_pause"] == [1.0, False]
    assert report["four"] == [1.0, False]
    assert report["eight"] == [1.0, True]


def test_fresh_needs_half_the_window_on_the_run():
    # Review I3: the run-4 embedding (4 of 13 window packets on the run) is stale, the run-8 one
    # (8 of 13) fresh.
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
            await asyncio.sleep(0.02)

    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)
    await push([5] * 19)
    await until(lambda: s.gate.voiceprint_ready)
    await push([5])
    await push([0] * PHRASE_GAP_PACKETS)
    flags = []
    for _ in range(10):
        await push([5])
        flags.append(seen[-1].voice_fresh)  # a held onset has no decision record yet
    await s.close()
    report({'flags': flags})

asyncio.run(run())
"""
    )
    assert report["flags"] == [False] * 8 + [True] * 2


def test_a_late_result_keeps_the_share_it_was_spawned_with():
    # Review I3: the run share is taken when the embedding starts, not when its result lands.
    report = _run(
        """
from trendcoffee.voice_gate import PHRASE_GAP_PACKETS

async def run():
    s, outs, decisions = session()
    await s.start()

    async def push(values):
        for v in values:
            s.push_audio(packet(v))
            await until(lambda: s._inbox.empty())
            await asyncio.sleep(0.02)

    await push([5] * 19)
    await until(lambda: s.gate.voiceprint_ready and not s._embedding)
    await push([5])
    await until(lambda: not s._embedding)
    await push([0] * PHRASE_GAP_PACKETS)
    gate_open, embed = asyncio.Event(), s._embed

    async def slow(audio):
        await gate_open.wait()
        return await embed(audio)

    s._embed = slow
    await push([5] * 7)  # the embedding started at run packet 4 waits
    gate_open.set()
    await until(lambda: not s._embedding)
    await asyncio.sleep(0.02)
    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)
    await push([5])  # run packet 8 reads the run-4 result
    flag = seen[-1].voice_fresh
    await s.close()
    report({'flag': flag})

asyncio.run(run())
"""
    )
    assert report["flag"] is False


def test_a_score_taken_over_the_guests_silent_face_is_marked():
    # The fix's refinement (2026-12-05): a stale reject is ignored only when its window was heard
    # over the guest's silent face (every packet's ASD <= asd_reject); over moving lips it is not.
    report = _run(
        """
from trendcoffee.voice_gate import PHRASE_GAP_PACKETS

async def run():
    faces = Faces(asd=0.9)
    s, outs, decisions = session(faces)
    await s.start()

    async def push(values):
        for v in values:
            s.push_audio(packet(v))
            await until(lambda: s._inbox.empty() and not s._embedding)
            await asyncio.sleep(0.02)

    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)

    def last():
        return [seen[-1].voice_fresh, seen[-1].voice_silent_face]

    await push([5] * 19)  # enrols over moving lips
    await until(lambda: s.gate.voiceprint_ready)
    faces.asd = 0.1  # somebody talks over the guest's silent face, long enough for a full window
    await push([0] * (PHRASE_GAP_PACKETS + 1) + [5] * 17)
    await push([0] * PHRASE_GAP_PACKETS)
    faces.asd = 0.9
    await push([5])  # the guest starts: the score is stale and was taken over a silent face
    after_silent = last()
    await push([0] * (PHRASE_GAP_PACKETS + 1) + [5] * 17)  # a phrase over moving lips
    await push([0] * PHRASE_GAP_PACKETS + [5])
    after_lips = last()
    await s.close()
    report({'after_silent': after_silent, 'after_lips': after_lips})

asyncio.run(run())
"""
    )
    assert report["after_silent"] == [False, True]
    assert report["after_lips"] == [False, False]


SILENT_WINDOW_RUN = """
from trendcoffee.voice_gate import PHRASE_GAP_PACKETS

async def run():
    faces = Faces(asd=0.9)
    s, outs, decisions = session(faces)
    await s.start()
    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)

    async def push(values, asds=None):
        for i, v in enumerate(values):
            if asds is not None:
                faces.asd = asds[i]
            s.push_audio(packet(v))
            await until(lambda: s._inbox.empty() and not s._embedding)
            await asyncio.sleep(0.02)

    await push([5] * 19)  # enrols over moving lips
    await until(lambda: s.gate.voiceprint_ready)
    await push([0] * (PHRASE_GAP_PACKETS + 1), [0.9] * (PHRASE_GAP_PACKETS + 1))  # phrase ends
    await push([5] * len(PHRASE), PHRASE)
    await push([0] * PHRASE_GAP_PACKETS, [0.9] * PHRASE_GAP_PACKETS)
    await push([5], [0.9])  # the next run reads the phrase's last score
    await s.close()
    report({'silent': seen[-1].voice_silent_face, 'fresh': seen[-1].voice_fresh})

asyncio.run(run())
"""


def test_one_packet_of_moving_lips_in_the_window_is_not_a_silent_face():
    # Re-review (2026-12-05): with any() instead of all(), one ASD dip would mark a companion
    # over the guest's moving lips as heard over a silent face and reopen the leak.
    phrase = [0.1] * 17
    phrase[10] = 0.9  # inside the last embedding's window (packets 4-16)
    report = _run(f"PHRASE = {phrase!r}\n" + SILENT_WINDOW_RUN)
    assert report == {"silent": False, "fresh": False}


def test_a_packet_without_asd_in_the_window_is_not_a_silent_face():
    phrase = [0.1] * 17
    phrase[10] = None  # the guest's face was not scored: no evidence that it was silent
    report = _run(f"PHRASE = {phrase!r}\n" + SILENT_WINDOW_RUN)
    assert report == {"silent": False, "fresh": False}


LIPS_WINDOW_RUN = """
from trendcoffee.voice_gate import PHRASE_GAP_PACKETS

async def run():
    faces = Faces(asd=0.9)
    s, outs, decisions = session(faces)
    await s.start()
    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)

    async def push(values, asds):
        for v, a in zip(values, asds):
            faces.asd = a
            s.push_audio(packet(v))
            await until(lambda: s._inbox.empty() and not s._embedding)
            await asyncio.sleep(0.02)

    await push([5] * 19, [0.9] * 19)  # enrols over moving lips
    await until(lambda: s.gate.voiceprint_ready)
    await push([0] * (PHRASE_GAP_PACKETS + 1), [0.9] * (PHRASE_GAP_PACKETS + 1))  # phrase ends
    await push([5] * len(PHRASE), PHRASE)
    await push([0] * PHRASE_GAP_PACKETS, [0.9] * PHRASE_GAP_PACKETS)
    await push([5], [0.9])  # the next run reads the phrase's last score
    await s.close()
    report({'lips': seen[-1].voice_lips,
            'logged': [d['voice_lips'] for d in decisions if d.get('voice_lips') is not None]})

asyncio.run(run())
"""


def test_the_voice_scores_share_over_moving_lips_is_signalled_and_logged():
    # 2026-12-07: the share of the score's window heard over moving lips (ASD > asd_reject) tells a
    # reject of the sound before the guest's words from one of the guest's (`Signals.voice_lips`).
    phrase = [0.1] * 17
    for i in (6, 9, 12):  # three of the last window's 13 packets show moving lips
        phrase[i] = 0.9
    some = _run(f"PHRASE = {phrase!r}\n" + LIPS_WINDOW_RUN)
    assert some["lips"] == pytest.approx(3 / 13)
    assert some["logged"]  # the decision records carry it
    assert _run("PHRASE = [0.9] * 17\n" + LIPS_WINDOW_RUN)["lips"] == pytest.approx(1.0)
    assert _run("PHRASE = [0.1] * 17\n" + LIPS_WINDOW_RUN)["lips"] == pytest.approx(0.0)


def test_a_new_silent_phrase_does_not_inherit_the_previous_phrases_lips():
    # The window's ASDs are cleared with its audio at a phrase's end: the first score of a silent
    # phrase (12 packets) right after a phrase over moving lips is a silent-face score.
    report = _run("PHRASE = [0.1] * 12\n" + SILENT_WINDOW_RUN)
    assert report == {"silent": True, "fresh": False}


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
    # A low score blocks; only the first packet enrols, read before lip sync counted as running in
    # the session (`_lip_sync_seen`): no voiceprint.
    assert report["low"][0] is False and report["low"][1] <= 0.08
    assert report["good"][0] is True


def test_only_a_window_of_mostly_pause_marks_a_short_phrase_for_enrolment():
    # Review of D (2026-12-05): a missing lip-sync score enrols only when Vision's fresh window
    # was mostly pause; a stale result (older than SYNC_FRESH_S) keeps blocking enrolment.
    report = _run(
        """
async def run():
    out = {}
    for name, age in (('fresh_pause', 0.0), ('stale', 2.0)):
        s, outs, decisions = session()
        s.faces.lip_sync = lambda track, *, stream_id, now, age=age: (s._last_t + 0.08 - age, 1.0)
        seen, step = [], s.gate.step
        s.gate.step = lambda signals: seen.append(signals) or step(signals)
        await s.start()
        for p in [packet(0)] * 3 + [packet(5)]:  # pauses, then a word: a window of mostly pause
            s.push_audio(p)
        await until(lambda: len(seen) >= 4)
        out[name] = [seen[3].guest_sync, seen[3].sync_short_phrase]
        await s.close()
    report(out)

asyncio.run(run())
"""
    )
    assert report["fresh_pause"] == [None, True]
    assert report["stale"] == [None, False]


def test_a_voice_score_says_from_which_packet_its_window_heard():
    # Second re-review M1 (2026-12-05): a match vouches only for the unscored packets its window
    # heard; the window is the phrase's newest second of speech when the embedding started.
    report = _run(
        """
async def run():
    s, outs, decisions = session()
    await s.start()
    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)
    for i in range(17):
        s.push_audio(packet(5))
        await until(lambda: s._inbox.empty() and not s._embedding)
        await asyncio.sleep(0.02)
    await until(lambda: len(decisions) >= 17)
    t = [x.t for x in seen]
    report({
        'none_before': [x.voice_from for x in seen[:12]],
        'first': seen[12].voice_from == t[0],
        'later': seen[16].voice_from == t[3],
        'logged': [d.get('voice_from') for d in decisions][16] == round(t[3], 3),
    })
    await s.close()

asyncio.run(run())
"""
    )
    assert report["none_before"] == [None] * 12
    assert report["first"] and report["later"] and report["logged"]


def test_a_failed_missing_or_unheard_lip_sync_read_is_no_short_phrase():
    # Re-review of D (2026-12-05): only a fresh window of mostly pause marks a short phrase. A read
    # that fails, a Vision with no result, and a fresh window over audio the session never heard
    # (it ends before the first packet) keep blocking enrolment.
    report = _run(
        """
def failing(track, *, stream_id, now):
    raise RuntimeError('vision gone')

async def run():
    out = {}
    for name, read in (
        ('failed', failing),
        ('none', lambda track, *, stream_id, now: None),
        ('unheard', lambda track, *, stream_id, now: (999.9, 1.0)),
    ):
        s, outs, decisions = session()
        s.faces.lip_sync = read
        seen, step = [], s.gate.step
        s.gate.step = lambda signals: seen.append(signals) or step(signals)
        await s.start()
        s.push_audio(packet(5))
        await until(lambda: len(seen) >= 1)
        out[name] = [seen[0].guest_sync, seen[0].sync_short_phrase]
        await s.close()
    report(out)

asyncio.run(run())
"""
    )
    assert report == {"failed": [None, False], "none": [None, False], "unheard": [None, False]}


def test_the_decision_log_says_when_a_packet_had_no_lip_sync_score_for_a_short_phrase():
    report = _run(
        """
async def run():
    s, outs, decisions = session()
    s.faces.lip_sync = lambda track, *, stream_id, now: (s._last_t + 0.08, 1.0)
    await s.start()
    for p in [packet(0)] * 3 + [packet(5)] + [packet(0)] * 8:  # a word inside mostly pause
        s.push_audio(p)
    await until(lambda: len(decisions) >= 12)
    report([d.get('sync_short_phrase') for d in decisions[:4]])
    await s.close()

asyncio.run(run())
"""
    )
    assert report[-1] is True
    assert set(report) <= {True, False}


# AV-MossFormer2: the guest's lips pick their words out of an overlap (2026-12-04) ----------------

AV_FAKES = """
import time as _time
from types import SimpleNamespace
from audio.domain.lips import LipCrops

EPOCH = 1.79e9  # the fake bridge clock: the wall clock's magnitude, far from time.monotonic()


class AvSeparator:
    context_s = 2.28
    lookahead_packets = 3
    fps = 25
    window_samples = 48000

    def __init__(self):
        self.calls = []

    def separate(self, mix, lips, enroll, skip, n):
        self.calls.append({
            'off_loop': threading.current_thread() is not LOOP_THREAD,
            'mix': mix.copy(), 'lips': lips.copy(), 'skip': skip, 'n': n,
            'enroll': None if enroll is None else enroll.copy(),
        })
        return mix[skip:skip + n] * 0.5


def av_session(faces=None, *, skew=0.0, av=True, crops=True, av_after_enrol=False):
    '''A session with the lip-conditioned separator; time.time() is the bridge clock - skew.'''
    outs, decisions = [], []

    async def on_pcm(pcm, accepted, reason):
        outs.append((pcm, accepted, reason))

    bridge = Bridge()
    bridge.clock = EPOCH
    bridge.crops_received = 0
    s = GateSession(
        owner=7, bridge=bridge, faces=faces or Faces(), vad=Vad(), embedder=Embedder(),
        separator=Separator(), on_pcm=on_pcm,
        on_decision=decisions.append, log_dir=None,
        av_separator=AvSeparator() if av else None, crops=LipCrops() if crops else None,
        min_speech_dbfs=None, av_after_enrol=av_after_enrol,
    )
    module.time = SimpleNamespace(
        time=lambda: bridge.clock - skew, monotonic=_time.monotonic, strftime=_time.strftime
    )
    return s, outs, decisions


def add_crops(s, t0, t1, track=7):
    '''One crop per 40 ms bin of [t0, t1), 5 ms after its centre, filled with its bin number.'''
    k = round((t0 - EPOCH) * 25)
    while EPOCH + k / 25 < t1 - 1e-6:
        crop = np.full((112, 112), k % 256, np.uint8)
        s.crops.add(track, EPOCH + (k + 0.5) / 25 + 0.005, crop)
        k += 1


def feed(s, pcm, crops=True):
    '''One microphone packet, with the guest's crops of its 80 ms when `crops`.'''
    if crops:
        add_crops(s, s.bridge.clock, s.bridge.clock + 0.08)
        s.bridge.crops_received += 2
    s.push_audio(pcm)


async def settle(s):
    '''Every packet pushed so far has been stepped.'''
    await until(lambda: s._inbox.empty() and s._last_t >= s.bridge.clock - 0.081)


def at(decisions, first, count):
    '''The decision records of `count` packets from the session's packet number `first`.'''
    t0, t1 = EPOCH + first * 0.08 - 0.01, EPOCH + (first + count) * 0.08 - 0.01
    return sorted((d for d in decisions if t0 <= d['t'] < t1), key=lambda d: d['t'])
"""


def test_av_request_uses_context_stretch_and_lookahead_with_matching_crops():
    # Before the TSE enrolment the lip-conditioned separator sees 3 s: 1.56 s before the 0.96 s
    # stretch and the 0.48 s after it, with the 75 crops of the same 3 s, never the enrolment
    # (none exists yet). Each stretch packet's ASD is re-read once the answer is back (R12).
    report, stderr = _run_with_stderr(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    s, outs, decisions = av_session(faces)
    await s.start()
    before = 30  # 38 packets (3.04 s) would make the TSE enrolment
    pushed = [packet(i + 1) for i in range(before)] + [packet(0)]  # then a pause
    for p in pushed:
        feed(s, p)
    await settle(s)
    tse_ready = s.gate.tse_ready
    faces.others_mouth = 0.8  # a companion talks over the guest
    stretch = [packet(1000 + 2 * i) for i in range(6)]
    after = [packet(3000 + 2 * i) for i in range(3)]  # the look-ahead
    for p in stretch + after:
        feed(s, p)
    pushed += stretch + after
    first = before + 1
    await until(lambda: len(at(decisions, first, 6)) == 6)
    await s.close()
    [call] = s.av_separator.calls
    heard = np.frombuffer(b''.join(pushed), dtype='<i2')[-48000:]
    records = at(decisions, first, 6)
    from trendcoffee.gate_fade import fade_in  # the stretch fades in where the gate opens (5 ms)
    half = np.frombuffer(b''.join(stretch), dtype='<i2') // 2
    expected = np.frombuffer(fade_in(half[:1280].tobytes()) + half[1280:].tobytes(), dtype='<i2')
    report({
        'tse_ready': tse_ready,
        'voiceprint_calls': len(s.separator.calls),
        'off_loop': call['off_loop'],
        'mix_len': len(call['mix']),
        'mix_matches': bool(np.allclose(call['mix'] * 32768, heard)),
        'skip': call['skip'],
        'n': call['n'],
        'lips_shape': list(call['lips'].shape),
        'lips_dtype': call['lips'].dtype.name,
        'lips_bins': call['lips'][:, 0, 0].tolist(),
        'expected_bins': [(2 * len(pushed) - 75 + k) % 256 for k in range(75)],
        'enroll': None if call['enroll'] is None else len(call['enroll']),
        'reasons': [d['reason'] for d in records],
        'kinds': [d['tse_kind'] for d in records],
        'av_off': [d['av_off'] for d in records],
        'av_skip': [d['av_skip'] for d in records],
        'call_av_skip': [c['av_skip'] for c in s.tse_calls],
        'lips': [d['lips'] for d in records],
        'separated_audio': bool(np.array_equal(
            np.frombuffer(b''.join(p for p, _, r in outs if r == 'separated'), dtype='<i2'),
            expected)),
        'rereads': [[track, round(t0 - EPOCH, 3), round(t1 - t0, 3), stream]
                    for track, t0, t1, stream in faces.rereads],
        'first': first,
    })

asyncio.run(run())
"""
    )
    assert report["tse_ready"] is False
    assert report["voiceprint_calls"] == 0
    assert report["off_loop"] is True
    assert report["mix_len"] == 48000 and report["mix_matches"] is True
    assert report["skip"] == 36480 and report["n"] == 7680
    assert report["lips_shape"] == [75, 112, 112] and report["lips_dtype"] == "uint8"
    assert report["lips_bins"] == report["expected_bins"]  # the crops of the same 3 s
    assert report["enroll"] is None
    assert report["reasons"] == ["separated"] * 6
    assert report["kinds"] == ["av"] * 6
    assert report["av_off"] == [None] * 6
    assert report["av_skip"] == [None] * 6 and report["call_av_skip"] == [None]
    assert report["lips"] == [True] * 6
    assert report["separated_audio"] is True
    first = report["first"]
    assert report["rereads"] == [[7, round(0.08 * (first + i), 3), 0.08, "s1"] for i in range(6)]
    [line] = [x for x in stderr.splitlines() if "AV-MossFormer2 this guest" in x]
    assert "calls 1 (ok 1)" in line and "crops" in line and "largest clock offset 0 ms" in line
    [line] = [x for x in stderr.splitlines() if "TSE calls this guest" in x]
    assert "kinds: ['av']" in line and "requests without a call: 0; AV skipped: {}" in line


def test_an_enrolled_stretch_with_lips_goes_to_av_with_the_enrolment():
    # Opt-in pick ③ (av_after_enrol=True): once the TSE enrolment exists AV-MossFormer2 still
    # serves a stretch over usable lips, with the look-ahead and the newest 3 s of the enrolment.
    report, stderr = _run_with_stderr(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    raw = [packet(i + 1) for i in range(38)] + [packet(0)]  # 38 packets: the TSE enrolment
    for p in raw:
        feed(s, p)
    await settle(s)
    tse_ready = s.gate.tse_ready
    faces.others_mouth = 0.8
    stretch = [packet(1000 + 2 * i) for i in range(6)]
    after = [packet(3000 + 2 * i) for i in range(3)]  # the look-ahead
    for p in stretch + after:
        feed(s, p)
    done = await until(lambda: len(at(decisions, 39, 6)) == 6)
    await s.close()
    [call] = s.av_separator.calls
    heard = np.frombuffer(b''.join(raw + stretch + after), dtype='<i2')[-48000:]
    enrolled = np.frombuffer(b''.join(raw[:38]), dtype='<i2')[-48000:]
    records = at(decisions, 39, 6)
    report({'tse_ready': tse_ready, 'done': done, 'voiceprint_calls': len(s.separator.calls),
            'mix_len': len(call['mix']),
            'mix_matches': bool(np.allclose(call['mix'] * 32768, heard)),
            'skip': call['skip'], 'n': call['n'],
            'enroll_len': None if call['enroll'] is None else len(call['enroll']),
            'enroll_matches': call['enroll'] is not None and bool(
                np.allclose(call['enroll'] * 32768, enrolled)),
            'reasons': [d['reason'] for d in records], 'kinds': [d['tse_kind'] for d in records],
            'lips': [d['lips'] for d in records], 'av_skip': [d['av_skip'] for d in records],
            'calls': [[c['kind'], c['av_skip']] for c in s.tse_calls]})

asyncio.run(run())
"""
    )
    assert report["tse_ready"] is True and report["done"] is True
    assert report["voiceprint_calls"] == 0
    assert report["mix_len"] == 48000 and report["mix_matches"] is True
    assert report["skip"] == 36480 and report["n"] == 7680
    assert report["enroll_len"] == 48000 and report["enroll_matches"] is True
    assert report["lips"] == [True] * 6
    assert report["reasons"] == ["separated"] * 6
    assert report["kinds"] == ["av"] * 6
    assert report["av_skip"] == [None] * 6
    assert report["calls"] == [["av", None]]
    [line] = [x for x in stderr.splitlines() if "TSE calls this guest" in x]
    assert "kinds: ['av']" in line and "AV skipped: {}" in line
    [line] = [x for x in stderr.splitlines() if "AV-MossFormer2 this guest" in x]
    assert "calls 1 (ok 1)" in line


def test_an_enrolment_completing_during_the_lookahead_sends_the_enrolment_to_av():
    # Opt-in pick ③ (av_after_enrol=True): the stretch closed before the TSE enrolment; the solo
    # words after it complete enrolment, so at the request AV-MossFormer2 serves with it.
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    raw = [packet(i + 1) for i in range(36)] + [packet(0)]  # 36 of the 38 enrolment packets
    for p in raw:
        feed(s, p)
    await settle(s)
    faces.others_mouth = 0.8
    stretch = [packet(1000 + 2 * i) for i in range(6)]
    for p in stretch:
        feed(s, p)
    await settle(s)
    at_close = s.gate.tse_ready
    faces.others_mouth = None  # the guest talks on alone: the look-ahead enrols
    for i in range(3):
        feed(s, packet(3000 + 2 * i))
    await until(lambda: len(at(decisions, 37, 6)) == 6)
    await settle(s)
    await s.close()
    call = s.av_separator.calls[0] if s.av_separator.calls else None
    records = at(decisions, 37, 6)
    report({'at_close': at_close, 'tse_ready': s.gate.tse_ready,
            'av_calls': len(s.av_separator.calls), 'voiceprint_calls': len(s.separator.calls),
            'enroll_len': None if call is None or call['enroll'] is None else len(call['enroll']),
            'reasons': [d['reason'] for d in records], 'kinds': [d['tse_kind'] for d in records],
            'av_skip': [d['av_skip'] for d in records]})

asyncio.run(run())
"""
    )
    assert report["at_close"] is False and report["tse_ready"] is True
    assert report["av_calls"] == 1 and report["voiceprint_calls"] == 0
    assert report["enroll_len"] == 48000
    assert report["reasons"] == ["separated"] * 6
    assert report["kinds"] == ["av"] * 6
    assert report["av_skip"] == [None] * 6


def test_a_failed_asd_re_read_answers_with_the_failure_path():
    # Final review I1: an AV answer whose ASD re-read cannot be made is discarded and the stretch
    # fails as before AV (the mix on high ASD, else silence), never checked on the packets' own
    # lag-0 scores (high here, which would have let the AV audio through).
    report = _run(
        AV_FAKES
        + """
class NoReread(Faces):
    def active_speaker_after(self, track, t0, t1, *, stream_id):
        raise RuntimeError('bridge reconnecting')


async def run():
    faces = NoReread()
    s, outs, decisions = av_session(faces)
    await s.start()
    for i in range(30):
        feed(s, packet(i + 1))
    feed(s, packet(0))
    await settle(s)
    faces.others_mouth = 0.8
    stretch = [packet(1000 + 2 * i) for i in range(6)]
    for p in stretch + [packet(3000 + 2 * i) for i in range(3)]:
        feed(s, p)
    await until(lambda: len(at(decisions, 31, 6)) == 6)
    await s.close()
    records = at(decisions, 31, 6)
    from trendcoffee.gate_fade import fade_in  # the stretch fades in where the gate opens (5 ms)
    mix = [fade_in(stretch[0]), *stretch[1:]]
    report({'av_calls': len(s.av_separator.calls), 'reasons': [d['reason'] for d in records],
            'own_asd': [d['guest_asd'] for d in records],
            'raw_mix': [p for p, _, r in outs if r == 'kept_mix_tse_failed'] == mix,
            'calls': [[c['kind'], c['ok'], c['error']] for c in s.tse_calls]})

asyncio.run(run())
"""
    )
    assert report["av_calls"] == 1
    assert report["own_asd"] == [0.9] * 6
    assert report["reasons"] == ["kept_mix_tse_failed"] * 6
    assert report["raw_mix"] is True
    assert report["calls"] == [["av", False, "asd_reread"]]


def test_av_audio_before_the_enrolment_leaves_as_silence_where_the_re_read_asd_is_low():
    # Rulings R10/R12: the AV model does not output silence for still lips. Before the enrolment
    # each packet is checked on its ASD re-read from a window ending after it (low here), not on
    # its own score at the time (high).
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    faces.reread = 0.1
    s, outs, decisions = av_session(faces)
    await s.start()
    for i in range(30):
        feed(s, packet(i + 1))
    feed(s, packet(0))
    await settle(s)
    faces.others_mouth = 0.8
    for i in range(9):
        feed(s, packet(1000 + 2 * i))
    await until(lambda: len(at(decisions, 31, 6)) == 6)
    await s.close()
    records = at(decisions, 31, 6)
    report({'calls': len(s.av_separator.calls), 'reasons': [d['reason'] for d in records],
            'own_asd': [d['guest_asd'] for d in records]})

asyncio.run(run())
"""
    )
    assert report["calls"] == 1
    assert report["own_asd"] == [0.9] * 6
    assert report["reasons"] == ["silenced_overlap"] * 6


def test_a_session_start_pads_the_av_window_with_zero_audio_and_the_first_crop():
    # Ruling R7: the separator always gets the 3 s ending at the look-ahead's end. Before the
    # session's first sample the audio is zeros (the separator pads a short mix) and the lips
    # repeat the first crop; only the part with audio needs crops (none exist before it here).
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    s, outs, decisions = av_session(faces)
    await s.start()
    for i in range(12):
        feed(s, packet(i + 1))
    await settle(s)
    faces.others_mouth = 0.8
    for i in range(9):
        feed(s, packet(1000 + 2 * i))
    await until(lambda: len(at(decisions, 12, 6)) == 6)
    await s.close()
    [call] = s.av_separator.calls
    report({'mix_len': len(call['mix']), 'skip': call['skip'], 'n': call['n'],
            'lips_shape': list(call['lips'].shape), 'lips_bins': call['lips'][:, 0, 0].tolist(),
            'reasons': [d['reason'] for d in at(decisions, 12, 6)]})

asyncio.run(run())
"""
    )
    assert report["mix_len"] == 21 * 1280  # the session's audio so far: short of 3 s
    assert report["skip"] == 12 * 1280 and report["n"] == 6 * 1280
    assert report["lips_shape"] == [75, 112, 112]
    assert report["lips_bins"] == [0] * 33 + list(range(42))
    assert report["reasons"] == ["separated"] * 6


@pytest.mark.parametrize("enrolled", [False, True])
def test_head_turn_mid_stretch_falls_back(enrolled):
    # The guest turns away halfway through the stretch, so the crops cover too little of the 3 s
    # window (`av_skip` "coverage"). Before the TSE enrolment the stretch fails as before AV; once
    # enrolled (with opt-in pick ③) MossFormer2 and the voiceprint serve it as before AV.
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    before = 38 if sys.argv[1] == 'True' else 30
    raw = [packet(i + 1) for i in range(before)] + [packet(0)]
    for p in raw:
        feed(s, p)
    await settle(s)
    faces.others_mouth = 0.8
    stretch = [packet(1000 + 2 * i) for i in range(6)]
    for i, p in enumerate(stretch + [packet(3000 + 2 * i) for i in range(3)]):
        feed(s, p, crops=i < 3)
    first = before + 1
    await until(lambda: len(at(decisions, first, 6)) == 6)
    await settle(s)
    await s.close()
    call = s.separator.calls[0] if s.separator.calls else None
    heard = np.frombuffer(b''.join(raw + stretch), dtype='<i2')[-(24000 + 7680):]
    records = at(decisions, first, 6)
    report({
        'av_calls': len(s.av_separator.calls),
        'voiceprint_calls': len(s.separator.calls),
        'voiceprint_mix': None if call is None else len(call['mix']),
        'voiceprint_matches': None if call is None else bool(
            np.allclose(call['mix'] * 32768, heard)),
        'reasons': [d['reason'] for d in records],
        'kinds': [d['tse_kind'] for d in records],
        'lips': [d['lips'] for d in records],
        'av_skip': [d['av_skip'] for d in records],
        'calls': [[c['kind'], c['av_skip']] for c in s.tse_calls],
    })

asyncio.run(run())
""",
        enrolled,
    )
    assert report["av_calls"] == 0
    assert report["lips"] == [True] * 4 + [False] * 2  # gone within 0.16 s of the last crop
    if enrolled:
        assert report["voiceprint_calls"] == 1
        assert report["voiceprint_mix"] == 24000 + 7680
        assert report["voiceprint_matches"] is True
        assert report["reasons"] == ["separated"] * 6
        assert report["kinds"] == ["voiceprint"] * 6
        assert report["av_skip"] == ["coverage"] * 6
        assert report["calls"] == [["voiceprint", "coverage"]]
    else:
        # The stretch (the packets with lips) fails as before AV; after the turn, rule 6.
        assert report["voiceprint_calls"] == 0
        assert report["reasons"] == ["kept_mix_tse_failed"] * 4 + ["kept_mix_overlap"] * 2
        assert report["kinds"] == [None] * 6
        assert report["av_skip"][:4] == ["coverage"] * 4
        assert report["calls"] == [[None, "coverage"]]  # no call, but the request is counted


@pytest.mark.parametrize("skew", [0.2, -0.2])
def test_a_clock_offset_over_80_ms_turns_av_off_for_the_session(skew):
    # Ruling R5: offset = span.end - time.time() right after the bridge's offer (the bridge
    # anchors its sample clock on the wall clock); a running median over 25 packets beyond 80 ms
    # turns AV off for the session with one av-worker.log line, and MossFormer2 serves.
    report, stderr = _run_with_stderr(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    s, outs, decisions = av_session(faces, skew=float(sys.argv[1]))
    await s.start()
    seen = []
    for i in range(38):
        feed(s, packet(i + 1))
        seen.append(s.av_off)
    feed(s, packet(0))
    await settle(s)
    faces.others_mouth = 0.8
    for i in range(9):
        feed(s, packet(1000 + 2 * i))
    await until(lambda: len(at(decisions, 39, 6)) == 6)
    await s.close()
    records = at(decisions, 39, 6)
    report({'seen': seen, 'av_calls': len(s.av_separator.calls),
            'voiceprint_calls': len(s.separator.calls),
            'reasons': [d['reason'] for d in records], 'kinds': [d['tse_kind'] for d in records],
            'av_off': sorted({d['av_off'] for d in records}),
            'lips': sorted({d['lips'] for d in records})})

asyncio.run(run())
""",
        skew,
    )
    assert report["seen"] == [None] * 24 + ["clock"] * 14  # the 25th packet fills the median
    assert report["av_calls"] == 0 and report["voiceprint_calls"] == 1
    assert report["reasons"] == ["separated"] * 6
    assert report["kinds"] == ["voiceprint"] * 6
    assert report["av_off"] == ["clock"] and report["lips"] == [False]
    [line] = [x for x in stderr.splitlines() if "off for this guest" in x]
    assert f"{skew * 1000:+.0f} ms" in line


@pytest.mark.parametrize("skew", [0.0, 0.05, -0.05])
def test_the_clock_check_compares_the_bridge_clock_with_the_wall_clock(skew):
    # The fake bridge clock has the wall clock's magnitude, far from time.monotonic(): an offset
    # taken from the monotonic arrival time would turn AV off here.
    report, stderr = _run_with_stderr(
        AV_FAKES
        + """
async def run():
    s, outs, decisions = av_session(skew=float(sys.argv[1]))
    await s.start()
    for i in range(40):
        feed(s, packet(i + 1))
    await settle(s)
    await s.close()
    report({'av_off': s.av_off})

asyncio.run(run())
""",
        skew,
    )
    assert report["av_off"] is None
    assert not [x for x in stderr.splitlines() if "off for this guest" in x]
    [line] = [x for x in stderr.splitlines() if "AV-MossFormer2 this guest" in x]
    assert f"largest clock offset {abs(skew) * 1000:.0f} ms" in line


def test_lips_signal_needs_recent_crops():
    # Signals.lips: AV can serve (loaded, crops, clocks in step) and crops cover 90 % of the newest
    # LIPS_RECENT_S; when the crops stop it turns false within that second (here 0.16 s).
    report = _run(
        AV_FAKES
        + """
async def run():
    out = {}
    for name, kwargs in (('av', {}), ('not_loaded', {'av': False}),
                         ('no_crops', {'crops': False})):
        s, outs, decisions = av_session(**kwargs)
        await s.start()
        crops = s.crops is not None
        if crops:
            add_crops(s, EPOCH - 1.0, EPOCH)  # Visual sends the guest's crops before the audio
        for i in range(10):
            feed(s, packet(i + 1), crops=crops)
        for i in range(14):
            feed(s, packet(100 + i), crops=False)  # the guest turned away: no crops
        feed(s, packet(0), crops=False)
        await until(lambda: len(at(decisions, 0, 24)) == 24)
        await s.close()
        records = at(decisions, 0, 24)
        out[name] = {'lips': [d['lips'] for d in records],
                     'av_off': sorted({str(d['av_off']) for d in records}),
                     'coverage': [d['crops_coverage'] for d in records[:2]]}
    report(out)

asyncio.run(run())
"""
    )
    assert report["av"]["lips"] == [True] * 11 + [False] * 13
    assert report["av"]["av_off"] == ["None"] and report["av"]["coverage"] == [1.0, 1.0]
    for why in ("not_loaded", "no_crops"):
        assert report[why]["lips"] == [False] * 24
        assert report[why]["av_off"] == [why] and report[why]["coverage"] == [None, None]


@pytest.mark.parametrize("why", ["not_loaded", "no_crops"])
def test_decision_log_names_the_tse_kind_and_why_av_was_off(why):
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    why = sys.argv[1]
    s, outs, decisions = av_session(faces, av=why != 'not_loaded', crops=why != 'no_crops')
    await s.start()
    crops = s.crops is not None
    for i in range(38):
        feed(s, packet(i + 1), crops=crops)
    feed(s, packet(0), crops=crops)
    await settle(s)
    faces.others_mouth = 0.8
    for i in range(6):
        feed(s, packet(1000 + 2 * i), crops=crops)
    await until(lambda: len(at(decisions, 39, 6)) == 6)
    await s.close()
    keys = ('reason', 'tse_kind', 'lips', 'av_off', 'av_skip')
    report({'records': [{k: d.get(k, 'missing') for k in keys} for d in at(decisions, 0, 45)],
            'av_calls': 0 if s.av_separator is None else len(s.av_separator.calls)})

asyncio.run(run())
""",
        why,
    )
    records = report["records"]
    assert records and all(r["av_off"] == why and r["lips"] is False for r in records)
    separated = [r for r in records if r["reason"] == "separated"]
    assert len(separated) == 6 and {r["tse_kind"] for r in separated} == {"voiceprint"}
    # Once enrolled MossFormer2 serves what AV cannot; `av_skip` names why (AV is off here).
    assert {r["av_skip"] for r in separated} == {"av_off"}
    assert {r["tse_kind"] for r in records if r["reason"] != "separated"} == {None}
    assert report["av_calls"] == 0


def test_av_serves_a_request_with_lookahead_and_mossformer2_the_rest_once_enrolled():
    # Ruling R13 + opt-in pick ③ (av_after_enrol=True): AV serves a request carrying look-ahead,
    # and MossFormer2 one AV cannot serve, without the look-ahead.
    report, stderr = _run_with_stderr(
        AV_FAKES
        + """
async def run():
    faces = Faces(asd=0.1)  # a still face: nothing enrols, nothing opens a stretch
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    for i in range(38):
        feed(s, packet(i + 1))
    for i in range(18):
        feed(s, packet(500 + i))
    await settle(s)
    before = s.gate.tse_ready
    history = list(s._history)
    s._request_tse(module.TseRequest(901, tuple(history[-6:]), 0))
    s._request_tse(module.TseRequest(902, tuple(history[-9:-3]), 3))
    await until(lambda: len(s.tse_calls) >= 2)
    s._request_tse(module.TseRequest(903, tuple(packet(7) for _ in range(6)), 3))  # not heard
    s.av_off = 'clock'
    s._request_tse(module.TseRequest(904, tuple(history[-9:-3]), 3))
    s.av_off = None
    s.gate.set_enrolment(True, True)  # the enrolment completed after the stretch's close
    s._enrolled = list(history[:38])
    s._request_tse(module.TseRequest(905, tuple(history[-9:-3]), 3))
    s._request_tse(module.TseRequest(906, tuple(history[-9:-3]), 0))
    await until(lambda: len(s.tse_calls) >= 6)
    await s.close()
    report({'before': before, 'kinds': [c['kind'] for c in s.tse_calls],
            'av_skip': [c['av_skip'] for c in s.tse_calls],
            'av': [[c['skip'], c['n'], len(c['mix']),
                    None if c['enroll'] is None else len(c['enroll'])]
                   for c in s.av_separator.calls],
            'voiceprint': [len(c['mix']) for c in s.separator.calls],
            'voiceprint_matches': bool(np.allclose(
                s.separator.calls[0]['mix'] * 32768,
                np.frombuffer(b''.join(history[:-3]), dtype='<i2')[-(24000 + 7680):]))})

asyncio.run(run())
"""
    )
    assert report["before"] is False
    assert report["kinds"] == [None, "av", None, None, "av", "voiceprint"]
    assert report["av_skip"] == [
        "no_lookahead",
        None,
        "input_error",
        "av_off",
        None,
        "no_lookahead",
    ]
    assert report["av"] == [[36480, 7680, 48000, None], [36480, 7680, 48000, 48000]]
    assert report["voiceprint"] == [24000 + 7680] and report["voiceprint_matches"] is True
    [line] = [x for x in stderr.splitlines() if "TSE calls this guest" in x]
    assert "TSE calls this guest: 3 (ok 3, failed 0); kinds: ['av', 'av', 'voiceprint']" in line
    assert "requests without a call: 3" in line
    assert "AV skipped: {'av_off': 1, 'input_error': 1, 'no_lookahead': 2}" in line


def test_an_enrolled_request_whose_av_input_fails_goes_to_mossformer2():
    # Opt-in pick ③ keeps the voiceprint path as the floor once enrolled: an error while building
    # AV's input (here the crop lookup) sends the request to MossFormer2, not to the failure path.
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces(asd=0.1)  # a still face: nothing opens a stretch
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    for i in range(38):
        feed(s, packet(i + 1))
    for i in range(18):
        feed(s, packet(500 + i))
    await settle(s)
    history = list(s._history)
    s.gate.set_enrolment(True, True)
    s._enrolled = list(history[:38])

    def broken(*args, **kwargs):
        raise RuntimeError('crop store gone')

    s.crops.window = broken
    s._request_tse(module.TseRequest(907, tuple(history[-9:-3]), 3))
    await until(lambda: len(s.tse_calls) >= 1)
    await s.close()
    report({'calls': [[c['kind'], c['ok'], c['av_skip']] for c in s.tse_calls],
            'av_calls': len(s.av_separator.calls), 'voiceprint_calls': len(s.separator.calls)})

asyncio.run(run())
"""
    )
    assert report["calls"] == [["voiceprint", True, "input_error"]]
    assert report["av_calls"] == 0 and report["voiceprint_calls"] == 1


def test_av_answers_silenced_by_the_voice_check_are_counted():
    # Opt-in pick ③: the separator returns zeros when its 2 s voice check rejects the enrolled
    # guest; the call records and the AV line count them.
    report, stderr = _run_with_stderr(
        AV_FAKES
        + """
async def run():
    faces = Faces(asd=0.1)  # a still face: nothing opens a stretch
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    for i in range(38):
        feed(s, packet(i + 1))
    for i in range(18):
        feed(s, packet(500 + i))
    await settle(s)
    history = list(s._history)
    s._request_tse(module.TseRequest(908, tuple(history[-9:-3]), 3))  # before the enrolment
    await until(lambda: len(s.tse_calls) >= 1)
    s.gate.set_enrolment(True, True)
    s._enrolled = list(history[:38])
    s._request_tse(module.TseRequest(909, tuple(history[-9:-3]), 3))  # kept
    await until(lambda: len(s.tse_calls) >= 2)
    s.av_separator.separate = lambda mix, lips, enroll, skip, n: np.zeros(n, np.float32)
    s._request_tse(module.TseRequest(910, tuple(history[-9:-3]), 3))  # rejected
    await until(lambda: len(s.tse_calls) >= 3)
    await s.close()
    report({'rejects': [c.get('voice_reject', 'missing') for c in s.tse_calls]})

asyncio.run(run())
"""
    )
    assert report["rejects"] == [False, False, True]
    [line] = [x for x in stderr.splitlines() if "AV-MossFormer2 this guest" in x]
    assert "calls 3 (ok 3)" in line and "with the enrolment 2 (voice check silenced 1)" in line


def test_the_core_hears_whether_av_voice_checked_its_answer():
    # Opt-in pick ③: only an AV answer separated with the enrolment was voice-checked by the
    # separator (the core then skips the mix's own voice score).
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces(asd=0.1)  # a still face: nothing opens a stretch
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    for i in range(38):
        feed(s, packet(i + 1))
    for i in range(18):
        feed(s, packet(500 + i))
    await settle(s)
    seen = []
    deliver = s.gate.separated

    def separated(request_id, pcm, kind='voiceprint', asd=None, voice_checked=False):
        seen.append([request_id, kind, voice_checked])
        return deliver(request_id, pcm, kind, asd, voice_checked)

    s.gate.separated = separated
    history = list(s._history)
    s._request_tse(module.TseRequest(911, tuple(history[-9:-3]), 3))  # before the enrolment
    await until(lambda: len(seen) >= 1)
    s.gate.set_enrolment(True, True)
    s._enrolled = list(history[:38])
    s._request_tse(module.TseRequest(912, tuple(history[-9:-3]), 3))  # AV with the enrolment
    await until(lambda: len(seen) >= 2)
    s._request_tse(module.TseRequest(913, tuple(history[-9:-3]), 0))  # MossFormer2
    await until(lambda: len(seen) >= 3)
    await s.close()
    report({'seen': seen})

asyncio.run(run())
"""
    )
    assert report["seen"] == [[911, "av", False], [912, "av", True], [913, "voiceprint", False]]


def test_a_voice_check_rejection_stays_silence_when_the_asd_re_read_fails():
    # An enrolled AV answer of zeros is the separator saying "not the guest": it needs no ASD
    # re-read (the core's check can only silence), so a failing re-read cannot turn it into the
    # failure path, which would let the unseparated mix out on high ASD.
    report = _run(
        AV_FAKES
        + """
class NoReread(Faces):
    def __init__(self):
        super().__init__()
        self.tries = 0

    def active_speaker_after(self, track, t0, t1, *, stream_id):
        self.tries += 1
        raise RuntimeError('bridge reconnecting')


async def run():
    faces = NoReread()
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    raw = [packet(i + 1) for i in range(38)] + [packet(0)]  # the TSE enrolment
    for p in raw:
        feed(s, p)
    await settle(s)
    s.av_separator.separate = lambda mix, lips, enroll, skip, n: np.zeros(n, np.float32)
    faces.others_mouth = 0.8
    stretch = [packet(1000 + 2 * i) for i in range(6)]
    for p in stretch + [packet(3000 + 2 * i) for i in range(3)]:
        feed(s, p)
    await until(lambda: len(at(decisions, 39, 6)) == 6)
    await s.close()
    records = at(decisions, 39, 6)
    report({'reasons': [d['reason'] for d in records], 'tries': faces.tries,
            'mix_out': any(p in stretch for p, _, r in outs),
            'calls': [[c['kind'], c['ok'], c['error'], c['voice_reject']] for c in s.tse_calls]})

asyncio.run(run())
"""
    )
    assert report["tries"] == 0
    assert report["mix_out"] is False
    assert "kept_mix_tse_failed" not in report["reasons"]
    assert report["calls"] == [["av", True, None, True]]


def test_a_failed_av_call_after_the_enrolment_takes_the_failure_path_without_mossformer2():
    # Opt-in pick ③: no second call after a failed AV call (the core gives up at 18 waiting
    # packets); the stretch fails as any failed separation does (the mix on high ASD, else silence).
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    s, outs, decisions = av_session(faces, av_after_enrol=True)
    await s.start()
    raw = [packet(i + 1) for i in range(38)] + [packet(0)]  # the TSE enrolment
    for p in raw:
        feed(s, p)
    await settle(s)

    def broken(mix, lips, enroll, skip, n):
        raise ValueError('non-finite separation')

    s.av_separator.separate = broken
    faces.others_mouth = 0.8
    stretch = [packet(1000 + 2 * i) for i in range(6)]
    for p in stretch + [packet(3000 + 2 * i) for i in range(3)]:
        feed(s, p)
    await until(lambda: len(at(decisions, 39, 6)) == 6)
    await s.close()
    records = at(decisions, 39, 6)
    report({'reasons': sorted({d['reason'] for d in records}),
            'voiceprint_calls': len(s.separator.calls),
            'calls': [[c['kind'], c['ok'], c['error']] for c in s.tse_calls]})

asyncio.run(run())
"""
    )
    assert report["voiceprint_calls"] == 0
    assert report["calls"] == [["av", False, "ValueError"]]
    assert report["reasons"] == ["kept_mix_tse_failed"]


def test_close_clears_the_crops():
    report = _run(
        AV_FAKES
        + """
async def run():
    s, outs, decisions = av_session()
    await s.start()
    for i in range(5):
        feed(s, packet(i + 1))
    await settle(s)
    held = s.crops.coverage(EPOCH, EPOCH + 0.4)
    await s.close()
    report({'held': held, 'after_close': s.crops.coverage(EPOCH, EPOCH + 0.4)})

asyncio.run(run())
"""
    )
    assert report == {"held": 1.0, "after_close": 0.0}


def test_owner_change_sets_the_crop_track():
    # A new guest track: the previous guest's crops are dropped and no longer taken.
    report = _run(
        AV_FAKES
        + """
async def run():
    s, outs, decisions = av_session()
    await s.start()
    for i in range(5):
        feed(s, packet(i + 1))
    await settle(s)
    held = s.crops.coverage(EPOCH, EPOCH + 0.4)
    s.set_owner(9)
    dropped = s.crops.coverage(EPOCH, EPOCH + 0.4)
    add_crops(s, EPOCH + 1.0, EPOCH + 1.08, track=7)  # the previous guest
    add_crops(s, EPOCH + 2.0, EPOCH + 2.08, track=9)  # the new one
    result = {'held': held, 'dropped': dropped,
              'previous': s.crops.coverage(EPOCH + 1.0, EPOCH + 1.08),
              'new': s.crops.coverage(EPOCH + 2.0, EPOCH + 2.08)}
    await s.close()
    report(result)

asyncio.run(run())
"""
    )
    assert report == {"held": 1.0, "dropped": 0.0, "previous": 0.0, "new": 1.0}


def test_vad_hangover_silence_is_excluded_from_the_voice_score_window():
    # Silero hangover keeps speech=True for 3 quiet packets (vad < 0.5, rms < -50 dBFS) after a
    # phrase while ASD lingers high; keeping them out of the 1 s TitaNet window stops silence
    # from dragging guest_voice down and inflating voice_lips.
    report = _run(
        """
class HangoverVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 1:  # silent hangover packet (-84 dBFS): speech=True with low vad
            self.last_probability = 0.05
            return True
        if v == 0:
            self.last_probability = 0.0
            return False
        self.last_probability = 0.9
        return True


class RecordingEmbedder(Embedder):
    def __init__(self):
        self.samples = []

    def embed(self, pcm):
        arr = np.asarray(pcm, dtype=np.int16)
        self.samples.append(sorted(set(arr.tolist())))
        return super().embed(pcm)


async def run():
    emb = RecordingEmbedder()
    s, outs, decisions = session(Faces(asd=0.9))
    s.vad = HangoverVad()
    s.embedder = emb
    await s.start()
    # 10 speech packets + 4 hangover packets (value 1) + 2 speech packets:
    # if hangover entered _window, speech_packets would reach 12 during hangover and embed value 1.
    for v in [3000] * 10 + [1] * 4 + [3000] * 2:
        s.push_audio(packet(v))
    await until(lambda: len(emb.samples) >= 1)
    await asyncio.sleep(0.05)
    await s.close()
    report({'embedded_values': emb.samples})

asyncio.run(run())
"""
    )
    assert report["embedded_values"]
    assert all(1 not in vals for vals in report["embedded_values"])


def test_an_open_turn_keeps_audible_syllables_that_silero_scores_below_threshold():
    # Split role: once the turn is open, an audible syllable (rms >= -38 dBFS, vad >= 0.15) with
    # moving lips (guest_asd > 0.3) passes as kept_confirmed instead of being cut by Silero 0.5,
    # while true room silence (rms < -44 dBFS) still returns clean silence for ChatGPT server_vad.
    report = _run(
        """
class FastSyllableVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 4000:  # ~-18 dBFS syllable scored 0.25 by Silero
            self.last_probability = 0.25
            return False
        if v == 0:
            self.last_probability = 0.02
            return False
        self.last_probability = 0.9
        return True


async def run():
    s, outs, decisions = session(Faces(asd=0.9))
    s.vad = FastSyllableVad()
    await s.start()
    # 3 strong speech packets open the turn, then 3 fast syllables Silero missed, then 5 silence.
    for v in [3000, 3000, 3000, 4000, 4000, 4000, 0, 0, 0, 0, 0]:
        s.push_audio(packet(v))
    await until(lambda: len(decisions) >= 6 and s.gate.turn_open is False)
    await asyncio.sleep(0.05)
    await s.close()
    report({
        'reasons': [r for _, _, r in outs],
        'turn_open_end': s.gate.turn_open,
        'syllables_out': [(a, r) for p, a, r in outs if int(np.frombuffer(p, dtype='<i2')[-1]) == 4000],
    })

asyncio.run(run())
"""
    )
    assert report["syllables_out"] == [[True, "kept_confirmed"]] * 3
    assert report["turn_open_end"] is False


def test_barge_in_keeps_low_vad_onset_when_camera_and_level_confirm_speech():
    # Live 14:00:26 ("Eh") and 14:01:38 ("Oh"): double-talk AEC/DFN3 attenuated the first 1-4
    # barge-in packets (rms >= -38 dBFS, Silero vad = 0.04..0.31 < 0.5) while Light-ASD was >= 0.70;
    # keep them as `kept_barge_in`, while still rejecting low-ASD echo or companion speech.
    report = _run(
        """
class AttenuatedBargeInVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 2500:  # ~-22 dBFS attenuated barge-in onset (Silero 0.06)
            self.last_probability = 0.06
            return False
        if v == 2600:  # ~-22 dBFS impulse/noise (Silero 0.002 < lead_vad)
            self.last_probability = 0.002
            return False
        if v == 0:
            self.last_probability = 0.02
            return False
        self.last_probability = 0.85
        return True


async def run():
    # Echo (low ASD) and non-speech impulse without a following barge-in stay silent.
    faces_neg = Faces(asd=0.1)
    sn, outsn, _ = session(faces=faces_neg)
    sn.vad = AttenuatedBargeInVad()
    sn.playback(True)
    await sn.start()
    sn.push_audio(packet(2500))  # low-ASD echo (-22 dBFS, vad=0.06)
    await asyncio.sleep(0.05)
    faces_neg.asd = 0.95
    sn.push_audio(packet(2600))  # high-ASD impulse (-22 dBFS, vad=0.002)
    sn.push_audio(packet(0))  # silence: neither enters a barge-in
    await until(lambda: len(outsn) >= 1 and sn._inbox.empty() and not sn._pending)
    await sn.close()

    # High-ASD attenuated barge-in onset passes immediately as kept_barge_in.
    faces = Faces(asd=0.95)
    s, outs, _ = session(faces=faces)
    s.vad = AttenuatedBargeInVad()
    s.playback(True)
    await s.start()
    s.push_audio(packet(2500))
    s.push_audio(packet(2500))
    s.push_audio(packet(3000))
    await until(lambda: len(outs) >= 3)
    await s.close()
    report({
        'neg_accepted': any(a for _, a, _ in outsn),
        'neg_dropped': sn.dropped,
        'outs': [(a, r) for _, a, r in outs[:3]],
    })

asyncio.run(run())
"""
    )
    assert report["neg_accepted"] is False
    assert report["neg_dropped"] == 0
    assert report["outs"] == [
        [True, "kept_barge_in"],
        [True, "kept_barge_in"],
        [True, "kept_barge_in"],
    ]


def test_playback_tail_expires_after_150ms():
    report = _run(
        """
from trendcoffee.gate_session import PLAYBACK_TAIL_S

async def run():
    s, _, _ = session(Faces(asd=0.9))
    s.playback(True)
    s.playback(False)
    during = s.playing
    await asyncio.sleep(0.18)
    after = s.playing
    report({'tail_s': PLAYBACK_TAIL_S, 'during': during, 'after': after})

asyncio.run(run())
"""
    )
    assert report["tail_s"] == 0.15
    assert report["during"] is True
    assert report["after"] is False


def test_silence_not_sent_to_pay_back_a_late_release_is_still_logged():
    # 2026-12-08: on-time silence the native input does not need (it still plays the late onset)
    # left no decision record, so a turn's silenced tail was invisible to the log and the replay.
    report = _run(
        """
async def run():
    faces = Faces(asd=0.5)
    s, outs, decisions = session(faces=faces)
    await s.start()
    for i in range(4):  # held, then released late on two confirmations
        if i == 2:
            faces.asd = 0.9
        s.push_audio(packet(1000 + i))
        await until(lambda: s._inbox.empty() and not s._pending)
    faces.visible = False  # the guest's face is gone: an unknown voice, silenced on time
    s.push_audio(packet(2000))
    await until(lambda: len(decisions) >= 5)
    await s.close()
    report({'outs': [(a, r) for _, a, r in outs],
            'decisions': [(d['reason'], d['accepted'], d['late'], d['dropped']) for d in decisions],
            'dropped': s.dropped})

asyncio.run(run())
"""
    )
    assert [r for _, r in report["outs"]] == ["kept_asd"] * 4  # the silenced packet is not sent
    assert report["decisions"][-1] == ["silenced_hidden_unknown", False, False, 1]
    assert report["dropped"] == 1


def test_quiet_and_hangover_packets_are_excluded_from_enrolment_and_zero_vad_from_scores():
    # Live 2026-12-09 (gate-101944-44, gate-191911-75): 25% of enrolled packets were Silero
    # hangover (vad < 0.5, including vad == 0.0) or RNNoise-muted silence (rms < -50 dBFS with
    # vad >= 0.5), pulling guest_voice down and causing AV voice-check to silence the guest.
    report = _run(
        """
class RealisticVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 1:  # zero-prob hangover silence (-90 dBFS)
            self.last_probability = 0.0
            return True
        if v == 2:  # low-prob hangover silence (-84 dBFS)
            self.last_probability = 0.12
            return True
        if v == 20:  # RNNoise-muted silence (-64 dBFS) while Silero LSTM still outputs 0.95
            self.last_probability = 0.95
            return True
        if v == 0:
            self.last_probability = 0.0
            return False
        self.last_probability = 0.95
        return True


class RecordingEmbedder(Embedder):
    def __init__(self):
        self.samples = []

    def embed(self, pcm):
        arr = np.asarray(pcm, dtype=np.int16)
        self.samples.append(sorted(set(arr.tolist())))
        return super().embed(pcm)


async def run():
    outs, decisions = [], []
    emb = RecordingEmbedder()

    async def on_pcm(pcm, accepted, reason):
        outs.append((pcm, accepted, reason))

    s = GateSession(
        owner=7,
        bridge=Bridge(),
        faces=Faces(asd=0.95),
        vad=RealisticVad(),
        embedder=emb,
        separator=Separator(),
        on_pcm=on_pcm,
        on_decision=decisions.append,
        log_dir=None,
    )
    await s.start()
    # 10 real speech packets + 10 quiet/hangover packets + 9 real speech packets = 19 audible (1.52 s).
    for v in [3000] * 10 + [1, 1, 2, 2, 20, 20, 20, 20, 1, 2] + [3000] * 9:
        s.push_audio(packet(v))
    await until(lambda: s.gate.voiceprint_ready and len(emb.samples) >= 2)
    await asyncio.sleep(0.05)
    enrolled_values = sorted(set(np.frombuffer(b''.join(s._enrolled), dtype='<i2').tolist()))
    enrolled_s = round(s.enrolled_s, 2)
    await s.close()
    report({
        'enrolled_values': enrolled_values,
        'enrolled_s': enrolled_s,
        'embedded_values': emb.samples,
    })

asyncio.run(run())
"""
    )
    assert report["enrolled_values"] == [3000]
    assert report["enrolled_s"] == 1.52
    assert all(set(vals) == {3000} for vals in report["embedded_values"])


def test_lip_synced_speaking_owner_contradicting_voiceprint_resets_enrolment():
    # Defense-in-depth for cross-lock: if a new speaking owner's lip-synced solo speech repeatedly
    # rejects the stored voiceprint, enrolment resets so the real speaker can enrol cleanly.
    report = _run(
        """
class TwoVoiceEmbedder(Embedder):
    def embed(self, pcm):
        arr = np.asarray(pcm, dtype=np.int16)
        self.calls.append((arr.dtype.name, len(arr)))
        if int(arr[-1]) >= 2000:
            return np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)  # orthogonal voice
        return np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)


async def run():
    faces = Faces(asd=0.95)
    s, outs, decisions = session(faces)
    s.embedder = TwoVoiceEmbedder()
    await s.start()
    faces.lip_sync = lambda track, *, stream_id, now: (s._last_t + 0.08, 3.5)
    # Enrol first speaker (value 500).
    for _ in range(20):
        s.push_audio(packet(500))
    await until(lambda: s.gate.voiceprint_ready)
    s.push_audio(packet(0))
    for _ in range(5):
        s.push_audio(packet(0))
    await until(lambda: s._inbox.empty())
    # Now second speaker (value 2500, orthogonal embedding) speaks solo with SyncNet 3.5.
    for _ in range(28):
        s.push_audio(packet(2500))
        await asyncio.sleep(0.005)
    await until(lambda: s.enrol_resets >= 1)
    resets = s.enrol_resets
    await s.close()
    report({'enrol_resets': resets})

asyncio.run(run())
"""
    )
    assert report["enrol_resets"] >= 1


def test_enrolled_stretch_routes_to_mossformer2_without_lookahead_by_default():
    # Step 4 (2026-12-09): once TSE enrolment exists, stretches go straight to MossFormer2
    # (voiceprint, lookahead=0, av_skip='enrolled') for lower latency; before enrolment AV serves.
    report = _run(
        AV_FAKES
        + """
async def run():
    faces = Faces()
    s, outs, decisions = av_session(faces)
    await s.start()
    for i in range(38):
        feed(s, packet(i + 1))
    feed(s, packet(0))
    await settle(s)
    faces.others_mouth = 0.8
    # Only 6 stretch packets (no 3 look-ahead packets needed!) must already trigger MossFormer2.
    for i in range(6):
        feed(s, packet(1000 + 2 * i))
    done = await until(lambda: len(at(decisions, 39, 6)) == 6)
    await s.close()
    records = at(decisions, 39, 6)
    report({
        'done': done,
        'av_calls': len(s.av_separator.calls),
        'voiceprint_calls': len(s.separator.calls),
        'reasons': [d['reason'] for d in records],
        'kinds': [d['tse_kind'] for d in records],
        'av_skip': [d['av_skip'] for d in records],
    })

asyncio.run(run())
"""
    )
    assert report["done"] is True
    assert report["av_calls"] == 0
    assert report["voiceprint_calls"] == 1
    assert report["reasons"] == ["separated"] * 6
    assert report["kinds"] == ["voiceprint"] * 6
    assert report["av_skip"] == ["enrolled"] * 6


def test_short_window_scoring_and_bot_voiceprint_log_numeric_scores_at_six_packets():
    # Phase 2 (2026-12-09): CAM++ configures min_score_packets=6 (0.48 s), embed_every_packets=2,
    # and bot_voiceprint. A 6-packet short phrase immediately gets a fresh voice score and logs
    # numeric bot_voice.
    report = _run(
        """
import numpy as np

async def run():
    bot_vec = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    outs, decisions = [], []

    async def on_pcm(pcm, accepted, reason):
        outs.append((pcm, accepted, reason))

    s = GateSession(
        owner=7,
        bridge=Bridge(),
        faces=Faces(),
        vad=Vad(),
        embedder=Embedder(),
        separator=Separator(),
        on_pcm=on_pcm,
        on_decision=decisions.append,
        log_dir=None,
        min_speech_dbfs=None,
        min_score_packets=6,
        embed_every_packets=2,
        bot_voiceprint=lambda: bot_vec,
    )
    await s.start()
    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)
    # 7 speech packets: packet 6 (index 5) triggers the first embed, packet 7 (index 6) reads it.
    for i in range(7):
        s.push_audio(packet(5))
        await until(lambda: s._inbox.empty() and not s._embedding)
        await asyncio.sleep(0.02)
    await until(lambda: len(decisions) >= 7)
    report({
        'fresh_at_6': seen[6].voice_fresh,
        'bot_voice_at_6': seen[6].bot_voice,
        'logged_bot_voice': decisions[6].get('bot_voice'),
        'none_before_6': [x.bot_voice for x in seen[:6]],
    })
    await s.close()

asyncio.run(run())
"""
    )
    assert report["none_before_6"] == [None] * 6
    assert report["fresh_at_6"] is True
    assert isinstance(report["bot_voice_at_6"], float)
    assert isinstance(report["logged_bot_voice"], float)


def test_quiet_hangover_while_playing_does_not_fire_false_barge_in():
    # Live 2026-12-09 gate-171800-149 @201 (17:19:03.68): after an open solo turn, Silero hangover
    # returned speech=True with vad=0.012 on quiet audio (-50 dBFS) just as playback started over
    # residual asd=0.975, firing a false kept_barge_in that interrupted Trend's reply.
    report = _run(
        """
class HangoverPlayVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 100:  # ~-50.3 dBFS quiet hangover (vad=0.012)
            self.last_probability = 0.012
            return True
        if v == 2500:  # ~-22.3 dBFS loud low-VAD barge-in (vad=0.25)
            self.last_probability = 0.25
            return True
        self.last_probability = 0.95 if v else 0.0
        return bool(v)


async def run():
    faces = Faces(asd=0.975)
    s, outs, _ = session(faces=faces)
    s.vad = HangoverPlayVad()
    await s.start()
    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)
    # Open solo turn first, then Trend starts speaking while quiet hangover arrives.
    s.push_audio(packet(3000))
    s.push_audio(packet(3000))
    await until(lambda: len(outs) >= 2)
    s.playback(True)
    s.push_audio(packet(100))  # quiet hangover -> gate_speech=False, must NOT fire kept_barge_in
    await until(lambda: len(seen) >= 3)
    s.push_audio(packet(2500))  # loud low-VAD barge-in -> MUST still fire kept_barge_in
    await until(lambda: len(outs) >= 3)
    await s.close()
    report({
        'hangover_speech': seen[2].speech,
        'barge_speech': seen[3].speech,
        'outs': [(a, r) for _, a, r in outs],
    })

asyncio.run(run())
"""
    )
    assert report["hangover_speech"] is False
    assert report["barge_speech"] is True
    assert report["outs"] == [
        [True, "kept_asd"],
        [True, "kept_asd"],
        [True, "kept_barge_in"],
    ]


def test_short_window_and_playing_window_flags_propagate_to_signals():
    report = _run(
        """
async def run():
    outs, decisions = [], []

    async def on_pcm(pcm, accepted, reason):
        outs.append((pcm, accepted, reason))

    s = GateSession(
        owner=7,
        bridge=Bridge(),
        faces=Faces(asd=0.95),
        vad=Vad(),
        embedder=Embedder(),
        separator=Separator(),
        on_pcm=on_pcm,
        on_decision=decisions.append,
        log_dir=None,
        min_speech_dbfs=None,
        min_score_packets=6,
        embed_every_packets=2,
    )
    await s.start()
    seen, step = [], s.gate.step
    s.gate.step = lambda signals: seen.append(signals) or step(signals)
    # 13 clean solo packets: index 6 reads the 6-packet (short) embed; index 12 reads the 12-packet (full) embed.
    for _ in range(13):
        s.push_audio(packet(3000))
        await until(lambda: s._inbox.empty() and not s._embedding)
        await asyncio.sleep(0.02)
    # End phrase cleanly with 6 silent packets (> PHRASE_GAP_PACKETS).
    for _ in range(6):
        s.push_audio(packet(0))
        await until(lambda: s._inbox.empty() and not s._embedding)
    # New phrase starting during playback (6 playing packets) then continuing solo (2 packets to release onset).
    s.playback(True)
    for _ in range(6):
        s.push_audio(packet(3000))
        await until(lambda: s._inbox.empty() and not s._embedding)
        await asyncio.sleep(0.02)
    s.playback(False)
    s._playing_until = 0.0
    for _ in range(2):
        s.push_audio(packet(3000))
        await until(lambda: s._inbox.empty() and not s._embedding)
    await until(lambda: len(decisions) >= 21)
    await s.close()
    report({
        'at_6': (seen[6].voice_short, seen[6].voice_played),
        'at_12': (seen[12].voice_short, seen[12].voice_played),
        'after_play_sig': (seen[-2].voice_short, seen[-2].voice_played),
        'after_play_log': (decisions[-2].get('voice_short'), decisions[-2].get('voice_played')),
    })

asyncio.run(run())
"""
    )
    assert report["at_6"] == [True, False]
    assert report["at_12"] == [False, False]
    assert report["after_play_sig"] == [True, True]
    assert report["after_play_log"] == [True, True]


def test_barge_in_low_vad_waits_for_asd_evidence_before_deciding():
    # Live gate-174849-165 @146 ("Thanh toán") and gate-175733-166 @35/@357/@493: non-speech
    # low-VAD barge-in packets (vad >= lead_vad, rms >= -38 dBFS) skipped wait_for_evidence, so
    # guest_asd stayed None and the barge-in onset rescue never fired.
    report = _run(
        """
class DelayedBridge(Bridge):
    async def wait_for_evidence(self, faces, t0, t1, *, timeout, track_id=None):
        self.waits += 1
        faces.asd = 0.95
        await asyncio.sleep(0)


class LowVadBarge(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 2000:  # ~-24 dBFS attenuated barge-in onset (Silero 0.12)
            self.last_probability = 0.12
            return False
        if v == 0:
            self.last_probability = 0.0
            return False
        self.last_probability = 0.9
        return True


async def run():
    faces = Faces(asd=None)
    bridge = DelayedBridge()
    outs, decisions = [], []

    async def on_pcm(pcm, accepted, reason):
        outs.append((int(np.frombuffer(pcm, dtype='<i2')[-1]), accepted, reason))

    s = GateSession(
        owner=7,
        bridge=bridge,
        faces=faces,
        vad=LowVadBarge(),
        embedder=Embedder(),
        separator=Separator(),
        on_pcm=on_pcm,
        on_decision=decisions.append,
        log_dir=None,
    )
    s.playback(True)
    await s.start()
    # Room silence must NOT call wait_for_evidence.
    s.push_audio(packet(0))
    await until(lambda: len(outs) >= 1)
    waits_after_silence = bridge.waits
    # Reset ASD to None so only wait_for_evidence can populate it for the low-VAD barge-in packet.
    faces.asd = None
    s.push_audio(packet(2000))
    await until(lambda: len(outs) >= 2)
    waits_after_low_vad = bridge.waits
    faces.asd = None
    s.push_audio(packet(3000))
    await until(lambda: len(outs) >= 3)
    await s.close()
    report({
        'waits_after_silence': waits_after_silence,
        'waits_after_low_vad': waits_after_low_vad,
        'waits_total': bridge.waits,
        'outs': outs,
    })

asyncio.run(run())
"""
    )
    assert report["waits_after_silence"] == 0
    assert report["waits_after_low_vad"] == 1
    assert report["waits_total"] >= 2
    assert report["outs"] == [
        [0, False, "silenced_no_voice"],
        [2000, True, "kept_barge_in"],
        [3000, True, "kept_barge_in"],
    ]


def test_loud_low_vad_solo_word_start_is_kept_as_lead_in():
    # Live gate-174849-165 @193 ("đơn mới"): loud solo word start (-19.5..-24.1 dBFS) scored
    # vad=0.002 (< lead_vad=0.03) must still enter VoiceGate lead-in as kept_lead_in.
    report = _run(
        """
class UnvoicedStartVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 2000:  # ~-24 dBFS >= LOUD_ONSET_DBFS (-34), Silero 0.002
            self.last_probability = 0.002
            return False
        if v == 0:
            self.last_probability = 0.0
            return False
        self.last_probability = 0.95
        return True


async def run():
    s, outs, decisions = session(Faces(asd=0.95))
    s.vad = UnvoicedStartVad()
    await s.start()
    for value in (0, 2000, 2000, 3000, 3000, 3000):
        s.push_audio(packet(value))
    await until(lambda: len([d for d in decisions if d['reason'] != 'kept_lead_in']) >= 3)
    await asyncio.sleep(0.05)
    await s.close()
    report({
        'lead': [(a, r) for p, a, r in outs if int(np.frombuffer(p, dtype='<i2')[-1]) == 2000],
    })

asyncio.run(run())
"""
    )
    assert report["lead"] == [[True, "kept_lead_in"], [True, "kept_lead_in"]]


def test_loud_low_vad_barge_in_ramping_asd_is_rescued_into_barge_in():
    # Live gate-083305-6 @95 pre[3] ("Cho mình 2 nước dừa" #1): loud low-VAD barge-in onset
    # (playing=True, rms=-22.7 dBFS, vad=0.062) while ASD is ramping (0.55 -> 0.80) must enter
    # the barge-in ramp and leave as kept_barge_in once high ASD follows, or silenced_echo if not.
    report = _run(
        """
class RampingBargeVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 2500:  # ~-22 dBFS >= LOUD_ONSET_DBFS (-34), Silero 0.062
            self.last_probability = 0.062
            return False
        if v == 0:
            self.last_probability = 0.0
            return False
        self.last_probability = 0.95
        return True


async def run():
    faces = Faces(asd=0.55)
    s, outs, _ = session(faces=faces)
    s.vad = RampingBargeVad()
    s.playback(True)
    await s.start()
    s.push_audio(packet(2500))
    await asyncio.sleep(0.05)
    faces.asd = 0.80
    s.push_audio(packet(3000))
    s.push_audio(packet(3000))
    await until(lambda: len(outs) >= 3)
    await s.close()

    # Safety: without following high ASD, packet(2500) at asd=0.55 is silenced_echo (not accepted).
    faces2 = Faces(asd=0.55)
    s2, outs2, decisions2 = session(faces=faces2)
    s2.vad = RampingBargeVad()
    s2.playback(True)
    await s2.start()
    s2.push_audio(packet(2500))
    await asyncio.sleep(0.05)
    s2.push_audio(packet(0))
    await until(lambda: len(decisions2) >= 1 and len(outs2) >= 1)
    await s2.close()
    report({
        'rescued': [(int(np.frombuffer(p, dtype='<i2')[-1]), a, r) for p, a, r in outs[:3]],
        'unconfirmed_decisions': [(d['accepted'], d['reason']) for d in decisions2],
        'unconfirmed_outs': [(a, r) for _, a, r in outs2],
    })

asyncio.run(run())
"""
    )
    assert report["rescued"] == [
        [2500, True, "kept_barge_in"],
        [3000, True, "kept_barge_in"],
        [3000, True, "kept_barge_in"],
    ]
    assert report["unconfirmed_decisions"][0] == [False, "silenced_echo"]
    assert not any(a for a, _ in report["unconfirmed_outs"])


def test_loud_high_asd_barge_in_survives_sub_lead_vad_dip_without_hole():
    # Live gate-090838-18 09:09:36.173 (between @114 and @115): playing=True, rms=-24.6 dBFS,
    # asd>=0.70, vad=0.026 (in [OPEN_TURN_VAD_MIN 0.01, lead_vad 0.03)) must pass as kept_barge_in
    # without punching an 80 ms silence hole; sub-0.70 ASD or quiet RMS stays blocked.
    report = _run(
        """
class MidDipVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 2500:  # ~-22 dBFS >= LOUD_ONSET_DBFS (-34), Silero 0.026
            self.last_probability = 0.026
            return False
        if v == 100:  # quiet hangover < ONSET_SPEECH_DBFS
            self.last_probability = 0.026
            return False
        self.last_probability = 0.95
        return True


async def run():
    faces = Faces(asd=0.90)
    s, outs, _ = session(faces=faces)
    s.vad = MidDipVad()
    s.playback(True)
    await s.start()
    s.push_audio(packet(3000))
    s.push_audio(packet(2500))  # loud vad=0.026 dip over asd=0.90 -> must pass!
    s.push_audio(packet(3000))
    await until(lambda: len(outs) >= 3)
    await s.close()

    # Safety 1: vad=0.026 with asd=0.55 (< 0.70) is NOT rescued (buffers passively in
    # _barge_lead and drops silently once quiet audio follows with no barge-in).
    faces_low = Faces(asd=0.55)
    s_low, outs_low, _ = session(faces=faces_low)
    s_low.vad = MidDipVad()
    s_low.playback(True)
    await s_low.start()
    s_low.push_audio(packet(2500))
    s_low.push_audio(packet(100))
    await until(lambda: len(outs_low) >= 1 and s_low._inbox.empty() and not s_low._pending)
    await s_low.close()

    # Safety 2: vad=0.026 with quiet RMS (packet 100) over asd=0.90 is NOT rescued.
    faces_q = Faces(asd=0.90)
    s_q, outs_q, _ = session(faces=faces_q)
    s_q.vad = MidDipVad()
    s_q.playback(True)
    await s_q.start()
    s_q.push_audio(packet(100))
    await until(lambda: len(outs_q) >= 1)
    await s_q.close()

    report({
        'barge': [(int(np.frombuffer(p, dtype='<i2')[-1]), a, r) for p, a, r in outs[:3]],
        'low_asd': [(a, r) for _, a, r in outs_low[:1]],
        'quiet': [(a, r) for _, a, r in outs_q[:1]],
    })

asyncio.run(run())
"""
    )
    assert report["barge"] == [
        [3000, True, "kept_barge_in"],
        [2500, True, "kept_barge_in"],
        [3000, True, "kept_barge_in"],
    ]
    assert report["low_asd"] == [[False, "silenced_no_voice"]]
    assert report["quiet"] == [[False, "silenced_no_voice"]]


def test_barge_lead_recovers_word_start_for_live_112701_and_112930_without_echo_leak():
    # Live gate-112320-72 @566..568 (11:27:01 "Dừng lại giúp tôi" -> "lại giúp tôi"):
    # pre[0] (-18.3 dBFS, vad=0.262) & pre[1] (-35.6 dBFS, vad=0.085) arrive while playing=True
    # before Light-ASD climbs (0.15 -> 0.35 -> 0.896).
    # Live gate-112735-75 @242..244 (11:29:30 "Tạm dừng lại"):
    # pre[0..1] (-28.0 dBFS, vad=0.001) arrive while playing=True before asd=0.859 / vad=0.200.
    # Both must leave in microphone order as kept_barge_in (pre- and post-voiceprint), while
    # unconfirmed echo (-18.3 dBFS / vad=0.262 or -28.0 dBFS / vad=0.001) never leaks and
    # AEC-level echo (-33.9 dBFS / vad=0.001 < BARGE_LEAD_DBFS -30) is not even buffered.
    report = _run(
        """
class LiveBargePreRollVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v == 4000:  # ~-18.3 dBFS, Silero 0.262 (11:27:01 pre[0])
            self.last_probability = 0.262
            return False
        if v == 540:  # ~-35.6 dBFS, Silero 0.085 (11:27:01 pre[1])
            self.last_probability = 0.085
            return False
        if v == 1300:  # ~-28.0 dBFS, Silero 0.001 (11:29:30 pre[0..1])
            self.last_probability = 0.001
            return False
        if v == 660:  # ~-33.9 dBFS, Silero 0.001 (AEC echo below BARGE_LEAD_DBFS)
            self.last_probability = 0.001
            return False
        if v == 2500:  # ~-22.4 dBFS, Silero 0.466 (11:27:01 @566)
            self.last_probability = 0.466
            return False
        if v == 4100:  # ~-18.1 dBFS, Silero 0.200 (11:29:30 @242)
            self.last_probability = 0.200
            return False
        if v == 0:
            self.last_probability = 0.0
            return False
        self.last_probability = 0.95
        return True


async def run():
    # 1. Live 11:27:01 (both pre-voiceprint and post-voiceprint)
    kept_1127 = {}
    for label, vp in (('pre_vp', False), ('post_vp', True)):
        faces = Faces(asd=0.15)
        s, outs, _ = session(faces=faces)
        s.vad = LiveBargePreRollVad()
        if vp:
            s.gate.set_enrolment(True, False)
        s.playback(True)
        await s.start()
        s.push_audio(packet(4000))
        await asyncio.sleep(0.05)
        faces.asd = 0.35
        s.push_audio(packet(540))
        await asyncio.sleep(0.05)
        faces.asd = 0.896
        s.push_audio(packet(2500))
        s.push_audio(packet(3000))
        await until(lambda: len(outs) >= 4)
        await s.close()
        kept_1127[label] = {
            'outs': [(int(np.frombuffer(p, dtype='<i2')[-1]), a, r) for p, a, r in outs[:4]],
            'dropped': s.dropped,
        }

    # 2. Live 11:29:30 (vad=0.001 at -28.0 dBFS, post-voiceprint)
    faces2 = Faces(asd=0.15)
    s2, outs2, _ = session(faces=faces2)
    s2.vad = LiveBargePreRollVad()
    s2.gate.set_enrolment(True, False)
    s2.playback(True)
    await s2.start()
    s2.push_audio(packet(1300))
    await asyncio.sleep(0.05)
    faces2.asd = 0.35
    s2.push_audio(packet(1300))
    await asyncio.sleep(0.05)
    faces2.asd = 0.859
    s2.push_audio(packet(4100))
    await until(lambda: len(outs2) >= 3)
    await s2.close()

    # 3. Safety: unconfirmed loud echo (-18.3 / vad=0.262 and -28.0 / vad=0.001) drops silently
    # and AEC-level echo (-33.9 dBFS / vad=0.001) leaves immediately on-time without buffering.
    faces_e = Faces(asd=0.05)
    se, outse, dece = session(faces=faces_e)
    se.vad = LiveBargePreRollVad()
    se.gate.set_enrolment(True, False)
    se.playback(True)
    await se.start()
    se.push_audio(packet(660))  # below BARGE_LEAD_DBFS (-30): immediate on-time silence
    await until(lambda: len(outse) >= 1)
    aec_immediate = len(outse)
    se.push_audio(packet(4000))
    se.push_audio(packet(1300))
    se.push_audio(packet(0))  # silence drops both buffered pre-roll packets without forwarding
    await until(lambda: len(outse) >= 2 and se._inbox.empty() and not se._pending)
    await se.close()

    report({
        'kept_1127': kept_1127,
        'kept_1129': [(int(np.frombuffer(p, dtype='<i2')[-1]), a, r) for p, a, r in outs2[:3]],
        'dropped_1129': s2.dropped,
        'aec_immediate': aec_immediate,
        'echo_outs': [(a, r) for _, a, r in outse],
        'echo_decisions': dece,
        'echo_dropped': se.dropped,
    })

asyncio.run(run())
"""
    )
    for label in ("pre_vp", "post_vp"):
        assert report["kept_1127"][label]["outs"] == [
            [4000, True, "kept_barge_in"],
            [540, True, "kept_barge_in"],
            [2500, True, "kept_barge_in"],
            [3000, True, "kept_barge_in"],
        ]
        assert report["kept_1127"][label]["dropped"] == 0
    assert report["kept_1129"] == [
        [1300, True, "kept_barge_in"],
        [1300, True, "kept_barge_in"],
        [4100, True, "kept_barge_in"],
    ]
    assert report["dropped_1129"] == 0
    assert report["aec_immediate"] == 1
    assert report["echo_outs"] == [
        [False, "silenced_no_voice"],
        [False, "silenced_no_voice"],
    ]
    assert report["echo_decisions"] == []
    assert report["echo_dropped"] == 0


def test_solo_fast_session_streams_raw_ambient_without_fader_cut_and_switches_strict_when_other_near():
    report = _run(
        """
class SceneFaces(Faces):
    def __init__(self, asd=0.9, tracks=None):
        super().__init__(asd=asd)
        self.tracks = tracks or [{'track_id': 7, 'distance_m': 0.6}]

    def tracks_at(self, t):
        return list(self.tracks)


class ThresholdVad(Vad):
    def packet(self, pcm):
        v = int(np.frombuffer(pcm, dtype='<i2')[0])
        if v <= 50:
            self.last_probability = 0.01
            return False
        self.last_probability = 0.95
        return True


async def run():
    # Solo guest + distant seated guest at 2.5 m (> OTHER_NEAR_M 1.5 m) stays in solo_fast:
    # ambient packet keeps raw audio untouched (EdgeFader must NOT zero it after speech!),
    # and speech opens immediately at 0 ms hold.
    faces = SceneFaces(
        asd=0.85,
        tracks=[{'track_id': 7, 'distance_m': 0.6}, {'track_id': 9, 'distance_m': 2.5}],
    )
    s, outs, decs = session(faces=faces, solo_fast=True)
    s.vad = ThresholdVad()
    await s.start()
    s.push_audio(packet(30))  # ambient before speech
    s.push_audio(packet(2000))  # solo speech -> kept_solo_fast immediately
    s.push_audio(packet(30))  # ambient right after speech -> raw PCM untouched (no fade-to-zero!)
    await until(lambda: len(outs) >= 3)
    # Close the solo phrase cleanly (PHRASE_GAP_PACKETS = 10 quiet packets total).
    for _ in range(9):
        s.push_audio(packet(30))
    await until(lambda: len(outs) >= 12)
    # Now a second person steps within 1.2 m (<= OTHER_NEAR_M) with low guest ASD -> strict hold!
    faces.tracks = [{'track_id': 7, 'distance_m': 0.6}, {'track_id': 3, 'distance_m': 1.2}]
    faces.asd = 0.45
    s.push_audio(packet(2000))
    await until(lambda: s._inbox.empty())
    held_len = len(s.gate._held)
    await s.close()
    report({
        'outs': [
            (int(np.frombuffer(p, dtype='<i2')[-1]), a, r)
            for p, a, r in outs[:3]
        ],
        'decisions': [(d['reason'], d['others_near']) for d in decs],
        'held_len': held_len,
    })

asyncio.run(run())
"""
    )
    assert report["outs"] == [
        [30, False, "silenced_no_voice"],
        [2000, True, "kept_solo_fast"],
        [30, False, "silenced_no_voice"],
    ]
    assert report["decisions"] == [["kept_solo_fast", False]]
    assert report["held_len"] == 1


def test_echo_gate_disabled_skips_playback_tail_and_never_emits_silenced_echo():
    report = _run(
        """
class SoloFaces(Faces):
    def tracks_at(self, t):
        return [{'track_id': 7, 'distance_m': 0.6}]


async def run():
    faces = SoloFaces(asd=0.03)
    s, outs, decs = session(faces=faces, solo_fast=True, echo_gate=False)
    await s.start()
    s.playback(True)
    playing_on = s.playing
    s.playback(False)
    playing_after_off = s.playing
    s.playback(True)
    for _ in range(5):
        s.push_audio(packet(2000))
    await until(lambda: len(outs) >= 5)
    faces.asd = 0.90
    s.push_audio(packet(2000))
    await until(lambda: len(outs) >= 6)
    await s.close()
    report({
        'playing_on': playing_on,
        'playing_after_off': playing_after_off,
        'outs': [(a, r) for _, a, r in outs[:6]],
    })

asyncio.run(run())
"""
    )
    assert report["playing_on"] is True
    assert report["playing_after_off"] is False
    assert report["outs"] == [[True, "kept_solo_barge"]] * 5 + [[True, "kept_barge_in"]]
