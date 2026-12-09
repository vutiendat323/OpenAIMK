"""Staff routes of the Reward / Marketing section and the campaign report (2026-12-09)."""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from trendcoffee.api import create_app
from trendcoffee.campaigns import seed_data
from trendcoffee.dashboard import campaign_report

STAFF = {"Authorization": "Bearer staff-test-secret"}
CUP, KEY = "2f43d72362", "b28f719e0f"  # the products of the seeded campaign
AVAILABLE = {
    CUP: {"variant": "e4a5", "name": "Ly TrendAI", "available": True},
    KEY: {"variant": "5425", "name": "Móc khóa TrendAI", "available": False},
}


class Shop:
    """A merchant that only answers the gift-menu read."""

    def __init__(self, items=AVAILABLE):
        self.items = items

    def gift_menu_items(self):
        return self.items


@pytest.fixture
def client(svc):
    return TestClient(create_app(service=svc, staff_token="staff-test-secret"))


def campaign_data(**changes):
    from datetime import date

    return {**seed_data(date(2026, 12, 1)), "name": "Tết", **changes}


ROUTES = [
    ("GET", "/api/staff/campaigns", None),
    ("POST", "/api/staff/campaigns", {}),
    ("PUT", "/api/staff/campaigns/x", {}),
    ("POST", "/api/staff/campaigns/x/start", {}),
    ("DELETE", "/api/staff/campaigns/x", None),
    ("PUT", "/api/staff/campaigns/x/stock", {}),
    ("GET", "/api/staff/campaigns/x/report", None),
    ("GET", "/api/staff/campaigns/x/log", None),
    ("GET", "/api/staff/gift-items", None),
]


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_every_route_needs_the_staff_token(client, method, path, body):
    answer = client.request(method, path, json=body)
    assert (answer.status_code, answer.json()) == (403, {"error": "staff_forbidden"})
    wrong = client.request(method, path, json=body, headers={"Authorization": "Bearer nope"})
    assert wrong.status_code == 403


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_every_route_is_off_when_no_staff_token_is_set(svc, monkeypatch, method, path, body):
    monkeypatch.delenv("TREND_STAFF_TOKEN", raising=False)
    off = TestClient(create_app(service=svc, staff_token=""))
    answer = off.request(method, path, json=body, headers=STAFF)
    assert (answer.status_code, answer.json()) == (503, {"error": "staff_disabled"})


def test_the_list_carries_the_switch_and_what_was_given(client, svc, monkeypatch):
    first = client.get("/api/staff/campaigns", headers=STAFF).json()
    assert first["enabled"] is False
    [seeded] = first["campaigns"]
    assert seeded["given"] == 0 and seeded["state"] == "draft"
    monkeypatch.setenv("TREND_CAMPAIGNS", "1")
    put_order(svc, "o1", "2026-12-10T05:00:00+00:00", gift(seeded["id"]))
    again = client.get("/api/staff/campaigns", headers=STAFF).json()
    assert again["enabled"] is True
    assert [c["given"] for c in again["campaigns"]] == [1]


def refused(answer, code, status):
    assert (answer.status_code, answer.json()) == (status, {"error": code})


def test_a_campaign_goes_through_create_save_start_pause_resume_end(client, svc, monkeypatch):
    monkeypatch.setenv("TREND_CAMPAIGNS", "1")
    svc.merchant = Shop()
    made = client.post("/api/staff/campaigns", json=campaign_data(), headers=STAFF)
    assert made.status_code == 200
    view = made.json()
    assert (view["state"], view["data"]["name"]) == ("draft", "Tết")
    path = f"/api/staff/campaigns/{view['id']}"

    saved = client.put(path, json=campaign_data(name="Tết 2"), headers=STAFF).json()
    assert saved["data"]["name"] == "Tết 2"

    # The seeded draft cannot start next to a live one; the new one starts first.
    started = client.post(f"{path}/start", headers=STAFF).json()
    assert (started["state"], started["shown"]) == ("active", "running")
    [other] = [
        c["id"]
        for c in client.get("/api/staff/campaigns", headers=STAFF).json()["campaigns"]
        if c["id"] != view["id"]
    ]
    refused(
        client.post(f"/api/staff/campaigns/{other}/start", headers=STAFF),
        "campaign_conflict",
        409,
    )

    assert client.post(f"{path}/pause", headers=STAFF).json()["state"] == "paused"
    assert client.post(f"{path}/resume", headers=STAFF).json()["state"] == "active"
    assert client.post(f"{path}/end", headers=STAFF).json()["state"] == "archived"
    refused(client.post(f"{path}/pause", headers=STAFF), "invalid_transition", 409)
    refused(client.put(path, json=campaign_data(), headers=STAFF), "invalid_transition", 409)

    actions = [row["action"] for row in client.get(f"{path}/log", headers=STAFF).json()]
    assert actions == ["created", "saved", "started", "paused", "resumed", "ended"]


def test_copy_makes_a_new_draft_and_unknown_actions_are_refused(client, svc):
    [seeded] = client.get("/api/staff/campaigns", headers=STAFF).json()["campaigns"]
    path = f"/api/staff/campaigns/{seeded['id']}"
    copy = client.post(f"{path}/copy", headers=STAFF).json()
    assert copy["id"] != seeded["id"] and copy["state"] == "draft"
    refused(client.post(f"{path}/explode", headers=STAFF), "invalid_transition", 409)


def test_start_needs_the_switch_and_errors_pass_through(client, svc, monkeypatch):
    svc.merchant = Shop()
    [seeded] = client.get("/api/staff/campaigns", headers=STAFF).json()["campaigns"]
    refused(
        client.post(f"/api/staff/campaigns/{seeded['id']}/start", headers=STAFF),
        "campaigns_disabled",
        403,
    )
    refused(
        client.post("/api/staff/campaigns/nope/pause", headers=STAFF), "campaign_not_found", 404
    )
    refused(
        client.put("/api/staff/campaigns/nope", json=campaign_data(), headers=STAFF),
        "campaign_not_found",
        404,
    )
    refused(client.delete("/api/staff/campaigns/nope", headers=STAFF), "campaign_not_found", 404)
    refused(
        client.get("/api/staff/campaigns/nope/report", headers=STAFF), "campaign_not_found", 404
    )
    refused(
        client.post("/api/staff/campaigns", json=campaign_data(name=""), headers=STAFF),
        "campaign_name",
        400,
    )


def test_a_body_that_is_not_an_object_is_refused(client):
    for body in ("[1]", "5", "null", "not json"):
        answer = client.post(
            "/api/staff/campaigns",
            content=body,
            headers={**STAFF, "Content-Type": "application/json"},
        )
        refused(answer, "invalid_request", 400)
    refused(
        client.put(
            "/api/staff/campaigns/x/stock",
            content="[]",
            headers={**STAFF, "Content-Type": "application/json"},
        ),
        "invalid_request",
        400,
    )


def test_a_draft_is_deleted_and_stock_is_set(client, svc):
    [seeded] = client.get("/api/staff/campaigns", headers=STAFF).json()["campaigns"]
    path = f"/api/staff/campaigns/{seeded['id']}"
    stocked = client.put(f"{path}/stock", json={CUP: 40, KEY: None}, headers=STAFF).json()
    assert stocked["stock"] == {CUP: 40, KEY: None}
    refused(client.put(f"{path}/stock", json={"other": 1}, headers=STAFF), "campaign_reward", 400)
    assert client.delete(path, headers=STAFF).json() == {"deleted": True}
    assert client.get("/api/staff/campaigns", headers=STAFF).json()["campaigns"] == []


def test_gift_items_list_the_shops_menu(client, svc):
    svc.merchant = Shop()
    answer = client.get("/api/staff/gift-items", headers=STAFF).json()
    assert answer["readable"] is True
    assert sorted(answer["items"], key=lambda i: i["product"]) == [
        {"product": CUP, "name": "Ly TrendAI", "available": True},
        {"product": KEY, "name": "Móc khóa TrendAI", "available": False},
    ]


@pytest.mark.parametrize("merchant", [Shop(items=None), None])
def test_gift_items_say_unreadable_when_the_pos_cannot_be_read(client, svc, merchant):
    svc.merchant = merchant
    answer = client.get("/api/staff/gift-items", headers=STAFF)
    assert (answer.status_code, answer.json()) == (200, {"items": [], "readable": False})


# The report

CAMPAIGN = "camp-1"


def gift(campaign=CAMPAIGN, kind="item", name="Ly", **more):
    return {"campaign": campaign, "kind": kind, "name": name, "percent": None, **more}


def put_order(svc, ident, created_at, order_gift, paid=True):
    data = {
        "id": ident,
        "created_at": created_at,
        "total_vnd": 45000,
        "payment_status": "paid" if paid else "unverified",
        "lines": [{"name": "Trà", "quantity": 1, "subtotal_vnd": 45000}],
    }
    if order_gift is not None:
        data["gift"] = order_gift
    with svc.store.connect(write=True) as db:
        db.execute(
            "INSERT OR REPLACE INTO orders (id, data) VALUES (?,?)", (ident, json.dumps(data))
        )
    return data


def put_kept(svc, ident, created_at, order_gift):
    data = {
        "id": ident,
        "created_at": created_at,
        "total_vnd": 45000,
        "charged_vnd": 45000,
        "method": "cash",
        "lines": [],
        "gift": order_gift,
    }
    with svc.store.connect(write=True) as db:
        db.execute(
            "INSERT OR REPLACE INTO sales_history (id, created_at, data) VALUES (?,?,?)",
            (ident, created_at, json.dumps(data)),
        )


@pytest.fixture
def sales(svc):
    voucher = gift(kind="voucher", name="Voucher 15%", percent=15)
    put_order(svc, "d1", "2026-12-10T05:00:00+00:00", gift())  # 10/12 12:00 shop time
    put_order(svc, "v2", "2026-12-11T03:00:00+00:00", voucher)  # 11/12 10:00
    put_order(svc, "late", "2026-12-10T23:30:00+00:00", gift())  # 11/12 06:30, the next shop day
    put_order(svc, "unpaid", "2026-12-10T06:00:00+00:00", gift(), paid=False)
    put_order(svc, "other", "2026-12-10T06:00:00+00:00", gift(campaign="camp-2"))
    put_order(svc, "plain", "2026-12-10T06:00:00+00:00", None)
    put_order(svc, "both", "2026-12-11T04:00:00+00:00", gift())
    put_kept(svc, "both", "2026-12-11T04:00:00+00:00", gift())  # kept after a purge, still stored
    put_kept(svc, "kept", "2026-12-10T09:00:00+00:00", voucher)  # purged, only kept
    with svc.store.connect(write=True) as db:  # damaged: no readable data / time
        db.execute("INSERT INTO orders (id, data) VALUES ('junk', 'not json')")
        db.execute(
            "INSERT INTO orders (id, data) VALUES ('notime', ?)",
            (json.dumps({"id": "notime", "payment_status": "paid", "gift": gift()}),),
        )
        db.execute("INSERT INTO sales_history (id, created_at, data) VALUES ('kjunk', 'x', '{{')")
    return svc


def test_the_report_counts_paid_gift_orders_by_day_once(sales, caplog):
    caplog.set_level(logging.WARNING)
    report = campaign_report(sales.store, CAMPAIGN, None, None)
    assert report == {
        "rewards": ["Ly", "Voucher 15%"],
        "days": [
            {"date": "2026-12-10", "counts": {"Ly": 1, "Voucher 15%": 1}},
            {"date": "2026-12-11", "counts": {"Ly": 2, "Voucher 15%": 1}},
        ],
        "totals": {"Ly": 3, "Voucher 15%": 2},
        "given": 5,
    }
    # a damaged order is named by its id only
    messages = sorted(r.getMessage() for r in caplog.records if r.levelno == logging.WARNING)
    assert messages == [
        "Order junk cannot be read; not counted",
        "Order kjunk cannot be read; not counted",
        "Order notime cannot be read; not counted",
    ]


def test_the_report_bounds_are_shop_days(sales):
    from datetime import date

    day = date(2026, 12, 11)
    report = campaign_report(sales.store, CAMPAIGN, day, day)
    assert report["days"] == [{"date": "2026-12-11", "counts": {"Ly": 2, "Voucher 15%": 1}}]
    assert report["given"] == 3
    assert campaign_report(sales.store, CAMPAIGN, day, None)["given"] == 3
    assert campaign_report(sales.store, CAMPAIGN, None, date(2026, 12, 10))["given"] == 2
    assert campaign_report(sales.store, "nobody", None, None) == {
        "rewards": [],
        "days": [],
        "totals": {},
        "given": 0,
    }


def test_the_report_route_takes_both_bounds_or_none(client, sales):
    [seeded] = client.get("/api/staff/campaigns", headers=STAFF).json()["campaigns"]
    # the report of an order set is by campaign id: point the sales at the seeded campaign
    with sales.store.connect(write=True) as db:
        for table in ("orders", "sales_history"):
            db.execute(
                f"UPDATE {table} SET data = replace(data, '\"camp-1\"', ?)",
                (json.dumps(seeded["id"]),),
            )
    path = f"/api/staff/campaigns/{seeded['id']}/report"
    whole = client.get(path, headers=STAFF).json()
    assert whole["given"] == 5 and whole["totals"] == {"Ly": 3, "Voucher 15%": 2}
    ranged = client.get(path, params={"from": "2026-12-10", "to": "2026-12-10"}, headers=STAFF)
    assert ranged.json()["given"] == 2
    refused(
        client.get(path, params={"from": "2026-12-10"}, headers=STAFF), "invalid_date_range", 400
    )
    refused(client.get(path, params={"to": "2026-12-10"}, headers=STAFF), "invalid_date_range", 400)
    refused(
        client.get(path, params={"from": "2026-12-11", "to": "2026-12-10"}, headers=STAFF),
        "invalid_date_range",
        400,
    )
    refused(
        client.get(path, params={"from": "x", "to": "y"}, headers=STAFF), "invalid_date_range", 400
    )


def test_an_unreadable_gift_never_breaks_the_report(svc):
    put_order(svc, "odd", "2026-12-10T05:00:00+00:00", {"campaign": CAMPAIGN, "name": None})
    put_order(svc, "str", "2026-12-10T05:00:00+00:00", "not a dict")
    report = campaign_report(svc.store, CAMPAIGN, None, None)
    assert report["given"] == 1 and len(report["rewards"]) == 1


@pytest.mark.parametrize(
    "kept",
    [
        {"id": "k1", "lines": [], "gift": {"campaign": CAMPAIGN}},
        {"id": "k2", "created_at": None, "lines": [], "gift": {"campaign": CAMPAIGN}},
        {"id": "k3", "created_at": "not a time", "lines": [], "gift": {"campaign": CAMPAIGN}},
    ],
)
def test_a_kept_row_without_a_usable_time_is_skipped_everywhere(sales, caplog, kept):
    from datetime import date

    from trendcoffee.dashboard import list_orders, overview

    caplog.set_level(logging.WARNING)
    first, last = date(2026, 12, 1), date(2026, 12, 31)
    before = (
        overview(sales.store, first, last)["totals"],
        list_orders(sales.store, first, last)["total"],
    )
    assert before[0]["orders"] == 7 and before[1] == 8  # the readable rows
    with sales.store.connect(write=True) as db:
        db.execute(
            "INSERT INTO sales_history (id, created_at, data) VALUES (?,?,?)",
            (kept["id"], "2026-12-10T05:00:00+00:00", json.dumps(kept)),
        )
    whole = campaign_report(sales.store, CAMPAIGN, None, None)
    assert whole["given"] == 5
    assert overview(sales.store, first, last)["totals"] == before[0]
    assert list_orders(sales.store, first, last)["total"] == before[1]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert f"Order {kept['id']} cannot be read; not counted" in warnings
    assert not any(CAMPAIGN in m or "gift" in m for m in warnings)
