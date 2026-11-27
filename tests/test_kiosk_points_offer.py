"""The first spoken "pay" of a guest with points is held once to offer them (owner, 2026-11-27).

Live 14:15: the guest typed their phone on the screen (VIP, 1,638 points), then said "thanh toán
giúp mình", and Codex placed the order at once: no points offered, no voucher said, no VietQR or
Xu asked. On the voice path only, a member with points and no points decision yet gets one
`points_offer` result per guest session; nothing is placed. The screen's pay button is never held.
"""

import asyncio

from test_kiosk_loyalty import host_for, recording_checkout, with_member
from test_kiosk_runtime import FakeCodex
from test_kiosk_vouchers import PHONE, VIP, act, voucher_host
from test_service_vouchers import VoucherShop

from trendcoffee.kiosk import TOOLS, InteractionHost

TAKEAWAY = {"fulfillment": "takeaway"}
# Fake members (PHONE is a fake number).
MEMBER = {"found": True, "slug": "fakeslug31", "label": "Minh", "points": 1200, "usual_items": []}
OTHER = {**MEMBER, "slug": "otherslug42", "label": "Lan", "points": 900}


async def coffee(host):
    await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})


async def voice_pay(host):
    return await host._tool("kiosk_checkout", TAKEAWAY)


def test_a_member_found_by_touch_is_offered_points_at_the_first_spoken_pay(svc):
    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)  # the screen: Codex saw nothing
        held = await voice_pay(host)
        assert held["error"] == "points_offer"
        assert held["member"] == {"label": "Minh", "points": 1200, "usualItems": []}
        assert held["pointsUsed"] == 0 and held["paymentMethod"] == "vietqr"
        assert held["payableVnd"] == 30000 and "voucher" in held
        assert PHONE not in str(held)
        assert calls == [], "nothing placed"
        order = await voice_pay(host)  # the next yes places: the offer was made
        assert "error" not in order and len(calls) == 1
        assert calls[-1]["points_used"] == 0

    asyncio.run(run())


def test_a_points_decision_by_codex_is_never_held(svc):
    async def run():
        for args, spent in (({"action": "use", "all": True}, 1200), ({"action": "cancel"}, 0)):
            with_member(svc, MEMBER)
            calls = recording_checkout(svc)
            host = host_for(svc)
            await coffee(host)
            await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
            await host._tool("kiosk_points", args)
            order = await voice_pay(host)
            assert "error" not in order and len(calls) == 1
            assert calls[-1]["points_used"] == spent and order["points_used"] == spent

    asyncio.run(run())


def test_a_points_decision_by_touch_is_never_held(svc):
    async def run():
        for value in ("all", 0):
            with_member(svc, MEMBER)
            calls = recording_checkout(svc)
            host = host_for(svc)
            await coffee(host)
            await act(host, type="member_phone", value=PHONE)
            await act(host, type="points", value=value)
            order = await voice_pay(host)
            assert "error" not in order and len(calls) == 1

    asyncio.run(run())


def test_no_points_or_no_member_is_never_held(svc):
    async def run():
        for member in ({**MEMBER, "points": 0}, None):
            calls = recording_checkout(svc)
            host = host_for(svc)
            await coffee(host)
            if member is not None:
                with_member(svc, member)
                await act(host, type="member_phone", value=PHONE)
            order = await voice_pay(host)
            assert "error" not in order and len(calls) == 1

    asyncio.run(run())


def test_the_screens_pay_button_is_never_held_for_points(svc):
    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        await act(host, type="fulfillment", value="takeaway")
        order = await host.command({"type": "checkout", "generation": 1})
        assert "error" not in order and len(calls) == 1

    asyncio.run(run())


def test_a_qr_shown_again_never_spends_the_offer(svc):
    """Member and pay both by touch, then Codex shows the QR again: the order, not an offer."""

    async def run():
        with_member(svc, MEMBER)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        await act(host, type="fulfillment", value="takeaway")
        placed = await host.command({"type": "checkout", "generation": 1})
        again = await host._tool("kiosk_checkout", {})
        assert "error" not in again and again["id"] == placed["id"]

    asyncio.run(run())


def test_one_offer_per_guest_session(svc):
    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        assert (await voice_pay(host))["error"] == "points_offer"
        await voice_pay(host)
        assert len(calls) == 1
        await coffee(host)  # a second order in the same session
        order = await voice_pay(host)
        assert "error" not in order and len(calls) == 2

    asyncio.run(run())


def test_forgetting_the_member_or_finding_another_offers_again(svc):
    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        assert (await voice_pay(host))["error"] == "points_offer"
        await act(host, type="member_phone", value=PHONE)  # the same member again: no reset
        order = await voice_pay(host)
        assert len(calls) == 1
        svc.staff_update(order["id"], payment_status="paid")  # the member may change again
        # Forgotten, then the same number found again: a new choice of member.
        await coffee(host)
        await act(host, type="member_forget")
        await act(host, type="member_phone", value=PHONE)
        assert (await voice_pay(host))["error"] == "points_offer"
        order = await voice_pay(host)
        assert len(calls) == 2
        svc.staff_update(order["id"], payment_status="paid")
        # Another member found without a forget.
        await coffee(host)
        with_member(svc, OTHER)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        held = await voice_pay(host)
        assert held["error"] == "points_offer" and held["member"]["label"] == "Lan"
        assert len(calls) == 2

    asyncio.run(run())


def test_a_new_guest_is_offered_points_again(svc):
    async def run():
        with_member(svc, MEMBER)

        async def send(event):
            pass

        host = InteractionHost(svc, codex=FakeCodex())
        await host.attach(svc.new_session(), send)
        await host.begin(manual=True)
        try:
            for _ in range(2):
                generation = host.generation
                await coffee(host)
                await host.command(
                    {
                        "type": "action",
                        "generation": generation,
                        "action": {"type": "member_phone", "value": PHONE},
                    }
                )
                assert (await voice_pay(host))["error"] == "points_offer"
                await host.end("next_guest")
                await host.begin(manual=True)
                assert host._points_offered is False, "a new guest starts with no offer made"
        finally:
            await host.close()

    asyncio.run(run())


def test_points_offer_wins_over_total_changed_and_counts_as_told(svc):
    async def run():
        shop = VoucherShop(eligible=[VIP])
        host = voucher_host(svc, shop)
        await coffee(host)
        found = await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        assert found["payableVnd"] == 28000  # Trend said 28,000 đ with VIP
        await act(host, type="voucher_off")  # the screen: 35,000 đ
        held = await voice_pay(host)
        assert held["error"] == "points_offer" and held["payableVnd"] == 35000
        assert host._told_payable == 35000, "the new total was told"
        order = await voice_pay(host)
        assert "error" not in order and order["payment"]["amount_vnd"] == 35000

    asyncio.run(run())


def test_trend_is_told_what_to_say_on_points_offer():
    checkout = next(t for t in TOOLS if t["name"] == "kiosk_checkout")["description"]
    assert "On points_offer nothing was placed" in checkout
    assert (
        "'Bạn được giảm <percent> % theo ưu đãi <title>, còn <payableVnd> đồng. Bạn có <points>"
        " điểm, có muốn dùng không ạ? Bạn trả bằng VietQR qua app ngân hàng hay Xu trong app"
        " Trend ạ?'" in checkout
    )
    assert "drop the voucher sentence when there is none" in checkout
    assert "kiosk_points(action=use, all=true or the amount named)" in checkout
    assert "kiosk_points(action=cancel)" in checkout
    assert "Never read the phone number." in checkout
