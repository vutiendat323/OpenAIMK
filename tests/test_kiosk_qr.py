"""The C920 reads the guest's Trend-app QR codes (kiosk camera QR, 2026-11-27): the member ID QR
attaches the member while the Tích điểm keypad is open, and the Xu QR pays a member's Xu order that
waits for it. The code itself never reaches a log, Codex, the screen or an event."""

import asyncio
import json
import logging
import re
import threading
import time
from pathlib import Path

import httpx
import pytest
from test_kiosk_loyalty import (
    MEMBER,
    PHONE,
    SLUG,
    host_for,
    placed,
    recording_checkout,
    with_member,
)
from test_merchant import PNG as SHOP_PNG
from test_service_loyalty import (
    MENU,
    SHOP_QR_BODY,
    Shop,
    connect,
    lose_the_self_answer,
    mark_merchant,
    refusal,
)

from trendcoffee.kiosk import QR_HINT_CODES, TOOLS, VOUCHER_RETRY_SECONDS, KioskError
from trendcoffee.service import ServiceError
from trendcoffee.session_notices import guest_situation, xu_qr_sentence, xu_scan_sentence

TOKEN = "Xu7kQ2mP9sLd4Rt8Vb1Nc6Hy3Wf5Ja0ZeGu2Ko8Ti4Mq7Lx1Pr9Ds3Fw6By0Cv5N"  # 64 characters
OTHER_TOKEN = "Pz3Lm8Qa1Rn6Sb4Tc9Ud2Ve7Wf5Xg0Yh3Zi8Aj1Bk6Cl4Dm9En2Fo7Gp5Hq0Ir3J"
ROW = {
    "slug": SLUG,
    "phonenumber": PHONE,
    "firstName": "Nguyễn Văn Minh",
    "accumulatedPoint": {"totalPoints": 1638},
}


CAMERA_UP = {"event": "no_person", "ts": 0, "local_camera_available": True}


class FakeVision:
    """The kiosk's Visual socket (the video owner): what the host sent on it."""

    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    def scans(self):
        return [message["on"] for message in self.sent if message.get("cmd") == "qr_scan"]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def qr_host(svc, shop=None, events=None, member=True):
    """A guest on the real Service with the stateful merchant fake, the C920 and a Visual link."""
    svc.ingest({"menu": {"items": MENU}})
    connect(svc, shop or Shop())
    if member:
        with_member(svc)
    host = host_for(svc, events)
    host.clock = Clock()
    host.vision = FakeVision()
    host.local_camera_available = True  # as Visual's events report the C920
    return host


def with_slug(svc, member=MEMBER):
    asked = []

    def find_member_by_slug(slug):
        asked.append(slug)
        return dict(member) if slug == member["slug"] else {"found": False}

    svc.find_member_by_slug = find_member_by_slug
    return asked


async def act(host, **action):
    return await host.command({"type": "action", "generation": host.generation, "action": action})


async def settle(host):
    for task in [task for task in (host._qr_lookup, host._xu_attempt) if task is not None]:
        await task


async def scan(host, text):
    await host._on_qr(text)
    await settle(host)


async def waiting_xu(host):
    """A member's Xu order placed on the C920: it waits for the guest's own Xu QR."""
    await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
    await host._tool("kiosk_points", {"action": "cancel"})  # this Shop keeps one order's points
    await host._tool("kiosk_payment", {"method": "xu"})
    order = await placed(host)
    assert order["payment"]["status"] == "awaiting_scan"
    return order


def hints(events):
    codes = [event["code"] for event in events if event["type"] == "qr_hint"]
    assert set(codes) <= QR_HINT_CODES, "a qr_hint the screen has no words for"
    return codes


def self_bodies(shop):
    return [b for b in shop.bodies("/payment/initiate") if b.get("pointPaymentType") == "self"]


def blocking_payment(svc):
    """pay_xu_self waits for `gate`; `started` is set once the attempt is at the merchant."""
    started, gate, tokens = threading.Event(), threading.Event(), []
    original = svc.pay_xu_self

    def pay_xu_self(token, order_id, qr_token):
        tokens.append(qr_token)
        started.set()
        gate.wait(5)
        return original(token, order_id, qr_token)

    svc.pay_xu_self = pay_xu_self
    return started, gate, tokens


async def until(condition, seconds=3.0):
    for _ in range(int(seconds / 0.01)):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


def test_the_keypad_opens_member_scanning_until_closed(svc):
    async def run():
        events = []
        host = qr_host(svc, events=events, member=False)
        assert host.snapshot()["memberScan"] is False
        snapshot = await act(host, type="member_scan", value=True)
        assert snapshot["memberScan"] is True
        assert host.vision.scans() == [True]
        assert [e for e in events if e["type"] == "state"][-1]["memberScan"] is True
        # No timeout (owner, 2026-11-30): the dialog waits until it is closed.
        host.clock.now += 600
        await host._qr_tick()
        assert host.vision.scans() == [True]
        # Closing the dialog closes the wait at once.
        await act(host, type="member_scan", value=False)
        assert host.vision.scans() == [True, False]
        assert host.snapshot()["memberScan"] is False and host.member_dialog is False
        assert [e for e in events if e["type"] == "state"][-1]["memberScan"] is False
        with pytest.raises(KioskError, match="invalid_member_scan"):
            await act(host, type="member_scan", value="yes")

    asyncio.run(run())


def test_a_member_id_code_attaches_the_member_like_the_keypad(svc, caplog):
    async def run():
        events = []
        host = qr_host(svc, Shop(users=[ROW]), events, member=False)
        calls = recording_checkout(svc)
        with caplog.at_level(logging.DEBUG):
            await act(host, type="member_scan", value=True)
            await scan(host, SLUG)
        snapshot = host.snapshot()
        assert snapshot["member"] == {"label": "Minh", "points": 1638, "usualItems": []}
        assert snapshot["memberScan"] is False and host.member_dialog is False
        assert host.vision.scans() == [True, False]
        assert hints(events) == []
        for shown in (snapshot, events):
            assert SLUG not in json.dumps(shown, ensure_ascii=False)
        assert SLUG not in caplog.text
        # The member's order is placed under them, as after the keypad.
        host._points_offered = True  # points answered: not under test
        await placed(host)
        assert calls[-1]["member"] == {"slug": SLUG, "label": "Minh"}

    asyncio.run(run())


def test_a_member_code_that_finds_nobody_says_why(svc):
    async def run():
        events = []
        host = qr_host(svc, Shop(users=[ROW]), events, member=False)
        await act(host, type="member_scan", value=True)
        await scan(host, "nobody1234")
        await scan(host, OTHER_TOKEN)  # a Xu QR held up at the keypad
        await scan(host, "https://example.com/not-a-member")  # no member ID at all
        assert hints(events) == ["member_not_found", "xu_qr_while_member", "member_not_found"]

        def down(slug):
            raise ServiceError("member_lookup_unavailable", 503)

        svc.find_member_by_slug = down
        await scan(host, SLUG)
        assert hints(events)[-1] == "member_lookup_unavailable"
        assert host.snapshot()["member"] is None and host.vision.scans() == [True]
        text = json.dumps(events, ensure_ascii=False)
        assert "nobody1234" not in text and OTHER_TOKEN not in text and SLUG not in text

    asyncio.run(run())


def test_a_member_code_that_finds_nobody_is_looked_up_once_per_keypad_window(svc):
    async def run():
        events = []
        host = qr_host(svc, events=events, member=False)
        asked = with_slug(svc)
        await act(host, type="member_scan", value=True)
        for _ in range(3):  # Visual sends a held code again every 3 s
            await scan(host, "nobody1234")
            await scan(host, OTHER_TOKEN)
        assert len(asked) == 2
        assert hints(events) == ["member_not_found", "xu_qr_while_member"] * 3
        # The keypad closed and opened again: a new window asks again.
        await act(host, type="member_scan", value=False)
        await act(host, type="member_scan", value=True)
        await scan(host, "nobody1234")
        assert len(asked) == 3
        # No timeout (2026-11-30): the same opening still remembers the miss much later.
        host.clock.now += 600
        await host._qr_tick()
        await scan(host, "nobody1234")
        assert len(asked) == 3
        # A lookup that could not be made is never remembered as a miss; it is asked again once
        # the retry pause is over (final review M2, 2026-11-30).

        def down(slug):
            asked.append(slug)
            raise ServiceError("member_lookup_unavailable", 503)

        svc.find_member_by_slug = down
        await scan(host, SLUG)
        host.clock.now += VOUCHER_RETRY_SECONDS + 1
        await scan(host, SLUG)
        assert len(asked) == 5
        assert hints(events)[-2:] == ["member_lookup_unavailable"] * 2
        text = json.dumps(events, ensure_ascii=False)
        assert "nobody1234" not in text and OTHER_TOKEN not in text

    asyncio.run(run())


def test_a_code_while_nothing_waits_is_dropped(svc):
    async def run():
        events = []
        host = qr_host(svc, events=events)
        asked = with_slug(svc)
        paid = []
        svc.pay_xu_self = lambda *args: paid.append(args)
        await scan(host, SLUG)  # no keypad open and no Xu order waiting
        await act(host, type="member_scan", value=True)
        for bad in (None, 7, "", "x" * 513):
            await scan(host, bad)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        await scan(host, SLUG)  # a member is attached already
        assert asked == [] and paid == [] and hints(events) == []

    asyncio.run(run())


def test_a_qr_event_never_reaches_presence(svc):
    import websockets

    async def run():
        received = []

        async def visual(socket):
            received.append(json.loads(await socket.recv()))
            await socket.send(json.dumps(CAMERA_UP))
            received.append(json.loads(await socket.recv()))
            await socket.send(json.dumps({"event": "qr", "text": SLUG}))
            await socket.send(json.dumps({"event": "no_person", "ts": 0}))
            await asyncio.sleep(2)

        async with websockets.serve(visual, "127.0.0.1", 0) as server:
            host = qr_host(svc, member=False)
            host.vision = None
            host.visual_url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            asked = with_slug(svc)
            observed = []

            async def observe(event):
                observed.append(event)

            host.observe = observe
            await act(host, type="member_scan", value=True)
            host.controller = "kiosk"
            task = asyncio.create_task(host._vision_loop())
            try:
                await until(lambda: len(observed) == 2)
                await settle(host)
            finally:
                host.controller = None
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        assert received[0]["cmd"] == "video_start"
        assert received[1] == {"cmd": "qr_scan", "on": True}
        assert observed == [CAMERA_UP, {"event": "no_person", "ts": 0}]
        assert asked == [SLUG] and host.snapshot()["member"]["label"] == "Minh"

    asyncio.run(run())


def previews(events):
    return [event["jpeg"] for event in events if event["type"] == "qr_preview"]


async def drain_previews(host):
    while host._preview_task is not None and not host._preview_task.done():
        await host._preview_task


def test_previews_are_forwarded_only_while_scanning(svc):
    async def run():
        events = []
        host = qr_host(svc, events=events, member=False)
        host._on_qr_preview("AAAA")  # scanning is off
        await drain_previews(host)
        assert previews(events) == []
        await act(host, type="member_scan", value=True)
        host._on_qr_preview("BBBB")
        await drain_previews(host)
        assert [e for e in events if e["type"] == "qr_preview"] == [
            {"type": "qr_preview", "generation": host.generation, "jpeg": "BBBB"}
        ]
        for bad in (None, 7, "", "x" * 200_001, b"AAAA"):
            host._on_qr_preview(bad)
        await drain_previews(host)
        assert previews(events) == ["BBBB"]
        await act(host, type="member_scan", value=False)  # scanning off again
        host._on_qr_preview("CCCC")
        await drain_previews(host)
        assert previews(events) == ["BBBB"]

    asyncio.run(run())


def test_a_slow_page_gets_only_the_newest_preview(svc):
    async def run():
        events, gate, entered = [], asyncio.Event(), asyncio.Event()
        host = qr_host(svc, events=events, member=False)

        async def send(event):
            if event["type"] == "qr_preview":
                entered.set()
                await gate.wait()
            events.append(event)

        host.send = send
        await act(host, type="member_scan", value=True)
        host._on_qr_preview("one")
        await asyncio.wait_for(entered.wait(), 1)  # the first one is stuck in send
        host._on_qr_preview("two")
        host._on_qr_preview("three")
        async with host.lock:  # a state meanwhile is not held up behind the previews
            await asyncio.wait_for(host.state(), 1)
        assert previews(events) == [] and any(e["type"] == "state" for e in events)
        gate.set()
        await drain_previews(host)
        assert previews(events) == ["one", "three"]

    asyncio.run(run())


def test_no_preview_after_the_session_ends(svc):
    async def run():
        events = []
        host = qr_host(svc, events=events, member=False)
        await act(host, type="member_scan", value=True)
        host._on_qr_preview("AAAA")
        await host.end("idle")
        await drain_previews(host)
        assert previews(events) == [] and host._preview_latest is None
        host._on_qr_preview("BBBB")  # no guest
        await drain_previews(host)
        assert previews(events) == []

    asyncio.run(run())


def test_a_preview_never_reaches_presence(svc, caplog):
    import websockets

    async def run():
        async def visual(socket):
            await socket.recv()
            await socket.send(json.dumps(CAMERA_UP))
            await socket.recv()
            await socket.send(json.dumps({"event": "qr_preview", "jpeg": "PREVIEWJPEG"}))
            await socket.send(json.dumps({"event": "no_person", "ts": 0}))
            await asyncio.sleep(2)

        async with websockets.serve(visual, "127.0.0.1", 0) as server:
            events = []
            host = qr_host(svc, events=events, member=False)
            host.vision = None
            host.visual_url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            observed = []

            async def observe(event):
                observed.append(event)

            host.observe = observe
            await act(host, type="member_scan", value=True)
            host.controller = "kiosk"
            task = asyncio.create_task(host._vision_loop())
            try:
                await until(lambda: len(observed) == 2)
                await drain_previews(host)
            finally:
                host.controller = None
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        assert observed == [CAMERA_UP, {"event": "no_person", "ts": 0}]
        assert previews(events) == ["PREVIEWJPEG"]
        assert "PREVIEWJPEG" not in caplog.text

    asyncio.run(run())


def test_a_routed_code_flashes_qr_read(svc):
    async def run():
        events = []
        host = qr_host(svc, Shop(users=[ROW]), events, member=False)
        await scan(host, SLUG)  # nothing waits: dropped
        assert not [e for e in events if e["type"] == "qr_read"]
        await act(host, type="member_scan", value=True)
        await scan(host, SLUG)
        reads = [e for e in events if e["type"] == "qr_read"]
        assert reads == [{"type": "qr_read", "generation": host.generation}]

    asyncio.run(run())


def test_a_slow_page_does_not_hold_up_a_read_code(svc, caplog):
    async def run():
        events, gate = [], asyncio.Event()
        host = qr_host(svc, Shop(users=[ROW]), events, member=False)

        async def send(event):
            if event["type"] == "qr_read":
                await gate.wait()
            events.append(event)

        host.send = send
        await act(host, type="member_scan", value=True)
        started = time.monotonic()
        with caplog.at_level(logging.WARNING):
            await host._on_qr(SLUG)  # returns at once, not after emit's 2 s timeout
            assert time.monotonic() - started < 0.5
            await settle(host)  # the lookup still runs
            assert host.snapshot()["member"]["label"] == "Minh"
            assert not [e for e in events if e["type"] == "qr_read"]
            gate.set()
            await asyncio.gather(*host.cleanup_tasks)
        assert [e["type"] for e in events if e["type"] == "qr_read"] == ["qr_read"]
        assert "dropped" not in caplog.text

    asyncio.run(run())


def test_a_failed_read_flash_is_not_a_dropped_code(svc, caplog):
    async def run():
        host = qr_host(svc, Shop(users=[ROW]), member=False)

        async def send(event):
            if event["type"] == "qr_read":
                raise RuntimeError("page gone")

        host.send = send
        await act(host, type="member_scan", value=True)
        with caplog.at_level(logging.WARNING):
            await scan(host, SLUG)
            await asyncio.gather(*host.cleanup_tasks)
        assert host.snapshot()["member"]["label"] == "Minh"
        assert "dropped" not in caplog.text

    asyncio.run(run())


def test_a_xu_order_placed_on_the_c920_waits_for_the_scan(svc):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        calls = recording_checkout(svc)
        assert host.snapshot()["qrCamera"] is True
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        host._points_offered = True
        await host._tool("kiosk_points", {"action": "use", "points": 500})
        await host._tool("kiosk_payment", {"method": "xu"})
        order = await placed(host)
        assert calls[-1]["xu_scan"] is True
        # The payment is ready on screen (the waiting panel): the exact qr_reply rule applies.
        assert order["payment"]["status"] == "awaiting_scan" and order["qr_available"] is True
        assert order["qr_reply"] == xu_scan_sentence(order["vibrating_card"])
        assert shop.bodies("/payment/initiate") == []
        assert host.vision.scans() == [True]
        assert host.snapshot()["member"]["points"] == 1138, "the points spent leave the balance"
        again = await host._tool("kiosk_payment", {})
        assert again["payment"]["status"] == "awaiting_scan" and again["qr_available"] is True
        assert again["qr_reply"] == xu_scan_sentence(order["vibrating_card"])
        shown_again = await host._tool("kiosk_checkout", {})  # the re-shown placed order
        assert shown_again["qr_available"] is True
        assert shown_again["qr_reply"] == xu_scan_sentence(order["vibrating_card"])
        shown = [e["order"] for e in events if e["type"] == "order"][-1]
        assert shown["payment"]["status"] == "awaiting_scan"
        assert host.vision.scans() == [True]

    asyncio.run(run())


def test_a_xu_order_without_a_member_keeps_the_shop_qr(svc):
    async def run():
        host = qr_host(svc, member=False)
        calls = recording_checkout(svc)
        await host._tool("kiosk_payment", {"method": "xu"})
        order = await placed(host)
        assert calls[-1]["xu_scan"] is False and order["payment"]["status"] == "pending"
        assert order["qr_available"] is True and order["qr_reply"] == xu_qr_sentence(
            order["vibrating_card"]
        )
        assert host.vision.scans() == []
        assert host.snapshot()["qrCamera"] is True, "the Xu choice asks for Tích điểm first"

    asyncio.run(run())


@pytest.mark.parametrize("camera", ["device", "no_visual_link", "c920_down", "c920_unknown"])
def test_the_device_camera_keeps_the_shop_xu_qr(svc, camera):
    async def run():
        host = qr_host(svc)
        if camera == "device":
            host.camera_source = "device"
        elif camera == "no_visual_link":
            host.vision = None
        else:  # Visual says the C920 is down, or has not said yet
            host.local_camera_available = False if camera == "c920_down" else None
        calls = recording_checkout(svc)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        host._points_offered = True
        await act(host, type="member_scan", value=True)
        await host._tool("kiosk_payment", {"method": "xu"})
        order = await placed(host)
        assert calls[-1]["xu_scan"] is False
        assert order["qr_available"] and order["payment"]["status"] == "pending"
        assert host.snapshot()["qrCamera"] is False and host.snapshot()["memberScan"] is False
        if host.vision is not None:
            assert host.vision.scans() == []

    asyncio.run(run())


def test_scanning_waits_for_visual_to_report_the_c920(svc):
    """Visual's events say whether the C920 works (local_camera_available): only while they say
    so does a QR wait open, and the screen's camera lines follow."""
    import websockets

    async def run():
        events, received = [], []
        reported, checked = asyncio.Event(), asyncio.Event()

        async def visual(socket):
            received.append(json.loads(await socket.recv()))
            down = {**CAMERA_UP, "local_camera_available": False}
            await socket.send(json.dumps(down))
            await reported.wait()
            await socket.send(json.dumps(CAMERA_UP))
            received.append(json.loads(await socket.recv()))
            await checked.wait()
            await socket.send(json.dumps(down))
            received.append(json.loads(await socket.recv()))
            await asyncio.sleep(2)

        async with websockets.serve(visual, "127.0.0.1", 0) as server:
            host = qr_host(svc, events=events, member=False)
            host.vision, host.local_camera_available = None, None
            host.visual_url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            await act(host, type="member_scan", value=True)  # the keypad is open
            host.controller = "kiosk"
            task = asyncio.create_task(host._vision_loop())
            try:
                await until(lambda: host.local_camera_available is False)
                await asyncio.sleep(0.05)
                assert host.snapshot()["qrCamera"] is False
                assert host.snapshot()["memberScan"] is False
                assert len(received) == 1, "no scanning while the C920 is down"
                reported.set()
                await until(lambda: len(received) == 2)
                assert received[1] == {"cmd": "qr_scan", "on": True}
                states = [e for e in events if e["type"] == "state"]
                assert states[-1]["qrCamera"] is True and states[-1]["memberScan"] is True
                checked.set()
                await until(lambda: len(received) == 3)
                assert received[2] == {"cmd": "qr_scan", "on": False}
                assert host.snapshot()["qrCamera"] is False
            finally:
                reported.set(), checked.set()  # a failure never leaves the fake Visual waiting
                host.controller = None
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        assert received[0]["cmd"] == "video_start"
        cameras = [e["local_available"] for e in events if e["type"] == "camera"]
        assert cameras == [False, True, False]
        assert host.local_camera_available is None, "unknown again once the link is gone"

    asyncio.run(run())


def test_a_token_of_another_user_hints_not_owner(svc):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        order = await waiting_xu(host)
        shop.self_answers = [refusal(160205, message="QR token does not belong to the order owner")]
        await scan(host, TOKEN)
        assert hints(events) == ["xu_not_owner"]
        assert svc.payment(host.token, order["id"])["status"] == "awaiting_scan"
        assert host.vision.scans() == [True]
        assert TOKEN not in json.dumps(events, ensure_ascii=False)

    asyncio.run(run())


def test_a_xu_token_pays_once_and_scanning_stops(svc, caplog):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        host.loop = asyncio.get_running_loop()  # the service's paid listener reaches the host
        order = await waiting_xu(host)
        with caplog.at_level(logging.DEBUG):
            await scan(host, TOKEN)
        assert [b["qrToken"] for b in self_bodies(shop)] == [TOKEN]
        shown = [e["order"] for e in events if e["type"] == "order"][-1]
        assert shown["id"] == order["id"] and shown["payment"]["status"] == "paid"
        assert shown["payment_status"] == "paid"
        assert host.vision.scans() == [True, False]
        assert hints(events) == []
        # The existing paid notice: the guest hears of it once, as for any verified payment.
        await until(lambda: any(e.get("view") == "progress" and "order_id" in e for e in events))
        assert host.paid_seen == {order["id"]}
        await scan(host, TOKEN)  # nothing waits any more
        assert len(self_bodies(shop)) == 1
        payment = await host._tool("kiosk_payment", {})
        assert payment["payment"]["status"] == "paid"
        for text in (json.dumps(events, ensure_ascii=False), json.dumps(payment), caplog.text):
            assert TOKEN not in text

    asyncio.run(run())


@pytest.mark.parametrize("code", [160209, 160210, 160211])
def test_an_order_the_merchant_cannot_take_in_xu_stops_waiting(svc, code):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        order = await waiting_xu(host)
        shop.self_answers = [refusal(code)]
        await scan(host, TOKEN)
        assert hints(events) == ["xu_not_payable"]  # staff help, not "try again"
        shown = [e["order"] for e in events if e["type"] == "order"][-1]
        assert shown["id"] == order["id"] and shown["payment"]["status"] == "review_required"
        assert host.vision.scans() == [True, False]
        await scan(host, OTHER_TOKEN)  # nothing waits any more: staff handle the order
        assert len(self_bodies(shop)) == 1 and hints(events) == ["xu_not_payable"]
        again = await host._tool("kiosk_checkout", {})
        assert again["payment"]["status"] == "review_required" and "qr_reply" not in again
        assert again["qr_available"] is False

    asyncio.run(run())


def test_tokens_during_an_attempt_are_dropped(svc):
    async def run():
        shop = Shop()
        host = qr_host(svc, shop)
        await waiting_xu(host)
        started, gate, tokens = blocking_payment(svc)
        await host._on_qr(TOKEN)
        await until(started.is_set)
        await host._on_qr(OTHER_TOKEN)
        await host._on_qr(TOKEN)
        gate.set()
        await settle(host)
        assert tokens == [TOKEN] and len(self_bodies(shop)) == 1

    asyncio.run(run())


def test_a_refused_token_is_never_sent_again(svc):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        await waiting_xu(host)
        shop.self_answers = [refusal(160201)]
        await scan(host, TOKEN)
        await scan(host, TOKEN)
        assert hints(events) == ["xu_token_refused", "xu_token_refused"]
        assert len(self_bodies(shop)) == 1
        await scan(host, OTHER_TOKEN)
        assert [b["qrToken"] for b in self_bodies(shop)] == [TOKEN, OTHER_TOKEN]
        assert [e["order"] for e in events if e["type"] == "order"][-1]["payment_status"] == "paid"

    asyncio.run(run())


@pytest.mark.parametrize(
    ("answer", "hint"),
    [
        (refusal(160205, message="QR token does not belong to the order owner"), "xu_not_owner"),
        (httpx.Response(400, json={"message": "Bad request"}), "xu_failed"),
        ("lost", "xu_checking"),
        (httpx.Response(200, json={"result": {}}), "xu_checking"),  # 200, the order still unpaid
    ],
    ids=["not_owner", "failed", "uncertain", "accepted_unpaid"],
)
def test_a_code_held_up_again_repeats_its_first_answer(svc, monkeypatch, answer, hint):
    """Visual sends a code that is still held up every 3 s: it is never sent twice, and the
    screen keeps saying why it was not taken (not "expired or used")."""
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)

    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        await waiting_xu(host)
        if answer == "lost":
            lose_the_self_answer(shop)  # the answer is lost and the order stays unpaid
        else:
            shop.self_answers = [answer]
        for _ in range(3):
            await scan(host, TOKEN)
        assert hints(events) == [hint] * 3
        assert len(self_bodies(shop)) == 1

    asyncio.run(run())


def test_a_switch_during_the_lost_answer_hold_asks_to_wait(svc):
    """The screen's VietQR button, kiosk_payment and kiosk_checkout all hear xu_attempt_running
    (the page: "Đang trừ Xu, bạn chờ một chút nhé."), not payment_method_locked."""

    async def run():
        shop = Shop()
        host = qr_host(svc, shop)
        order = await waiting_xu(host)
        mark_merchant(svc, order, xu_self_lost_at=time.time())
        with pytest.raises(ServiceError, match="xu_attempt_running"):
            await act(host, type="pay_method", value="vietqr")
        with pytest.raises(ServiceError, match="xu_attempt_running"):
            await host._tool("kiosk_payment", {"method": "vietqr"})
        with pytest.raises(ServiceError, match="xu_attempt_running"):
            await host._tool("kiosk_checkout", {"method": "vietqr"})
        assert shop.bodies("/payment/initiate") == []
        assert svc.payment(host.token, order["id"])["status"] == "awaiting_scan"

    asyncio.run(run())


def test_a_token_held_up_while_the_merchant_may_still_pay_is_tried_later(svc):
    """After a lost SELF answer the service refuses for 30 s before any request: that token was
    never sent, so it is not remembered as tried."""

    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        await waiting_xu(host)
        original = svc.pay_xu_self
        answers = [ServiceError("xu_attempt_running", 409)]

        def pay_xu_self(*args):
            if answers:
                raise answers.pop()
            return original(*args)

        svc.pay_xu_self = pay_xu_self
        await scan(host, TOKEN)
        assert hints(events) == [] and self_bodies(shop) == []
        await scan(host, TOKEN)
        assert [b["qrToken"] for b in self_bodies(shop)] == [TOKEN]

    asyncio.run(run())


def test_a_ten_character_code_while_waiting_for_xu_hints_the_member_qr(svc):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        await waiting_xu(host)
        shop.self_answers = [refusal(160201)]
        await scan(host, SLUG)
        await scan(host, SLUG)
        assert hints(events) == ["member_qr_while_xu", "member_qr_while_xu"]
        assert len(self_bodies(shop)) == 1
        assert host.snapshot()["member"]["label"] == "Minh", "the member is unchanged"

    asyncio.run(run())


def test_switches_wait_for_a_running_attempt(svc):
    async def run():
        shop = Shop()
        host = qr_host(svc, shop)
        await waiting_xu(host)
        started, gate, _ = blocking_payment(svc)
        await host._on_qr(TOKEN)
        await until(started.is_set)
        try:
            with pytest.raises(KioskError, match="xu_attempt_running"):
                await act(host, type="pay_method", value="vietqr")
            with pytest.raises(KioskError, match="xu_attempt_running"):
                await act(host, type="xu_shop_qr")
        finally:
            gate.set()
        await settle(host)
        assert shop.bodies("/payment/initiate") == self_bodies(shop) and len(self_bodies(shop)) == 1

    asyncio.run(run())


def test_the_fallback_button_shows_the_shop_xu_qr(svc):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        order = await waiting_xu(host)
        shown = await act(host, type="xu_shop_qr")
        assert shown["id"] == order["id"] and shown["payment"]["qr_image"] == SHOP_PNG
        assert [e["order"] for e in events if e["type"] == "order"][-1] == shown
        assert shop.bodies("/payment/initiate") == [SHOP_QR_BODY]
        assert host.vision.scans() == [True, False]
        with pytest.raises(ServiceError, match="xu_scan_closed"):
            await act(host, type="xu_shop_qr")

    asyncio.run(run())


def test_forbidden_self_falls_back_to_the_shop_qr_for_later_orders(svc, caplog):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        calls = recording_checkout(svc)
        order = await waiting_xu(host)
        shop.self_answers = [httpx.Response(403, json={"message": "Forbidden"})]
        with caplog.at_level(logging.WARNING, logger="trendcoffee.kiosk"):
            await scan(host, TOKEN)
        assert host.xu_self_disabled is True
        shown = [e["order"] for e in events if e["type"] == "order"][-1]
        assert shown["payment"]["qr_image"] == SHOP_PNG and shown["payment"]["status"] == "pending"
        assert shop.bodies("/payment/initiate")[-1] == SHOP_QR_BODY
        assert host.vision.scans() == [True, False]
        assert host.snapshot()["qrCamera"] is False
        refused = [m for m in caplog.messages if "Xu SELF refused" in m]
        assert refused == ["Xu SELF refused for NV kiosk; shop Xu QR from now on"]
        assert TOKEN not in caplog.text
        # The next Xu order shows the shop's Xu QR at once.
        svc.staff_update(order["id"], payment_status="paid")
        await host._tool("kiosk_payment", {"method": "xu"})
        later = await placed(host)
        assert calls[-1]["xu_scan"] is False and later["qr_available"]

    asyncio.run(run())


def test_scanning_is_sent_again_after_the_visual_link_reconnects(svc):
    import websockets

    async def run():
        links = []

        async def visual(socket):
            messages = []
            links.append(messages)
            messages.append(json.loads(await socket.recv()))
            await socket.send(json.dumps(CAMERA_UP))
            messages.append(json.loads(await socket.recv()))
            if len(links) == 1:
                return  # the link drops while the order waits for the scan
            await asyncio.sleep(3)

        host = qr_host(svc)
        await waiting_xu(host)
        host.vision = None
        async with websockets.serve(visual, "127.0.0.1", 0) as server:
            host.visual_url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            host.controller = "kiosk"
            task = asyncio.create_task(host._vision_loop())
            try:
                await until(lambda: len(links) == 2 and len(links[1]) == 2, seconds=5)
            finally:
                host.controller = None
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        for messages in links:
            assert messages[0]["cmd"] == "video_start"
            assert messages[1] == {"cmd": "qr_scan", "on": True}

    asyncio.run(run())


def test_a_camera_switch_to_the_device_closes_scanning(svc):
    async def run():
        shop = Shop()
        host = qr_host(svc, shop)
        order = await waiting_xu(host)
        assert host.vision.scans() == [True]
        host.camera_source = "device"
        await host._qr_tick()
        assert host.vision.scans() == [True, False]
        assert host.snapshot()["qrCamera"] is False
        # The order still has a way to pay: the shop's Xu QR, then VietQR.
        shown = await act(host, type="xu_shop_qr")
        assert shown["payment"]["qr_image"] == SHOP_PNG
        switched = await act(host, type="pay_method", value="vietqr")
        assert switched["qr_available"] and switched["order_id"] == order["id"]
        assert shop.bodies("/payment/initiate")[-1]["paymentMethod"] == "bank-transfer"
        assert host.vision.scans() == [True, False]

    asyncio.run(run())


def test_a_new_guest_starts_with_scanning_off_and_no_hints(svc):
    async def run():
        events = []
        shop = Shop()
        host = qr_host(svc, shop, events)
        order = await waiting_xu(host)
        token = host.token
        started, gate, _ = blocking_payment(svc)
        await host._on_qr(TOKEN)
        attempt = host._xu_attempt
        await until(started.is_set)
        await act(host, type="member_scan", value=True)
        await host.end("next_guest")
        assert host.vision.scans() == [True, False]
        # The next guest, before the attempt of the one who left has finished.
        host.token, host.active = svc.new_session(), True
        assert host._xu_attempt is None and host.member_dialog is False
        seen = len(events)
        gate.set()
        await attempt
        assert svc.progress(token)["orders"][0]["payment_status"] == "paid", "the service saved it"
        assert svc.progress(token)["orders"][0]["id"] == order["id"]
        assert not [e for e in events[seen:] if e["type"] in ("qr_hint", "order", "state")]
        await host.state()
        assert host.vision.scans() == [True, False]
        assert host.snapshot()["memberScan"] is False

    asyncio.run(run())


def test_trend_is_told_how_the_camera_reads_the_app_codes():
    assert xu_scan_sentence(4) == (
        "Anh chị mở app Trend, chọn Thanh toán bằng Xu rồi đưa mã QR lại gần camera nhé, "
        "thẻ của anh chị là số 4."
    )
    assert xu_scan_sentence(None) == (
        "Anh chị mở app Trend, chọn Thanh toán bằng Xu rồi đưa mã QR lại gần camera nhé."
    )
    tools = {tool["name"]: tool["description"] for tool in TOOLS}
    assert (
        "A member may instead show the Mã QR định danh from the Trend app: call "
        "kiosk_scan(action=open), which opens the Tôi là thành viên sign-in."
        in tools["kiosk_customer"]
    )
    for name in ("kiosk_checkout", "kiosk_payment"):
        assert (
            "A Xu order may wait for the guest to show the app's Thanh toán bằng Xu QR to the "
            "camera (status awaiting_scan, qr_available true): say qr_reply; paid is only what "
            "kiosk_payment reports." in tools[name]
        )
        assert (
            "xu_attempt_running: a Xu payment for this order is being checked; ask the guest to "
            "wait a moment, change nothing." in tools[name]
        )
    waiting = {"id": "o1", "merchant": {"state": "created"}, "payment": {"status": "awaiting_scan"}}
    state, facts = guest_situation([], order=waiting)
    assert state == "awaiting_payment" and "camera" in facts and "QR on screen" not in facts


def test_every_hint_the_host_sends_has_words_on_the_screen():
    """The page shows a qr_hint only when frontend/src/qrHints.ts has its code."""
    source = (Path(__file__).parents[1] / "frontend" / "src" / "qrHints.ts").read_text()
    keys = set(re.findall(r"^  (\w+):", source, flags=re.MULTILINE))
    assert keys == QR_HINT_CODES
    assert {"xu_checking", "xu_not_payable"} <= keys


@pytest.mark.parametrize("fault", ["none", "no_staff", "c920_down", "device", "xu_refused"])
def test_the_member_qr_tab_needs_the_c920_and_the_staff_sign_in(svc, fault):
    """memberQrReady is what the Tích điểm dialog's QR tab needs: the C920 and the staff sign-in
    the lookup uses. The merchant refusing SELF Xu (a Xu signal) does not touch it."""

    async def run():
        host = qr_host(svc, member=False)
        merchant = svc.merchant
        assert host.snapshot()["memberQrReady"] is True
        if fault == "no_staff":
            merchant.staff = None
        elif fault == "c920_down":
            host.local_camera_available = False
        elif fault == "device":
            host.camera_source = "device"
        elif fault == "xu_refused":
            host.xu_self_disabled = True
        snapshot = host.snapshot()
        assert snapshot["memberQrReady"] is (fault in ("none", "xu_refused"))
        assert snapshot["qrCamera"] is (fault in ("none", "no_staff"))
        # The window opens exactly when the tab is ready.
        await act(host, type="member_scan", value=True)
        assert host.snapshot()["memberScan"] is snapshot["memberQrReady"]

    asyncio.run(run())
