"""The kiosk host's member, points and VietQR/Xu choice (2026-11-26): the phone number and the
member's merchant slug never reach the screen or Codex, and a placed order keeps its choices."""

import asyncio
import json
import logging

import pytest
from test_kiosk_runtime import FakeCodex

from trendcoffee.kiosk import TOOLS, InteractionHost, KioskError, menu_for_codex, public_order
from trendcoffee.service import ServiceError
from trendcoffee.session_notices import xu_qr_sentence

PHONE = "0912000185"
SLUG = "a1b2c3d4e5"
MEMBER = {
    "found": True,
    "slug": SLUG,
    "label": "Minh",
    "points": 1638,
    "usual_items": [{"id": "coffee", "name": "Cà phê sữa"}],
}
PNG = "data:image/png;base64,iVBORw0KGgo="


def with_member(svc, member=MEMBER):
    asked = []

    def find_member(phone):
        asked.append(phone)
        return dict(member)

    svc.find_member = find_member
    return asked


def host_for(svc, events=None):
    host = InteractionHost(svc, codex=FakeCodex())
    host.token = svc.new_session()
    host.active, host.generation = True, 1

    async def send(event):
        if events is not None:
            events.append(event)

    host.send = send
    return host


def recording_checkout(svc):
    calls = []
    original = svc.checkout

    def checkout(*args, **kwargs):
        calls.append(kwargs)
        return original(*args, **kwargs)

    svc.checkout = checkout
    return calls


async def placed(host):
    await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
    return await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})


def test_a_spoken_number_finds_the_member_and_the_snapshot_hides_it(svc, caplog):
    async def run():
        events = []
        asked = with_member(svc)
        host = host_for(svc, events)
        with caplog.at_level(logging.DEBUG):
            result = await host._tool("kiosk_customer", {"phone": PHONE, "action": "find"})
            touched = await host.command(
                {
                    "type": "action",
                    "generation": 1,
                    "action": {"type": "member_phone", "value": PHONE},
                }
            )
        assert asked == [PHONE, PHONE]
        assert result == {
            "found": True,
            "label": "Minh",
            "points": 1638,
            "usual_items": [{"id": "coffee", "name": "Cà phê sữa"}],
            "pointsUsed": 1638,  # used by default (owner, 2026-12-03)
        }
        snapshot = host.snapshot()
        assert snapshot["member"] == {
            "label": "Minh",
            "points": 1638,
            "usualItems": [{"id": "coffee", "name": "Cà phê sữa"}],
        }
        assert snapshot["pointsUsed"] == 1638 and snapshot["paymentMethod"] == "vietqr"
        for shown in (result, touched, snapshot, events):
            text = json.dumps(shown, ensure_ascii=False)
            assert PHONE not in text and SLUG not in text
        assert "Minh" in json.dumps(snapshot, ensure_ascii=False)
        assert PHONE not in caplog.text

        svc.find_member = lambda phone: {"found": False}
        assert await host._tool("kiosk_customer", {"phone": "0911111111"}) == {"found": False}
        assert host.snapshot()["member"] is None
        with_member(svc)
        await host._tool("kiosk_customer", {"phone": PHONE})
        assert await host._tool("kiosk_customer", {"action": "forget"}) == {"forgotten": True}
        assert host.snapshot()["member"] is None

    asyncio.run(run())


def test_a_failed_lookup_says_so_and_keeps_the_sale(svc):
    async def run():
        host = host_for(svc)

        def down(phone):
            raise ServiceError("member_lookup_unavailable", 503)

        svc.find_member = down
        with pytest.raises(ServiceError, match="member_lookup_unavailable"):
            await host._tool("kiosk_customer", {"phone": PHONE})
        with pytest.raises(ServiceError, match="invalid_phone"):
            await host.command(
                {"type": "action", "generation": 1, "action": {"type": "member_phone", "value": 5}}
            )
        order = await placed(host)
        assert order["id"] and host.snapshot()["member"] is None

    asyncio.run(run())


def test_checkout_passes_member_points_and_method_to_the_service(svc):
    async def run():
        with_member(svc)
        calls = recording_checkout(svc)
        host = host_for(svc)
        with pytest.raises(KioskError, match="points_need_member"):
            await host._tool("kiosk_points", {"action": "use", "points": 500})
        await host._tool("kiosk_customer", {"phone": PHONE, "action": "find"})
        state = await host._tool("kiosk_points", {"action": "use", "points": 5000})
        assert state["pointsUsed"] == 1638, "never more than the member's points"
        state = await host._tool("kiosk_points", {"action": "use", "points": 500})
        assert state["pointsUsed"] == 500
        await host._tool("kiosk_points", {"action": "cancel"})
        assert host.snapshot()["pointsUsed"] == 0
        await host._tool("kiosk_points", {"action": "use", "all": True})
        assert host.snapshot()["pointsUsed"] == 1638
        await host._tool("kiosk_points", {"action": "cancel"})
        await host._tool("kiosk_points", {"action": "use"})
        assert host.snapshot()["pointsUsed"] == 1638, "no amount means the whole allowed amount"
        state = await host._tool("kiosk_points", {"action": "use", "all": True, "points": 300})
        assert state["pointsUsed"] == 300, "a named number is never exceeded"
        await host._tool("kiosk_points", {"action": "use", "all": True})
        for bad in (
            {"points": "all"},
            {"points": 0},
            {"all": "yes"},
            {"points": 1.5},
            {"all": False},
        ):
            with pytest.raises(KioskError, match="invalid_points"):
                await host._tool("kiosk_points", {"action": "use", **bad})
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "xu"})
        assert calls[-1]["member"] == {"slug": SLUG, "label": "Minh"}
        assert calls[-1]["points_used"] == 1638
        assert calls[-1]["payment_method"] == "xu"
        assert order["payment_method"] == "xu" and order["points_used"] == 1638
        assert SLUG not in json.dumps(order, ensure_ascii=False)
        snapshot = host.snapshot()
        # Local queue: no QR, so nothing was spent at the merchant and the balance stays.
        assert snapshot["member"]["points"] == 1638
        assert snapshot["pointsUsed"] == 0 and snapshot["paymentMethod"] == "vietqr"

    asyncio.run(run())


def test_page_actions_choose_points_and_method(svc):
    async def run():
        with_member(svc)
        calls = recording_checkout(svc)
        host = host_for(svc)

        async def act(**action):
            return await host.command({"type": "action", "generation": 1, "action": action})

        await act(type="member_phone", value=PHONE)
        assert (await act(type="points", value="all"))["pointsUsed"] == 1638
        assert (await act(type="points", value=0))["pointsUsed"] == 0
        assert (await act(type="points", value=700))["pointsUsed"] == 700
        for bad in (True, -1, "some", 1.5):
            with pytest.raises(ServiceError, match="invalid_points"):
                await act(type="points", value=bad)
        assert (await act(type="pay_method", value="xu"))["paymentMethod"] == "xu"
        with pytest.raises(ServiceError, match="invalid_payment_method"):
            await act(type="pay_method", value="cash")
        await act(type="member_forget")
        snapshot = host.snapshot()
        assert snapshot["member"] is None and snapshot["pointsUsed"] == 0
        await placed(host)
        assert calls[-1]["member"] is None and calls[-1]["points_used"] == 0
        assert calls[-1]["payment_method"] == "xu"

    asyncio.run(run())


def test_a_new_guest_never_inherits_the_member(svc):
    async def run():
        with_member(svc)

        async def send(event):
            pass

        host = InteractionHost(svc, codex=FakeCodex())
        await host.attach(svc.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            await tool({"tool": "kiosk_customer", "arguments": {"phone": PHONE, "action": "find"}})
            await tool({"tool": "kiosk_points", "arguments": {"action": "use", "all": True}})
            await tool({"tool": "kiosk_payment", "arguments": {"method": "xu"}})
            snapshot = host.snapshot()
            assert snapshot["member"]["label"] == "Minh"
            assert snapshot["pointsUsed"] == 1638 and snapshot["paymentMethod"] == "xu"
            await host.end("next_guest")
            await host.begin(manual=True)
            snapshot = host.snapshot()
            assert snapshot["member"] is None
            assert snapshot["pointsUsed"] == 0
            assert snapshot["paymentMethod"] == "vietqr"
        finally:
            await host.close()

    asyncio.run(run())


def test_points_and_member_lock_once_the_qr_exists(svc):
    async def run():
        with_member(svc)
        host = host_for(svc)
        await host._tool("kiosk_customer", {"phone": PHONE, "action": "find"})
        host._points_offered = True  # points answered: not under test (2026-11-27 offer)
        order = await placed(host)
        with pytest.raises(KioskError, match="order_locked"):
            await host._tool("kiosk_points", {"action": "use", "points": 100})
        with pytest.raises(KioskError, match="order_locked"):
            await host._tool("kiosk_points", {"action": "cancel"})
        # The member signs in again for the next order; the placed one keeps its owner.
        found = await host._tool("kiosk_customer", {"phone": PHONE, "action": "find"})
        assert found["applies_from_next_order"] is True
        with pytest.raises(KioskError, match="order_locked"):
            await host.command(
                {"type": "action", "generation": 1, "action": {"type": "points", "value": "all"}}
            )
        # Only a Xu order may move to VietQR; this one is VietQR (and has no merchant).
        with pytest.raises(ServiceError, match="payment_method_locked"):
            await host._tool("kiosk_payment", {"method": "xu"})
        with pytest.raises(ServiceError, match="payment_method_locked"):
            await host._tool("kiosk_checkout", {"method": "xu"})
        # "Không phải tôi" only clears this session's choice; the placed order keeps its owner.
        assert await host._tool("kiosk_customer", {"action": "forget"}) == {"forgotten": True}
        svc.staff_update(order["id"], payment_status="paid")
        found = await host._tool("kiosk_customer", {"phone": PHONE, "action": "find"})
        assert found["found"], "a paid order no longer locks the next one"

    asyncio.run(run())


def test_the_xu_qr_reply_tells_how_to_scan(svc, monkeypatch):
    assert xu_qr_sentence(4) == (
        "Anh chị mở web hoặc app Trend, chọn Quét QR trả bằng xu rồi quét mã trên màn hình nhé, "
        "thẻ của anh chị là số 4."
    )
    assert xu_qr_sentence(None) == (
        "Anh chị mở web hoặc app Trend, chọn Quét QR trả bằng xu rồi quét mã trên màn hình nhé."
    )

    async def run():
        host = host_for(svc)
        stored = {}

        def checkout(token, lines, fulfillment=None, table_label=None, **kwargs):
            stored.update(
                id="o1",
                payment_method=kwargs["payment_method"],
                payment_status="unverified",
                vibrating_card=4,
                payment={"order_id": "o1", "status": "pending", "qr_image": PNG},
                merchant={"state": "created", "order_slug": "abc"},
            )
            return dict(stored)

        monkeypatch.setattr(svc, "checkout", checkout)
        monkeypatch.setattr(svc, "progress", lambda token: {"orders": [dict(stored)]})
        monkeypatch.setattr(
            svc,
            "payment",
            lambda token, order_id: {**stored["payment"], "vibrating_card": 4},
        )
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "xu"})
        assert order["qr_available"] and order["qr_reply"] == xu_qr_sentence(4)
        again = await host._tool("kiosk_checkout", {})
        assert again["qr_reply"] == xu_qr_sentence(4)
        payment = await host._tool("kiosk_payment", {})
        assert payment["qr_reply"] == xu_qr_sentence(4)

    asyncio.run(run())


def test_a_xu_order_switches_to_vietqr_and_says_the_bank_sentence(svc, monkeypatch):
    from trendcoffee.session_notices import qr_sentence

    async def run():
        events = []
        host = host_for(svc, events)
        stored = {}

        def checkout(token, lines, fulfillment=None, table_label=None, **kwargs):
            stored.update(
                id="o1",
                payment_method=kwargs["payment_method"],
                payment_status="unverified",
                vibrating_card=2,
                payment={"order_id": "o1", "status": "pending", "qr_image": PNG},
                merchant={"state": "created", "order_slug": "abc"},
            )
            return dict(stored)

        switched = []

        def switch_payment(token, order_id, method):
            switched.append((order_id, method))
            stored.update(
                payment_method="vietqr",
                payment={"order_id": "o1", "status": "pending", "qr_image": PNG + "bank"},
            )
            return {**stored["payment"], "vibrating_card": 2}

        monkeypatch.setattr(svc, "checkout", checkout)
        monkeypatch.setattr(svc, "switch_payment", switch_payment)
        monkeypatch.setattr(svc, "progress", lambda token: {"orders": [dict(stored)]})
        monkeypatch.setattr(
            svc, "payment", lambda token, order_id: {**stored["payment"], "vibrating_card": 2}
        )
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "xu"})
        # The screen's "Đổi sang VietQR" is the page action pay_method on a placed Xu order.
        result = await host.command(
            {"type": "action", "generation": 1, "action": {"type": "pay_method", "value": "vietqr"}}
        )
        assert switched == [("o1", "vietqr")]
        assert result["qr_reply"] == qr_sentence(2)
        assert host.snapshot()["paymentMethod"] == "vietqr"
        shown = [e["order"] for e in events if e["type"] == "order"][-1]
        assert shown["payment_method"] == "vietqr"
        assert shown["payment"]["qr_image"] == PNG + "bank"
        again = await host._tool("kiosk_checkout", {})
        assert again["qr_reply"] == qr_sentence(2), "the re-shown order is the switched one"

        # A second cart takes the method chosen next; the placed order is never switched by it.
        stored.update(payment_method="xu")
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        await host.command(
            {"type": "action", "generation": 1, "action": {"type": "pay_method", "value": "xu"}}
        )
        await host._tool("kiosk_payment", {"method": "vietqr"})
        await host._tool("kiosk_payment", {"method": "xu"})
        assert switched == [("o1", "vietqr")]
        assert host.snapshot()["paymentMethod"] == "xu"

    asyncio.run(run())


def test_a_vanished_order_shows_no_qr_and_frees_the_member(svc, monkeypatch):
    async def run():
        with_member(svc)
        host = host_for(svc)
        stored = {}

        def checkout(token, lines, fulfillment=None, table_label=None, **kwargs):
            stored.update(
                id="o1",
                payment_method="vietqr",
                payment_status="unverified",
                vibrating_card=3,
                member={"slug": SLUG, "label": "Minh"},
                payment={"order_id": "o1", "status": "pending", "qr_image": PNG},
                merchant={"state": "applying_points", "order_slug": "abc"},
            )
            return dict(stored)

        monkeypatch.setattr(svc, "checkout", checkout)
        monkeypatch.setattr(svc, "progress", lambda token: {"orders": [dict(stored)]})
        monkeypatch.setattr(
            svc, "payment", lambda token, order_id: {**stored["payment"], "vibrating_card": 3}
        )
        await host._tool("kiosk_customer", {"phone": PHONE})
        host._points_offered = True  # points answered: not under test (2026-11-27 offer)
        await placed(host)
        progress = await host._tool("kiosk_progress", {})
        assert progress["orders"][0]["merchant"]["state"] == "applying_points"
        assert SLUG not in json.dumps(progress, ensure_ascii=False)
        found = await host._tool("kiosk_customer", {"phone": PHONE})
        assert found["applies_from_next_order"] is True  # the next order's member
        # The merchant removed the unpaid order: its payment is cancelled for good.
        stored.update(
            merchant={"state": "vanished", "order_slug": "abc"},
            payment={"order_id": "o1", "status": "cancelled", "qr_image": None},
        )
        payment = await host._tool("kiosk_payment", {})
        assert payment["payment"]["status"] == "cancelled"
        assert not payment["qr_available"] and "qr_reply" not in payment
        again = await host._tool("kiosk_checkout", {})
        assert not again["qr_available"] and "qr_reply" not in again
        assert again["payment"]["status"] == "cancelled"
        found = await host._tool("kiosk_customer", {"phone": PHONE})
        assert found["found"], "a cancelled order locks nothing"

    asyncio.run(run())


def test_public_order_never_shows_the_member_slug():
    order = {
        "id": "o1",
        "member": {"slug": SLUG, "label": "Minh"},
        "points_used": 1000,
        "merchant": {"state": "created", "order_slug": "abc"},
    }
    shown = public_order(order)
    assert shown["member"] == {"label": "Minh"}
    assert SLUG not in json.dumps(shown)
    assert order["member"]["slug"] == SLUG, "the stored order is not changed"
    with_voucher = {**order, "merchant": {"state": "created", "voucher": "TestAI"}}
    shown = public_order(with_voucher)
    assert SLUG not in json.dumps(shown) and "voucher" not in json.dumps(shown)
    assert public_order({"id": "o2", "member": None})["member"] is None


def test_codex_gets_the_new_tools_and_best_seller_marks():
    tools = {tool["name"]: tool for tool in TOOLS}
    customer = tools["kiosk_customer"]["inputSchema"]
    assert customer["properties"]["phone"]["maxLength"] == 20
    assert customer["properties"]["action"]["enum"] == ["find", "forget"]
    points = tools["kiosk_points"]["inputSchema"]["properties"]
    assert points["action"]["enum"] == ["use", "cancel"]
    assert points["points"] == {"type": "integer", "minimum": 1}
    assert points["all"] == {"type": "boolean"}
    for name in ("kiosk_checkout", "kiosk_payment"):
        assert tools[name]["inputSchema"]["properties"]["method"]["enum"] == ["vietqr", "xu"]
    assert "best_sellers" in tools["kiosk_menu"]["inputSchema"]["properties"]["sort"]["enum"]
    # The rules live in the tool descriptions (the rules file has a word cap).
    assert "never ask every guest" in tools["kiosk_customer"]["description"]
    assert "Never read the number back" in tools["kiosk_customer"]["description"]
    assert "used by default without asking" in tools["kiosk_points"]["description"]
    # A question how to pay never picks a method or places the order (live 2026-11-27 09:10/09:11).
    for name in ("kiosk_checkout", "kiosk_payment"):
        assert "only to the way the guest chose" in tools[name]["description"] or (
            "never choose it for them" in tools[name]["description"]
        )
        assert "asks how to pay or mentions" not in tools[name]["description"]
    checkout = tools["kiosk_checkout"]["description"]
    assert "is not a yes: place nothing, hold the lines" in checkout
    assert "quét mã VietQR bằng app ngân hàng, hoặc trả bằng Xu trong app Trend" in checkout
    assert "at most 2 drinks per turn" in tools["kiosk_menu"]["description"]
    assert "'bán chạy' only" in tools["kiosk_menu"]["description"]
    slim = menu_for_codex(
        {
            "items": [
                {"id": "a", "name": "A", "best_seller": True, "product_id": "p"},
                {"id": "b", "name": "B", "best_seller": False},
            ],
            "best_sellers_unavailable": True,
        }
    )
    assert slim["items"] == [
        {"id": "a", "name": "A", "best_seller": True},
        {"id": "b", "name": "B"},
    ]
    assert slim["best_sellers_unavailable"] is True


def test_ban_chay_asks_the_live_pos_ranking_first():
    """Final review 2026-11-26: the rules sent 'bán chạy' to the snapshot's top_sell marks, so
    voice rarely used the POS ranking. The marks are only the fallback now."""
    from trendcoffee.codex_voice import INSTRUCTIONS

    assert "kiosk_menu(sort='best_sellers')" in INSTRUCTIONS
    assert "if best_sellers_unavailable" in INSTRUCTIONS
    assert "(a question how to pay is not: see method)" in " ".join(INSTRUCTIONS.split())
    assert len(INSTRUCTIONS.split()) < 1700
    menu = next(tool for tool in TOOLS if tool["name"] == "kiosk_menu")["description"]
    assert "best_sellers_unavailable: use the items marked top_sell" in menu
    assert "cannot check it now" not in menu


def test_no_tool_schema_uses_a_combinator_codex_has_never_seen_live():
    """Final review 2026-11-26: Codex might reject anyOf/oneOf/allOf/const at thread start, which
    would break every voice session; every tool keeps the plain shapes seen live."""

    def keys(node):
        if isinstance(node, dict):
            for key, value in node.items():
                yield key
                yield from keys(value)
        elif isinstance(node, list):
            for value in node:
                yield from keys(value)

    for tool in TOOLS:
        found = {"anyOf", "oneOf", "allOf", "const"} & set(keys(tool["inputSchema"]))
        assert not found, (tool["name"], found)


def test_the_progress_route_never_shows_the_member_slug(svc):
    from fastapi.testclient import TestClient

    from trendcoffee.api import create_app

    client = TestClient(create_app(service=svc, staff_token="staff-test-secret"))
    token = client.post("/api/sessions").json()["session_token"]
    svc.checkout(
        token,
        [{"item_id": "coffee", "quantity": 1, "options": {}, "note": ""}],
        "takeaway",
        checkout_id="c1",
        member={"slug": SLUG, "label": "Minh"},
    )
    assert svc.progress(token)["orders"][0]["member"]["slug"] == SLUG  # stored for staff
    response = client.get("/api/progress", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 200
    orders = response.json()["orders"]
    assert orders[0]["member"] == {"label": "Minh"}
    assert SLUG not in response.text


def test_best_sellers_reach_codex_without_the_whole_catalog(svc, monkeypatch):
    async def run():
        events = []
        host = host_for(svc, events)
        items = [
            {"id": "a", "name": "A", "price_vnd": 1, "best_seller": True},
            {"id": "b", "name": "B", "price_vnd": 2},
            {"id": "c", "name": "C", "price_vnd": 3, "best_seller": True},
            {"id": "d", "name": "D", "price_vnd": 4},
        ]
        seen = []

        def menu_search(query, queries=None, **kwargs):
            seen.append(kwargs.get("sort"))
            return {"items": [dict(item) for item in items], "categories": []}

        monkeypatch.setattr(svc, "menu_search", menu_search)
        result = await host._tool("kiosk_menu", {"sort": "best_sellers"})
        assert seen == ["best_sellers"]
        assert [item["id"] for item in result["items"]] == ["a", "c"]
        assert events[-1]["view"] == "menu" and events[-1]["item_ids"] == ["a", "c"]

        def unavailable(query, queries=None, **kwargs):
            return {
                "items": [dict(item, best_seller=False) for item in items],
                "categories": [],
                "best_sellers_unavailable": True,
            }

        monkeypatch.setattr(svc, "menu_search", unavailable)
        result = await host._tool("kiosk_menu", {"sort": "best_sellers"})
        assert result == {"best_sellers_unavailable": True, "items": []}
        other = await host._tool("kiosk_menu", {"sort": "price_asc"})
        assert len(other["items"]) == 4, "other sorts are unchanged"

    asyncio.run(run())


def test_the_best_seller_lookup_never_blocks_the_event_loop(svc, monkeypatch):
    """The ranking is a merchant HTTP call (final review 2026-11-26): it runs off the loop, so
    speaker playback, the socket and voice keep going while the POS is slow."""
    import threading

    async def run():
        host = host_for(svc)
        threads = []

        def menu_search(query, queries=None, **kwargs):
            threads.append(threading.get_ident())
            return {"items": [{"id": "a", "name": "A", "best_seller": True}], "categories": []}

        monkeypatch.setattr(svc, "menu_search", menu_search)
        await host._tool("kiosk_menu", {"sort": "best_sellers"})
        assert threads and threads[0] != threading.get_ident()

    asyncio.run(run())


def merchant_host(svc, monkeypatch, outcome, events=None):
    """A host whose checkout ends in `outcome` (payment status), as Service.checkout saves it."""
    with_member(svc)
    host = host_for(svc, events)
    stored = {}

    def checkout(token, lines, fulfillment=None, table_label=None, **kwargs):
        live = outcome == "pending"
        stored.update(
            id="o1",
            payment_method=kwargs["payment_method"],
            payment_status="unverified",
            vibrating_card=5,
            points_used=kwargs["points_used"],
            member=kwargs["member"],
            payment={"status": outcome, "qr_image": PNG if live else None},
            merchant={
                "state": "created" if live else outcome,
                "member_attached": True,
                **({"order_slug": "abc"} if outcome != "rejected" else {}),
            },
        )
        return dict(stored)

    monkeypatch.setattr(svc, "checkout", checkout)
    monkeypatch.setattr(svc, "progress", lambda token: {"orders": [dict(stored)] if stored else []})
    return host


async def order_with_points(host):
    await host._tool("kiosk_customer", {"phone": PHONE})
    await host._tool("kiosk_points", {"action": "use", "points": 500})
    host._points_offered = True  # points said: not under test
    await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
    return await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "xu"})


def test_a_qr_order_spends_the_points_and_the_next_order_starts_on_vietqr(svc, monkeypatch):
    async def run():
        host = merchant_host(svc, monkeypatch, "pending")
        order = await order_with_points(host)
        assert order["qr_available"]
        snapshot = host.snapshot()
        assert snapshot["member"]["points"] == 1138, "the points spent leave the balance"
        assert snapshot["pointsUsed"] == 0
        assert snapshot["paymentMethod"] == "vietqr", "VietQR stays the default"
        with pytest.raises(KioskError, match="order_locked"):
            await host._tool("kiosk_points", {"action": "cancel"})

    asyncio.run(run())


def test_a_rejected_order_locks_nothing_and_spends_no_points(svc, monkeypatch):
    async def run():
        host = merchant_host(svc, monkeypatch, "rejected")
        order = await order_with_points(host)
        assert not order["qr_available"]
        snapshot = host.snapshot()
        assert snapshot["member"]["points"] == 1638
        assert snapshot["pointsUsed"] == 500 and snapshot["paymentMethod"] == "xu", (
            "the guest's choices stay for the retry"
        )
        state = await host._tool("kiosk_points", {"action": "cancel"})
        assert state["pointsUsed"] == 0
        assert (await host._tool("kiosk_customer", {"phone": PHONE}))["found"]

    asyncio.run(run())


@pytest.mark.parametrize("outcome", ["uncertain", "review_required"])
def test_an_unknown_merchant_outcome_keeps_the_lock_but_not_the_spend(svc, monkeypatch, outcome):
    async def run():
        host = merchant_host(svc, monkeypatch, outcome)
        await order_with_points(host)
        assert host.snapshot()["member"]["points"] == 1638, "points not known to be spent"
        with pytest.raises(KioskError, match="order_locked"):
            await host._tool("kiosk_points", {"action": "cancel"})
        found = await host._tool("kiosk_customer", {"phone": PHONE})
        assert found["applies_from_next_order"] is True  # the next order's member

    asyncio.run(run())


def test_a_method_given_to_checkout_reaches_the_screen(svc):
    async def run():
        events = []
        host = host_for(svc, events)
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        await host._tool("kiosk_checkout", {"hold": True, "method": "xu"})
        states = [e for e in events if e["type"] == "state"]
        assert states[-1]["paymentMethod"] == "xu"
        assert states[-1]["revision"] == host.snapshot()["revision"]
        with pytest.raises(KioskError, match="fulfillment_required"):
            await host._tool("kiosk_checkout", {"method": "vietqr"})
        states = [e for e in events if e["type"] == "state"]
        assert states[-1]["paymentMethod"] == "vietqr"
        assert states[-1]["revision"] == host.snapshot()["revision"]

    asyncio.run(run())


def shop_host(svc, shop, events=None):
    """A host on the real Service and a stateful merchant fake (tests/test_service_loyalty)."""
    from test_service_loyalty import MENU, connect

    svc.ingest({"menu": {"items": MENU}})
    connect(svc, shop)
    return host_for(svc, events)


@pytest.mark.parametrize("via", ["screen", "voice"])
def test_a_failed_xu_qr_falls_back_to_vietqr(svc, via):
    """Final review 2026-11-26: a Xu QR the merchant would not make left the order on "needs
    staff" with no way on; the screen's switch and Trend's kiosk_payment(method="vietqr") now
    give the same order a VietQR."""
    from test_merchant import PNG as SHOP_PNG
    from test_service_loyalty import Shop

    from trendcoffee.session_notices import qr_sentence

    async def run():
        events = []
        shop = Shop(refused_methods={"point"})
        host = shop_host(svc, shop, events)
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "xu"})
        assert not order["qr_available"] and order["payment"]["status"] == "review_required"
        shown = [e["order"] for e in events if e["type"] == "order"][-1]
        assert shown["payment_method"] == "xu"
        assert shown["merchant"]["error"] not in (
            "merchant_order_mismatch",
            "merchant_payment_mismatch",
        )
        if via == "screen":
            result = await host.command(
                {
                    "type": "action",
                    "generation": 1,
                    "action": {"type": "pay_method", "value": "vietqr"},
                }
            )
        else:
            result = await host._tool("kiosk_payment", {"method": "vietqr"})
        assert result["qr_available"] and result["qr_reply"] == qr_sentence(order["vibrating_card"])
        assert shop.bodies("/payment/initiate")[-1]["paymentMethod"] == "bank-transfer"
        shown = [e["order"] for e in events if e["type"] == "order"][-1]
        assert shown["payment_method"] == "vietqr" and shown["payment"]["qr_image"] == SHOP_PNG

    asyncio.run(run())


def test_trend_offers_vietqr_when_xu_cannot_be_made(svc):
    """The tools tell Trend what to do after a failed Xu QR, and the kiosk refuses Xu before
    placing anything while it is not signed in (it would go public, where Xu has no route)."""
    from test_service_loyalty import Shop

    tools = {tool["name"]: tool for tool in TOOLS}
    for name in ("kiosk_checkout", "kiosk_payment"):
        assert "If a Xu QR could not be made" in tools[name]["description"]
        assert "kiosk_payment(method='vietqr')" in tools[name]["description"]
    assert "xu_unavailable" in tools["kiosk_checkout"]["description"]

    async def run():
        shop = Shop(login_status=401)
        host = shop_host(svc, shop)
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        with pytest.raises(ServiceError, match="xu_unavailable"):
            await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "xu"})
        assert shop.merchant_calls() == [] and host._open_order() is None
        order = await host._tool("kiosk_checkout", {"method": "vietqr"})
        assert order["payment_method"] == "vietqr" and order["qr_available"]

    asyncio.run(run())


def test_the_shown_points_are_what_the_order_can_really_spend(svc):
    """Points never pay the last 1,000 đ (the service clamps them): the screen and Trend see
    the clamped amount once drinks are waiting (final review 2026-11-26)."""

    async def run():
        with_member(svc, {**MEMBER, "points": 50000})
        calls = recording_checkout(svc)
        host = host_for(svc)
        await host._tool("kiosk_customer", {"phone": PHONE})
        state = await host._tool("kiosk_points", {"action": "use", "all": True})
        assert state["pointsUsed"] == 50000, "no drinks yet: the guest's choice"
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        assert host.snapshot()["pointsUsed"] == 29000
        state = await host._tool("kiosk_points", {"action": "use", "points": 40000})
        assert state["pointsUsed"] == 29000
        state = await host._tool("kiosk_points", {"action": "use", "points": 700})
        assert state["pointsUsed"] == 700
        await host._tool("kiosk_points", {"action": "use", "all": True})
        host._points_offered = True  # points said: not under test
        await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert calls[-1]["points_used"] == 50000, "the service clamps the order itself"

    asyncio.run(run())


def test_trend_learns_when_the_chosen_points_were_not_used(svc, monkeypatch):
    """A public order has no owner, so its points are dropped (member_attached false,
    points_used 0): the result says so plainly and Trend must not claim the points."""
    tools = {tool["name"]: tool for tool in TOOLS}
    for name in ("kiosk_points", "kiosk_checkout"):
        assert "points could not be used this time" in tools[name]["description"]
        assert "never claim" in tools[name]["description"]

    async def run():
        host = merchant_host(svc, monkeypatch, "pending")
        original = svc.checkout

        placed = {}

        def public(*args, **kwargs):
            order = original(*args, **kwargs)
            order["merchant"]["member_attached"] = False
            order["points_used"] = 0
            placed.update(order)
            return dict(order)

        monkeypatch.setattr(svc, "checkout", public)
        monkeypatch.setattr(svc, "progress", lambda token: {"orders": [dict(placed)]})
        order = await order_with_points(host)
        assert order["member_attached"] is False and order["points_used"] == 0
        assert SLUG not in json.dumps(order, ensure_ascii=False)
        again = await host._tool("kiosk_checkout", {})
        assert again["member_attached"] is False and again["points_used"] == 0

    asyncio.run(run())
