"""The host shows the checkout step that matches what Trend asks (owner, 2026-11-28).

Design: docs/superpowers/specs/2026-11-28-kiosk-checkout-steps-design.md, "Voice and screen".
Only the emitted view changes; what the tools decide stays the same.
"""

import asyncio

from test_kiosk_loyalty import host_for, with_member
from test_kiosk_points_offer import MEMBER, coffee, voice_pay
from test_kiosk_vouchers import PHONE, VIP, act, voucher_host
from test_service_vouchers import VoucherShop

from trendcoffee.kiosk import TOOLS


def views(events):
    return [e["view"] for e in events if e["type"] == "view"]


def test_a_held_cart_that_is_ready_shows_payment(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        await coffee(host)
        held = await host._tool("kiosk_checkout", {"hold": True, "fulfillment": "takeaway"})
        assert held["held"] is True
        assert views(events)[-1] == "payment"

    asyncio.run(run())


def test_a_hold_that_changes_the_drinks_shows_cart(svc):
    """Final review I8: Trend holds on every drink change; the guest must see the new lines."""

    async def run():
        events = []
        host = host_for(svc, events)
        await coffee(host)
        line = {"item_id": "coffee", "quantity": 2, "options": {}, "note": ""}
        held = await host._tool(
            "kiosk_checkout", {"lines": [line], "hold": True, "fulfillment": "takeaway"}
        )
        assert held["held"] is True
        assert views(events)[-1] == "cart"

    asyncio.run(run())


def test_a_held_cart_without_fulfillment_shows_cart(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        await coffee(host)
        held = await host._tool("kiosk_checkout", {"hold": True})
        assert held["held"] is True
        assert views(events)[-1] == "cart"

    asyncio.run(run())


def test_adding_drinks_only_keeps_dock_without_opening_sidebar(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        line = {"item_id": "coffee", "quantity": 2, "options": {}, "note": ""}
        held = await host._tool("kiosk_checkout", {"lines": [line], "hold": True})
        assert held["held"] is True
        assert views(events) == []
        assert any(e["type"] == "state" and len(e["cart"]) == 1 for e in events)

    asyncio.run(run())


def test_adding_another_drink_repeating_existing_fulfillment_keeps_dock(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        await coffee(host)
        await host._tool("kiosk_checkout", {"hold": True, "fulfillment": "takeaway"})
        events.clear()
        line = {"item_id": "coffee", "quantity": 2, "options": {}, "note": ""}
        held = await host._tool(
            "kiosk_checkout", {"lines": [line], "hold": True, "fulfillment": "takeaway"}
        )
        assert held["held"] is True
        assert views(events) == []

    asyncio.run(run())


def test_adding_a_drink_with_a_note_opens_cart_sidebar(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        line = {"item_id": "coffee", "quantity": 1, "options": {}, "note": "ít đá"}
        held = await host._tool("kiosk_checkout", {"lines": [line], "hold": True})
        assert held["held"] is True
        assert views(events)[-1] == "cart"

    asyncio.run(run())


def test_adding_a_drink_with_explicit_payment_method_opens_cart_sidebar(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        line = {"item_id": "coffee", "quantity": 1, "options": {}, "note": ""}
        held = await host._tool(
            "kiosk_checkout", {"lines": [line], "hold": True, "method": "vietqr"}
        )
        assert held["held"] is True
        assert views(events)[-1] == "cart"

    asyncio.run(run())


def test_voice_order_note_and_fulfillment_open_sidebar_while_touch_does_not(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        await coffee(host)
        events.clear()
        await host._tool("kiosk_order_note", {"note": "ít đường"})
        assert views(events)[-1] == "cart"
        events.clear()
        await host._tool("kiosk_fulfillment", {"fulfillment": "takeaway"})
        assert views(events)[-1] == "payment"
        events.clear()
        await act(host, type="order_note", value="không đá")
        await act(host, type="fulfillment", value="takeaway")
        assert views(events) == []

    asyncio.run(run())


def test_voice_fulfillment_on_empty_cart_does_not_open_sidebar(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        await host._tool("kiosk_fulfillment", {"fulfillment": "takeaway"})
        assert views(events) == []

    asyncio.run(run())


def test_voice_cart_set_with_note_opens_cart_sidebar(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        await coffee(host)
        assert views(events) == []
        await host._tool(
            "kiosk_cart",
            {"action": "set", "item_id": "coffee", "quantity": 1, "note": "ít đá"},
        )
        assert views(events)[-1] == "cart"

    asyncio.run(run())


def test_points_applied_shows_payment(svc):
    async def run():
        events = []
        with_member(svc, MEMBER)
        host = host_for(svc, events)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        held = await voice_pay(host)
        assert held["error"] == "points_applied"
        assert views(events)[-1] == "payment"

    asyncio.run(run())


def test_total_changed_shows_payment(svc):
    async def run():
        events = []
        host = voucher_host(svc, VoucherShop(eligible=[VIP]), events)
        await coffee(host)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        await host._tool("kiosk_points", {"action": "cancel"})  # points decided: no offer
        await act(host, type="voucher_off")  # the screen: dearer than Trend said
        held = await voice_pay(host)
        assert held["error"] == "total_changed"
        assert views(events)[-1] == "payment"

    asyncio.run(run())


def test_progress_shows_done_only_for_a_paid_or_local_order(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        unpaid = {"id": "u1", "payment_status": "unverified", "merchant": {"state": "ok"}}
        paid = {**unpaid, "id": "p1", "payment_status": "paid"}
        local = {"id": "l1", "payment_status": "unverified"}
        for orders, expected in (
            ([], "payment"),
            ([unpaid, paid], "payment"),
            ([paid, unpaid], "progress"),
            ([local], "progress"),
        ):
            svc.progress = lambda token, orders=orders: {"orders": orders, "handoffs": []}
            await host._tool("kiosk_progress", {})
            assert views(events)[-1] == expected, orders

    asyncio.run(run())


def test_customer_tool_names_the_member_button():
    (tool,) = [t for t in TOOLS if t["name"] == "kiosk_customer"]
    assert "Tôi là thành viên" in tool["description"]
    assert "tap Tích điểm" not in tool["description"]
