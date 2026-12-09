from datetime import UTC, date, datetime

import pytest

from trendcoffee import campaigns as c
from trendcoffee.service import ServiceError

CUP, KEY = "2f43d72362", "b28f719e0f"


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
    return c.validate({**base, **changes})


AVAILABLE = {
    CUP: {"variant": "e4a5", "name": "Ly TrendAI", "available": True},
    KEY: {"variant": "5425", "name": "Móc khóa TrendAI", "available": True},
}


def test_the_switch_is_exactly_one():
    assert c.switch_on({"TREND_CAMPAIGNS": "1"}) is True
    assert c.switch_on({"TREND_CAMPAIGNS": "true"}) is False
    assert c.switch_on({}) is False


@pytest.mark.parametrize(
    "change,code",
    [
        ({"name": ""}, "campaign_name"),
        ({"name": "x" * 81}, "campaign_name"),
        ({"ends_on": "2026-12-09"}, "campaign_dates"),
        ({"starts_on": "soon"}, "campaign_dates"),
        ({"hours": {"from": "17:00", "until": "14:00"}}, "campaign_hours"),
        ({"weekdays": [0]}, "campaign_dates"),
        ({"tiers": []}, "campaign_tiers"),
        (
            {"tiers": [{"min_vnd": 1500, "reward": {"type": "voucher", "percent": 15}}]},
            "campaign_tiers",
        ),
        (
            {"tiers": [{"min_vnd": 0, "reward": {"type": "voucher", "percent": 0}}]},
            "campaign_reward",
        ),
        (
            {"tiers": [{"min_vnd": 0, "reward": {"type": "item", "product": "", "name": "Ly"}}]},
            "campaign_reward",
        ),
        ({"fallback_percent": 101}, "campaign_reward"),
    ],
)
def test_validation_codes(change, code):
    with pytest.raises(ServiceError) as caught:
        data(**change)
    assert caught.value.code == code and caught.value.status == 400


def test_tiers_are_sorted_and_get_ids():
    tiers = data()["tiers"]
    assert [t["min_vnd"] for t in tiers] == [0, 100_000, 200_000]
    assert all(len(t["id"]) == 8 for t in tiers)


def test_schedule_in_shop_time():
    d = data(weekdays=[4], hours={"from": "14:00", "until": "17:00"})  # Thursday, 14-17
    # 2026-12-10 is a Thursday; 07:00 UTC = 14:00 shop time.
    assert c.in_schedule(d, datetime(2026, 12, 10, 7, 0, tzinfo=UTC)) is True
    assert c.in_schedule(d, datetime(2026, 12, 10, 10, 0, tzinfo=UTC)) is False  # 17:00 excluded
    assert c.in_schedule(d, datetime(2026, 12, 11, 7, 0, tzinfo=UTC)) is False  # Friday
    every = data()
    assert (
        c.in_schedule(every, datetime(2026, 12, 9, 23, 30, tzinfo=UTC)) is True
    )  # 10th in Vietnam
    assert c.in_schedule(every, datetime(2026, 12, 20, 17, 0, tzinfo=UTC)) is False  # 21st


def test_shown_states():
    d, before = data(), datetime(2026, 12, 1, tzinfo=UTC)
    assert c.shown_state("active", d, before, True) == "scheduled"
    assert c.shown_state("active", d, datetime(2026, 12, 12, 5, tzinfo=UTC), True) == "running"
    assert c.shown_state("active", d, datetime(2026, 12, 25, tzinfo=UTC), True) == "ended"
    assert c.shown_state("active", d, datetime(2026, 12, 12, 5, tzinfo=UTC), False) == "switch_off"
    assert c.shown_state("paused", d, before, True) == "paused"


def test_the_tier_and_the_gift():
    d = data()
    assert c.pick_tier(d, 99_999)["min_vnd"] == 0
    tier = c.pick_tier(d, 200_000)
    gift = c.choose("k1", d, tier, AVAILABLE, {})
    assert gift == {
        "kind": "item",
        "campaign": "k1",
        "tier": tier["id"],
        "product": CUP,
        "variant": "e4a5",
        "name": "Ly",
        "percent": None,
        "fallback_percent": 15,
    }
    small = c.choose("k1", d, c.pick_tier(d, 50_000), {}, {})
    assert small["kind"] == "voucher" and small["percent"] == 15 and small["name"] == "Voucher 15%"
    only = data(tiers=[{"min_vnd": 50_000, "reward": {"type": "voucher", "percent": 10}}])
    assert c.pick_tier(only, 49_000) is None


def test_an_empty_or_unavailable_item_falls_back_or_gives_nothing():
    d = data()
    tier = c.pick_tier(d, 250_000)
    empty = c.choose("k1", d, tier, AVAILABLE, {CUP: 0})
    assert empty["kind"] == "voucher" and empty["percent"] == 15
    assert empty["fallback"] == "unavailable"
    locked = {**AVAILABLE, CUP: {**AVAILABLE[CUP], "available": False}}
    assert c.choose("k1", d, tier, locked, {CUP: None})["fallback"] == "unavailable"
    assert c.choose("k1", data(fallback_percent=None), tier, {}, {}) is None


def test_the_seed():
    seed = c.validate(c.seed_data(date(2026, 12, 9)))
    assert seed["name"] == c.SEED_NAME == "ORDER TREND AI – 100% TRÚNG QUÀ"
    assert [
        (t["min_vnd"], t["reward"].get("product") or t["reward"]["percent"]) for t in seed["tiers"]
    ] == [(0, 15), (100_000, KEY), (200_000, CUP)]
    assert seed["starts_on"] == "2026-12-09" and seed["ends_on"] is None


def test_validate_keeps_ids_and_does_not_mutate():
    raw = {
        "name": " Tết ",
        "starts_on": "2026-12-10",
        "ends_on": None,
        "weekdays": [5, 1, 5],
        "hours": {"from": "09:00", "until": "23:59"},
        "fallback_percent": None,
        "tiers": [
            {"id": "abcd1234", "min_vnd": 5000, "reward": {"type": "voucher", "percent": 5}},
            {"min_vnd": 0, "reward": {"type": "voucher", "percent": 1}},
        ],
    }
    before = repr(raw)
    out = c.validate(raw)
    assert repr(raw) == before
    assert out["name"] == "Tết" and out["weekdays"] == [1, 5] and out["ends_on"] is None
    assert [t["min_vnd"] for t in out["tiers"]] == [0, 5000]
    assert out["tiers"][1]["id"] == "abcd1234" and len(out["tiers"][0]["id"]) == 8
    assert c.validate(out) == out


@pytest.mark.parametrize("hours", [{"from": "24:00", "until": "25:00"}, {"from": "9:00"}, "x"])
def test_bad_hours(hours):
    with pytest.raises(ServiceError) as caught:
        data(hours=hours)
    assert caught.value.code == "campaign_hours"


def test_choose_never_raises_on_odd_content():
    d = data()
    tier = c.pick_tier(d, 250_000)
    for available, stock in [
        (None, None),
        ({CUP: "x"}, {}),
        ({CUP: {"available": True}}, {}),
        (AVAILABLE, {CUP: "many"}),
        (AVAILABLE, {CUP: -1}),
    ]:
        assert c.choose("k1", d, tier, available, stock)["fallback"] == "unavailable"
    assert c.choose("k1", d, tier, AVAILABLE, {CUP: 3})["kind"] == "item"
    assert c.choose("k1", d, tier, AVAILABLE, {CUP: None})["kind"] == "item"
