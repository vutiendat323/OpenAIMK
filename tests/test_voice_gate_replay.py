"""Offline replay of a staff capture through the voice gate (no models, no network)."""

import base64
import importlib.util
import json
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "voice_gate_replay.py"

PACKET = 1280  # samples per 80 ms


def _module():
    spec = importlib.util.spec_from_file_location("voice_gate_replay", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _capture(tmp_path, asd=(0.9, 0.9, 0.9)):
    path = tmp_path / "capture-120000.jsonl"
    lines = []
    for i, value in enumerate(asd):
        pcm = (1000 + i).to_bytes(2, "little", signed=True) * PACKET
        lines.append(
            json.dumps(
                {
                    "t": 100.0 + 0.08 * i,
                    "pcm": base64.b64encode(pcm).decode(),
                    "guest_asd": value,
                    "guest_visible": True,
                    "others_talking": False,
                    "playing": False,
                }
            )
        )
    path.write_text("\n".join(lines) + "\n")
    return path


def test_replay_counts_one_reason_per_packet(tmp_path, capsys):
    module = _module()
    capture = _capture(tmp_path)
    assert module.main([str(capture)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["packets"] == 3
    assert sum(summary["reasons"].values()) == 3
    assert summary["accepted"] == 3  # high ASD confirms the utterance; the held packet leaves too


def test_replay_respects_nearby_group_and_silences_outside_or_unseparated_voice(tmp_path):
    capture = _capture(tmp_path, asd=(0.01, 0.99, 0.99))
    packets = [json.loads(line) for line in capture.read_text().splitlines()]
    for packet, scope in zip(packets, ("group", "outside", "isolate"), strict=True):
        packet["voice_scope"] = scope
    summary, audio = _module().replay(packets)
    assert summary["reasons"] == {"kept_nearby": 1, "silenced_outside_range": 2}
    assert len(audio) == PACKET * 2


def test_replay_threshold_flag_changes_the_decision(tmp_path, capsys):
    module = _module()
    capture = _capture(tmp_path, asd=(0.5, 0.5, 0.5))
    module.main([str(capture)])
    assert json.loads(capsys.readouterr().out)["accepted"] == 0
    module.main([str(capture), "--asd-accept", "0.4"])
    assert json.loads(capsys.readouterr().out)["accepted"] == 3


def test_replay_writes_the_approved_audio_as_16k_mono_wav(tmp_path, capsys):
    module = _module()
    capture = _capture(tmp_path)
    out = tmp_path / "approved.wav"
    module.main([str(capture), "--out", str(out)])
    capsys.readouterr()
    with wave.open(str(out), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 16000)
        assert wav.getnframes() == 3 * PACKET


def test_replay_does_not_import_numpy_or_network_modules():
    source = SCRIPT.read_text()
    assert "import numpy" not in source.split("def ")[0]
    for name in ("socket", "http", "urllib", "requests", "aiohttp", "websockets"):
        assert f"import {name}" not in source


def test_replay_counts_an_utterance_still_held_at_the_end(tmp_path, capsys):
    module = _module()
    capture = _capture(tmp_path, asd=(None, None, None))  # never confirmed: held, then dropped
    module.main([str(capture)])
    summary = json.loads(capsys.readouterr().out)
    assert sum(summary["reasons"].values()) == summary["packets"] == 3
    assert summary["accepted"] == 0


def test_summary_and_help_state_the_replay_limit(tmp_path, capsys):
    import pytest

    module = _module()
    module.main([str(_capture(tmp_path))])
    assert json.loads(capsys.readouterr().out)["limits"] == "asd_pcm_only"
    with pytest.raises(SystemExit):
        module.main(["--help"])
    help_text = " ".join(capsys.readouterr().out.split())
    assert "not recomputed" in help_text and "TSE" in help_text
    assert "NO EFFECT offline" in help_text
