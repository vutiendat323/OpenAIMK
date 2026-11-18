"""The kiosk monitor's readers: the undated API log, the voice gate logs and today's orders."""

import json
import sqlite3
from datetime import datetime, timedelta

from scripts import kiosk_monitor as km

TZ = km.TZ


def test_the_api_log_keeps_only_the_current_run_and_dates_its_clock_times(tmp_path):
    log = tmp_path / "kiosk-api.log"
    log.write_text(
        "Kiosk guest session ended at 09:00:00: customer_left\n"  # an earlier run
        "INFO:     Uvicorn running on http://127.0.0.1:8080\n"
        'INFO:     127.0.0.1:1 - "GET /health HTTP/1.1" 200 OK\n'
        "Merchant checkout at 23:59:50 took 3.0 s (ok)\n"
        "Trend's reply audio arrived at 23:59:51 while the speaker was stopped; it is not played\n"
        "ERROR something broke\n"
        "Kiosk guest session ended at 00:00:10: customer_left\n"
    )
    reader = km.ApiLog(log)
    start = datetime(2026, 11, 18, 23, 0, tzinfo=TZ)
    reader.refresh(start)
    assert [(t.strftime("%d %H:%M:%S"), text[:16]) for t, text in reader.entries] == [
        ("18 23:59:50", "Merchant checkou"),
        ("18 23:59:50", "ERROR something "),  # an undated error takes the line before's time
        ("19 00:00:10", "Kiosk guest sess"),  # the clock went back: the next day
    ]
    with log.open("a") as handle:
        handle.write("Kiosk guest found again as track 2 (was 1) at 00:01:00\n")
    reader.refresh(start)
    assert reader.entries[-1][0] == datetime(2026, 11, 19, 0, 1, tzinfo=TZ)
    with log.open("a") as handle:
        handle.write("INFO:     Uvicorn running on http://127.0.0.1:8080\n")
        handle.write("Merchant checkout at 00:05:00 took 1.0 s (ok)\n")
    reader.refresh(start)
    assert [text[:17] for _, text in reader.entries] == ["Merchant checkout"]


def test_repeated_merchant_rejections_are_counted_once():
    lines = [
        "Merchant GET /orders/ab rejected at 11:38:15 with HTTP 400",
        "A guest turn cut Trend off at 11:38:18; 100 ms of the reply dropped",
        "Merchant GET /orders/ab rejected at 11:38:26 with HTTP 400",
        "A guest turn cut Trend off at 11:38:44; 460 ms of the reply dropped",
    ]
    assert km.collapse(lines) == [
        (lines[0], 2),
        (lines[1], 1),
        (lines[3], 1),  # not consecutive: kept, each cut is its own event
    ]


def test_gate_summary_counts_decisions_and_shows_them_as_runs(tmp_path):
    path = tmp_path / "gate-113814-56.jsonl"
    t = datetime(2026, 11, 18, 11, 38, 14, tzinfo=TZ).timestamp()
    rows = [("silenced_echo", False)] * 3 + [("kept_confirmed", True)] * 2
    path.write_text(
        "".join(
            json.dumps({"t": t + i * 0.08, "reason": r, "accepted": a}) + "\n"
            for i, (r, a) in enumerate(rows)
        )
    )
    summary = km.gate_summary(path)
    assert summary[0] == "gate-113814-56.jsonl: 5 gói 80 ms, cho qua 2 (40 %)"
    assert summary[1] == "  silenced_echo 3, kept_confirmed 2"
    assert summary[3:] == ["  11:38:14  - silenced_echo ×3", "  11:38:14  + kept_confirmed ×2"]


def test_gate_files_are_picked_by_their_start_time(tmp_path):
    for name in ("gate-113752-53.jsonl", "gate-113814-56.jsonl", "gate-114419-62.jsonl"):
        (tmp_path / name).write_text("")
    day = datetime.now(TZ).date()
    first = datetime.combine(day, datetime.min.time(), tzinfo=TZ).replace(hour=11, minute=38)
    found = km.gate_files(tmp_path, first, first + timedelta(minutes=3))
    assert [p.name for p in found] == ["gate-113814-56.jsonl"]


def test_orders_are_today_only_with_payment_and_print_state(tmp_path):
    db_path = tmp_path / "trendcoffee.db"
    db = sqlite3.connect(db_path)
    db.execute("CREATE TABLE orders (id TEXT PRIMARY KEY, quote TEXT, session TEXT, data TEXT)")
    db.execute(
        "CREATE TABLE print_jobs (order_id TEXT PRIMARY KEY, merchant_order_id TEXT, "
        "state TEXT, error TEXT)"
    )

    def order(oid, created, paid):
        data = {
            "created_at": created,
            "vibrating_card": 9,
            "lines": [{"quantity": 1, "name": "Cold Brew Original"}],
            "total_vnd": 52000,
            "payment_status": "paid" if paid else "unverified",
            "payment": {"status": "paid" if paid else "pending"},
            "fulfillment": "at_table",
            "merchant": {"order_slug": "6904b0fb53"},
        }
        db.execute("INSERT INTO orders (id, data) VALUES (?, ?)", (oid, json.dumps(data)))

    order("a", "2026-11-18T04:39:20+00:00", True)  # 11:39 in Vietnam
    order("b", "2026-11-17T16:59:00+00:00", False)  # 23:59 the day before
    db.execute("INSERT INTO print_jobs VALUES ('a', '6904b0fb53', 'completed', '')")
    db.commit()
    db.close()
    found = km.orders_on(db_path, datetime(2026, 11, 18).date())
    assert len(found) == 1
    assert found[0]["created"].strftime("%H:%M:%S") == "11:39:20"
    assert (found[0]["card"], found[0]["paid"], found[0]["print"]) == (9, True, "completed")
    assert found[0]["fulfillment"] == "tại quán" and km.money(found[0]["total"]) == "52.000"


def test_a_session_ends_at_its_last_line_not_when_its_file_was_rewritten():
    started = datetime(2026, 11, 17, 23, 58, 0, tzinfo=TZ)
    lines = [("23:58:05", "Khách", "Cho mình"), ("00:01:30", "Trend", "Dạ")]
    assert km.last_said(started, lines) == datetime(2026, 11, 18, 0, 1, 30, tzinfo=TZ)
    assert km.last_said(started, []) is None


def test_text_is_cut_by_terminal_columns():
    assert km.fit("Cà phê sữa đá", 20) == "Cà phê sữa đá"
    assert km.fit("Cà phê sữa đá", 8) == "Cà phê …"
    assert km.width("Cà") == 2  # a combining accent takes no column


def test_the_distance_gauge_marks_the_guest_and_both_distances():
    bar, scale = km.gauge(0.8, 0.6, 1.0, 41, 2.0)
    assert bar.index("│") == 12 and bar.index("┆") == 20  # 0.6 m and 1.0 m of 2.0 m
    assert bar.index("●") == 16 and set(bar[:16]) <= {"━", "│"}
    assert scale.startswith("0m") and scale.rstrip().endswith("2m")
    assert "●" not in km.gauge(None, 0.6, 1.0, 41, 2.0)[0]


def test_the_distance_chart_puts_each_reading_in_its_row_and_draws_both_distances():
    chart = km.distance_chart([None, 0.5, 0.8, 1.1], 0.6, 1.0, 40, 10, 2.0)
    rows = {line.split("│", 1)[0].strip(): line.split("│", 1)[1] for line in chart[:-1]}
    assert rows["0.4m"].count("●") == 1  # 0.5 m
    assert rows["0.6m"].endswith("◀ mở phiên") and set(rows["0.6m"][:18]) == {"─"}
    assert rows["1.0m"].endswith("◀ giữ phiên") and "●" in rows["1.0m"]  # 1.1 m
    assert rows["0.8m"].count("●") == 1 and rows["1.8m"].strip() == ""
