"""The voucher QR scan dialog on the C920 (spec 2026-12-02-kiosk-voucher-qr-scan-design.md).

While "Quét mã QR voucher" is open, a QR the C920 reads is a voucher: looked up by slug, then by
code, and applied as a typed code would be. The QR text and the slug never reach a log, Codex,
an event or the screen. No requests reach the real coffee shop."""

import asyncio
import json
import logging
import threading

import pytest
from test_kiosk_loyalty import PHONE, placed, with_member
from test_kiosk_qr import act, qr_host
from test_merchant_vouchers import raw_voucher
from test_service_vouchers import VoucherShop

from trendcoffee.kiosk import TOOLS, KioskError
from trendcoffee.next_say import VOUCHER_POPUP

QR = "ffc6043e7a"
OPEN = raw_voucher(
    code="TestAI2611",
    slug=QR,
    title="TestAI2611",
    value=10,
    minOrderValue=0,
    isVerificationIdentity=False,
)


def scan_host(svc, events=None, member=False, **shop):
    return qr_host(svc, VoucherShop(**{"slugs": {QR: OPEN}, **shop}), events, member=member)


async def coffee(host, quantity=1):
    return await host._tool(
        "kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": quantity}
    )


async def opened(host):
    await coffee(host)
    return await act(host, type="voucher_scan", value=True)


async def scanned(host, text):
    await host._on_qr(text)
    if host._voucher_lookup is not None:
        await host._voucher_lookup
    await asyncio.sleep(0)  # the qr_read flash is spawned


def lookups(host):
    shop = host.service.merchant.transport.handler
    return [query for _, path, query in shop.calls if path == "/voucher/specific/public"]


def test_opening_the_dialog_starts_scanning_and_closing_stops_it(svc):
    async def run():
        events = []
        host = scan_host(svc, events)
        with pytest.raises(KioskError, match="voucher_needs_cart"):
            await act(host, type="voucher_scan", value=True)
        snapshot = await opened(host)
        assert snapshot["voucherDialog"] is True and snapshot["voucherChecking"] is False
        assert host._qr_purpose() == "voucher"
        assert host.vision.scans() == [True]
        assert [e for e in events if e["type"] == "state"][-1]["voucherDialog"] is True
        snapshot = await act(host, type="voucher_scan", value=False)
        assert snapshot["voucherDialog"] is False and host.vision.scans() == [True, False]
        with pytest.raises(KioskError, match="invalid_voucher_scan"):
            await act(host, type="voucher_scan", value="yes")

    asyncio.run(run())


def test_a_scanned_voucher_applies_and_closes_the_dialog(svc, caplog):
    caplog.set_level(logging.DEBUG, logger="trendcoffee")

    async def run():
        events = []
        host = scan_host(svc, events)
        await opened(host)
        await scanned(host, QR)
        snapshot = host.snapshot()
        assert snapshot["voucherDialog"] is False and host.vision.scans() == [True, False]
        assert snapshot["voucher"]["title"] == "Mã giảm giá"
        assert snapshot["voucher"]["percent"] == 10 and snapshot["payableVnd"] == 31500
        assert [e["type"] for e in events].count("qr_read") == 1
        text = json.dumps([snapshot, events], ensure_ascii=False) + caplog.text
        assert QR not in text and "testai2611" not in text.lower()

    asyncio.run(run())


def test_a_voucher_url_qr_applies_too(svc):
    async def run():
        host = scan_host(svc)
        await opened(host)
        await scanned(host, f"https://trendcoffee.net/voucher/{QR}")
        assert host.snapshot()["voucher"]["percent"] == 10

    asyncio.run(run())


def test_a_non_voucher_qr_keeps_the_dialog_open_with_an_error(svc):
    async def run():
        host = scan_host(svc)
        await opened(host)
        await scanned(host, "two words")
        snapshot = host.snapshot()
        assert snapshot["voucherDialog"] is True
        assert snapshot["voucher"]["error"] == "voucher_qr_invalid"
        assert lookups(host) == []

    asyncio.run(run())


def test_a_refused_qr_is_looked_up_once_per_opening(svc):
    async def run():
        host = scan_host(svc)
        await opened(host)
        for _ in range(3):
            await scanned(host, "deadbeef00")
            assert host.snapshot()["voucher"]["error"] == "voucher_not_found"
        assert lookups(host) == [{"slug": "deadbeef00"}, {"code": "deadbeef00"}]
        await act(host, type="voucher_scan", value=False)
        await act(host, type="voucher_scan", value=True)
        assert host.snapshot()["voucher"] is None, "a new opening starts without the old error"
        await scanned(host, "deadbeef00")
        assert len(lookups(host)) == 4

    asyncio.run(run())


def test_a_voucher_found_after_the_dialog_closed_is_not_applied(svc):
    async def run():
        host = scan_host(svc)
        await opened(host)
        async with host.lock:  # the guest's close takes the host lock before the lookup
            await host._on_qr(QR)
            await asyncio.sleep(0)
            await host._set_voucher_dialog(False)
        await host._voucher_lookup
        assert host.snapshot()["voucher"] is None and lookups(host) == []

    asyncio.run(run())


def test_a_lookup_finishing_after_the_session_ended_is_dropped(svc):
    async def run():
        host = scan_host(svc)
        await opened(host)
        async with host.lock:  # the session ends before the lookup takes the lock
            await host._on_qr(QR)
            await asyncio.sleep(0)
            host.generation += 1
        await host._voucher_lookup
        assert host.voucher_code_record is None and lookups(host) == []

    asyncio.run(run())


def test_the_dialog_closes_when_the_cart_empties(svc):
    async def run():
        host = scan_host(svc)
        await opened(host)
        line = host.cart[0]["key"]
        snapshot = await host._tool("kiosk_cart", {"action": "remove", "line_key": line})
        assert snapshot.get("voucherDialog", host.voucher_dialog) is False
        assert host.voucher_dialog is False and host.vision.scans() == [True, False]

    asyncio.run(run())


def test_the_dialog_cannot_open_while_a_xu_qr_is_awaited(svc):
    async def run():
        host = scan_host(svc, member=True)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        host._points_offered = True
        await host._tool("kiosk_payment", {"method": "xu"})
        order = await placed(host)
        assert order["payment"]["status"] == "awaiting_scan"
        await coffee(host)  # a new cart beside the order that waits for the Xu QR
        with pytest.raises(KioskError, match="voucher_scan_busy"):
            await act(host, type="voucher_scan", value=True)
        assert host._qr_purpose() == "xu"

    asyncio.run(run())


def test_member_keypad_wins_over_the_voucher_dialog(svc):
    async def run():
        host = scan_host(svc)
        await opened(host)
        await act(host, type="member_scan", value=True)
        assert host._qr_purpose() == "member"

    asyncio.run(run())


def test_voucher_checking_is_true_only_while_a_lookup_runs(svc):
    async def run():
        events = []
        host = scan_host(svc, events)
        await opened(host)
        started, gate = threading.Event(), threading.Event()
        original = svc.voucher_options

        def voucher_options(*args, **kwargs):
            started.set()
            gate.wait(5)
            return original(*args, **kwargs)

        svc.voucher_options = voucher_options
        await host._on_qr(QR)
        while not started.is_set():
            await asyncio.sleep(0.01)
        assert [e for e in events if e["type"] == "state"][-1]["voucherChecking"] is True
        gate.set()
        await host._voucher_lookup
        assert host.snapshot()["voucherChecking"] is False

    asyncio.run(run())


# Final review (2026-12-02) I1: a second voucher that applies is a success, not "no longer applies".
def test_a_second_scanned_voucher_replaces_the_first_and_closes_the_dialog(svc):
    five = raw_voucher(
        code="OTHER5",
        slug="other5slug",
        title="Năm",
        value=5,
        minOrderValue=0,
        isVerificationIdentity=False,
    )

    async def run():
        host = scan_host(svc, slugs={QR: OPEN, "other5slug": five})
        await opened(host)
        await scanned(host, QR)
        await act(host, type="voucher_scan", value=True)
        await scanned(host, "other5slug")
        snapshot = host.snapshot()
        assert snapshot["voucherDialog"] is False
        assert snapshot["voucher"]["error"] is None and snapshot["voucher"]["percent"] == 5

    asyncio.run(run())


# Final review I2: a refusal is remembered only for the guest and cart it was given for.
def test_a_voucher_refused_before_sign_in_is_looked_up_again_after_it(svc):
    vip = raw_voucher(slug="vipslug", minOrderValue=0)

    async def run():
        host = scan_host(svc, slugs={QR: OPEN, "vipslug": vip})
        await opened(host)
        await scanned(host, "vipslug")
        assert host.snapshot()["voucher"]["error"] == "voucher_needs_member"
        with_member(svc)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        before = len(lookups(host))
        await scanned(host, "vipslug")
        assert len(lookups(host)) > before
        assert host.snapshot()["voucher"]["error"] != "voucher_needs_member"

    asyncio.run(run())


def test_the_member_dialog_closes_the_voucher_dialog(svc):
    async def run():
        host = scan_host(svc)
        await opened(host)
        await act(host, type="member_scan", value=True)
        assert host.snapshot()["voucherDialog"] is False

    asyncio.run(run())


# Final review M2 (graded Important): a voucher check that is down is not asked on every resend.
def test_a_voucher_lookup_outage_pauses_the_scan_lookups(svc):
    async def run():
        host = scan_host(svc, slugs={QR: 503})
        await opened(host)
        for _ in range(3):
            await scanned(host, QR)
            assert host.snapshot()["voucher"]["error"] == "voucher_unavailable"
        assert len(lookups(host)) == 1
        host.clock.now += 60
        await scanned(host, QR)
        assert len(lookups(host)) == 2

    asyncio.run(run())


# Owner 2026-12-03: saying "Mình muốn sử dụng voucher" (Codex: kiosk_voucher enter) opens the
# "Quét mã QR voucher" popup, not only the code field.
def test_saying_voucher_opens_the_scan_popup(svc):
    async def run():
        events = []
        host = scan_host(svc, events)
        await coffee(host)
        assert await host._tool("kiosk_voucher", {"action": "enter"}) == {
            "entry_open": True,
            "say": VOUCHER_POPUP,
        }
        assert host.snapshot()["voucherDialog"] is True and host._qr_purpose() == "voucher"
        # The page still gets the event: it shows the cart, where the popup lives.
        assert [e for e in events if e["type"] == "action"][-1]["name"] == "voucher_entry"

    asyncio.run(run())


def test_saying_voucher_replaces_the_member_popup(svc):
    async def run():
        host = scan_host(svc)
        await coffee(host)
        await act(host, type="member_scan", value=True)
        await host._tool("kiosk_voucher", {"action": "enter"})
        snapshot = host.snapshot()
        assert snapshot["memberScan"] is False and snapshot["voucherDialog"] is True

    asyncio.run(run())


def test_saying_voucher_without_the_camera_keeps_to_the_code_field(svc):
    async def run():
        events = []
        host = scan_host(svc, events)
        await coffee(host)
        host.local_camera_available = False
        assert await host._tool("kiosk_voucher", {"action": "enter"}) == {
            "entry_open": True,
            "say": VOUCHER_POPUP,
        }
        assert host.snapshot()["voucherDialog"] is False
        assert [e for e in events if e["type"] == "action"][-1]["name"] == "voucher_entry"

    asyncio.run(run())


def test_the_voucher_tool_tells_trend_to_offer_scan_or_typing():
    description = next(t for t in TOOLS if t["name"] == "kiosk_voucher")["description"]
    assert "Anh chị đưa mã QR voucher vào camera, hoặc chạm ô để gõ mã nhé" in description
    assert "never ask the guest to say or read a code" in description
