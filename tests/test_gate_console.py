"""The target audio monitor: staff-only local playback of what the voice gate hands to Trend.

Pure Python (no numpy), so it runs in the root environment with a stand-in for the player.
"""

import pytest

from trendcoffee.gate_console import (
    EVIDENCE,
    NO_HEADPHONES,
    SINK_ENV,
    GateConsole,
    TargetAudioMonitor,
)

SPEECH = b"\x10\x00" * 1280  # one 80 ms packet of 16 kHz mono int16
SILENCE = bytes(2560)


class Stdin:
    def __init__(self):
        self.data = bytearray()
        self.closed = False

    def write(self, data):
        self.data.extend(data)
        return len(data)

    def flush(self):
        pass

    def close(self):
        self.closed = True


class Player:
    def __init__(self, argv, **kwargs):
        self.argv, self.kwargs = argv, kwargs
        self.stdin = Stdin()
        self.terminated = False
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def monitor(sink="alsa_output.headphones", **kwargs):
    players = []

    def spawn(argv, **options):
        player = Player(argv, **options)
        players.append(player)
        return player

    clock = Clock()
    return TargetAudioMonitor(sink=sink, spawn=spawn, clock=clock, **kwargs), players, clock


def test_it_is_off_by_default_and_plays_nothing():
    m, players, _ = monitor()
    m.push(SPEECH, True)
    assert players == []
    assert m.snapshot() == {"enabled": False, "status": "off", "error": None}


def test_on_it_plays_the_forwarded_audio_as_raw_16k_mono_and_reports_playing():
    m, players, clock = monitor()
    m.set_enabled(True)
    assert len(players) == 1
    argv = players[0].argv
    assert argv[0] == "pacat" and "--playback" in argv and "--raw" in argv
    assert {"--format=s16le", "--rate=16000", "--channels=1"} <= set(argv)
    assert m.snapshot()["status"] == "waiting"  # on, nothing accepted yet
    m.push(SILENCE, False)  # what the native voice received for a rejected packet
    m.push(SPEECH, True)
    assert bytes(players[0].stdin.data) == SILENCE + SPEECH
    assert m.snapshot() == {"enabled": True, "status": "playing", "error": None}
    clock.now += 2.0  # no accepted speech for a while
    assert m.snapshot()["status"] == "waiting"


def test_off_and_close_stop_the_player():
    m, players, _ = monitor()
    m.set_enabled(True)
    m.set_enabled(False)
    assert players[0].terminated and players[0].stdin.closed
    m.push(SPEECH, True)
    assert bytes(players[0].stdin.data) == b""
    m.set_enabled(True)
    m.close()
    assert players[1].terminated
    assert m.snapshot()["enabled"] is False


def test_a_chosen_sink_is_passed_to_the_player():
    m, players, _ = monitor(sink="alsa_output.headphones")
    m.set_enabled(True)
    assert "--device=alsa_output.headphones" in players[0].argv


def test_without_headphones_set_it_refuses_to_play_on_the_kiosk_speaker(monkeypatch):
    # 2026-12-07: on the default sink (the kiosk speaker) the guest heard their own voice up to
    # 0.9 s late while still talking, and the speaker reaches the microphone again.
    monkeypatch.delenv(SINK_ENV, raising=False)
    m, players, _ = monitor(sink=None)
    with pytest.raises(ValueError, match=SINK_ENV):
        m.set_enabled(True)
    assert players == []
    assert m.snapshot() == {"enabled": False, "status": "error", "error": NO_HEADPHONES}


def test_a_player_that_cannot_start_reports_an_error_and_stays_off():
    def broken(argv, **options):
        raise FileNotFoundError("pacat")

    m = TargetAudioMonitor(sink="alsa_output.headphones", spawn=broken)
    with pytest.raises(ValueError):
        m.set_enabled(True)
    snapshot = m.snapshot()
    assert snapshot["enabled"] is False and snapshot["status"] == "error" and snapshot["error"]


def test_a_player_that_exits_stops_playback_without_raising():
    m, players, _ = monitor()
    m.set_enabled(True)
    players[0].returncode = 1  # the player died (sink gone)
    m.push(SPEECH, True)
    snapshot = m.snapshot()
    assert snapshot["enabled"] is False and snapshot["status"] == "error"


class Session:
    """Only what GateConsole reads from a GateSession."""

    owner = 7
    playing = False

    class gate:  # noqa: N801 - stands in for the VoiceGate instance
        voiceprint_ready = False
        tse_ready = False

    def __init__(self):
        self.bridge = type("Bridge", (), {"asd_late": 0, "asd_age_ms": []})()


def test_the_console_accepts_only_the_monitor_setting():
    m, players, _ = monitor()
    console = GateConsole(Session(), m)
    assert console.tune("target_audio_monitor", True) == {
        "key": "target_audio_monitor",
        "value": True,
    }
    assert len(players) == 1
    with pytest.raises(ValueError):
        console.tune("voice_match", 0.7)  # the kiosk gate has no live thresholds here
    with pytest.raises(ValueError):
        console.tune("target_audio_monitor", "on")
    assert console.values() == {}
    with pytest.raises(ValueError):
        console.save({})


def test_without_a_monitor_the_toggle_is_refused():
    console = GateConsole(Session(), None)
    with pytest.raises(ValueError):
        console.tune("target_audio_monitor", True)


def test_the_reduced_gate_release_reasons_are_face_evidence():
    # Voice gate reduction 2026-11-16: the hold limit and the phrase end release on the guest's
    # face (high ASD); `kept_asd_short` stays for older decision logs.
    for reason in ("kept_asd", "kept_hold_limit", "kept_phrase_end", "kept_asd_short"):
        assert EVIDENCE[reason] == "asd"
