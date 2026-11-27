"""The staff view of kiosk conversations kept in the kiosk's own Codex home (read-only)."""

import json

import pytest

from scripts import kiosk_sessions


def _write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))


def _home(tmp_path):
    home = tmp_path / "codex-home"
    tid = "01a1e75c-0000-7000-8000-000000000001"
    _write(
        home / "archived_sessions" / f"rollout-2026-11-17T09-36-13-{tid}.jsonl",
        [
            {
                "timestamp": "2026-11-17T02:36:13.000Z",
                "type": "session_meta",
                "payload": {"id": tid},
            },
            {
                "timestamp": "2026-11-17T02:36:20.000Z",
                "type": "realtime_item",
                "payload": {"type": "transcript_segment", "role": "user", "text": " Order ly cà"},
            },
            {
                "timestamp": "2026-11-17T02:36:20.500Z",
                "type": "realtime_item",
                "payload": {"type": "transcript_segment", "role": "user", "text": " phê nhé"},
            },
            {
                "timestamp": "2026-11-17T02:36:22.000Z",
                "type": "response_item",
                "payload": {
                    "type": "custom_tool_call",
                    "name": "exec",
                    "input": 'await tools.kiosk_menu({queries:["cà phê"]})',
                },
            },
            {
                "timestamp": "2026-11-17T02:36:25.000Z",
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "Bạn muốn cà phê sữa không ạ?"}],
                },
            },
        ],
    )
    _write(
        home / "session_index.jsonl",
        [
            {"id": tid, "thread_name": "Kiosk 09:36 — đang phục vụ"},
            {"id": tid, "thread_name": "Kiosk 09:36–09:38"},
        ],
    )
    return home


def test_the_list_names_each_kiosk_session_with_its_local_start(tmp_path):
    sessions = kiosk_sessions.find(_home(tmp_path))
    assert [s.name for s in sessions] == ["Kiosk 09:36–09:38"]
    assert sessions[0].started.strftime("%Y-%m-%d %H:%M") == "2026-11-17 09:36"  # UTC+7


def test_a_session_shows_the_guests_words_joined_and_what_trend_did(tmp_path):
    session = kiosk_sessions.find(_home(tmp_path))[0]
    lines = kiosk_sessions.timeline(session.path)
    assert lines == [
        ("09:36:20", "Khách", "Order ly cà phê nhé"),
        ("09:36:22", "Công cụ", 'await tools.kiosk_menu({queries:["cà phê"]})'),
        ("09:36:25", "Codex", "Bạn muốn cà phê sữa không ạ?"),
    ]


def test_tui_runs_the_rust_monitor_when_it_is_built_and_the_curses_one_otherwise(
    tmp_path, monkeypatch
):
    from scripts import kiosk_monitor

    class Replaced(Exception):  # `execv` does not return
        pass

    started = []

    def execv(path, argv):
        started.append((path, argv))
        raise Replaced

    binary = tmp_path / "kiosk-monitor"
    binary.write_text("")
    monkeypatch.setattr(kiosk_sessions, "RUST_MONITOR", binary)
    monkeypatch.setattr(kiosk_sessions.os, "execv", execv)
    ran = []
    monkeypatch.setattr(kiosk_monitor, "main", lambda: ran.append("curses") or 0)
    with pytest.raises(Replaced):
        kiosk_sessions.main(["tui", "--home", str(tmp_path / "home")])
    assert started[0][0] == str(binary)
    assert started[0][1][-2:] == ["--home", str(tmp_path / "home")]
    assert "--runtime" in started[0][1]
    assert ran == []

    kiosk_sessions.main(["tui", "--python"])  # asked for: the curses monitor
    monkeypatch.setattr(kiosk_sessions, "RUST_MONITOR", tmp_path / "not-built")
    kiosk_sessions.main(["tui"])  # not built: the curses monitor
    assert ran == ["curses", "curses"]
    assert len(started) == 1


def test_a_spoken_phone_is_masked_in_the_monitor(tmp_path, capsys):
    home = tmp_path / "codex-home"
    tid = "01a1e75c-0000-7000-8000-000000000002"
    at = "2026-11-26T02:36:2"
    _write(
        home / "sessions" / "2026" / f"rollout-2026-11-26T09-36-13-{tid}.jsonl",
        [
            {
                "timestamp": at + "0.000Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "name": "kiosk_customer",
                    "arguments": json.dumps({"phone": "0912000185", "action": "find"}),
                },
            },
            {
                "timestamp": at + "1.000Z",
                "type": "response_item",
                "payload": {
                    "type": "custom_tool_call",
                    "name": "exec",
                    "input": 'await tools.kiosk_customer({phone: "0912 000 185", action: "find"})',
                },
            },
            {
                "timestamp": at + "2.000Z",
                "type": "realtime_item",
                "payload": {
                    "type": "transcript_segment",
                    "role": "user",
                    "text": "Số mình là 0912.000.185 nhé",
                },
            },
        ],
    )
    lines = kiosk_sessions.timeline(kiosk_sessions.find(home)[0].path)
    assert [who for _, who, _ in lines] == ["Công cụ", "Công cụ", "Khách"]
    assert all("···185" in text for _, _, text in lines)
    kiosk_sessions.main(["show", "1", "--home", str(home)])
    printed = capsys.readouterr().out
    assert "···185" in printed
    for whole in ("0912000185", "0912 000 185", "0912.000.185", "912000"):
        assert whole not in printed
