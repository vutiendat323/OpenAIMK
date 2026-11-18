"""A live terminal monitor of the kiosk: guest sessions, what was said, the API log, the voice
gate and today's orders, in one screen (curses, standard library only; read-only).

    .venv/bin/python scripts/kiosk_monitor.py
    .venv/bin/python scripts/kiosk_sessions.py tui        # the same

Left: the guest sessions, newest first (● live). Right: the chosen session's chat, full timeline,
its API log lines, its voice gate decisions, today's orders, or the camera's live distance against
the start and stay distances (from `/api/kiosk/status`). Keys are shown at the bottom.

Sources: the Codex rollouts (`kiosk_sessions.find`/`timeline`), `.runtime/kiosk-api.log` from its
last `Uvicorn running` line (the log has no dates: they are counted from the API's start record),
`.runtime/voice-gate/gate-HHMMSS-<track>.jsonl` and `.runtime/trendcoffee.db` opened read-only.
"""

from __future__ import annotations

import contextlib
import curses
import json
import locale
import re
import socket
import sqlite3
import textwrap
import time
import unicodedata
import urllib.request
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

try:  # run as `python scripts/kiosk_monitor.py` or imported as `scripts.kiosk_monitor`
    from scripts import kiosk_sessions
except ImportError:  # pragma: no cover - the script's own directory is on sys.path
    import kiosk_sessions

ROOT = kiosk_sessions.ROOT
RUNTIME = ROOT / ".runtime"
TZ = kiosk_sessions.KIOSK_TZ
TABS = ("Chat", "Đầy đủ", "Log API", "Voice gate", "Đơn hôm nay", "Khoảng cách")
SERVICES = (("API", 8080), ("Visual", 9877), ("Avatar", 8010))
LIVE_S = 20  # a rollout written this recently is a session in progress
REFRESH_S = 2.0
PRESENCE_S = 0.5  # how often the camera's last distance is read from the API
API = "http://127.0.0.1:8080"
CHART_TOP_M = 2.0
SESSIONS_SHOWN = 200
CLOCK = re.compile(r"\bat (\d{2}):(\d{2}):(\d{2})\b")
START_LINE = b"Uvicorn running"
NOISE = ("while the speaker was stopped; it is not played",)


# Text width ------------------------------------------------------------------------------------


def _cell(char: str) -> int:
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def width(text: str) -> int:
    return sum(_cell(c) for c in text)


def fit(text: str, cells: int) -> str:
    """*text* cut to *cells* terminal columns (… when cut)."""
    text = unicodedata.normalize("NFC", text)
    if width(text) <= cells:
        return text
    out, used = [], 0
    for char in text:
        if used + _cell(char) > cells - 1:
            break
        out.append(char)
        used += _cell(char)
    return "".join(out) + "…" if cells > 0 else ""


def wrap(text: str, cells: int) -> list[str]:
    text = unicodedata.normalize("NFC", " ".join(text.split()))
    return textwrap.wrap(text, max(cells, 10)) or [""]


def money(vnd: int) -> str:
    return f"{vnd:,}".replace(",", ".")


def collapse(lines) -> list[tuple[str, int]]:
    """Lines as (first line, count): lines that differ only in their numbers are counted on the
    first one when they follow each other, and wherever they are for a merchant rejection (the
    API retries an order the merchant no longer has every ten seconds)."""
    out: list[tuple[str, int]] = []
    first: dict[str, int] = {}
    last_key = None
    for text in lines:
        key = re.sub(r"\d+", "#", text)
        repeated = first.get(key) if "rejected" in text else None
        if repeated is None and out and key == last_key:
            repeated = len(out) - 1
        if repeated is not None:
            out[repeated] = (out[repeated][0], out[repeated][1] + 1)
        else:
            first.setdefault(key, len(out))
            out.append((text, 1))
        last_key = key
    return out


# API log ---------------------------------------------------------------------------------------


@dataclass
class ApiLog:
    """The current API run's lines that carry a clock time ("… at HH:MM:SS …"), with dates.

    The log has no dates. Lines are dated from the API's start record (`kiosk-api.json`, written
    when the launcher starts it); a clock that goes back more than six hours is the next day.
    """

    path: Path
    start: datetime | None = None
    entries: list[tuple[datetime, str]] = field(default_factory=list)
    _offset: int = 0
    _last: datetime | None = None
    _rest: bytes = b""

    def refresh(self, started: datetime | None) -> None:
        try:
            size = self.path.stat().st_size
        except OSError:
            self.entries, self._offset = [], 0
            return
        if size < self._offset or self._offset == 0 or started != self.start:
            data = self.path.read_bytes()
            begin = data.rfind(START_LINE)
            begin = data.rfind(b"\n", 0, begin) + 1 if begin >= 0 else 0
            self.start, self.entries, self._last, self._rest = started, [], None, b""
            self._feed(data[begin:])
            self._offset = size
            return
        if size > self._offset:
            with self.path.open("rb") as handle:
                handle.seek(self._offset)
                chunk = handle.read(size - self._offset)
            self._offset = size
            if START_LINE in chunk:  # restarted: only the new run counts
                self._offset = 0
                self.refresh(started)
                return
            self._feed(chunk)

    def _feed(self, chunk: bytes) -> None:
        data = self._rest + chunk
        lines = data.split(b"\n")
        self._rest = lines.pop()
        base = (self.start or datetime.now(TZ)).date()
        for raw in lines:
            text = raw.decode("utf-8", "replace").rstrip()
            if not text or text.startswith("INFO:") or any(n in text for n in NOISE):
                continue
            match = CLOCK.search(text)
            if match:
                h, m, s = map(int, match.groups())
                moment = datetime.combine(
                    self._last.date() if self._last else base,
                    datetime.min.time().replace(hour=h, minute=m, second=s),
                    tzinfo=TZ,
                )
                if self._last and moment < self._last - timedelta(hours=6):
                    moment += timedelta(days=1)
                self._last = moment
                self.entries.append((moment, text))
            elif self._last and ("ERROR" in text or "Traceback" in text or "Error" in text):
                self.entries.append((self._last, text))

    def between(self, first: datetime, last: datetime) -> list[tuple[datetime, str]]:
        return [(t, text) for t, text in self.entries if first <= t <= last]


def api_started() -> datetime | None:
    """When the launcher last started the API (its record's time), or None."""
    try:
        return datetime.fromtimestamp((RUNTIME / "kiosk-api.json").stat().st_mtime, TZ)
    except OSError:
        return None


# Voice gate ------------------------------------------------------------------------------------


GATE_NAME = re.compile(r"gate-(\d{2})(\d{2})(\d{2})-(\w+)\.jsonl$")


def gate_files(folder: Path, first: datetime, last: datetime) -> list[Path]:
    """The gate logs that started inside [first, last]; a file's date is its modification day."""
    found = []
    for path in sorted(folder.glob("gate-*.jsonl")):
        match = GATE_NAME.search(path.name)
        if not match:
            continue
        h, m, s = map(int, match.groups()[:3])
        day = datetime.fromtimestamp(path.stat().st_mtime, TZ).date()
        started = datetime.combine(day, datetime.min.time(), tzinfo=TZ).replace(
            hour=h, minute=m, second=s
        )
        if first <= started <= last:
            found.append(path)
    return found


def gate_summary(path: Path) -> list[str]:
    """Packet counts per decision, then the decisions as runs over time."""
    rows = []
    for line in path.read_text(errors="replace").splitlines():
        with contextlib.suppress(ValueError):
            rows.append(json.loads(line))
    if not rows:
        return [f"{path.name}: trống"]
    accepted = sum(1 for r in rows if r.get("accepted"))
    reasons = Counter(str(r.get("reason")) for r in rows)
    out = [
        f"{path.name}: {len(rows)} gói 80 ms, cho qua {accepted} ({100 * accepted // len(rows)} %)",
        "  " + ", ".join(f"{reason} {count}" for reason, count in reasons.most_common()),
        "",
    ]
    run_start, run_reason, run_accepted, count = None, None, False, 0
    for row in rows + [{"t": None, "reason": None}]:
        reason = row.get("reason")
        if reason != run_reason:
            if run_reason is not None and run_start is not None:
                clock = datetime.fromtimestamp(run_start, TZ).strftime("%H:%M:%S")
                mark = "+" if run_accepted else "-"
                out.append(f"  {clock}  {mark} {run_reason} ×{count}")
            run_start, run_reason, count = row.get("t"), reason, 0
            run_accepted = bool(row.get("accepted"))
        count += 1
    return out


# Orders ----------------------------------------------------------------------------------------


def orders_on(db_path: Path, day: date) -> list[dict]:
    """The day's orders (kiosk time), newest first, from the database opened read-only."""
    if not db_path.exists():
        return []
    try:
        db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return []
    try:
        rows = db.execute(
            "SELECT o.id, o.data, p.state, p.error FROM orders o"
            " LEFT JOIN print_jobs p ON p.order_id = o.id"
            " ORDER BY json_extract(o.data,'$.created_at') DESC LIMIT 300"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        db.close()
    found = []
    for _, data, print_state, print_error in rows:
        try:
            order = json.loads(data)
            created = datetime.fromisoformat(order["created_at"]).astimezone(TZ)
        except (ValueError, KeyError, TypeError):
            continue
        if created.date() != day:
            continue
        payment = order.get("payment") or {}
        found.append(
            {
                "created": created,
                "card": order.get("vibrating_card"),
                "lines": ", ".join(
                    f"{line.get('quantity', 1)}x {line.get('name', '?')}"
                    for line in order.get("lines", [])
                ),
                "total": order.get("total_vnd") or 0,
                "paid": order.get("payment_status") == "paid",
                "payment": payment.get("status") or order.get("payment_status") or "?",
                "fulfillment": {"takeaway": "mang đi", "at_table": "tại quán"}.get(
                    order.get("fulfillment"), order.get("fulfillment") or ""
                ),
                "slug": (order.get("merchant") or {}).get("order_slug") or "",
                "print": f"{print_state}{' ' + print_error if print_error else ''}"
                if print_state
                else "",
            }
        )
    return found


# Presence (Visual camera distance) -------------------------------------------------------------


def api_json(path: str) -> dict | None:
    """A GET on the local API (read-only), or None."""
    try:
        with urllib.request.urlopen(API + path, timeout=0.5) as response:
            return json.loads(response.read())
    except (OSError, ValueError):
        return None


def gauge(distance: float | None, start: float, stay: float, cells: int, top: float) -> list[str]:
    """A 0..top metre bar: the nearest person (●), the start distance (│) and the stay distance (┆)."""
    cells = max(cells, 20)

    def column(metres: float) -> int:
        return min(cells - 1, max(0, round(metres / top * (cells - 1))))

    bar = ["─"] * cells
    bar[column(start)], bar[column(stay)] = "│", "┆"
    if distance:
        for x in range(column(distance)):
            if bar[x] == "─":
                bar[x] = "━"
        bar[column(distance)] = "●"
    scale = [" "] * cells
    for metres in [i / 2 for i in range(int(top * 2) + 1)]:
        label = f"{metres:g}m"
        x = min(column(metres), cells - len(label))
        scale[x : x + len(label)] = label
    return ["".join(bar), "".join(scale)]


def distance_chart(
    samples: list[float | None], start: float, stay: float, cells: int, rows: int, top: float
) -> list[str]:
    """The last distances as a chart, newest on the right; ─ is the start distance, ┄ the stay
    distance, a blank column a reading with nobody in front of the camera. A row is labelled
    with its lower bound and holds the distances from it up to the next row's."""
    columns = max(cells - 22, 10)
    shown = [None] * (columns - len(samples[-columns:])) + list(samples[-columns:])
    step = top / rows
    out = []
    for r in range(rows):
        low = top - (r + 1) * step
        high = low + step
        line = []
        for value in shown:
            if value and low <= min(value, top - 1e-9) < high:
                line.append("●")
            elif low <= start < high:
                line.append("─")
            elif low <= stay < high:
                line.append("┄")
            else:
                line.append(" ")
        mark = (
            " ◀ mở phiên" if low <= start < high else " ◀ giữ phiên" if low <= stay < high else ""
        )
        out.append(f"{low:4.1f}m │" + "".join(line) + mark)
    out.append("      └" + "─" * columns)
    return out


# Model -----------------------------------------------------------------------------------------


@dataclass
class Row:
    session: kiosk_sessions.Session
    ended: datetime
    guest_turns: int
    live: bool


class Monitor:
    def __init__(self, home: Path = kiosk_sessions.HOME, runtime: Path = RUNTIME) -> None:
        self.home, self.runtime = home, runtime
        self.log = ApiLog(runtime / "kiosk-api.log")
        self._timelines: dict[Path, tuple[tuple[float, int], list]] = {}
        self.rows: list[Row] = []
        self.orders: list[dict] = []
        self.services: list[tuple[str, int, bool]] = []
        self.refreshed = 0.0
        self.presence: dict | None = None  # the API's presence diagnostics
        self.timing: dict = {}
        self.distances: deque[float | None] = deque(maxlen=600)  # 5 minutes at PRESENCE_S
        self.polled = 0.0

    def poll_presence(self) -> None:
        status = api_json("/api/kiosk/status")
        self.presence = (status or {}).get("presence") if status else None
        if self.presence is not None:
            self.presence["session_active"] = bool(status.get("session_active"))
            last = self.presence.get("last") or {}
            value = last.get("distance_m")
            self.distances.append(value if isinstance(value, (int, float)) and value > 0 else None)
        else:
            self.distances.append(None)
        self.polled = time.monotonic()

    def timeline(self, path: Path) -> list[tuple[str, str, str]]:
        try:
            stat = path.stat()
        except OSError:
            return []
        key = (stat.st_mtime, stat.st_size)
        cached = self._timelines.get(path)
        if cached and cached[0] == key:
            return cached[1]
        lines = kiosk_sessions.timeline(path)
        self._timelines[path] = (key, lines)
        return lines

    def refresh(self) -> None:
        now = datetime.now(TZ)
        rows = []
        for session in kiosk_sessions.find(self.home)[:SESSIONS_SHOWN]:
            try:
                written = datetime.fromtimestamp(session.path.stat().st_mtime, TZ)
            except OSError:
                continue
            lines = self.timeline(session.path)
            turns = sum(1 for _, who, _ in lines if who == "Khách")
            live = not session.archived and (now - written).total_seconds() < LIVE_S
            rows.append(Row(session, last_said(session.started, lines) or written, turns, live))
        self.rows = rows
        self.log.refresh(api_started())
        self.orders = orders_on(self.runtime / "trendcoffee.db", now.date())
        self.services = [(name, port, _listening(port)) for name, port in SERVICES]
        self.timing = ((api_json("/api/kiosk/timing") or {}).get("values")) or self.timing
        self.refreshed = time.monotonic()

    # Right pane content: lists of (text, style) lines ---------------------------------------

    def lines(self, tab: int, row: Row | None, cells: int) -> list[tuple[str, str]]:
        if tab == 4:
            return self._orders(row, cells)
        if tab == 5:
            return self._presence(cells)
        if row is None:
            return [("Chưa có phiên nào.", "dim")]
        first = row.session.started - timedelta(seconds=5)
        last = row.ended + timedelta(seconds=60)
        head = [
            (
                f"Phiên {row.session.started:%d/%m %H:%M:%S} – {row.ended:%H:%M:%S}"
                f"  ·  khách nói {row.guest_turns} lần  ·  {row.session.name or '(không tên)'}",
                "title",
            ),
            (str(row.session.path), "dim"),
            ("", ""),
        ]
        if tab in (0, 1):
            return head + self._timeline(row, tab == 0, cells)
        if tab == 2:
            if self.log.start is None or row.ended < self.log.start:
                return head + [
                    ("Phiên này trước lần khởi động API hiện tại: log API không có ngày,", "dim"),
                    ("nên không lọc được dòng của nó.", "dim"),
                ]
            found = self.log.between(first, last)
            if not found:
                return head + [("Không có dòng log nào trong khoảng giờ của phiên.", "dim")]
            out = []
            for text, repeats in collapse(text for _, text in found):
                style = "bad" if ("ERROR" in text or "rejected" in text) else ""
                if "Kiosk guest" in text:
                    style = "guest"
                elif "Merchant checkout" in text:
                    style = "codex"
                if repeats > 1:
                    text += f"   (lặp lại ×{repeats})"
                for part in wrap(text, cells):
                    out.append((part, style))
            return head + out
        files = gate_files(self.runtime / "voice-gate", first, last)
        if not files:
            return head + [
                ("Không có log voice gate cho phiên này (chỉ giữ 30 file mới nhất).", "dim")
            ]
        out = [("+ cho qua   - chặn   (mỗi dòng: một chuỗi gói cùng quyết định)", "dim"), ("", "")]
        for path in files:
            for text in gate_summary(path):
                style = "good" if " + " in text else "bad" if " - " in text else "title"
                out.append((fit(text, cells), style if text.startswith("  ") else "title"))
            out.append(("", ""))
        return head + out

    def _timeline(self, row: Row, chat: bool, cells: int) -> list[tuple[str, str]]:
        styles = {"Khách": "guest", "Trend": "trend", "Codex": "codex", "Công cụ": "tool"}
        out = []
        for at, who, text in self.timeline(row.session.path):
            if chat and who not in ("Khách", "Trend"):
                continue
            if who == "Kết quả" and len(text) > 300:
                text = text[:300] + " …"
            prefix = f"{at}  {who:8} "
            parts = wrap(text, cells - len(prefix))
            style = styles.get(who, "dim")
            out.append((prefix + parts[0], style))
            out += [(" " * len(prefix) + part, style) for part in parts[1:]]
        return out or [("Phiên này chưa có lời nào.", "dim")]

    def _orders(self, row: Row | None, cells: int) -> list[tuple[str, str]]:
        paid = sum(1 for o in self.orders if o["paid"])
        out = [(f"Đơn hôm nay: {len(self.orders)}, đã trả tiền {paid}", "title"), ("", "")]
        for order in self.orders:
            mine = row is not None and (
                row.session.started <= order["created"] <= row.ended + timedelta(seconds=30)
            )
            style = (
                "good" if order["paid"] else "bad" if order["print"].startswith("abandon") else ""
            )
            text = (
                f"{order['created']:%H:%M:%S}  thẻ {order['card'] or '-':>2}  "
                f"{money(order['total']):>9}đ  {order['payment']:<9} {order['fulfillment']:<8} "
                f"{order['lines']}"
            )
            out.append((fit(text + ("  ◀ phiên này" if mine else ""), cells), style))
            detail = f"          bên quán {order['slug'] or '-'}   in: {order['print'] or '-'}"
            out.append((fit(detail, cells), "dim"))
        if not self.orders:
            out.append(("Chưa có đơn nào hôm nay.", "dim"))
        return out

    def _presence(self, cells: int) -> list[tuple[str, str]]:
        p = self.presence
        if p is None:
            return [("Không đọc được /api/kiosk/status: API chưa chạy?", "bad")]
        start = float(p.get("threshold_m") or self.timing.get("presence_distance_m") or 0.6)
        stay = float(p.get("stay_m") or self.timing.get("presence_stay_m") or 1.0)
        enter = self.timing.get("enter_seconds", p.get("enter_seconds"))
        leave = self.timing.get("leave_seconds")
        last = p.get("last") or {}
        distance = self.distances[-1] if self.distances else None
        top = max(CHART_TOP_M, stay + 0.5)
        if distance is None:
            where, style = "không có ai trước camera", "dim"
        elif distance < start:
            where, style = "trong vùng MỞ PHIÊN", "good"
        elif distance < stay:
            where, style = "vùng GIỮ PHIÊN (chỉ giữ phiên đang mở, không mở phiên mới)", "codex"
        else:
            where, style = "NGOÀI vùng (khách trong phiên ở đây quá lâu là rời đi)", "bad"
        session = (
            f"đang mở, khách track {p.get('track_id')}"
            if p.get("active") or p.get("session_active")
            else "không có phiên"
        )
        out = [
            ("Camera (Visual): người gần nhất so với hai mốc khoảng cách", "title"),
            ("", ""),
            (
                f"Gần nhất: {f'{distance:.2f} m' if distance else '—'}   →  {where}",
                style,
            ),
            (
                f"Phiên: {session}   ·   lần đo cuối: {last.get('event', '?')}, "
                f"track {last.get('track')}, trễ {last.get('age_s')} s",
                "",
            ),
            ("", ""),
        ]
        out += [(line, "trend") for line in gauge(distance, start, stay, cells - 2, top)]
        out += [
            ("", ""),
            (
                f"│ Khoảng cách (mở phiên) {start:.2f} m: đứng gần hơn mức này "
                f"{enter} s thì mở phiên",
                "good",
            ),
            (
                f"┆ Khoảng cách giữ phiên {stay:.2f} m: khách trong phiên lùi xa hơn mức này "
                f"{leave} s thì tính là rời đi",
                "codex",
            ),
            ("", ""),
            (f"Khoảng cách 5 phút gần nhất (mỗi cột {PRESENCE_S:g} s, mới nhất bên phải)", "title"),
        ]
        out += [
            (line, "trend")
            for line in distance_chart(list(self.distances), start, stay, cells, 10, top)
        ]
        reasons = p.get("reasons") or {}
        out += [
            ("", ""),
            (
                "Lý do của các lần đo từ khi API chạy: "
                + ", ".join(f"{k} {v}" for k, v in sorted(reasons.items(), key=lambda i: -i[1])),
                "dim",
            ),
            (
                "Đổi hai mốc: Cài đặt trên màn hình kiosk (mục Bắt đầu phiên / Kết thúc phiên).",
                "dim",
            ),
        ]
        return [(fit(text, cells), style) for text, style in out]

    def header(self) -> str:
        parts = [f"Trend Kiosk  {datetime.now(TZ):%H:%M:%S}"]
        parts += [f"{name} {'●' if up else '○'}" for name, _, up in self.services]
        paid = sum(1 for o in self.orders if o["paid"])
        parts.append(f"Đơn hôm nay {len(self.orders)} (trả {paid})")
        if self.orders:
            newest = self.orders[0]
            parts.append(
                f"Mới nhất {newest['created']:%H:%M} thẻ {newest['card']} {newest['payment']}"
            )
        if self.distances and self.distances[-1]:
            parts.append(f"Gần nhất {self.distances[-1]:.2f} m")
        if any(r.live for r in self.rows):
            parts.append("● khách đang ở kiosk")
        return "  │  ".join(parts)


def last_said(started: datetime, lines: list[tuple[str, str, str]]) -> datetime | None:
    """The time of a session's last line (a rollout file is rewritten long after, e.g. when it
    is unarchived, so its modification time is not the end)."""
    clocks = [at for at, _, _ in lines if re.fullmatch(r"\d{2}:\d{2}:\d{2}", at)]
    if not clocks:
        return None
    h, m, s = map(int, clocks[-1].split(":"))
    end = started.replace(hour=h, minute=m, second=s, microsecond=0)
    return end + timedelta(days=1) if end < started - timedelta(minutes=1) else end


def _listening(port: int) -> bool:
    with socket.socket() as connection:
        connection.settimeout(0.2)
        return connection.connect_ex(("127.0.0.1", port)) == 0


# Screen ----------------------------------------------------------------------------------------


KEYS = "j/k chọn phiên · J/K PgUp/PgDn cuộn · g/G đầu/cuối · Tab hoặc 1-6 đổi mục · f theo dõi · r làm mới · q thoát"


class Screen:
    def __init__(self, stdscr, monitor: Monitor) -> None:
        self.scr, self.m = stdscr, monitor
        self.tab, self.selected, self.scroll, self.follow = 0, None, 0, True
        self.colors = {}

    def setup(self) -> None:
        curses.curs_set(0)
        self.scr.timeout(250)
        self.scr.keypad(True)
        if curses.has_colors():
            curses.start_color()
            with contextlib.suppress(curses.error):
                curses.use_default_colors()
            pairs = {
                "head": (curses.COLOR_BLACK, curses.COLOR_CYAN),
                "guest": (curses.COLOR_CYAN, -1),
                "trend": (curses.COLOR_GREEN, -1),
                "codex": (curses.COLOR_YELLOW, -1),
                "tool": (curses.COLOR_MAGENTA, -1),
                "good": (curses.COLOR_GREEN, -1),
                "bad": (curses.COLOR_RED, -1),
                "title": (curses.COLOR_WHITE, -1),
                "dim": (curses.COLOR_WHITE, -1),
            }
            for number, (name, (fg, bg)) in enumerate(pairs.items(), start=1):
                with contextlib.suppress(curses.error):
                    curses.init_pair(number, fg, bg)
                    self.colors[name] = curses.color_pair(number)
        self.colors["title"] = self.colors.get("title", 0) | curses.A_BOLD
        self.colors["dim"] = self.colors.get("dim", 0) | curses.A_DIM
        self.colors["head"] = self.colors.get("head", curses.A_REVERSE) | curses.A_BOLD

    def put(self, y: int, x: int, text: str, cells: int, style: str = "") -> None:
        with contextlib.suppress(curses.error):
            self.scr.addstr(y, x, fit(text, cells), self.colors.get(style, 0))

    def row_index(self) -> int:
        ids = [r.session.id for r in self.m.rows]
        if self.follow or self.selected not in ids:
            return 0
        return ids.index(self.selected)

    def draw(self) -> None:
        self.scr.erase()
        height, cols = self.scr.getmaxyx()
        if height < 10 or cols < 60:
            self.put(0, 0, "Cửa sổ quá nhỏ (cần ít nhất 60×10).", cols)
            self.scr.refresh()
            return
        self.put(0, 0, fit(" " + self.m.header(), cols - 1).ljust(cols - 1), cols - 1, "head")
        x = 1
        for number, name in enumerate(TABS):
            label = f" {number + 1} {name} "
            self.put(1, x, label, cols - x, "head" if number == self.tab else "dim")
            x += width(label) + 1
        self.put(
            1,
            cols - 16,
            "● theo dõi" if self.follow else "○ theo dõi",
            15,
            "good" if self.follow else "dim",
        )
        left = min(34, cols // 3)
        body = height - 3
        index = self.row_index()
        top = max(0, index - body + 1)
        for line, row in enumerate(self.m.rows[top : top + body]):
            minutes, seconds = divmod(int((row.ended - row.session.started).total_seconds()), 60)
            text = (
                f"{'●' if row.live else ' '} {row.session.started:%d/%m %H:%M}"
                f" {minutes:>2}:{seconds:02}  khách {row.guest_turns:>2}"
            )
            style = "head" if top + line == index else ("good" if row.live else "")
            self.put(2 + line, 0, text.ljust(left), left, style)
        for y in range(2, height - 1):
            self.put(y, left, "│", 1, "dim")
        row = self.m.rows[index] if self.m.rows else None
        cells = cols - left - 2
        lines = self.m.lines(self.tab, row, cells)
        bottom = max(0, len(lines) - body)
        if self.follow:
            self.scroll = bottom
        self.scroll = max(0, min(self.scroll, bottom))
        for line, (text, style) in enumerate(lines[self.scroll : self.scroll + body]):
            self.put(2 + line, left + 2, text, cells, style)
        self.put(height - 1, 0, " " + KEYS, cols - 1, "dim")
        self.scr.refresh()

    def key(self, key: int) -> bool:
        """Handles one key; False quits."""
        height, _ = self.scr.getmaxyx()
        page = max(1, height - 4)
        index = self.row_index()
        if key in (ord("q"), 27):
            return False
        if key in (ord("j"), curses.KEY_DOWN, ord("k"), curses.KEY_UP):
            step = 1 if key in (ord("j"), curses.KEY_DOWN) else -1
            if self.m.rows:
                index = max(0, min(len(self.m.rows) - 1, index + step))
                self.selected = self.m.rows[index].session.id
            self.follow, self.scroll = False, 0
        elif key in (ord("J"), curses.KEY_NPAGE):
            self.follow, self.scroll = False, self.scroll + (page if key == curses.KEY_NPAGE else 3)
        elif key in (ord("K"), curses.KEY_PPAGE):
            self.follow = False
            self.scroll = max(0, self.scroll - (page if key == curses.KEY_PPAGE else 3))
        elif key == ord("g"):
            self.follow, self.scroll = False, 0
        elif key == ord("G"):
            self.scroll = 10**9
        elif key in (ord("\t"), curses.KEY_RIGHT, ord("l")):
            self.tab, self.scroll = (self.tab + 1) % len(TABS), 0
        elif key in (curses.KEY_BTAB, curses.KEY_LEFT, ord("h")):
            self.tab, self.scroll = (self.tab - 1) % len(TABS), 0
        elif ord("1") <= key <= ord(str(len(TABS))):
            self.tab, self.scroll = key - ord("1"), 0
        elif key == ord("f"):
            self.follow = not self.follow
            if not self.follow and self.m.rows:
                self.selected = self.m.rows[index].session.id
        elif key == ord("r"):
            self.m.refresh()
        return True

    def run(self) -> None:
        self.setup()
        self.m.refresh()
        while True:
            if time.monotonic() - self.m.refreshed >= REFRESH_S:
                self.m.refresh()
            if time.monotonic() - self.m.polled >= PRESENCE_S:
                self.m.poll_presence()
            self.draw()
            key = self.scr.getch()
            if key != -1 and not self.key(key):
                return


def main(argv: list[str] | None = None) -> int:
    locale.setlocale(locale.LC_ALL, "")
    monitor = Monitor()
    try:
        curses.wrapper(lambda stdscr: Screen(stdscr, monitor).run())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
