"""The kiosk host's vouchers (2026-11-27): a member's group voucher and a typed code on the cart,
the guest's choice (off, on, another one), and the voucher at placing. The typed code and the
voucher's merchant slug never reach the screen, Codex or the log.

Spec: docs/superpowers/specs/2026-11-27-kiosk-vouchers-design.md (§1 "Guest choice", §2, §4, §5,
"Identity rule"). No requests reach the real coffee shop.
"""

import asyncio
import json
import logging
import threading

import httpx
import pytest
from test_kiosk_loyalty import host_for, recording_checkout, with_member
from test_kiosk_runtime import FakeCodex
from test_merchant_vouchers import raw_voucher
from test_service_loyalty import MENU, connect
from test_service_vouchers import TYPED, VoucherShop, metro

from trendcoffee.codex_voice import INSTRUCTIONS
from trendcoffee.kiosk import TOOLS, InteractionHost, KioskError, public_order
from trendcoffee.next_say import VOUCHER_POPUP

PHONE = "0900000001"  # a fake number
VIP_SLUG, METRO_SLUG, MEMBER_SLUG = "vipslug77", "metroslug88", "memberslug99"
MEMBER = {"found": True, "slug": MEMBER_SLUG, "label": "An", "points": 50000, "usual_items": []}
VIP = raw_voucher(code="VIP20%TC", slug=VIP_SLUG, title="VIP20%TC", value=20)
METRO = metro(slug=METRO_SLUG)
ENTRY_OPEN = {"entry_open": True, "say": VOUCHER_POPUP}
PRIVATE = (VIP_SLUG, METRO_SLUG, MEMBER_SLUG, TYPED, PHONE)
NO_LONGER = "voucher_no_longer_applies"


def voucher_host(svc, shop, events=None, *, points=0):
    """The member has no points unless asked: they are used by default (owner, 2026-12-03) and
    would change every total here."""
    svc.ingest({"menu": {"items": MENU}})
    connect(svc, shop)
    with_member(svc, {**MEMBER, "points": points})
    return host_for(svc, events)


async def act(host, **action):
    return await host.command({"type": "action", "generation": 1, "action": action})


async def coffee(host, quantity=1):
    return await host._tool(
        "kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": quantity}
    )


async def member(host):
    return await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})


def leaks(*shown):
    text = json.dumps(shown, ensure_ascii=False, default=str)
    return [value for value in PRIVATE if value in text]


def voucher_calls(shop):
    return [call for call in shop.merchant_calls() if call[1].startswith("/voucher/")]


def decided(host):
    """The points were already told or decided: not what this test checks, so the first
    spoken yes is not held for them (tests/test_kiosk_points_offer.py)."""
    host._points_offered = True


def test_member_gets_the_group_voucher_on_screen_without_its_slug(svc, caplog):
    caplog.set_level(logging.DEBUG, logger="trendcoffee")

    async def run():
        events = []
        host = voucher_host(svc, VoucherShop(eligible=[VIP]), events, points=50000)
        cart = await coffee(host)
        assert cart["voucher"] is None and cart["payableVnd"] == 35000
        found = await member(host)
        # Used by default, after the voucher, and they leave 1,000 đ to pay.
        assert found["pointsUsed"] == 27000 and found["payableVnd"] == 1000
        assert (await host._tool("kiosk_points", {"action": "cancel"}))["pointsUsed"] == 0
        snapshot = host.snapshot()
        assert snapshot["voucher"] == {
            "title": "VIP20%TC",
            "percent": 20,
            "discountVnd": 7000,
            "off": False,
            "options": [{"title": "VIP20%TC", "percent": 20}],
            "error": None,
        }
        assert snapshot["payableVnd"] == 28000 and snapshot["voucherEntry"] is True
        assert found["voucher"]["title"] == "VIP20%TC"
        # Points come off after the voucher, and leave 1,000 đ to pay.
        state = await host._tool("kiosk_points", {"action": "use", "all": True})
        assert state["pointsUsed"] == 27000 and state["payableVnd"] == 1000
        assert not leaks(cart, found, state, snapshot, events)
        assert not leaks(caplog.text)

    asyncio.run(run())


def test_typed_code_never_reaches_codex_or_results(svc, caplog):
    caplog.set_level(logging.DEBUG, logger="trendcoffee")

    async def run():
        events = []
        shop = VoucherShop(codes={TYPED: METRO})
        host = voucher_host(svc, shop, events)
        replies = [await act(host, type="voucher_code", value=TYPED)]
        # Since 2026-12-02 (owner B) a guest with no member may type a code: only drinks come
        # first. Whether this voucher needs the member is the shop's answer (below).
        assert replies[-1]["voucher"]["error"] == "voucher_needs_cart"
        replies.append(await host._tool("kiosk_voucher", {"action": "enter"}))
        assert replies[-1] == {"error": "voucher_needs_cart"}
        replies.append(await member(host))
        replies.append(await act(host, type="voucher_code", value=TYPED))
        assert replies[-1]["voucher"]["error"] == "voucher_needs_cart"
        assert voucher_calls(shop) == [], "no code goes to the shop before a member and a drink"
        replies.append(await coffee(host))
        replies.append(await act(host, type="voucher_code", value=f" {TYPED} "))
        assert replies[-1]["voucher"] == {
            "title": "Vé tàu metro",
            "percent": 10,
            "discountVnd": 3500,
            "off": False,
            "options": [{"title": "Vé tàu metro", "percent": 10}],
            "error": None,
        }
        assert replies[-1]["payableVnd"] == 31500
        # A wrong second code says so and keeps the code that works.
        replies.append(await act(host, type="voucher_code", value="khongco"))
        assert replies[-1]["voucher"]["error"] == "voucher_not_found"
        assert replies[-1]["voucher"]["title"] == "Vé tàu metro"
        replies.append(await coffee(host))  # the typed voucher is checked again, by its slug
        assert replies[-1]["voucher"]["title"] == "Vé tàu metro"
        assert replies[-1]["voucher"]["error"] is None
        replies.append(await host._tool("kiosk_voucher", {"action": "enter"}))
        assert replies[-1]["entry_open"] is True
        assert [e for e in events if e["type"] == "action"][-1]["name"] == "voucher_entry"
        with pytest.raises(KioskError, match="invalid_voucher_code") as caught:
            await act(host, type="voucher_code", value=5)
        replies.append(str(caught.value))
        assert not leaks(replies, host.snapshot(), events, caplog.text)
        assert any(path == "/voucher/specific/public" for _, path in voucher_calls(shop))

    asyncio.run(run())


def test_guest_can_turn_the_voucher_off_and_on_and_choose(svc):
    async def run():
        host = voucher_host(svc, VoucherShop(codes={TYPED: METRO}, eligible=[VIP]))
        await coffee(host)
        await member(host)
        state = await act(host, type="voucher_code", value=TYPED)
        assert state["voucher"]["options"] == [
            {"title": "VIP20%TC", "percent": 20},
            {"title": "Vé tàu metro", "percent": 10},
        ], "the larger discount comes first and is applied"
        assert state["voucher"]["title"] == "VIP20%TC" and state["payableVnd"] == 28000
        revision = state["revision"]
        state = await host._tool("kiosk_voucher", {"action": "off"})
        assert state["voucher"]["off"] is True and state["payableVnd"] == 35000
        assert state["revision"] > revision
        state = await host._tool("kiosk_voucher", {"action": "on"})
        assert state["voucher"]["off"] is False and state["payableVnd"] == 28000
        state = await host._tool("kiosk_voucher", {"action": "choose", "title": "vé tàu metro"})
        assert state["voucher"]["title"] == "Vé tàu metro" and state["payableVnd"] == 31500
        await coffee(host)  # a cart change keeps the guest's choice
        assert host.snapshot()["voucher"]["title"] == "Vé tàu metro"
        state = await act(host, type="voucher_choose", value="VIP20%TC")
        assert state["voucher"]["title"] == "VIP20%TC" and state["payableVnd"] == 56000
        state = await act(host, type="voucher_off")
        assert state["voucher"]["off"] is True and state["payableVnd"] == 70000
        state = await act(host, type="voucher_choose", value="Vé tàu metro")
        assert state["voucher"]["off"] is False, "picking a voucher uses it"
        state = await act(host, type="voucher_on")
        assert state["voucher"]["title"] == "Vé tàu metro" and state["payableVnd"] == 63000
        with pytest.raises(KioskError, match="voucher_not_listed"):
            await host._tool("kiosk_voucher", {"action": "choose", "title": "Khác"})
        with pytest.raises(KioskError, match="voucher_not_listed"):
            await act(host, type="voucher_choose", value=None)

    asyncio.run(run())


def test_checkout_places_the_chosen_voucher_and_shows_the_qr_amount(svc):
    async def run():
        events = []
        shop = VoucherShop(eligible=[VIP])
        host = voucher_host(svc, shop, events, points=50000)
        calls = recording_checkout(svc)
        await coffee(host)
        await member(host)
        await host._tool("kiosk_points", {"action": "use", "points": 1000})
        host._points_offered = True  # points said: not under test
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert calls[-1]["voucher"]["slug"] == VIP_SLUG
        assert shop.bodies("/orders")[0]["voucher"] == VIP_SLUG
        assert order["voucher"] == {"title": "VIP20%TC", "percent": 20, "discount_vnd": 7000}
        assert order["payment"]["amount_vnd"] == 27000 and order["payable_vnd"] == 27000
        assert order["qr_available"]
        shown = [e["order"] for e in events if e["type"] == "order"][-1]
        assert shown["voucher"]["title"] == "VIP20%TC" and shown["payable_vnd"] == 27000
        progress = await host._tool("kiosk_progress", {})
        assert not leaks(order, shown, progress, events)
        # The next order starts on no voucher choice of its own.
        assert host.voucher_code_record is None and host.voucher_off is False
        assert host.voucher_choice is None and host.voucher_error is None

    asyncio.run(run())


def test_checkout_without_the_voucher_when_off(svc):
    async def run():
        shop = VoucherShop(eligible=[VIP])
        host = voucher_host(svc, shop)
        calls = recording_checkout(svc)
        await coffee(host)
        await member(host)
        decided(host)
        await host._tool("kiosk_voucher", {"action": "off"})
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert calls[-1]["voucher"] is None
        assert shop.bodies("/orders")[0]["voucher"] is None
        assert order["payment"]["amount_vnd"] == 35000 and "voucher" not in order

    asyncio.run(run())


def test_cart_change_drops_a_voucher_that_no_longer_applies(svc):
    async def run():
        group = {**VIP, "minOrderValue": 40000}
        shop = VoucherShop(codes={TYPED: METRO}, eligible=[group])
        host = voucher_host(svc, shop)
        await member(host)
        await coffee(host, 2)
        assert host.snapshot()["voucher"]["title"] == "VIP20%TC"
        state = await host._tool(
            "kiosk_cart", {"action": "set", "item_id": "coffee", "quantity": 1}
        )
        assert state["voucher"]["title"] is None and state["voucher"]["error"] == NO_LONGER
        assert state["payableVnd"] == 35000
        # A typed voucher is checked again on each cart change, without its code.
        await act(host, type="voucher_code", value=TYPED)
        assert host.snapshot()["voucher"]["title"] == "Vé tàu metro"
        shop.refusals[METRO_SLUG] = (400, "Voucher has expired")
        state = await host._tool("kiosk_cart", {"action": "add", "item_id": "tea", "quantity": 1})
        assert shop.bodies("/voucher/validate")[-1]["voucher"] == METRO_SLUG
        # 55,000 đ now meets the group voucher's minimum: it replaces the dropped code.
        assert state["voucher"]["title"] == "VIP20%TC" and state["voucher"]["error"] == NO_LONGER
        assert host.voucher_code_record is None
        state = await host._tool("kiosk_cart", {"action": "clear"})
        assert state["voucher"] is None and state["payableVnd"] is None

    asyncio.run(run())


def test_forgetting_the_member_clears_member_vouchers(svc):
    async def run():
        shop = VoucherShop(codes={TYPED: METRO}, eligible=[VIP])
        host = voucher_host(svc, shop)
        calls = recording_checkout(svc)
        await coffee(host)
        await member(host)
        await act(host, type="voucher_code", value=TYPED)
        assert len(host.snapshot()["voucher"]["options"]) == 2
        assert await host._tool("kiosk_customer", {"action": "forget"}) == {"forgotten": True}
        snapshot = host.snapshot()
        assert snapshot["voucher"] is None and snapshot["payableVnd"] == 35000
        assert host.voucher_code_record is None
        await member(host)  # the group voucher comes back with the member, not the code
        assert host.snapshot()["voucher"]["options"] == [{"title": "VIP20%TC", "percent": 20}]
        state = await act(host, type="member_forget")
        assert state["voucher"] is None
        # Trend last said 28,000 đ: the touch raised it, so the first yes says the new total.
        changed = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert changed["error"] == "total_changed" and changed["payableVnd"] == 35000
        await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert calls[-1]["voucher"] is None and calls[-1]["member"] is None

    asyncio.run(run())


def test_voucher_actions_are_locked_after_the_qr(svc):
    async def run():
        host = voucher_host(svc, VoucherShop(codes={TYPED: METRO}, eligible=[VIP]))
        await coffee(host)
        await member(host)
        decided(host)
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert order["qr_available"]
        for args in (
            {"action": "enter"},
            {"action": "off"},
            {"action": "on"},
            {"action": "choose", "title": "VIP20%TC"},
        ):
            with pytest.raises(KioskError, match="order_locked"):
                await host._tool("kiosk_voucher", args)
        for action in (
            {"type": "voucher_code", "value": TYPED},
            {"type": "voucher_off"},
            {"type": "voucher_on"},
            {"type": "voucher_choose", "value": "VIP20%TC"},
        ):
            with pytest.raises(KioskError, match="order_locked") as caught:
                await act(host, **action)
            assert TYPED not in str(caught.value)

    asyncio.run(run())


def test_voucher_dropped_at_checkout_returns_the_new_total(svc):
    async def run():
        events = []
        # The eligible list still names a voucher that the merchant's validation refuses.
        refusal = (400, "User not in user group that can use voucher")
        shop = VoucherShop(eligible=[VIP], refusals={VIP_SLUG: refusal})
        host = voucher_host(svc, shop, events)
        calls = recording_checkout(svc)
        await coffee(host)
        await member(host)
        decided(host)
        assert host.snapshot()["payableVnd"] == 28000
        result = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert result["error"] == "voucher_dropped"
        assert result["payableVnd"] == 35000 and result["voucher"]["error"] == NO_LONGER
        assert result["voucher"]["title"] is None, "the refused voucher is not offered again"
        assert ("POST", "/orders") not in shop.merchant_calls()
        assert [e for e in events if e["type"] == "checkout"][-1] == {
            "type": "checkout",
            "generation": 1,
            "pending": False,
            "error": "voucher_dropped",
        }
        assert [e for e in events if e["type"] == "state"][-1]["payableVnd"] == 35000
        assert not leaks(result, events)
        # The guest hears the new total and says yes again: the same cart, at full price.
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert calls[-1]["voucher"] is None
        assert order["payment"]["amount_vnd"] == 35000 and order["qr_available"]

    asyncio.run(run())


def test_a_method_the_voucher_excludes_never_places_a_dearer_order(svc):
    """The guest heard the voucher's total; choosing Xu in the same checkout call drops a
    bank-transfer-only voucher. Nothing is placed: Trend says the new total and asks again."""

    async def run():
        only_bank = {**VIP, "voucherPaymentMethods": [{"paymentMethod": "bank-transfer"}]}
        shop = VoucherShop(eligible=[only_bank])
        host = voucher_host(svc, shop)
        await coffee(host)
        await member(host)
        decided(host)
        assert host.snapshot()["payableVnd"] == 28000
        result = await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "xu"})
        assert result["error"] == "voucher_dropped" and result["payableVnd"] == 35000
        assert result["paymentMethod"] == "xu"
        assert ("POST", "/orders") not in shop.merchant_calls()
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "xu"})
        assert order["payment"]["amount_vnd"] == 35000 and order["payment_method"] == "xu"

    asyncio.run(run())


def test_the_voucher_lookups_never_block_the_event_loop(svc, monkeypatch):
    async def run():
        host = voucher_host(svc, VoucherShop(eligible=[VIP]))
        threads = []
        original = svc.voucher_options

        def voucher_options(*args, **kwargs):
            threads.append(threading.get_ident())
            return original(*args, **kwargs)

        monkeypatch.setattr(svc, "voucher_options", voucher_options)
        await coffee(host)
        await member(host)
        await act(host, type="voucher_code", value=TYPED)
        assert len(threads) == 2 and threading.get_ident() not in threads

    asyncio.run(run())


def test_notes_and_a_reordered_resend_never_ask_the_shop_again(svc):
    """Only the drinks, their quantities, the member and the method decide a voucher: a note or
    a resend of the same cart in another order asks nothing at placing."""

    async def run():
        shop = VoucherShop(codes={TYPED: METRO}, eligible=[VIP])
        host = voucher_host(svc, shop)
        await member(host)
        await host._tool(
            "kiosk_cart",
            {
                "action": "add",
                "lines": [
                    {"item_id": "coffee", "quantity": 1},
                    {"item_id": "tea", "quantity": 2},
                ],
            },
        )
        await act(host, type="voucher_code", value=TYPED)
        asked = len(voucher_calls(shop))
        key = host.cart[0]["key"]
        await act(host, type="line_note", key=key, value="ít đá")
        await host._tool("kiosk_order_note", {"note": "mang đi"})
        await host._tool(
            "kiosk_checkout",
            {
                "hold": True,
                "lines": [
                    {"item_id": "tea", "quantity": 2},
                    {"item_id": "coffee", "quantity": 1, "note": "ít đá"},
                ],
            },
        )
        assert len(voucher_calls(shop)) == asked
        assert host.snapshot()["voucher"]["title"] == "VIP20%TC"

    asyncio.run(run())


def test_a_failed_voucher_lookup_never_fails_the_cart(svc, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger="trendcoffee")

    async def run():
        host = voucher_host(svc, VoucherShop(eligible=[VIP]))
        await member(host)

        def broken(*args, **kwargs):
            raise KeyError(VIP_SLUG)

        monkeypatch.setattr(svc, "voucher_options", broken)
        state = await coffee(host)
        assert [line["item"]["id"] for line in state["cart"]] == ["coffee"]
        assert state["voucher"] is None and state["payableVnd"] == 35000
        assert "Kiosk voucher refresh failed: KeyError" in caplog.text
        assert not leaks(caplog.text)

    asyncio.run(run())


def test_a_declined_voucher_and_a_typed_code_stay_for_the_guest_session(svc):
    """Spec §1 "Guest choice" and §2: a declined voucher stays off, and a typed code stays, for
    this guest's session; the code is checked again for the next order's cart."""

    async def run():
        shop = VoucherShop(codes={TYPED: METRO}, eligible=[VIP])
        host = voucher_host(svc, shop)
        calls = recording_checkout(svc)
        await coffee(host)
        await member(host)
        decided(host)
        await act(host, type="voucher_code", value=TYPED)
        await act(host, type="voucher_off")
        changed = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert changed["error"] == "total_changed", "the touch raised the told 28,000 đ"
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert calls[-1]["voucher"] is None and order["payment"]["amount_vnd"] == 35000
        svc.staff_update(order["id"], payment_status="paid")
        validated = len(shop.bodies("/voucher/validate"))
        state = await coffee(host)
        assert state["voucher"]["off"] is True and state["payableVnd"] == 35000
        assert state["voucher"]["options"] == [
            {"title": "VIP20%TC", "percent": 20},
            {"title": "Vé tàu metro", "percent": 10},
        ]
        assert shop.bodies("/voucher/validate")[validated:] == [
            {
                "voucher": METRO_SLUG,
                "user": MEMBER_SLUG,
                "orderItems": [{"quantity": 1, "variant": "coffee"}],
            }
        ], "the typed code is checked again for the new cart"
        await act(host, type="voucher_choose", value="Vé tàu metro")
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert calls[-1]["voucher"]["slug"] == METRO_SLUG
        assert order["payment"]["amount_vnd"] == 31500

    asyncio.run(run())


def test_a_short_pos_failure_keeps_the_shown_voucher_and_retries(svc, monkeypatch):
    """A failed group lookup is not "no longer applies": the shown voucher stays, and the next
    state asks again."""
    from trendcoffee.service import ServiceError

    async def run():
        now = [1000.0]
        host = voucher_host(svc, VoucherShop(eligible=[VIP]))
        host.clock = lambda: now[0]
        await coffee(host)
        await member(host)
        assert host.snapshot()["voucher"]["title"] == "VIP20%TC"
        real, asked = svc.merchant.group_vouchers, []

        def down(*args, **kwargs):
            asked.append(1)
            raise ServiceError("merchant_unavailable", 503)

        monkeypatch.setattr(svc.merchant, "group_vouchers", down)
        state = await coffee(host)
        assert state["voucher"]["title"] == "VIP20%TC" and state["voucher"]["error"] is None
        assert state["payableVnd"] == 56000
        now[0] += 16  # after the pause (test_a_failed_lookup_is_not_retried_for_15_seconds)
        await host.state()
        assert len(asked) == 2, "the next state asks again"

        def recovered(*args, **kwargs):
            asked.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(svc.merchant, "group_vouchers", recovered)
        now[0] += 16
        await host.state()
        assert len(asked) == 3 and host.snapshot()["voucher"]["title"] == "VIP20%TC"
        await host.state()
        assert len(asked) == 3, "a refresh that worked is not repeated"
        # A failure inside the host keeps what was shown too.
        monkeypatch.setattr(svc, "voucher_options", lambda *a, **k: 1 / 0)
        state = await coffee(host)
        assert state["voucher"]["title"] == "VIP20%TC" and state["voucher"]["error"] is None
        assert state["payableVnd"] == 84000

    asyncio.run(run())


def test_trend_is_told_what_to_say_for_each_voucher_code():
    tools = {tool["name"]: tool for tool in TOOLS}
    described = tools["kiosk_voucher"]["description"]
    for code in (
        "voucher_no_longer_applies",
        "voucher_unavailable",
        "voucher_needs_cart",
        "voucher_not_listed",
        "voucher_needs_member",
    ):
        assert code in described, code
    assert "After action=enter returns an error, never tell the guest to type" in described
    checkout = tools["kiosk_checkout"]["description"]
    assert "voucher_dropped" in checkout and "voucher_unverified" in checkout


def test_a_new_guest_never_inherits_the_vouchers(svc):
    async def run():
        svc.ingest({"menu": {"items": MENU}})
        connect(svc, VoucherShop(codes={TYPED: METRO}, eligible=[VIP]))
        with_member(svc, MEMBER)

        async def send(event):
            pass

        host = InteractionHost(svc, codex=FakeCodex())
        await host.attach(svc.new_session(), send)
        await host.begin(manual=True)
        try:
            await coffee(host)
            await member(host)
            generation = host.generation
            await host.command(
                {
                    "type": "action",
                    "generation": generation,
                    "action": {"type": "voucher_code", "value": TYPED},
                }
            )
            await host._tool("kiosk_voucher", {"action": "off"})
            assert host.voucher_code_record and host.voucher_off and host.voucher_options
            await host.end("next_guest")
            await host.begin(manual=True)
            assert host.snapshot()["voucher"] is None
            assert host.voucher_code_record is None and host.voucher_off is False
            assert host.voucher_options == [] and host.voucher_choice is None
            assert host.voucher_error is None
            await coffee(host)
            assert host.snapshot()["voucher"] is None
        finally:
            await host.close()

    asyncio.run(run())


def test_public_order_shows_the_voucher_without_its_slug_and_the_qr_amount():
    order = {
        "id": "o1",
        "member": {"slug": MEMBER_SLUG, "label": "An"},
        "voucher": {
            "slug": VIP_SLUG,
            "title": "VIP20%TC",
            "percent": 20,
            "source": "group",
            "methods": ["bank-transfer", "point"],
        },
        "voucher_discount_vnd": 7000,
        "payable_vnd": 28000,
        "payment": {"amount_vnd": 28000, "status": "pending"},
        "merchant": {
            "state": "created",
            "voucher": VIP_SLUG,
            "voucher_percent": 20,
            "voucher_methods": ["bank-transfer", "point"],
        },
    }
    shown = public_order(order)
    assert shown["voucher"] == {"title": "VIP20%TC", "percent": 20, "discount_vnd": 7000}
    assert shown["merchant"] == {"state": "created"}
    assert not leaks(shown)
    assert order["voucher"]["slug"] == VIP_SLUG, "the stored order is not changed"
    # The hidden voucher lowers the QR amount after the quote: the guest sees the QR's amount.
    hidden = {
        "id": "o2",
        "payable_vnd": 35000,
        "payment": {"amount_vnd": 31500, "status": "pending"},
        "merchant": {"state": "created", "voucher": "hiddenslug", "voucher_percent": 10},
    }
    shown = public_order(hidden)
    assert shown["payable_vnd"] == 31500 and "hiddenslug" not in json.dumps(shown)
    assert public_order({"id": "o3", "payable_vnd": 1000})["payable_vnd"] == 1000


def test_kiosk_voucher_schema_is_flat_and_rules_stay_under_the_cap():
    tools = {tool["name"]: tool for tool in TOOLS}
    schema = tools["kiosk_voucher"]["inputSchema"]
    assert schema["properties"] == {
        "action": {"enum": ["enter", "off", "on", "choose"]},
        "title": {"type": "string", "maxLength": 100},
    }
    assert schema["required"] == ["action"] and schema["additionalProperties"] is False
    assert "anyOf" not in json.dumps(schema)
    described = tools["kiosk_voucher"]["description"]
    for words in (
        "Trend never reads or spells a code",
        "'Anh chị đưa mã QR voucher vào camera, hoặc chạm ô để gõ mã nhé'",
        "'Mã này cần tài khoản Trend, bạn đọc hoặc gõ số điện thoại giúp mình nhé.'",
        "'Bạn được giảm <percent> % theo ưu đãi <title>, còn <payable> đồng'",
        "'không dùng voucher' (off), 'dùng lại voucher' (on) or pick another (choose)",
    ):
        assert words in described
    assert (
        "points_applied, total_changed, voucher_dropped: nothing was placed"
        in tools["kiosk_checkout"]["description"]
    )
    rules = " ".join(INSTRUCTIONS.split())
    assert (
        "MEMBERS, VOUCHERS AND XU: follow the kiosk_customer, kiosk_points, kiosk_voucher and"
        " method descriptions." in rules
    )
    assert "MEMBERS AND XU:" not in rules
    assert len(INSTRUCTIONS.split()) < 1700


# Final whole-change review fixes (2026-11-27).

ONLY_BANK = {**VIP, "voucherPaymentMethods": [{"paymentMethod": "bank-transfer"}]}
AT_40000 = {**VIP, "minOrderValue": 40000}
TAKEAWAY = {"fulfillment": "takeaway"}


def orders(shop):
    return [call for call in shop.merchant_calls() if call == ("POST", "/orders")]


async def held_then_placed(host, shop, payable, **args):
    """The spoken yes after a touch raised the total: nothing placed and the new total said;
    the next yes places it."""
    placed = len(orders(shop))
    changed = await host._tool("kiosk_checkout", {**TAKEAWAY, **args})
    assert changed["error"] == "total_changed" and changed["payableVnd"] == payable
    assert len(orders(shop)) == placed, "nothing placed"
    order = await host._tool("kiosk_checkout", TAKEAWAY)
    assert order["payment"]["amount_vnd"] == payable and order["qr_available"]
    return changed, order


def test_a_touch_xu_tap_is_said_before_the_next_voice_order(svc):
    """The reviewer's probe: Trend told 28,000 đ with the VIP voucher, the guest taps Xu,
    which the voucher does not take."""

    async def run():
        shop = VoucherShop(eligible=[ONLY_BANK])
        host = voucher_host(svc, shop)
        await coffee(host)
        assert (await member(host))["payableVnd"] == 28000
        decided(host)
        await act(host, type="pay_method", value="xu")  # a touch: Codex sees nothing
        changed, order = await held_then_placed(host, shop, 35000)
        assert changed["voucher"]["error"] == NO_LONGER, "the result shows why"
        assert order["payment_method"] == "xu"

    asyncio.run(run())


def test_a_touch_forget_member_is_said_before_the_next_voice_order(svc):
    async def run():
        shop = VoucherShop(eligible=[VIP])
        host = voucher_host(svc, shop)
        calls = recording_checkout(svc)
        await coffee(host)
        assert (await member(host))["payableVnd"] == 28000
        await act(host, type="member_forget")
        await held_then_placed(host, shop, 35000)
        assert calls[-1]["member"] is None and calls[-1]["voucher"] is None

    asyncio.run(run())


def test_a_cart_emptied_and_rebuilt_by_touch_is_said_before_the_next_voice_order(svc):
    async def run():
        shop = VoucherShop(eligible=[ONLY_BANK])
        host = voucher_host(svc, shop)
        await coffee(host)
        assert (await member(host))["payableVnd"] == 28000
        decided(host)
        await act(host, type="remove", key=host.cart[0]["key"])
        await act(host, type="pay_method", value="xu")
        await act(host, type="add", item={"id": "coffee"}, quantity=1)
        _, order = await held_then_placed(host, shop, 35000)
        assert order["payment_method"] == "xu"
        svc.staff_update(order["id"], payment_status="paid")
        # Emptied by touch, then the drinks come back in Trend's own yes: still said first.
        await coffee(host)
        assert host.snapshot()["payableVnd"] == 28000
        await act(host, type="remove", key=host.cart[0]["key"])
        await act(host, type="pay_method", value="xu")
        lines = [{"item_id": "coffee", "quantity": 1}]
        await held_then_placed(host, shop, 35000, lines=lines)

    asyncio.run(run())


def test_a_voucher_turned_off_by_touch_is_said_before_the_next_voice_order(svc):
    async def run():
        shop = VoucherShop(eligible=[VIP])
        host = voucher_host(svc, shop)
        calls = recording_checkout(svc)
        await coffee(host)
        assert (await member(host))["payableVnd"] == 28000
        decided(host)
        await act(host, type="voucher_off")
        await held_then_placed(host, shop, 35000)
        assert calls[-1]["voucher"] is None

    asyncio.run(run())


def test_a_smaller_voucher_chosen_by_touch_is_said_before_the_next_voice_order(svc):
    async def run():
        shop = VoucherShop(eligible=[VIP, METRO])
        host = voucher_host(svc, shop)
        calls = recording_checkout(svc)
        await coffee(host)
        assert (await member(host))["payableVnd"] == 28000
        decided(host)
        await act(host, type="voucher_choose", value="Vé tàu metro")
        await held_then_placed(host, shop, 31500)
        assert calls[-1]["voucher"]["slug"] == METRO_SLUG

    asyncio.run(run())


def test_points_cancelled_by_touch_are_said_before_the_next_voice_order(svc):
    async def run():
        shop = VoucherShop(eligible=[VIP])
        host = voucher_host(svc, shop, points=50000)
        await coffee(host)
        await member(host)
        used = await host._tool("kiosk_points", {"action": "use", "points": 1000})
        assert used["payableVnd"] == 27000
        await act(host, type="points", value=0)
        await held_then_placed(host, shop, 28000)

    asyncio.run(run())


def test_a_lower_or_equal_total_places_at_once(svc):
    async def run():
        shop = VoucherShop(eligible=[AT_40000])
        host = voucher_host(svc, shop)
        calls = recording_checkout(svc)
        await member(host)
        decided(host)
        assert (await coffee(host, 2))["payableVnd"] == 56000
        key = host.cart[0]["key"]
        await act(host, type="quantity", key=key, value=1)  # 35,000 đ: lower, the voucher gone
        await act(host, type="quantity", key=key, value=2)  # back to the 56,000 đ Trend said
        order = await host._tool("kiosk_checkout", TAKEAWAY)
        assert calls[-1]["voucher"]["slug"] == VIP_SLUG
        assert order["payment"]["amount_vnd"] == 56000

    asyncio.run(run())


def test_a_member_found_on_the_screen_lowers_the_total_and_places_at_once(svc):
    async def run():
        shop = VoucherShop(eligible=[VIP])
        host = voucher_host(svc, shop)
        assert (await coffee(host))["payableVnd"] == 35000  # Trend said 35,000 đ
        await act(host, type="member_phone", value=PHONE)  # VIP 20 %: 28,000 đ
        decided(host)
        order = await host._tool("kiosk_checkout", TAKEAWAY)
        assert order["payment"]["amount_vnd"] == 28000 and order["qr_available"]

    asyncio.run(run())


def test_drinks_added_in_the_yes_are_said_before_they_are_placed(svc):
    """Fix round 3 ruling: the rule is only "more than Trend last said": drinks Trend adds in
    the yes itself raise the total, so it says the new total and asks once more."""

    async def run():
        shop = VoucherShop()
        host = voucher_host(svc, shop)
        assert (await coffee(host))["payableVnd"] == 35000
        lines = [{"item_id": "coffee", "quantity": 1}, {"item_id": "tea", "quantity": 1}]
        total = 35000 + next(item["price_vnd"] for item in MENU if item["id"] == "tea")
        await held_then_placed(host, shop, total, lines=lines)

    asyncio.run(run())


def test_resent_lines_never_hide_a_touch_raise(svc):
    """Probes test_lines_mask_touch_raise / _forget: Trend said 56,000 đ for 2 coffees with
    VIP; the screen goes to 1 coffee and no voucher (or no member); Trend's yes resends the 2
    coffees: 70,000 đ is more than it said."""

    async def run():
        for touch in ({"type": "voucher_off"}, {"type": "member_forget"}):
            shop = VoucherShop(eligible=[VIP])
            host = voucher_host(svc, shop)
            await member(host)
            decided(host)
            assert (await coffee(host, 2))["payableVnd"] == 56000
            await act(host, type="quantity", key=host.cart[0]["key"], value=1)
            await act(host, **touch)
            assert host.snapshot()["payableVnd"] == 35000
            lines = [{"item_id": "coffee", "quantity": 2}]
            await held_then_placed(host, shop, 70000, lines=lines)

    asyncio.run(run())


def test_a_total_heard_in_pending_cart_is_the_told_total(svc):
    """Probe test_pending_cart_lower_not_recorded: kiosk_payment with a waiting cart says the
    cart's total under pending_cart."""

    async def run():
        shop = VoucherShop(eligible=[ONLY_BANK])
        host = voucher_host(svc, shop)
        await coffee(host)
        await member(host)
        decided(host)
        held = await host._tool("kiosk_checkout", {**TAKEAWAY, "hold": True, "method": "xu"})
        assert held["payableVnd"] == 35000
        paid = await host._tool("kiosk_payment", {"method": "vietqr"})
        assert paid["pending_cart"]["payableVnd"] == 28000
        assert host._told_payable == 28000
        await act(host, type="pay_method", value="xu")
        await held_then_placed(host, shop, 35000)

    asyncio.run(run())


def test_a_result_without_a_total_keeps_the_told_total(svc):
    """Probe test_empty_cart_view_clears_told: an empty-cart view says no total; the told
    28,000 đ stays until an order is placed or a new guest comes."""

    async def run():
        shop = VoucherShop(eligible=[ONLY_BANK])
        host = voucher_host(svc, shop)
        await coffee(host)
        assert (await member(host))["payableVnd"] == 28000
        decided(host)
        await act(host, type="remove", key=host.cart[0]["key"])
        view = await host._tool("kiosk_cart", {"action": "view"})
        assert view["payableVnd"] is None and host._told_payable == 28000
        await act(host, type="pay_method", value="xu")
        await act(host, type="add", item={"id": "coffee"}, quantity=1)
        await held_then_placed(host, shop, 35000)
        assert host._told_payable is None, "reset after the order"

    asyncio.run(run())


def test_the_screens_pay_button_is_never_held(svc):
    async def run():
        shop = VoucherShop(eligible=[ONLY_BANK])
        host = voucher_host(svc, shop)
        await coffee(host)
        assert (await member(host))["payableVnd"] == 28000
        await act(host, type="pay_method", value="xu")
        await act(host, type="fulfillment", value="takeaway")
        order = await host.command({"type": "checkout", "generation": 1})
        assert order["payment"]["amount_vnd"] == 35000 and order["payment_method"] == "xu"

    asyncio.run(run())


def test_a_guest_never_told_a_total_is_not_held(svc):
    async def run():
        shop = VoucherShop(eligible=[ONLY_BANK])
        host = voucher_host(svc, shop)
        await act(host, type="add", item={"id": "coffee"}, quantity=1)
        await act(host, type="member_phone", value=PHONE)
        decided(host)
        assert host.snapshot()["payableVnd"] == 28000
        await act(host, type="pay_method", value="xu")
        order = await host._tool("kiosk_checkout", TAKEAWAY)
        assert order["payment"]["amount_vnd"] == 35000

    asyncio.run(run())


def test_a_touch_pay_refusal_with_a_failed_refresh_is_said_at_the_next_voice_yes(svc, monkeypatch):
    """The re-review's minor: the touch pay's voucher_dropped goes to the screen only, and the
    forced refresh after it fails. The told total still holds the next spoken yes."""

    async def run():
        refusal = (400, "User not in user group that can use voucher")
        shop = VoucherShop(eligible=[VIP], refusals={VIP_SLUG: refusal})
        host = voucher_host(svc, shop)
        await coffee(host)
        assert (await member(host))["payableVnd"] == 28000
        decided(host)
        await act(host, type="fulfillment", value="takeaway")
        monkeypatch.setattr(svc, "voucher_options", lambda *a, **k: 1 / 0)
        dropped = await host.command({"type": "checkout", "generation": 1})
        assert dropped["error"] == "voucher_dropped" and dropped["payableVnd"] == 35000
        await held_then_placed(host, shop, 35000)

    asyncio.run(run())


def test_the_voice_callback_records_the_told_total(svc):
    """Through the voice connection's own tool callback: a result with a total is what Trend
    was told; a touch that raises it holds the next yes once."""

    async def run():
        svc.ingest({"menu": {"items": MENU}})
        shop = VoucherShop(eligible=[ONLY_BANK])
        connect(svc, shop)
        with_member(svc, {**MEMBER, "points": 0})
        codex = FakeCodex()

        async def send(event):
            pass

        host = InteractionHost(svc, codex=codex)
        await host.attach(svc.new_session(), send)
        await host.begin(manual=True)
        try:
            tool, _ = codex.callbacks[host.thread_id]

            async def voice(name, **arguments):
                return await tool({"tool": name, "arguments": arguments})

            async def touch(**action):
                generation = host.generation
                await host.command({"type": "action", "generation": generation, "action": action})

            await voice("kiosk_cart", action="add", item_id="coffee", quantity=1)
            told = await voice("kiosk_customer", action="find", phone=PHONE)
            decided(host)
            assert told["payableVnd"] == 28000
            await touch(type="pay_method", value="xu")
            noted = await voice("kiosk_order_note", note="ít đá")  # Trend now hears 35,000 đ
            assert noted["voucher"]["error"] == NO_LONGER and noted["payableVnd"] == 35000
            order = await voice("kiosk_checkout", fulfillment="takeaway")
            assert order["payment"]["amount_vnd"] == 35000
            await voice("kiosk_cart", action="add", item_id="coffee", quantity=1)
            assert host.snapshot()["payableVnd"] == 28000
            await touch(type="pay_method", value="xu")
            changed = await voice("kiosk_checkout", fulfillment="takeaway")
            assert changed["error"] == "total_changed" and changed["payableVnd"] == 35000
            order = await voice("kiosk_checkout", fulfillment="takeaway")
            assert order["payment"]["amount_vnd"] == 35000
        finally:
            await host.close()

    asyncio.run(run())


class RefusingShop(VoucherShop):
    """A POS whose create refuses the guest's voucher (live 143416 shape): nothing created."""

    def __call__(self, request):
        path = request.url.path.removeprefix("/api/latest")
        body = json.loads(request.content) if request.content else None
        if request.method == "POST" and path == "/orders" and body.get("voucher") == VIP_SLUG:
            self.calls.append((request.method, path, body))
            return httpx.Response(400, json={"message": "Must verify identity to use voucher"})
        return super().__call__(request)


def test_a_voucher_refused_at_create_is_not_offered_again_for_the_cart(svc):
    async def run():
        shop = RefusingShop(eligible=[VIP])
        host = voucher_host(svc, shop)
        calls = recording_checkout(svc)
        await coffee(host)
        await member(host)
        decided(host)
        rejected = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert rejected["payment"]["status"] == "rejected"
        assert calls[-1]["voucher"]["slug"] == VIP_SLUG
        # Trend puts the same cart back: its result says the voucher went and the new total.
        state = await coffee(host)
        assert state["voucher"]["title"] is None and state["voucher"]["error"] == NO_LONGER
        assert state["payableVnd"] == 35000
        host._voucher_key = None  # the same cart asked again: said once, not again
        await host.state()
        assert host.voucher_error is None
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert calls[-1]["voucher"] is None
        assert order["payment"]["amount_vnd"] == 35000 and order["qr_available"]

    asyncio.run(run())


def test_a_create_refusal_then_a_resent_cart_is_said_before_placing(svc):
    async def run():
        shop = RefusingShop(eligible=[VIP])
        host = voucher_host(svc, shop)
        await coffee(host)
        await member(host)
        decided(host)
        await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        lines = [{"item_id": "coffee", "quantity": 1}]
        result = await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "lines": lines})
        assert result["error"] == "total_changed" and result["payableVnd"] == 35000
        assert result["voucher"]["error"] == NO_LONGER
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert order["payment"]["amount_vnd"] == 35000

    asyncio.run(run())


def test_a_failed_lookup_is_not_retried_for_15_seconds(svc, monkeypatch):
    """While the POS hangs, each state would wait for it again under the host lock."""
    from trendcoffee.service import ServiceError

    async def run():
        now = [1000.0]
        host = voucher_host(svc, VoucherShop(eligible=[VIP]))
        host.clock = lambda: now[0]
        await coffee(host)
        await member(host)
        real, asked = svc.merchant.group_vouchers, []

        def down(*args, **kwargs):
            asked.append(1)
            raise ServiceError("merchant_unavailable", 503)

        monkeypatch.setattr(svc.merchant, "group_vouchers", down)
        state = await coffee(host)
        assert len(asked) == 1 and state["voucher"]["title"] == "VIP20%TC"
        await host.state()
        state = await coffee(host)  # a cart change inside the pause asks nothing either
        assert len(asked) == 1 and state["voucher"]["title"] == "VIP20%TC"
        assert state["payableVnd"] == 84000
        now[0] += 16
        monkeypatch.setattr(svc.merchant, "group_vouchers", real)
        await host.state()
        assert host._voucher_key == host._voucher_key_now(), "asked again after the pause"

    asyncio.run(run())


def test_trend_says_a_pos_refusal_in_its_own_words():
    described = {tool["name"]: tool for tool in TOOLS}["kiosk_voucher"]["description"]
    assert "never read the shop's English reason aloud" in described


def test_trend_is_told_what_to_say_on_total_changed():
    described = {tool["name"]: tool for tool in TOOLS}["kiosk_checkout"]["description"]
    assert "points_applied, total_changed, voucher_dropped: nothing was placed" in described
    assert "say `say`, then follow `next`" in described
    assert "the guest changed the cart on the screen" not in described


def test_trend_is_told_to_announce_a_new_voucher_once():
    """Live 2026-11-27 13:43: Codex had VIP20%TC −20 % in the hold result and never told the guest."""
    from trendcoffee.kiosk import TOOLS

    checkout = next(t for t in TOOLS if t["name"] == "kiosk_checkout")["description"]
    # Since 2026-12-03 the held cart's `say` announces it (tests/test_next_say.py).
    assert "`say` already tells the guest the voucher, the points and the new total" in checkout


# Guests with no member (owner B, 2026-12-02; spec 2026-12-02-kiosk-voucher-qr-scan-design.md):
# a voucher that verifies no identity applies to them; one that does still asks for the phone.
OPEN_SLUG = "ffc6043e7a"
OPEN = raw_voucher(
    code="TestAI2611",
    slug=OPEN_SLUG,
    title="TestAI2611",
    value=10,
    minOrderValue=0,
    isVerificationIdentity=False,
)


def guest_host(svc, shop, events=None):
    """A guest who has not signed in (the member lookup would find MEMBER)."""
    return voucher_host(svc, shop, events)


def test_a_guest_without_a_member_applies_a_code_that_needs_no_identity(svc, caplog):
    caplog.set_level(logging.DEBUG, logger="trendcoffee")

    async def run():
        events = []
        shop = VoucherShop(codes={"TestAI2611": OPEN})
        host = guest_host(svc, shop, events)
        await coffee(host)
        reply = await act(host, type="voucher_code", value="TestAI2611")
        assert host.member is None
        assert reply["voucher"]["title"] == "Mã giảm giá" and reply["voucher"]["percent"] == 10
        assert reply["voucher"]["error"] is None and reply["payableVnd"] == 31500
        assert shop.bodies("/voucher/validate/public")[0]["user"] == ""
        text = json.dumps([reply, events], ensure_ascii=False) + caplog.text
        assert OPEN_SLUG not in text and "testai2611" not in text.lower()

    asyncio.run(run())


def test_a_guest_without_a_member_is_asked_to_sign_in_for_an_identity_code(svc):
    async def run():
        shop = VoucherShop(codes={TYPED: METRO})
        host = guest_host(svc, shop)
        await coffee(host)
        reply = await act(host, type="voucher_code", value=TYPED)
        assert reply["voucher"]["error"] == "voucher_needs_member"
        assert reply["voucher"]["title"] is None
        assert shop.bodies("/voucher/validate/public") == []

    asyncio.run(run())


def test_a_guest_voucher_stays_after_the_guest_signs_in(svc):
    async def run():
        shop = VoucherShop(codes={"TestAI2611": OPEN})
        host = guest_host(svc, shop)
        await coffee(host)
        await act(host, type="voucher_code", value="TestAI2611")
        reply = await member(host)
        assert host.member is not None
        assert reply["voucher"]["title"] == "Mã giảm giá" and reply["voucher"]["error"] is None
        assert shop.bodies("/voucher/validate")[-1]["user"] == MEMBER_SLUG
        await coffee(host)  # checked again, now for the member, on the staff route
        assert host.snapshot()["voucher"]["title"] == "Mã giảm giá"

    asyncio.run(run())


def test_a_guest_voucher_is_rechecked_without_a_member_on_a_cart_change(svc):
    async def run():
        shop = VoucherShop(codes={"TestAI2611": OPEN})
        host = guest_host(svc, shop)
        await coffee(host)
        await act(host, type="voucher_code", value="TestAI2611")
        shop.refusals[OPEN_SLUG] = (400, "Voucher has expired")
        reply = await coffee(host, 2)
        assert reply["voucher"]["title"] is None
        assert reply["voucher"]["error"] == "voucher_no_longer_applies"
        assert len(shop.bodies("/voucher/validate/public")) == 2

    asyncio.run(run())


def test_kiosk_voucher_enter_opens_without_a_member(svc):
    async def run():
        events = []
        host = guest_host(svc, VoucherShop(), events)
        await coffee(host)
        assert await host._tool("kiosk_voucher", {"action": "enter"}) == ENTRY_OPEN
        assert [e for e in events if e["type"] == "action"][-1]["name"] == "voucher_entry"

    asyncio.run(run())


def test_the_voucher_tool_says_some_codes_need_the_phone():
    text = next(tool for tool in TOOLS if tool["name"] == "kiosk_voucher")["description"]
    assert "a code needs the guest's phone first" not in text
    assert "some codes need the guest's phone first" in text
    assert "voucher_needs_member" in text


def test_a_guest_without_a_member_places_the_order_with_the_voucher(svc):
    async def run():
        shop = VoucherShop(codes={"TestAI2611": OPEN})
        host = guest_host(svc, shop)
        await coffee(host)
        await act(host, type="voucher_code", value="TestAI2611")
        order = await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        assert shop.bodies("/orders")[0]["voucher"] == OPEN_SLUG
        assert order["voucher"] == {"title": "Mã giảm giá", "percent": 10, "discount_vnd": 3500}
        assert order["payment"]["amount_vnd"] == 31500 and order["payable_vnd"] == 31500
        assert not leaks(order) and OPEN_SLUG not in json.dumps(order)

    asyncio.run(run())
