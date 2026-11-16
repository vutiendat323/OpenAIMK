"""scripts/voice_gate_trace.py reads a voice-gate decision log: lip-sync cuts and VAD onsets."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def row(t, reason, accepted, **extra):
    base = {
        "t": t,
        "owner": 7,
        "reason": reason,
        "accepted": accepted,
        "vad": 0.9,
        "guest_asd": 0.95,
        "playing": False,
        "guest_sync": None,
        "guest_voice": None,
        "rms_dbfs": -22.0,
    }
    return {**base, **extra}


def test_it_reports_lip_sync_cuts_and_missed_word_starts(tmp_path):
    log = tmp_path / "gate-180000-7.jsonl"
    lines = [
        row(1000.00, "kept_confirmed", True, onset={"pre": [], "missed": False}),
        row(1000.08, "kept_confirmed", True),
        row(1000.16, "silenced_lip_sync", False, guest_sync=1.2),
        row(1000.24, "silenced_lip_sync", False, guest_sync=1.4),
        row(1000.32, "kept_confirmed", True, guest_sync=3.1),
        row(
            1002.00,
            "kept_asd",
            True,
            onset={
                "pre": [
                    {"vad": 0.05, "rms_dbfs": -60.0},
                    {"vad": 0.31, "rms_dbfs": -25.0},
                    {"vad": 0.42, "rms_dbfs": -24.0},
                ],
                "missed": True,
            },
        ),
    ]
    # Trend's own echo starting a run is not a guest word the VAD missed (live 19:11, 13 of 14).
    lines.append(
        row(
            1004.00,
            "silenced_echo",
            False,
            playing=True,
            onset={"pre": [{"vad": 0.4, "rms_dbfs": -24.0}], "missed": True},
        )
    )
    log.write_text("".join(json.dumps(x) + "\n" for x in lines))
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts/voice_gate_trace.py"), "--json", str(log)],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(result.stdout)
    cut = report["lip_sync_cuts"]
    assert len(cut) == 1 and cut[0]["packets"] == 2 and cut[0]["ms"] == 160
    assert cut[0]["min_sync"] == 1.2 and cut[0]["guest_face"] is True
    onsets = report["onsets"]
    assert onsets["runs"] == 2 and onsets["missed"] == 1  # runs while Trend is silent
    assert onsets["during_playback"] == 1
    missed = onsets["missed_runs"][0]
    assert missed["ms"] == 160  # the two speech-level packets before the VAD said speech
    assert missed["pre_vad"] == [0.05, 0.31, 0.42]


def test_it_counts_what_happened_to_overlapped_speech(tmp_path):
    log = tmp_path / "gate-180000-8.jsonl"
    reasons = ["separated"] * 12 + ["kept_mix_tse_failed"] * 12 + ["silenced_overlap"] * 2
    lines = [
        row(1000 + i * 0.08, reason, reason != "silenced_overlap", others_talking=True)
        for i, reason in enumerate(reasons)
    ]
    lines.append(row(1003.0, "kept_confirmed", True))
    log.write_text("".join(json.dumps(x) + "\n" for x in lines))
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts/voice_gate_trace.py"), "--json", str(log)],
        capture_output=True,
        text=True,
        check=True,
    )
    overlap = json.loads(result.stdout)["overlap"]
    assert overlap["others_talking"] == 26
    assert overlap["outcomes"] == {
        "separated": 12,
        "kept_mix_tse_failed": 12,
        "silenced_overlap": 2,
    }


def test_it_counts_word_starts_the_gate_sent_with_their_utterance(tmp_path):
    # User decision 2026-11-16: packets before the VAD onset leave as `kept_lead_in`.
    log = tmp_path / "gate-180000-9.jsonl"
    lines = [
        row(1000.00, "kept_lead_in", True, vad=0.2),
        row(1000.08, "kept_lead_in", True, vad=0.1),
        row(1000.16, "kept_confirmed", True, onset={"pre": [], "missed": False}),
        row(1002.00, "kept_lead_in", True, vad=0.05),
        row(1002.08, "kept_confirmed", True, onset={"pre": [], "missed": False}),
    ]
    log.write_text("".join(json.dumps(x) + "\n" for x in lines))
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts/voice_gate_trace.py"), "--json", str(log)],
        capture_output=True,
        text=True,
        check=True,
    )
    onsets = json.loads(result.stdout)["onsets"]
    assert onsets["lead_in"] == {"utterances": 2, "packets": 3, "ms": 240}
