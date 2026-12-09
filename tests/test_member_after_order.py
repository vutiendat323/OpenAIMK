"""Sign-in while the guest's placed order waits for payment (owner, 2026-12-01, choice A).

Live 13:58: after a VietQR order the guest said "Tôi đã thành viên" and asked for a new order to
sign in; kiosk_scan answered order_locked twice and Trend promised "the next order", which the
lock also refused. The placed order keeps its owner, points and voucher; the member signs in for
the next order, and with drinks in a new cart the points and voucher go to that cart.
"""

import asyncio

import pytest
from test_kiosk_loyalty import PHONE, SLUG, placed
from test_kiosk_qr import ROW, qr_host, scan, waiting_xu
from test_kiosk_vouchers import (
    METRO,
    TYPED,
    VIP,
    VoucherShop,
    coffee,
    decided,
    member,
    voucher_host,
)
from test_service_loyalty import Shop

from trendcoffee.kiosk import KioskError


def orders(svc, host):
    return {order["id"]: order for order in svc.progress(host.token)["orders"]}


def test_kiosk_scan_opens_while_the_placed_order_waits(svc):
    async def run():
        host = qr_host(svc, member=False)
        await placed(host)
        result = await host._tool("kiosk_scan", {"action": "open"})
        assert result["opened"] is True and result["camera"] is True
        assert result["applies_from_next_order"] is True
        assert host.snapshot()["memberDialog"] is True

    asyncio.run(run())


def test_a_member_found_after_the_order_owns_only_the_next_order(svc):
    async def run():
        host = qr_host(svc)
        first = await placed(host)
        found = await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        assert found["found"] is True and found["applies_from_next_order"] is True
        host._points_offered = True  # points answered: not under test
        second = await placed(host)
        placed_orders = orders(svc, host)
        assert placed_orders[first["id"]].get("member") is None, "the placed order keeps no owner"
        assert placed_orders[second["id"]]["member"] == {"slug": SLUG, "label": "Minh"}

    asyncio.run(run())


def test_a_member_qr_read_while_a_vietqr_order_waits_signs_the_guest_in(svc):
    async def run():
        host = qr_host(svc, Shop(users=[ROW]), member=False)
        await placed(host)
        await host._tool("kiosk_scan", {"action": "open"})
        assert host._qr_purpose() == "member"
        await scan(host, SLUG)
        assert host.snapshot()["member"] is not None

    asyncio.run(run())


def test_an_order_waiting_for_the_guests_xu_qr_keeps_the_camera(svc):
    async def run():
        host = qr_host(svc)
        await waiting_xu(host)
        await host._tool("kiosk_customer", {"action": "forget"})
        result = await host._tool("kiosk_scan", {"action": "open"})
        assert result["opened"] is True and result["camera"] is False, "the keypad only"
        assert host._qr_purpose() == "xu"

    asyncio.run(run())


def test_points_go_to_the_next_cart_but_never_to_the_placed_order(svc):
    async def run():
        host = qr_host(svc)
        await placed(host)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        with pytest.raises(KioskError, match="order_locked"):
            await host._tool("kiosk_points", {"action": "use", "points": 100})
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        state = await host._tool("kiosk_points", {"action": "use", "points": 100})
        host._points_offered = True  # points said: not under test
        assert state["pointsUsed"] == 100
        second = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert orders(svc, host)[second["id"]]["points_used"] == 100

    asyncio.run(run())


def test_a_voucher_goes_to_the_next_cart_but_never_to_the_placed_order(svc):
    async def run():
        host = voucher_host(svc, VoucherShop(codes={TYPED: METRO}, eligible=[VIP]))
        await coffee(host)
        await member(host)
        decided(host)
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert order["qr_available"]
        with pytest.raises(KioskError, match="order_locked"):
            await host._tool("kiosk_voucher", {"action": "off"})
        await coffee(host)
        await host._tool("kiosk_voucher", {"action": "off"})
        assert host.voucher_off is True

    asyncio.run(run())
