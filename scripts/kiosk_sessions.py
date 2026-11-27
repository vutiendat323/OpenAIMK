"""Read kiosk conversations: what the guest said, what Trend said and what Codex did.

The kiosk runs Codex with its own home (`.runtime/codex-home`, see `codex_voice.py`), so
`codex resume` on the owner's account never lists them. Since 2026-11-17 a thread that served a
guest stays unarchived there: `CODEX_HOME=.runtime/codex-home codex resume` lists it. This reads
the rollout files (active and archived), read-only.

    .venv/bin/python scripts/kiosk_sessions.py              # the newest 20 sessions
    .venv/bin/python scripts/kiosk_sessions.py show 1       # the newest one, in full
    .venv/bin/python scripts/kiosk_sessions.py show 09:36   # the session that started then
    .venv/bin/python scripts/kiosk_sessions.py show 09:36 --chat  # only the guest and Trend talking
    .venv/bin/python scripts/kiosk_sessions.py tui          # live monitor
    .venv/bin/python scripts/kiosk_sessions.py tui --python # the curses monitor, not the Rust one

`tui` runs the Rust monitor (`tools/kiosk-monitor`, built with `cargo build --release
--manifest-path tools/kiosk-monitor/Cargo.toml`) when it is built, otherwise
`scripts/kiosk_monitor.py` (curses), which shows the same screens.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
HOME = ROOT / ".runtime" / "codex-home"
RUST_MONITOR = ROOT / "tools" / "kiosk-monitor" / "target" / "release" / "kiosk-monitor"
KIOSK_TZ = ZoneInfo("Asia/Ho_Chi_Minh")  # the timezone Codex reports for kiosk threads
PREFIX = "rollout-"
STAMP = "%Y-%m-%dT%H-%M-%S"  # the start time in a rollout file name, local time
# A guest's phone number (2026-11-26) shows as its last 3 digits: the kiosk_customer argument,
# and a mobile number in what was said. Tool results keep theirs (the shop's own hotline).
PHONE_ARGUMENT = re.compile(r"""(["']?phone["']?\s*:\s*)(["'])(.*?)\2""")
SPOKEN_PHONE = re.compile(r"(?<!\d)0[35789](?:[ .-]?\d){8}(?!\d)")


@dataclass(frozen=True)
class Session:
    id: str
    name: str
    started: datetime
    path: Path
    archived: bool


def find(home: Path = HOME) -> list[Session]:
    """Every kiosk thread in *home*, newest first."""
    names = {}
    index = home / "session_index.jsonl"
    if index.exists():
        for line in index.read_text().splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            names[entry.get("id")] = entry.get("thread_name") or ""
    sessions = []
    files = [(p, False) for p in (home / "sessions").rglob(f"{PREFIX}*.jsonl")]
    files += [(p, True) for p in (home / "archived_sessions").glob(f"{PREFIX}*.jsonl")]
    for path, archived in files:
        stem = path.stem[len(PREFIX) :]
        try:
            started = datetime.strptime(stem[:19], STAMP).replace(tzinfo=KIOSK_TZ)
        except ValueError:
            continue
        thread = stem[20:]
        sessions.append(Session(thread, names.get(thread, ""), started, path, archived))
    return sorted(sessions, key=lambda s: s.started, reverse=True)


def _clock(timestamp: str) -> str:
    try:
        moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return "--:--:--"
    return moment.astimezone(KIOSK_TZ).strftime("%H:%M:%S")


def _text(content) -> str:
    return " ".join(c.get("text", "") for c in content or [] if isinstance(c, dict)).strip()


def _last_digits(number: str) -> str:
    return "···" + re.sub(r"\D", "", number)[-3:]


def mask_phone(who: str, text: str) -> str:
    """*text* with a guest's phone number cut to its last 3 digits."""
    if who == "Kết quả":
        return text
    if "kiosk_customer" in text:
        text = PHONE_ARGUMENT.sub(lambda m: m[1] + m[2] + _last_digits(m[3]) + m[2], text)
    return SPOKEN_PHONE.sub(lambda m: _last_digits(m[0]), text)


def timeline(path: Path) -> list[tuple[str, str, str]]:
    """(time, who, text) in order; spoken fragments of one speaker are joined."""
    lines: list[tuple[str, str, str]] = []
    spoken = None  # the speaker of the last line, while it is still being spoken
    for raw in path.read_text().splitlines():
        try:
            record = json.loads(raw)
        except ValueError:
            continue
        payload = record.get("payload") or {}
        kind, at = payload.get("type"), _clock(str(record.get("timestamp", "")))
        if kind == "transcript_segment":
            who = "Khách" if payload.get("role") == "user" else "Trend"
            text = " ".join(str(payload.get("text", "")).split())
            if spoken == who and lines:
                first, _, before = lines[-1]
                lines[-1] = (first, who, f"{before} {text}".strip())
            elif text:
                lines.append((at, who, text))
                spoken = who
            continue
        if kind == "message" and payload.get("role") == "assistant":
            line = (at, "Codex", _text(payload.get("content")))
        elif kind == "message" and payload.get("role") == "user":
            text = _text(payload.get("content"))
            if not text or text.startswith("<"):  # environment context, not the kiosk
                continue
            line = (at, "Kiosk", text)
        elif kind == "custom_tool_call":
            line = (at, "Công cụ", str(payload.get("input", "")).strip())
        elif kind == "function_call":
            line = (at, "Công cụ", f"{payload.get('name')} {payload.get('arguments', '')}")
        elif kind in ("custom_tool_call_output", "function_call_output"):
            output = payload.get("output")
            text = _text(output) if isinstance(output, list) else str(output or "")
            line = (at, "Kết quả", " ".join(text.split()))
        else:
            continue
        lines.append(line)
        spoken = None
    # Masked after joining: a number may arrive in several spoken fragments.
    return [(at, who, mask_phone(who, text)) for at, who, text in lines]


def _pick(sessions: list[Session], key: str) -> Session | None:
    if key.isdigit() and 1 <= int(key) <= len(sessions):
        return sessions[int(key) - 1]
    for s in sessions:
        if s.started.strftime("%H:%M") == key or s.id.startswith(key):
            return s
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kiosk conversations (read-only).")
    parser.add_argument("command", nargs="?", default="list", choices=("list", "show", "tui"))
    parser.add_argument("session", nargs="?", help="number from the list, HH:MM or thread id")
    parser.add_argument("-n", type=int, default=20, help="sessions to list (default 20)")
    parser.add_argument("--full", action="store_true", help="do not shorten tool results")
    parser.add_argument("--chat", action="store_true", help="only what the guest and Trend said")
    parser.add_argument("--home", type=Path, default=HOME)
    parser.add_argument("--python", action="store_true", help="tui: the curses monitor")
    args = parser.parse_args(argv)
    if args.command == "tui":
        if not args.python:
            if RUST_MONITOR.exists():
                command = [str(RUST_MONITOR), "--runtime", str(ROOT / ".runtime")]
                os.execv(command[0], [*command, "--home", str(args.home)])
            print(
                "Chưa có bản Rust (nhanh hơn): cargo build --release "
                "--manifest-path tools/kiosk-monitor/Cargo.toml",
                file=sys.stderr,
            )
        try:
            from scripts import kiosk_monitor
        except ImportError:  # run as a script: its own directory is on sys.path
            import kiosk_monitor
        return kiosk_monitor.main()
    sessions = find(args.home)
    if args.command == "list":
        for number, s in enumerate(sessions[: args.n], start=1):
            words = sum(1 for _, who, _ in timeline(s.path) if who == "Khách")
            print(
                f"{number:3}  {s.started:%m-%d %H:%M}  {s.name or '(không tên)':32}  "
                f"khách nói {words:2} lần  {s.id}"
            )
        return 0
    chosen = _pick(sessions, args.session or "1")
    if chosen is None:
        print(f"Không tìm thấy phiên {args.session!r}", file=sys.stderr)
        return 1
    print(f"{chosen.name or '(không tên)'}  bắt đầu {chosen.started:%Y-%m-%d %H:%M}")
    print(f"{chosen.path}\n")
    for at, who, text in timeline(chosen.path):
        if args.chat and who not in ("Khách", "Trend"):
            continue
        if who == "Kết quả" and not args.full and len(text) > 200:
            text = text[:200] + " …"
        print(f"{at}  {who:8} {text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
