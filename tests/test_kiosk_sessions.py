"""The staff view of kiosk conversations kept in the kiosk's own Codex home (read-only)."""

import json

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
