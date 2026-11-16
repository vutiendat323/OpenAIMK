"""Offline counterfactual of voice gate decisions over logged signals (no models, no network)."""

import importlib.util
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
    assert s.trend_voice is None
    assert s.guest_sync == 3.1
    assert len(s.pcm) == 2560


def test_signals_from_log_treats_low_vad_as_no_speech():
    cf = _module()
    assert cf.signals_from_log(_line(1.0, vad=0.49)).speech is False
    assert cf.signals_from_log(_line(1.0, vad=0.5)).speech is True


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
