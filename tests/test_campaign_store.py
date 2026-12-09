import json
import re
import sqlite3
from datetime import UTC, date, datetime

import pytest

from trendcoffee.campaign_store import Campaigns, take_stock
from trendcoffee.campaigns import SEED_NAME
from trendcoffee.service import ServiceError
from trendcoffee.store import Store

CUP, KEY = "2f43d72362", "b28f719e0f"
ON = {"TREND_CAMPAIGNS": "1"}
INSIDE = datetime(2026, 12, 12, 5, 0, tzinfo=UTC)  # 12:00 shop time, a Saturday


def data(**changes):
    base = {
        "name": "Tết",
        "starts_on": "2026-12-10",
        "ends_on": "2026-12-20",
        "weekdays": [],
        "hours": None,
        "fallback_percent": 15,
        "tiers": [
            {"min_vnd": 0, "reward": {"type": "voucher", "percent": 15}},
            {"min_vnd": 100_000, "reward": {"type": "item", "product": KEY, "name": "Móc khóa"}},
            {"min_vnd": 200_000, "reward": {"type": "item", "product": CUP, "name": "Ly"}},
        ],
    }
    return {**base, **changes}


VOUCHER_ONLY = {"tiers": [{"min_vnd": 0, "reward": {"type": "voucher", "percent": 10}}]}

AVAILABLE = {
    CUP: {"variant": "e4a5", "name": "Ly TrendAI", "available": True},
    KEY: {"variant": "5425", "name": "Móc khóa TrendAI", "available": True},
}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "k.db")


@pytest.fixture
def campaigns(store):
    return Campaigns(store, gift_items=lambda: AVAILABLE, environ=ON)


def refused(call, code, status):
    with pytest.raises(ServiceError) as caught:
        call()
    assert (caught.value.code, caught.value.status) == (code, status)


def item_gift(campaign, product, kind="item"):
    return {"gift": {"kind": kind, "campaign": campaign, "product": product, "variant": "v"}}


def test_seed_once(campaigns):
    campaigns.seed(date(2026, 12, 9))
    campaigns.seed(date(2026, 12, 9))
    listed = campaigns.list(now=INSIDE)
    assert listed["enabled"] is True
    [only] = listed["campaigns"]
    assert only["state"] == "draft" and only["shown"] == "draft"
    assert only["data"]["name"] == SEED_NAME and only["data"]["starts_on"] == "2026-12-09"
    assert [line["action"] for line in campaigns.log(only["id"])] == ["seeded"]


def test_seed_skips_a_kiosk_that_has_campaigns(campaigns):
    campaigns.create(data())
    campaigns.seed(date(2026, 12, 9))
    assert [c["data"]["name"] for c in campaigns.list(now=INSIDE)["campaigns"]] == ["Tết"]


def test_a_deleted_seeded_draft_does_not_come_back(store):
    first = Campaigns(store, gift_items=lambda: AVAILABLE, environ=ON)
    first.seed(date(2026, 12, 9))
    [only] = first.list(now=INSIDE)["campaigns"]
    first.delete(only["id"])
    assert first.list(now=INSIDE)["campaigns"] == []
    second = Campaigns(store, gift_items=lambda: AVAILABLE, environ=ON)
    second.seed(date(2026, 12, 9))
    first.seed(date(2026, 12, 10))
    assert second.list(now=INSIDE)["campaigns"] == []
    assert [line["action"] for line in second.log(only["id"])] == ["seeded"]


def test_two_instances_on_a_fresh_store_seed_exactly_once(store):
    one = Campaigns(store, gift_items=lambda: AVAILABLE, environ=ON)
    two = Campaigns(store, gift_items=lambda: AVAILABLE, environ=ON)
    one.seed(date(2026, 12, 9))
    two.seed(date(2026, 12, 9))
    assert len(one.list(now=INSIDE)["campaigns"]) == 1


def test_view_shape(campaigns):
    view = campaigns.create(data())
    assert set(view) == {"id", "state", "shown", "data", "stock", "created_at", "updated_at"}
    assert len(view["id"]) == 12 and view["stock"] == {}
    assert [t["min_vnd"] for t in view["data"]["tiers"]] == [0, 100_000, 200_000]
    assert campaigns.get(view["id"], now=INSIDE) == {**view, "shown": "draft"}
    refused(lambda: campaigns.get("nope"), "campaign_not_found", 404)
    refused(lambda: campaigns.create(data(name="")), "campaign_name", 400)


def test_start_pause_resume_end_and_copy(campaigns, store):
    cid = campaigns.create(data())["id"]
    refused(lambda: campaigns.act(cid, "pause"), "invalid_transition", 409)
    refused(lambda: campaigns.act(cid, "resume"), "invalid_transition", 409)
    refused(lambda: campaigns.act(cid, "end"), "invalid_transition", 409)
    assert campaigns.act(cid, "start")["state"] == "active"
    assert campaigns.get(cid, now=INSIDE)["shown"] == "running"
    refused(lambda: campaigns.act(cid, "start"), "invalid_transition", 409)
    assert campaigns.act(cid, "pause")["state"] == "paused"
    assert campaigns.act(cid, "resume")["state"] == "active"
    campaigns.set_stock(cid, {CUP: 3})
    assert campaigns.act(cid, "end")["state"] == "archived"
    refused(lambda: campaigns.act(cid, "resume"), "invalid_transition", 409)
    refused(lambda: campaigns.act(cid, "fly"), "invalid_transition", 409)
    refused(lambda: campaigns.act("nope", "start"), "campaign_not_found", 404)

    copy = campaigns.act(cid, "copy")
    assert copy["id"] != cid and copy["state"] == "draft"
    assert copy["data"] == campaigns.get(cid)["data"] and copy["stock"] == {}
    with store.connect() as db:
        rows = db.execute("SELECT * FROM campaign_stock WHERE campaign=?", (copy["id"],))
        assert rows.fetchall() == []
    assert campaigns.log(copy["id"])[0]["action"] == "created"
    assert campaigns.log(copy["id"])[0]["data"] == {"copied_from": cid}
    actions = [line["action"] for line in campaigns.log(cid)]
    assert actions == ["created", "started", "paused", "resumed", "stock_set", "ended"]
    assert campaigns.log(cid)[1]["data"] == {"from": "draft", "to": "active"}


def test_only_one_live_campaign(campaigns):
    a = campaigns.create(data())["id"]
    b = campaigns.create(data(name="B"))["id"]
    campaigns.act(a, "start")
    refused(lambda: campaigns.act(b, "start"), "campaign_conflict", 409)
    campaigns.act(a, "pause")
    refused(lambda: campaigns.act(b, "start"), "campaign_conflict", 409)
    assert campaigns.get(b)["state"] == "draft"
    assert [line["action"] for line in campaigns.log(b)] == ["created"]
    campaigns.act(a, "end")
    assert campaigns.act(b, "start")["state"] == "active"


def test_the_database_refuses_a_second_live_row(campaigns, store):
    a = campaigns.create(data())["id"]
    b = campaigns.create(data(name="B"))["id"]
    campaigns.act(a, "start")
    with pytest.raises(sqlite3.IntegrityError), store.connect(write=True) as db:
        db.execute("UPDATE campaigns SET state='active' WHERE id=?", (b,))
    with pytest.raises(sqlite3.IntegrityError), store.connect(write=True) as db:
        db.execute("UPDATE campaigns SET state='paused' WHERE id=?", (b,))


def test_switch_off_refuses_start_and_resume(campaigns, store):
    off = Campaigns(store, gift_items=lambda: AVAILABLE, environ={})
    assert off.enabled() is False and campaigns.enabled() is True
    cid = off.create(data())["id"]  # creating and editing work with the switch off
    refused(lambda: off.act(cid, "start"), "campaigns_disabled", 403)
    campaigns.act(cid, "start")
    off.act(cid, "pause")  # pausing and ending stay allowed
    refused(lambda: off.act(cid, "resume"), "campaigns_disabled", 403)
    campaigns.act(cid, "resume")
    assert off.running(INSIDE) is None
    assert campaigns.running(INSIDE)[0] == cid
    listed = off.list(now=INSIDE)
    assert listed["enabled"] is False and listed["campaigns"][0]["shown"] == "switch_off"


def test_start_checks_the_gift_items(campaigns, store):
    cid = campaigns.create(data())["id"]
    missing = Campaigns(store, gift_items=lambda: {CUP: AVAILABLE[CUP]}, environ=ON)
    refused(lambda: missing.act(cid, "start"), "campaign_reward", 400)
    unreadable = Campaigns(store, gift_items=lambda: None, environ=ON)
    refused(lambda: unreadable.act(cid, "start"), "campaign_items_unchecked", 503)
    no_merchant = Campaigns(store, environ=ON)
    refused(lambda: no_merchant.act(cid, "start"), "campaign_items_unchecked", 503)
    assert campaigns.get(cid)["state"] == "draft"

    # A locked or sold-out gift item passes: it simply falls back when chosen.
    locked = {**AVAILABLE, KEY: {**AVAILABLE[KEY], "available": False}}
    assert Campaigns(store, gift_items=lambda: locked, environ=ON).act(cid, "start")["state"] == (
        "active"
    )
    # Saving an active campaign whose item has since gone missing succeeds.
    saved = missing.save(cid, {**campaigns.get(cid)["data"], "fallback_percent": 20})
    assert saved["state"] == "active" and saved["data"]["fallback_percent"] == 20
    assert unreadable.save(cid, campaigns.get(cid)["data"])["state"] == "active"

    # A voucher-only campaign never needs the POS.
    campaigns.act(cid, "end")
    other = no_merchant.create(data(name="V", **VOUCHER_ONLY))["id"]
    assert no_merchant.act(other, "start")["state"] == "active"
    # A draft can be saved while the POS cannot be read.
    third = unreadable.create(data(name="C"))["id"]
    assert unreadable.save(third, data(name="C2"))["data"]["name"] == "C2"


def test_start_revalidates_stored_data(campaigns, store):
    cid = campaigns.create(data())["id"]
    with store.connect(write=True) as db:
        db.execute("UPDATE campaigns SET data=? WHERE id=?", (json.dumps(data(name="")), cid))
    refused(lambda: campaigns.act(cid, "start"), "campaign_name", 400)


def test_save_refuses_an_archived_campaign(campaigns):
    cid = campaigns.create(data(**VOUCHER_ONLY))["id"]
    campaigns.act(cid, "start")
    campaigns.act(cid, "end")
    refused(lambda: campaigns.save(cid, data(name="X")), "invalid_transition", 409)
    refused(lambda: campaigns.save("nope", data()), "campaign_not_found", 404)
    refused(lambda: campaigns.save(cid, data(name="")), "campaign_name", 400)


def test_delete_only_an_unused_draft(campaigns, store):
    gone = campaigns.create(data())["id"]
    campaigns.set_stock(gone, {CUP: 1})
    campaigns.delete(gone)
    refused(lambda: campaigns.get(gone), "campaign_not_found", 404)
    assert campaigns.stock(gone) == {}
    assert [line["action"] for line in campaigns.log(gone)] == ["created", "stock_set"]
    refused(lambda: campaigns.delete(gone), "campaign_not_found", 404)

    active = campaigns.create(data(name="A"))["id"]
    campaigns.act(active, "start")
    refused(lambda: campaigns.delete(active), "invalid_transition", 409)

    used = campaigns.create(data(name="U"))["id"]
    kept = campaigns.create(data(name="K"))["id"]
    with store.connect(write=True) as db:
        db.execute("INSERT INTO orders(id, data) VALUES ('bad', 'not json')")
        db.execute("INSERT INTO orders(id, data) VALUES ('none', '{}')")
        db.execute(
            "INSERT INTO orders(id, data) VALUES ('o1', ?)", (json.dumps(item_gift(used, CUP)),)
        )
        db.execute(
            "INSERT INTO sales_history VALUES ('s1', '2026-12-10T05:00:00+00:00', ?)",
            (json.dumps(item_gift(kept, KEY)),),
        )
    refused(lambda: campaigns.delete(used), "campaign_in_use", 409)
    refused(lambda: campaigns.delete(kept), "campaign_in_use", 409)
    assert campaigns.get(used)["state"] == "draft"


def test_stock_and_take_stock(campaigns, store):
    cid = campaigns.create(data())["id"]
    view = campaigns.set_stock(cid, {CUP: 2, KEY: None})
    assert view["stock"] == {CUP: 2, KEY: None} == campaigns.stock(cid)
    [line] = [x for x in campaigns.log(cid) if x["action"] == "stock_set"]
    assert line["data"] == {CUP: {"before": None, "after": 2}}  # KEY: no limit before and after

    for expected in (1, 0, -1):
        with store.connect(write=True) as db:
            take_stock(db, item_gift(cid, CUP))
        assert campaigns.stock(cid)[CUP] == expected
    with store.connect(write=True) as db:
        take_stock(db, item_gift(cid, KEY, kind="keychain"))
        take_stock(db, item_gift(cid, CUP, kind="voucher"))
        take_stock(db, {"gift": {"kind": "voucher", "campaign": cid, "product": None}})
        take_stock(db, {"gift": None})
        take_stock(db, {"gift": "odd"})
        take_stock(db, {})
    assert campaigns.stock(cid) == {CUP: -1, KEY: None}
    with store.connect(write=True) as db:
        take_stock(db, item_gift(cid, CUP, kind="cup"))
    assert campaigns.stock(cid)[CUP] == -2

    campaigns.set_stock(cid, {CUP: 5})
    assert campaigns.log(cid)[-1]["data"] == {CUP: {"before": -2, "after": 5}}
    count = len(campaigns.log(cid))
    campaigns.set_stock(cid, {CUP: 5})  # nothing changed: no line
    assert len(campaigns.log(cid)) == count

    refused(lambda: campaigns.set_stock(cid, {CUP: -1}), "campaign_reward", 400)
    refused(lambda: campaigns.set_stock(cid, {CUP: True}), "campaign_reward", 400)
    refused(lambda: campaigns.set_stock(cid, {CUP: "2"}), "campaign_reward", 400)
    refused(lambda: campaigns.set_stock(cid, {"other": 2}), "campaign_reward", 400)
    refused(lambda: campaigns.set_stock("nope", {CUP: 1}), "campaign_not_found", 404)
    assert campaigns.stock(cid) == {CUP: 5, KEY: None}


def test_the_log_records_changes_and_no_secrets(campaigns):
    cid = campaigns.create(data())["id"]
    stored = campaigns.get(cid)["data"]
    campaigns.save(cid, {**stored, "name": "Tết 2"})
    line = campaigns.log(cid)[-1]
    assert line["action"] == "saved"
    assert line["data"] == {"name": {"before": "Tết", "after": "Tết 2"}}
    assert set(line) == {"at", "action", "data"}
    count = len(campaigns.log(cid))
    campaigns.save(cid, campaigns.get(cid)["data"])  # nothing changed: no line
    assert len(campaigns.log(cid)) == count

    campaigns.set_stock(cid, {CUP: 1})
    campaigns.act(cid, "start")
    text = json.dumps(campaigns.log(cid), ensure_ascii=False)
    assert '"code"' not in text
    assert re.search(r"[A-Za-z0-9_\-]{20,}", text) is None


def test_running_follows_the_schedule(campaigns, store):
    hours = {"from": "14:00", "until": "17:00"}
    cid = campaigns.create(data(hours=hours))["id"]
    assert campaigns.running(datetime(2026, 12, 12, 8, 0, tzinfo=UTC)) is None  # a draft
    campaigns.act(cid, "start")
    assert campaigns.running(datetime(2026, 12, 12, 5, 0, tzinfo=UTC)) is None  # 12:00
    found = campaigns.running(datetime(2026, 12, 12, 8, 0, tzinfo=UTC))  # 15:00
    assert found == (cid, campaigns.get(cid)["data"])
    assert campaigns.get(cid, now=datetime(2026, 12, 12, 5, 0, tzinfo=UTC))["shown"] == "off_hours"
    assert campaigns.running(datetime(2026, 12, 21, 8, 0, tzinfo=UTC)) is None  # after the end
    campaigns.act(cid, "pause")
    assert campaigns.running(datetime(2026, 12, 12, 8, 0, tzinfo=UTC)) is None
    campaigns.act(cid, "resume")
    assert campaigns.running() is None or campaigns.running()[0] == cid  # real clock: no crash


def test_a_corrupt_stored_row_does_not_break_reads(campaigns, store, caplog):
    cid = campaigns.create(data())["id"]
    campaigns.act(cid, "start")
    with store.connect(write=True) as db:
        db.execute("UPDATE campaigns SET data=? WHERE id=?", ('{"name": "x"}', cid))
    assert campaigns.running(INSIDE) is None
    assert any("campaign" in r.getMessage() for r in caplog.records)
    assert all('"name"' not in r.getMessage() for r in caplog.records)
    [row] = campaigns.list(now=INSIDE)["campaigns"]
    assert row["shown"] == "active" and row["data"] == {"name": "x"}
    with store.connect(write=True) as db:
        db.execute("UPDATE campaigns SET data='not json' WHERE id=?", (cid,))
    assert campaigns.running(INSIDE) is None
    [row] = campaigns.list(now=INSIDE)["campaigns"]
    assert row["shown"] == "active" and row["data"] is None
