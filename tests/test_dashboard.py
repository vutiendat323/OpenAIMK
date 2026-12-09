import json
import sqlite3
from datetime import date

import pytest
from fastapi.testclient import TestClient
from test_service import line

from scripts.backfill_sales_history import backfill
from trendcoffee.api import create_app
from trendcoffee.dashboard import (
    charged,
    list_orders,
    method_of,
    overview,
    parse_range,
    sales_record,
)
from trendcoffee.merchant import MerchantClient
from trendcoffee.service import ServiceError


def shop(monkeypatch, remote):
    client = MerchantClient()
    monkeypatch.setattr(client, "validate", lambda remote, order: None)
    monkeypatch.setattr(client, "payable", lambda remote, order: 45000)
    order = {
        "id": "o1",
        "created_at": "2026-12-04T03:00:00+00:00",
        "merchant": {"order_slug": "s1"},
    }
    return client.payment(remote, order)


@pytest.mark.parametrize("method", ["cash", "credit-card", "bank-transfer", "point"])
def test_a_paid_payment_keeps_the_shops_method(monkeypatch, method):
    remote = {"status": "paid", "payment": {"amount": 45000, "paymentMethod": method}}
    assert shop(monkeypatch, remote)["shop_method"] == method


def test_an_unpaid_payment_has_no_shop_method(monkeypatch):
    assert "shop_method" not in shop(monkeypatch, {"status": "pending", "payment": {}})


def paid_order(svc, paid=True):
    token = svc.new_session()
    quote = svc.quote(token, [line(quantity=2, note="ít đá")], fulfillment="takeaway")
    order = svc.submit(token, quote["id"], quote["confirmation_token"], True)
    if paid:
        svc.staff_update(order["id"], payment_status="paid")
    return order


def expire_all(svc):
    with svc.store.connect(write=True) as db:
        db.execute("UPDATE sessions SET expires=0")


def kept(svc):
    with svc.store.connect() as db:
        return [json.loads(r[0]) for r in db.execute("SELECT data FROM sales_history")]


def test_the_purge_keeps_paid_orders_without_guest_data(svc):
    order, unpaid = paid_order(svc), paid_order(svc, paid=False)
    expire_all(svc)
    svc.new_session()
    [record] = kept(svc)
    assert record["id"] == order["id"] != unpaid["id"]
    assert (record["charged_vnd"], record["method"]) == (60000, "bank")
    assert record["lines"] == [
        {"name": "Cà phê sữa", "quantity": 2, "options": {}, "subtotal_vnd": 60000}
    ]
    assert not {"session", "member", "order_note"} & set(record)
    assert "ít đá" not in json.dumps(record, ensure_ascii=False)
    with svc.store.connect() as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0


def test_an_order_that_cannot_be_copied_stays_and_a_session_still_starts(svc):
    order = paid_order(svc)
    with svc.store.connect(write=True) as db:
        db.execute(
            "UPDATE orders SET data=? WHERE id=?", ('{"payment_status":"paid"}', order["id"])
        )
    expire_all(svc)
    assert svc.new_session()
    with svc.store.connect() as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 1


@pytest.mark.parametrize(
    "order, method",
    [
        ({"payment": {"shop_method": "cash"}, "payment_method": "vietqr"}, "cash"),
        ({"payment": {"shop_method": "credit-card"}}, "card"),
        ({"payment": {"shop_method": "point"}}, "xu"),
        ({"payment": {}, "payment_method": "xu"}, "xu"),
        ({}, "bank"),
    ],
)
def test_the_method_is_the_shops_when_known(order, method):
    assert method_of(order) == method


@pytest.mark.parametrize(
    "order, amount",
    [
        ({"payment": {"amount_vnd": 41000}, "payable_vnd": 42000, "total_vnd": 45000}, 41000),
        ({"payable_vnd": 42000, "total_vnd": 45000}, 42000),
        ({"payment": None, "total_vnd": 45000}, 45000),
    ],
)
def test_the_charged_amount(order, amount):
    assert charged(order) == amount


def stored(svc, ident, created_at, paid=True, **extra):
    data = {
        "id": ident,
        "created_at": created_at,
        "total_vnd": 45000,
        "payment_status": "paid" if paid else "unverified",
        "lines": [{"name": "Trà Đào Nhãn", "quantity": 1, "subtotal_vnd": 45000}],
        **extra,
    }
    with svc.store.connect(write=True) as db:
        db.execute(
            "INSERT OR REPLACE INTO orders (id, data) VALUES (?,?)", (ident, json.dumps(data))
        )
    return data


DAY = date(2026, 12, 4)


def test_days_follow_vietnam_midnight(svc):
    stored(svc, "late", "2026-12-03T16:59:59+00:00")  # 03/12 23:59:59 in Vietnam
    stored(svc, "early", "2026-12-03T17:00:00+00:00")  # 04/12 00:00:00
    result = overview(svc.store, date(2026, 12, 3), DAY)
    assert [(r["key"], r["orders"]) for r in result["rows"]] == [
        ("2026-12-03", 1),
        ("2026-12-04", 1),
    ]


def test_totals_count_paid_orders_by_method_and_one_day_is_by_hour(svc):
    stored(svc, "a", "2026-12-04T02:00:00+00:00", payment={"amount_vnd": 40000})
    stored(svc, "b", "2026-12-04T02:30:00+00:00", payment_method="xu")
    stored(svc, "c", "2026-12-04T03:00:00+00:00", paid=False)
    result = overview(svc.store, DAY, DAY)
    assert (result["group"], len(result["rows"]), result["unpaid_orders"]) == ("hour", 24, 1)
    assert (result["totals"]["orders"], result["totals"]["revenue_vnd"]) == (2, 85000)
    assert result["totals"]["methods"]["bank"] == {"orders": 1, "revenue_vnd": 40000}
    assert result["totals"]["methods"]["xu"] == {"orders": 1, "revenue_vnd": 45000}
    assert result["totals"]["methods"]["cash"] == {"orders": 0, "revenue_vnd": 0}
    assert result["rows"][9]["orders"] == 2  # 02:00 UTC is 09:00 in Vietnam


def test_an_order_both_stored_and_kept_counts_once_and_kept_ones_show(svc):
    live = stored(svc, "a", "2026-12-04T02:00:00+00:00")
    old = {**live, "id": "gone"}
    with svc.store.connect(write=True) as db:
        for order in (live, old):
            db.execute(
                "INSERT INTO sales_history VALUES (?,?,?)",
                (order["id"], order["created_at"], json.dumps(sales_record(order, None))),
            )
    assert overview(svc.store, DAY, DAY)["totals"]["orders"] == 2
    assert {o["id"] for o in list_orders(svc.store, DAY, DAY)["orders"]} == {"a", "gone"}


def test_filters_search_and_pages(svc):
    for n in range(55):
        stored(
            svc,
            f"o{n:02}",
            f"2026-12-04T02:00:{n:02}+00:00",
            paid=n % 5 != 0,
            vibrating_card=n % 10 + 1,
        )
    stored(
        svc,
        "xu",
        "2026-12-04T03:00:00+00:00",
        payment_method="xu",
        member={"slug": "m-secret", "label": "Lan"},
        session="s",
    )
    first = list_orders(svc.store, DAY, DAY)
    assert (first["total"], first["pages"], len(first["orders"])) == (56, 2, 50)
    assert first["orders"][0]["id"] == "xu" and first["orders"][0]["member"] == "Lan"
    assert "m-secret" not in json.dumps(first)
    assert len(list_orders(svc.store, DAY, DAY, page=2)["orders"]) == 6
    assert list_orders(svc.store, DAY, DAY, paid="unpaid")["total"] == 11
    assert list_orders(svc.store, DAY, DAY, method="xu")["total"] == 1
    assert list_orders(svc.store, DAY, DAY, q="tra dao")["total"] == 56
    assert list_orders(svc.store, DAY, DAY, q="3")["total"] == 6  # pickup card 3
    assert list_orders(svc.store, DAY, DAY, paid="unpaid")["orders"][0]["charged_vnd"] is None


@pytest.mark.parametrize(
    "start, end",
    [("2026-12-05", "2026-12-04"), ("x", "2026-12-04"), ("2025-12-03", "2026-12-04")],
)
def test_a_bad_range_is_refused(start, end):
    with pytest.raises(ServiceError, match="invalid_date_range"):
        parse_range(start, end)


def test_a_damaged_order_does_not_break_the_page(svc):
    stored(svc, "ok", "2026-12-04T02:00:00+00:00")
    stored(svc, "bad", "not a time")
    assert overview(svc.store, DAY, DAY)["totals"]["orders"] == 1
    assert [o["id"] for o in list_orders(svc.store, DAY, DAY)["orders"]] == ["ok"]


def test_backfill_adds_only_purged_paid_orders_once(svc, tmp_path):
    gone, live, unpaid = paid_order(svc), paid_order(svc), paid_order(svc, paid=False)
    copy = tmp_path / "backup.db"
    with svc.store.connect() as db:
        target = sqlite3.connect(copy)
        db.backup(target)
        target.close()
    with svc.store.connect(write=True) as db:
        db.execute("DELETE FROM orders WHERE id IN (?,?)", (gone["id"], unpaid["id"]))
    assert backfill(svc.store.path, copy) == 1
    assert backfill(svc.store.path, copy) == 0
    assert [r["id"] for r in kept(svc)] == [gone["id"]]
    assert live["id"] != gone["id"]


def test_backfill_refuses_a_missing_database(tmp_path):
    with pytest.raises(FileNotFoundError):
        backfill(tmp_path / "no.db", tmp_path / "no-backup.db")
    assert not (tmp_path / "no.db").exists()


def test_the_routes_need_the_staff_code(svc):
    stored(svc, "a", "2026-12-04T02:00:00+00:00")
    client = TestClient(create_app(service=svc, staff_token="s3cret"))
    query = "?from=2026-12-04&to=2026-12-04"
    for name in ("overview", "orders"):
        url = f"/api/staff/dashboard/{name}{query}"
        assert client.get(url).status_code == 403
        assert client.get(url, headers={"Authorization": "Bearer s3cret"}).status_code == 200
    headers = {"Authorization": "Bearer s3cret"}
    found = client.get("/api/staff/dashboard/overview" + query, headers=headers).json()
    assert found["totals"]["orders"] == 1
    bad = client.get("/api/staff/dashboard/overview?from=2026-12-05&to=2026-12-04", headers=headers)
    assert (bad.status_code, bad.json()) == (400, {"error": "invalid_date_range"})


def test_the_page_gets_its_style_nonce(svc):
    client = TestClient(create_app(service=svc, staff_token="s3cret"))
    for path in ("/dashboard", "/dashboard.html"):
        page = client.get(path)
        assert page.status_code == 200 and "__CSP_NONCE__" not in page.text
        assert "'nonce-" in page.headers["Content-Security-Policy"]
        assert "kiosk-assets/dashboard-" in page.text


@pytest.mark.parametrize("extra", [{"total_vnd": None}, {"payment": {"amount_vnd": "45000"}}])
def test_an_order_with_an_amount_that_is_not_a_number_does_not_break_the_page(svc, extra):
    stored(svc, "ok", "2026-12-04T02:00:00+00:00")
    stored(svc, "bad", "2026-12-04T02:00:00+00:00", **extra)
    assert overview(svc.store, DAY, DAY)["totals"]["revenue_vnd"] == 45000


def test_an_order_with_an_amount_that_is_not_a_number_is_not_purged(svc):
    order = paid_order(svc)
    with svc.store.connect(write=True) as db:
        db.execute(
            "UPDATE orders SET data=json_set(data, '$.total_vnd', NULL, '$.payable_vnd', NULL)"
        )
    expire_all(svc)
    assert svc.new_session()
    assert kept(svc) == []
    with svc.store.connect() as db:
        assert [r[0] for r in db.execute("SELECT id FROM orders")] == [order["id"]]


@pytest.mark.parametrize("state", ["refund_pending", "refunded", "failed"])
def test_a_refund_set_by_staff_shows_over_the_shops_paid_answer(svc, state):
    stored(svc, "a", "2026-12-04T02:00:00+00:00", payment={"status": "paid"}, paid=False)
    with svc.store.connect(write=True) as db:
        db.execute("UPDATE orders SET data=json_set(data, '$.payment_status', ?)", (state,))
    [row] = list_orders(svc.store, DAY, DAY)["orders"]
    assert (row["paid"], row["payment_state"]) == (False, state)
