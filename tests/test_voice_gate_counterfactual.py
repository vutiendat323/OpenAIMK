"""Offline counterfactual of voice gate decisions over logged signals (no models, no network)."""

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "voice_gate_counterfactual.py"


def _module():
    spec = importlib.util.spec_from_file_location("voice_gate_counterfactual", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _line(t, **fields):
    line = {
        "t": t,
        "owner": 1,
        "reason": "silenced_unconfirmed",
        "accepted": False,
        "vad": 0.9,
        "guest_asd": 0.8,
        "guest_visible": True,
        "others_talking": False,
        "playing": False,
        "guest_voice": None,
        "trend_voice": None,
        "guest_sync": None,
        "voiceprint_ready": False,
        "tse_ready": False,
    }
    line.update(fields)
    return line


def test_signals_from_log_maps_every_logged_field():
    cf = _module()
    line = _line(
        12.5,
        vad=0.9,
        guest_asd=0.8,
        guest_visible=True,
        others_talking=False,
        playing=False,
        guest_voice=None,
        trend_voice=None,
        guest_sync=3.1,
    )
    s = cf.signals_from_log(line)
    assert s.t == 12.5
    assert s.speech is True
    assert getattr(s, "vad", 0.9) == 0.9  # a core without a vad field ignores it
    assert s.guest_asd == 0.8
    assert s.guest_visible is True
    assert s.others_talking is False
    assert s.playing is False
    assert s.guest_voice is None
    assert not hasattr(s, "trend_voice")  # dropped signals in older logs are ignored cleanly
    assert not hasattr(s, "guest_sync")
    assert len(s.pcm) == 2560


def test_signals_from_log_carries_the_voice_score_freshness():
    # Review I4 (2026-12-05): without them every stale reject replays as a fresh one.
    cf = _module()
    s = cf.signals_from_log(_line(1.0, guest_voice=0.2, voice_fresh=False, voice_silent_face=True))
    assert s.voice_fresh is False and s.voice_silent_face is True
    older = cf.signals_from_log(_line(1.0, guest_voice=0.2))  # logs from before the fields
    assert older.voice_fresh is True and older.voice_silent_face is False


def test_signals_from_log_carries_the_voice_scores_window():
    # Second re-review M1 (2026-12-05): a replayed match vouches only for what its window heard.
    cf = _module()
    assert cf.signals_from_log(_line(1.0, guest_voice=0.8, voice_from=0.04)).voice_from == 0.04
    assert cf.signals_from_log(_line(1.0, guest_voice=0.8)).voice_from is None


def test_signals_from_log_treats_low_vad_as_no_speech():
    cf = _module()
    assert cf.signals_from_log(_line(1.0, vad=0.49)).speech is False
    assert cf.signals_from_log(_line(1.0, vad=0.5)).speech is True


def test_signals_from_log_prefers_the_logged_speech_flag():
    # Final review 2026-11-16: the VAD's decision is logged as `speech` since then; older logs
    # fall back to vad >= 0.5.
    cf = _module()
    assert cf.signals_from_log(_line(1.0, vad=0.3, speech=True)).speech is True
    assert cf.signals_from_log(_line(1.0, vad=0.9, speech=False)).speech is False
    assert cf.signals_from_log(_line(1.0, vad=0.9)).speech is True


def test_replay_returns_one_decision_per_logged_packet():
    cf = _module()
    from trendcoffee.voice_gate import VoiceGate

    lines = [_line(1.0 + 0.08 * i) for i in range(6)]
    decisions = cf.replay(lines, VoiceGate)
    assert [d["t"] for d in decisions] == [line["t"] for line in lines]
    assert all(set(d) == {"t", "accepted", "reason"} for d in decisions)


def test_replay_is_deterministic_and_sorts_by_time():
    cf = _module()
    from trendcoffee.voice_gate import VoiceGate

    lines = [_line(1.0 + 0.08 * i) for i in range(8)]
    assert cf.replay(list(reversed(lines)), VoiceGate) == cf.replay(lines, VoiceGate)


def test_compare_counts_a_packet_cut_before_and_kept_now():
    cf = _module()
    lines = [_line(1.0)]
    old = [{"t": 1.0, "accepted": False, "reason": "silenced_unconfirmed"}]
    new = [{"t": 1.0, "accepted": True, "reason": "kept_asd"}]
    result = cf.compare(old, new, lines)
    assert result["newly_accepted"] == {"silenced_unconfirmed": 1}
    assert result["newly_cut"] == {}
    assert result["unsafe_accepts"] == 0


def test_compare_counts_a_packet_kept_before_and_cut_now():
    cf = _module()
    lines = [_line(1.0, voiceprint_ready=True)]
    old = [{"t": 1.0, "accepted": True, "reason": "kept_confirmed"}]
    new = [{"t": 1.0, "accepted": False, "reason": "silenced_uncertain"}]
    result = cf.compare(old, new, lines)
    assert result["newly_cut"] == {"silenced_uncertain": 1}
    assert result["newly_accepted"] == {}
    assert result["by_phase"]["ready"]["newly_cut"] == {"silenced_uncertain": 1}
    assert result["by_phase"]["not_ready"]["newly_cut"] == {}


def test_compare_flags_a_new_accept_over_a_still_visible_face():
    cf = _module()
    lines = [_line(1.0, guest_asd=0.1, guest_visible=True)]
    old = [{"t": 1.0, "accepted": False, "reason": "silenced_unconfirmed"}]
    new = [{"t": 1.0, "accepted": True, "reason": "kept_asd"}]
    result = cf.compare(old, new, lines)
    assert result["unsafe_accepts"] == 1
    assert result["by_phase"]["not_ready"]["unsafe_accepts"] == 1


def test_compare_flags_a_new_accept_over_a_low_guest_voice_score():
    cf = _module()
    lines = [_line(1.0, guest_asd=None, guest_voice=0.2, voiceprint_ready=True)]
    old = [{"t": 1.0, "accepted": False, "reason": "silenced_uncertain"}]
    new = [{"t": 1.0, "accepted": True, "reason": "kept_voice"}]
    result = cf.compare(old, new, lines)
    assert result["unsafe_accepts"] == 1
    assert result["by_phase"]["ready"]["unsafe_accepts"] == 1


def test_compare_does_not_flag_an_unseen_face_without_a_voice_score():
    cf = _module()
    lines = [_line(1.0, guest_asd=0.1, guest_visible=False)]
    old = [{"t": 1.0, "accepted": False, "reason": "silenced_unconfirmed"}]
    new = [{"t": 1.0, "accepted": True, "reason": "kept_asd"}]
    assert cf.compare(old, new, lines)["unsafe_accepts"] == 0


def test_load_old_core_from_a_git_ref_matches_the_working_tree():
    cf = _module()
    old = cf.load_core_from_ref("HEAD")
    lines = [_line(1.0 + 0.08 * i) for i in range(6)]
    from trendcoffee.voice_gate import VoiceGate

    assert cf.replay(lines, old.VoiceGate) == cf.replay(lines, VoiceGate)


def _overlap_line(t, owner=1):
    return _line(
        t,
        owner=owner,
        guest_asd=0.9,
        guest_voice=0.7,
        others_talking=True,
        voiceprint_ready=True,
        tse_ready=True,
    )


def test_replay_survives_an_owner_change_while_overlap_packets_wait_in_the_old_core():
    cf = _module()
    old = cf.load_core_from_ref("HEAD")
    lines = [_overlap_line(1.0 + 0.08 * i) for i in range(3)]
    lines.append(_overlap_line(1.0 + 0.08 * 3, owner=2))  # the guest changes under the queue
    for core in (old.VoiceGate, sys.modules["trendcoffee.voice_gate"].VoiceGate):
        decisions = cf.replay(lines, core)
        assert len(decisions) == 4
        assert "silenced_owner_changed" in {d["reason"] for d in decisions}


def test_replay_gives_the_core_under_test_its_own_signals_class():
    cf = _module()
    old = cf.load_core_from_ref("HEAD")
    s = cf.signals_from_log(_line(1.0), signals_cls=old.Signals)
    assert type(s) is old.Signals


def _write_log(path, lines):
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")


def test_summary_has_one_entry_per_session_beside_the_totals(tmp_path):
    cf = _module()
    first, second = tmp_path / "gate-1.jsonl", tmp_path / "gate-2.jsonl"
    _write_log(first, [_line(1.0 + 0.08 * i) for i in range(3)])
    _write_log(second, [_line(5.0 + 0.08 * i) for i in range(5)])
    summary = cf.summarize([first, second], "HEAD")
    assert set(summary["sessions"]) == {"gate-1.jsonl", "gate-2.jsonl"}
    assert summary["sessions"]["gate-1.jsonl"]["packets"] == 3
    assert summary["sessions"]["gate-2.jsonl"]["packets"] == 5
    assert summary["packets"] == 8
    assert "unsafe_accepts" in summary["sessions"]["gate-1.jsonl"]


def test_delay_stats_report_median_p90_and_max():
    cf = _module()
    stats = cf.delay_stats([0.0, 0.0, 80.0, 80.0, 160.0, 160.0, 240.0, 240.0, 320.0, 800.0])
    assert stats == {"count": 10, "median_ms": 160.0, "p90_ms": 320.0, "max_ms": 800.0}
    assert cf.delay_stats([]) == {"count": 0, "median_ms": None, "p90_ms": None, "max_ms": None}


def test_hold_delay_of_a_held_then_released_onset_is_the_wait_of_each_packet():
    cf = _module()
    from trendcoffee.voice_gate import VoiceGate

    lines = [_line(1.0 + 0.08 * i, guest_asd=0.9) for i in range(2)]
    decisions = cf.replay_detailed(lines, VoiceGate)
    assert [d["accepted"] for d in decisions] == [True, True]
    assert [d["delay_ms"] for d in decisions] == [80.0, 0.0]


def test_session_result_reports_the_hold_delays_of_both_cores_per_phase():
    cf = _module()
    from trendcoffee.voice_gate import VoiceGate

    lines = [_line(1.0 + 0.08 * i, guest_asd=0.9) for i in range(2)]
    result = cf.session_result(lines, VoiceGate, VoiceGate)
    assert result["hold_delay_ms"]["new"]["total"]["max_ms"] == 80.0
    assert result["hold_delay_ms"]["old"]["not_ready"]["count"] == 2
    assert result["hold_delay_ms"]["new"]["ready"]["count"] == 0


def test_main_exits_1_after_printing_when_a_new_accept_is_unsafe(tmp_path, monkeypatch, capsys):
    cf = _module()
    log = tmp_path / "gate-1.jsonl"
    _write_log(log, [_line(1.0)])
    monkeypatch.setattr(cf, "summarize", lambda paths, ref: {"unsafe_accepts": 1})
    assert cf.main(["--old-ref", "HEAD", str(log)]) == 1
    assert json.loads(capsys.readouterr().out)["unsafe_accepts"] == 1


def test_main_exits_0_when_no_new_accept_is_unsafe(tmp_path, capsys):
    cf = _module()
    log = tmp_path / "gate-1.jsonl"
    _write_log(log, [_line(1.0 + 0.08 * i) for i in range(3)])
    assert cf.main(["--old-ref", "HEAD", str(log)]) == 0
    assert json.loads(capsys.readouterr().out)["unsafe_accepts"] == 0
