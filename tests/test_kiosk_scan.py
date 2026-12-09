"""kiosk_scan: Codex opens and closes the Tích điểm sign-in (owner, 2026-11-30).

The dialog stays open until the guest says bỏ or taps close, a member is attached, an order is
placed or the guest leaves; voice and touch share one host flag.
"""

import asyncio
import json

import pytest
from test_kiosk_loyalty import PHONE, SLUG, placed
from test_kiosk_qr import ROW, act, qr_host, scan, with_slug
from test_service_loyalty import Shop

from trendcoffee.kiosk import TOOLS, KioskError


def states(events):
    return [event for event in events if event["type"] == "state"]


async def kiosk_scan(host, action):
    return await host._tool("kiosk_scan", {"action": action})


def test_kiosk_scan_opens_the_dialog_and_the_camera(svc):
    async def run():
        events = []
        host = qr_host(svc, events=events, member=False)
        result = await kiosk_scan(host, "open")
        assert result["opened"] is True and result["camera"] is True
        snapshot = host.snapshot()
        assert snapshot["memberDialog"] is True and snapshot["memberScan"] is True
        assert host.vision.scans() == [True]
        assert states(events)[-1]["memberDialog"] is True

    asyncio.run(run())


def test_the_dialog_has_no_timeout(svc):
    async def run():
        host = qr_host(svc, member=False)
        await kiosk_scan(host, "open")
        host.clock.now += 600
        await host._qr_tick()
        snapshot = host.snapshot()
        assert snapshot["memberDialog"] is True and snapshot["memberScan"] is True
        assert host.vision.scans() == [True]

    asyncio.run(run())


def test_kiosk_scan_close_and_touch_close_share_the_flag(svc):
    async def run():
        host = qr_host(svc, member=False)
        await kiosk_scan(host, "open")
        await act(host, type="member_scan", value=False)
        assert host.snapshot()["memberDialog"] is False
        assert host.vision.scans() == [True, False]
        await act(host, type="member_scan", value=True)
        assert host.snapshot()["memberDialog"] is True
        result = await kiosk_scan(host, "close")
        assert result["opened"] is False and host.snapshot()["memberDialog"] is False
        assert host.vision.scans() == [True, False, True, False]

    asyncio.run(run())


def test_open_twice_is_one_window(svc):
    async def run():
        host = qr_host(svc, member=False)
        serial = host.member_dialog_serial
        await kiosk_scan(host, "open")
        await act(host, type="member_scan", value=True)  # the screen's own open, as it follows
        await kiosk_scan(host, "open")
        assert host.vision.scans() == [True]
        assert host.member_dialog_serial == serial + 1

    asyncio.run(run())


def test_without_camera_the_dialog_opens_for_the_keypad(svc):
    async def run():
        host = qr_host(svc, member=False)
        host.local_camera_available = False
        result = await kiosk_scan(host, "open")
        assert result["opened"] is True and result["camera"] is False
        snapshot = host.snapshot()
        assert snapshot["memberDialog"] is True and snapshot["memberScan"] is False

    asyncio.run(run())


def test_refusals(svc):
    async def run():
        host = qr_host(svc)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        # Final review I3: Trend gets the label and points it is told to say, never a bare code.
        result = await kiosk_scan(host, "open")
        assert result["opened"] is False and result["error"] == "already_member"
        assert result["member"]["label"] and result["member"]["points"] is not None
        assert host.snapshot()["memberDialog"] is False
        with pytest.raises(KioskError, match="invalid_action"):
            await kiosk_scan(host, "maybe")
        host._points_offered = True  # points answered: not under test
        await host._tool("kiosk_customer", {"action": "forget"})
        await placed(host)
        # An unpaid placed order no longer refuses it (owner 2026-12-01): the next order's member.
        result = await kiosk_scan(host, "open")
        assert result["opened"] is True and result["applies_from_next_order"] is True

    asyncio.run(run())


def test_attach_by_phone_closes_it(svc):
    async def run():
        host = qr_host(svc)
        await kiosk_scan(host, "open")
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        assert host.snapshot()["memberDialog"] is False and host.member_dialog is False

    asyncio.run(run())


def test_attach_by_qr_closes_it(svc):
    async def run():
        host = qr_host(svc, Shop(users=[ROW]), member=False)
        await kiosk_scan(host, "open")
        await scan(host, SLUG)
        assert host.snapshot()["member"] is not None
        assert host.snapshot()["memberDialog"] is False

    asyncio.run(run())


def test_placing_an_order_closes_it(svc):
    async def run():
        host = qr_host(svc, member=False)
        await kiosk_scan(host, "open")
        await placed(host)
        assert host.snapshot()["memberDialog"] is False

    asyncio.run(run())


def test_a_new_guest_starts_closed(svc):
    async def run():
        host = qr_host(svc, member=False)
        await kiosk_scan(host, "open")
        host._reset_qr()
        assert host.member_dialog is False and host.snapshot()["memberDialog"] is False

    asyncio.run(run())


def test_no_slug_or_phone_in_results(svc):
    async def run():
        events = []
        host = qr_host(svc, Shop(users=[ROW]), events, member=False)
        with_slug(svc)
        shown = [await kiosk_scan(host, "open")]
        await scan(host, SLUG)
        shown.append(await kiosk_scan(host, "close"))
        text = json.dumps([shown, events], ensure_ascii=False)
        assert SLUG not in text and PHONE not in text

    asyncio.run(run())


def test_the_tool_is_offered_and_kiosk_customer_points_to_it():
    tools = {tool["name"]: tool for tool in TOOLS}
    scan_tool = tools["kiosk_scan"]
    assert scan_tool["inputSchema"]["properties"]["action"]["enum"] == ["open", "close"]
    assert len(scan_tool["description"].split()) <= 90
    assert "kiosk_scan(action=open)" in tools["kiosk_customer"]["description"]
    assert "ask them to tap" not in tools["kiosk_customer"]["description"]


def test_a_down_merchant_is_asked_again_only_after_a_pause(svc):
    """Final review M2: the dialog has no timeout, so a code held up while the member lookup is
    down must not hold the host for a lookup every 3 s for as long as the guest waits."""

    async def run():
        from test_kiosk_qr import hints

        from trendcoffee.kiosk import VOUCHER_RETRY_SECONDS
        from trendcoffee.service import ServiceError

        events = []
        host = qr_host(svc, events=events, member=False)
        asked = []

        def down(slug):
            asked.append(slug)
            raise ServiceError("member_lookup_unavailable", 503)

        svc.find_member_by_slug = down
        await kiosk_scan(host, "open")
        await scan(host, SLUG)
        await scan(host, SLUG)  # Visual again 3 s later: no second lookup
        assert len(asked) == 1
        assert hints(events) == ["member_lookup_unavailable"] * 2
        host.clock.now += VOUCHER_RETRY_SECONDS + 1
        await scan(host, SLUG)
        assert len(asked) == 2

    asyncio.run(run())
