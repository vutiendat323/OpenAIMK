"""A member's points are used by default and said before the order (owner, 2026-12-03).

Until then the first spoken "pay" was held to ask about the points (`points_offer`, 2026-11-27).
Live 15:45 Codex got that result and spent all 2,747 points without asking. The owner's rule now:
never ask; use all the points unless the guest says no; Trend says it once before placing. A
spoken pay is held once (`points_applied`) when no held cart has told it. The screen's pay button
is never held: the payment step shows the points.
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


def test_a_members_points_are_used_and_said_once_before_placing(svc):
    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)  # the screen: Codex saw nothing
        held = await voice_pay(host)
        assert held["error"] == "points_applied"
        assert held["member"] == {"label": "Minh", "points": 1200, "usualItems": []}
        assert held["pointsUsed"] == 1200 and held["paymentMethod"] == "vietqr"
        assert held["payableVnd"] == 28800 and "voucher" in held
        assert PHONE not in str(held)
        assert calls == [], "nothing placed"
        order = await voice_pay(host)  # the next yes places
        assert "error" not in order and len(calls) == 1
        assert calls[-1]["points_used"] == 1200

    asyncio.run(run())


def test_the_same_codex_turn_cannot_place_after_the_stop(svc):
    """Live 15:45: the stop, kiosk_points and the order ran in one Codex turn, Trend silent."""

    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        turn = ["turn-1"]
        host.codex.running_turn = lambda thread: turn[0]
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        assert (await voice_pay(host))["error"] == "points_applied"
        assert (await voice_pay(host))["error"] == "points_applied"
        await host._tool("kiosk_points", {"action": "use", "all": True})  # no way round it
        assert (await voice_pay(host))["error"] == "points_applied"
        assert calls == [], "nothing placed before the guest could answer"
        turn[0] = "turn-2"  # the guest answered
        order = await voice_pay(host)
        assert "error" not in order and calls[-1]["points_used"] == 1200

    asyncio.run(run())


def test_only_trends_own_words_count_as_told(svc):
    async def run():
        for said, stopped in (
            ("Dạ, em đã thêm cà phê vào giỏ rồi ạ.", True),
            ("Mình mở phần tích điểm giúp bạn nhé.", True),
            ("Dạ, đã dùng một nghìn hai trăm điểm, còn 28.800 đồng ạ.", False),
        ):
            with_member(svc, MEMBER)
            calls = recording_checkout(svc)
            host = host_for(svc)
            await coffee(host)
            await act(host, type="member_phone", value=PHONE)
            held = await host._tool("kiosk_checkout", {"hold": True})
            assert held["held"] is True and held["pointsUsed"] == 1200
            host._trend_said(said)
            result = await voice_pay(host)
            assert (result.get("error") == "points_applied") is stopped, said
            assert len(calls) == (0 if stopped else 1)

    asyncio.run(run())


def test_a_guest_who_declines_keeps_their_points(svc):
    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        assert (await voice_pay(host))["error"] == "points_applied"
        assert (await host._tool("kiosk_points", {"action": "cancel"}))["pointsUsed"] == 0
        await act(host, type="member_phone", value=PHONE)  # found again: the "no" stays
        order = await voice_pay(host)
        assert "error" not in order and calls[-1]["points_used"] == 0

    asyncio.run(run())


def test_finding_the_member_tells_codex_the_points_used(svc):
    async def run():
        with_member(svc, MEMBER)
        host = host_for(svc)
        await coffee(host)
        found = await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        assert found["points"] == 1200 and found["pointsUsed"] == 1200

    asyncio.run(run())


def test_an_order_the_merchant_may_hold_uses_no_points_again(svc):
    """An order with no QR (merchant unreachable) may have the points: the next one spends none."""

    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        await voice_pay(host)
        await voice_pay(host)
        await coffee(host)
        await voice_pay(host)
        assert [call["points_used"] for call in calls] == [1200, 0]

    asyncio.run(run())


def test_points_codex_spends_are_still_said_and_a_refusal_is_not_held(svc):
    async def run():
        for args, spent in (({"action": "use", "all": True}, 1200), ({"action": "cancel"}, 0)):
            with_member(svc, MEMBER)
            calls = recording_checkout(svc)
            host = host_for(svc)
            await coffee(host)
            await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
            await host._tool("kiosk_points", args)
            if spent:  # Codex's own call is not the guest hearing it
                assert (await voice_pay(host))["error"] == "points_applied" and calls == []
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
        assert calls[-1]["points_used"] == 1200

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


def test_points_are_told_once_per_guest_session(svc):
    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        assert (await voice_pay(host))["error"] == "points_applied"
        await voice_pay(host)
        assert len(calls) == 1
        await coffee(host)  # a second order in the same session
        order = await voice_pay(host)
        assert "error" not in order and len(calls) == 2

    asyncio.run(run())


def test_forgetting_the_member_or_finding_another_tells_again(svc):
    async def run():
        with_member(svc, MEMBER)
        calls = recording_checkout(svc)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        assert (await voice_pay(host))["error"] == "points_applied"
        await act(host, type="member_phone", value=PHONE)  # the same member again: no reset
        order = await voice_pay(host)
        assert len(calls) == 1
        svc.staff_update(order["id"], payment_status="paid")  # the member may change again
        # Forgotten, then the same number found again: a new choice of member.
        await coffee(host)
        await act(host, type="member_forget")
        await act(host, type="member_phone", value=PHONE)
        assert (await voice_pay(host))["error"] == "points_applied"
        order = await voice_pay(host)
        assert len(calls) == 2
        svc.staff_update(order["id"], payment_status="paid")
        # Another member found without a forget.
        await coffee(host)
        with_member(svc, OTHER)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        held = await voice_pay(host)
        assert held["error"] == "points_applied" and held["member"]["label"] == "Lan"
        assert len(calls) == 2

    asyncio.run(run())


def test_a_new_guest_is_told_again(svc):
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
                assert (await voice_pay(host))["error"] == "points_applied"
                await host.end("next_guest")
                await host.begin(manual=True)
                assert host._points_offered is False, "a new guest was told nothing"
        finally:
            await host.close()

    asyncio.run(run())


def test_the_points_left_after_a_qr_are_used_and_told_for_the_next_order(svc):
    async def run():
        host = voucher_host(svc, VoucherShop(eligible=[VIP]), points=50000)
        await coffee(host)
        await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        host._trend_said("Đã dùng 27.000 điểm, còn 1.000 đồng.")
        order = await voice_pay(host)
        assert order["points_used"] == 27000 and order["qr_available"]
        svc.staff_update(order["id"], payment_status="paid")
        await coffee(host)
        held = await voice_pay(host)
        assert held["error"] == "points_applied" and held["pointsUsed"] == 23000

    asyncio.run(run())


def test_points_applied_wins_over_total_changed_and_counts_as_told(svc):
    async def run():
        shop = VoucherShop(eligible=[VIP])
        host = voucher_host(svc, shop, points=5000)
        await coffee(host)
        found = await host._tool("kiosk_customer", {"action": "find", "phone": PHONE})
        used = found["pointsUsed"]
        assert used > 0 and found["payableVnd"] == 28000 - used  # with VIP
        await act(host, type="voucher_off")  # the screen: the voucher is off
        held = await voice_pay(host)
        assert held["error"] == "points_applied" and held["payableVnd"] == 35000 - used
        assert host._told_payable == 35000 - used, "the new total was told"
        order = await voice_pay(host)
        assert "error" not in order

    asyncio.run(run())


def test_trend_is_told_what_to_say_on_points_applied():
    checkout = next(t for t in TOOLS if t["name"] == "kiosk_checkout")["description"]
    points = next(t for t in TOOLS if t["name"] == "kiosk_points")["description"]
    # The sentence itself is the host's `say` (tests/test_next_say.py).
    assert "points_applied, total_changed, voucher_dropped: nothing was placed" in checkout
    assert "Never ask whether to use points" in checkout
    assert "Never read the phone number." in checkout
    assert "only when the guest" in points
    for text in (checkout, points):
        assert "points_offer" not in text and "có muốn dùng không" not in text
