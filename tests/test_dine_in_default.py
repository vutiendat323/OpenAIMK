"""Owner 2026-12-10: DINE IN is lit before the guest answers. Trend still asks how the drinks are
served; a yes while that is unanswered places the order as dine-in (tại quán)."""

import asyncio
from types import SimpleNamespace

import pytest
from test_kiosk_loyalty import host_for

from trendcoffee.codex_voice import INSTRUCTIONS
from trendcoffee.kiosk import TOOLS, KioskError
from trendcoffee.service import ServiceError


def shop(svc, monkeypatch, tables=("7",)):
    """A host with a shop that picks tables, and a checkout that records how it was served."""
    placed = []

    def resolve_table(table_label=None):
        if not table_label and not tables:
            raise ServiceError("no_available_tables", 409)
        return table_label or tables[0]

    def checkout(token, lines, fulfillment=None, table_label=None, **kwargs):
        placed.append((fulfillment, table_label))
        return {
            "id": "o1",
            "payment_method": kwargs["payment_method"],
            "payment_status": "unverified",
        }

    host = host_for(svc)
    monkeypatch.setattr(svc, "merchant", SimpleNamespace())
    monkeypatch.setattr(svc, "resolve_table", resolve_table)
    monkeypatch.setattr(svc, "checkout", checkout)
    monkeypatch.setattr(svc, "progress", lambda token: {"orders": []})
    return host, placed


async def hold_coffee(host):
    return await host._tool(
        "kiosk_checkout", {"hold": True, "lines": [{"item_id": "coffee", "quantity": 1}]}
    )


def test_the_held_cart_still_asks_and_the_choice_stays_open(svc, monkeypatch):
    async def run():
        host, placed = shop(svc, monkeypatch)
        held = await hold_coffee(host)
        assert "tại quán hay mang đi" in held["say"]
        assert held["fulfillment"] == "" and placed == []

    asyncio.run(run())


def test_a_yes_with_no_answer_places_dine_in_at_a_free_table(svc, monkeypatch):
    async def run():
        host, placed = shop(svc, monkeypatch)
        await hold_coffee(host)
        await host._tool("kiosk_checkout", {})
        assert placed == [("at_table", "7")]

    asyncio.run(run())


def test_an_answer_of_takeaway_wins_over_the_default(svc, monkeypatch):
    async def run():
        host, placed = shop(svc, monkeypatch)
        await hold_coffee(host)
        await host._tool("kiosk_checkout", {"hold": True, "fulfillment": "takeaway"})
        await host._tool("kiosk_checkout", {})
        assert placed == [("takeaway", None)]

    asyncio.run(run())


def test_the_default_with_no_free_table_places_nothing(svc, monkeypatch):
    async def run():
        host, placed = shop(svc, monkeypatch, tables=())
        await hold_coffee(host)
        with pytest.raises(KioskError, match="no_available_tables"):
            await host._tool("kiosk_checkout", {})
        assert placed == [] and len(host.cart) == 1

    asyncio.run(run())


def test_codex_is_told_that_an_unanswered_yes_is_dine_in():
    flat = " ".join(INSTRUCTIONS.split())
    assert "A yes with it still unanswered places tại quán" in flat
    assert "Fulfillment must be explicit" not in flat
    checkout = next(tool for tool in TOOLS if tool["name"] == "kiosk_checkout")
    assert "places tại quán, the screen's default" in checkout["description"]
