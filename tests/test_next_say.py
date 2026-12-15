"""The sentences the kiosk gives Codex (design 2026-12-03-kiosk-agent-say), word for word."""

import asyncio

from test_kiosk_loyalty import MEMBER, host_for, with_member
from test_kiosk_points_offer import coffee
from test_kiosk_vouchers import PHONE, VIP, act, member, voucher_host
from test_service_vouchers import VoucherShop

from trendcoffee.kiosk import TOOLS
from trendcoffee.next_say import held_say, stop_say

HOW = "Anh chị dùng tại quán hay mang đi, có ghi chú gì không ạ?"
PAY = "Anh chị trả bằng VietQR hay Xu?"
PLACE = "Em đặt đơn luôn nhé?"


def test_held_sentences_are_the_approved_ones():
    assert held_say([("Latte ", 1)], "", note_asked=False) == f"Em thêm Latte rồi. {HOW}"
    assert held_say([("Latte", 1)], "takeaway", note_asked=False, member=True) == (
        f"Em thêm Latte rồi. {PAY}"
    )
    assert held_say([("Latte", 2)], "", note_asked=True) == (
        "Em thêm 2 Latte rồi. Anh chị dùng tại quán hay mang đi ạ?"
    )
    assert held_say([], "takeaway", note_asked=True, member=True) == f"Dạ, mang đi ạ. {PAY}"
    assert held_say([], "at_table", note_asked=True, member=True) == f"Dạ, tại quán ạ. {PAY}"


def test_a_walk_in_guest_is_asked_to_place_not_how_to_pay():
    """Owner, 2026-12-05: a khách lẻ is not asked "VietQR hay Xu?"; VietQR unless they name Xu."""
    assert held_say([("Latte", 1)], "takeaway", note_asked=False) == f"Em thêm Latte rồi. {PLACE}"
    assert held_say([], "at_table", note_asked=True) == f"Dạ, tại quán ạ. {PLACE}"
    assert stop_say("points_applied", points=0, payable=93253) == (
        "Tổng là 93.253 đồng. Em đặt đơn luôn nhé?"
    )


def test_at_most_two_drinks_are_named():
    two = [("Latte", 1), ("Trà Lê", 2)]
    assert held_say(two, "takeaway", note_asked=True, member=True) == (
        f"Em thêm Latte và 2 Trà Lê rồi. {PAY}"
    )
    many = [*two, ("Espresso", 1), ("Americano", 1)]
    assert held_say(many, "takeaway", note_asked=True, member=True) == (
        f"Em thêm các món rồi. {PAY}"
    )


def test_a_drink_already_in_the_cart_is_updated_not_added(svc):
    """ "Lấy hai ly latte" with one waiting: "đã thêm 2" would sound like three."""

    async def run():
        host = host_for(svc)
        await hold(host, "coffee", fulfillment="takeaway")
        lines = [{"item_id": "coffee", "quantity": 2}]
        changed = await host._tool("kiosk_checkout", {"lines": lines, "hold": True})
        name = host.cart[0]["item"]["name"].strip()
        assert changed["say"] == f"Em đổi thành 2 {name} rồi. {PLACE}"
        noted = [{"item_id": "coffee", "quantity": 2, "note": "ít đá"}]
        again = await host._tool("kiosk_checkout", {"lines": noted, "hold": True})
        assert again["say"] == f"Em cập nhật 2 {name} rồi. {PLACE}"

    asyncio.run(run())


def test_a_new_voucher_and_points_come_before_the_question():
    voucher = {"title": "VIP20", "percent": 20}
    assert held_say(
        [("Latte", 1)], "takeaway", note_asked=True, voucher=voucher, payable=44000, member=True
    ) == (f"Em thêm Latte rồi. Giảm 20%, còn 44.000 đồng. {PAY}")
    assert held_say(
        [], "takeaway", note_asked=True, voucher=voucher, points=2747, payable=41253, member=True
    ) == ("Dạ, mang đi ạ. Giảm 20% và đã dùng 2.747 điểm, còn 41.253 đồng. " + PAY)


def test_stop_sentences_are_the_approved_ones():
    assert stop_say("points_applied", points=2747, payable=93253, member=True) == (
        f"Đã dùng 2.747 điểm, còn 93.253 đồng. {PAY}"
    )
    assert stop_say("points_applied", points=2747, payable=93253, method="vietqr") == (
        "Đã dùng 2.747 điểm, còn 93.253 đồng. Em đặt đơn luôn nhé?"
    )
    assert stop_say("total_changed", payable=65000) == "Tổng giờ là 65.000 đồng. Em đặt luôn nhé?"
    assert stop_say("voucher_dropped", payable=65000) == (
        "Voucher không còn dùng được, tổng là 65.000 đồng. Em đặt luôn nhé?"
    )


def hold(host, *names, **extra):
    lines = [{"item_id": name, "quantity": 1} for name in names]
    return host._tool("kiosk_checkout", {"lines": lines, "hold": True, **extra})


def test_the_note_question_is_asked_once(svc):
    async def run():
        host = host_for(svc)
        assert HOW in (await hold(host, "coffee"))["say"]
        again = await hold(host, "coffee")
        assert "ghi chú" not in again["say"] and "mang đi ạ?" in again["say"]
        assert (await hold(host, "coffee", fulfillment="takeaway"))["say"].endswith(PLACE)

    asyncio.run(run())


def test_a_note_already_given_is_not_asked_for(svc):
    async def run():
        host = host_for(svc)
        lines = [{"item_id": "coffee", "quantity": 1, "note": "ít đá"}]
        held = await host._tool("kiosk_checkout", {"lines": lines, "hold": True})
        assert "ghi chú" not in held["say"]

    asyncio.run(run())


def test_points_and_voucher_are_in_say_once_and_again_when_they_change(svc):
    async def run():
        host = voucher_host(svc, VoucherShop(eligible=[VIP]), points=5000)
        await coffee(host)
        await member(host)
        first = await host._tool("kiosk_checkout", {"hold": True})
        assert "Giảm 20%" in first["say"] and "5.000 điểm" in first["say"]
        assert "VIP20%TC" not in first["say"]
        assert "điểm" not in (await host._tool("kiosk_checkout", {"hold": True}))["say"]
        assert host._points_offered is False, "only Trend's own words count as told"
        host._trend_said(first["say"])
        assert host._points_offered is True

    asyncio.run(run())


def test_the_points_stop_has_its_sentence_and_next_step(svc):
    async def run():
        with_member(svc, MEMBER)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        stop = await host._tool("kiosk_checkout", {"fulfillment": "takeaway", "method": "vietqr"})
        assert stop["error"] == "points_applied" and "điểm" in stop["say"]
        assert "Em đặt đơn luôn nhé?" in stop["say"] and "wait" in stop["next"]

    asyncio.run(run())


def test_dropped_voucher_text_is_not_mixed_with_a_held_sentence(svc):
    async def run():
        host = host_for(svc)
        await coffee(host)
        host.voucher_error = "voucher_not_found"
        held = await host._tool("kiosk_checkout", {"hold": True})
        assert "say" not in held, "Codex explains the voucher error itself"

    asyncio.run(run())


def test_a_method_for_a_waiting_cart_never_shows_the_older_orders_qr(svc):
    """Live 2026-12-03 16:35: "xài xu để thanh toán" with a new cart got the old order's QR."""

    async def run():
        host = host_for(svc)
        await coffee(host)
        await host._tool("kiosk_checkout", {"fulfillment": "takeaway"})
        await coffee(host)
        chosen = await host._tool("kiosk_payment", {"method": "xu"})
        assert chosen["paymentMethod"] == "xu" and "qr_reply" not in chosen
        assert "kiosk_checkout" in chosen["next"] and chosen["cart"]

    asyncio.run(run())


def test_points_said_without_da_count_as_told(svc):
    async def run():
        with_member(svc, MEMBER)
        host = host_for(svc)
        await coffee(host)
        await act(host, type="member_phone", value=PHONE)
        host._trend_said("Bạn có muốn dùng 1.000 điểm không ạ?")
        assert host._points_offered is False
        host._trend_said("Đã cập nhật Latte mang đi; dùng 1.000 điểm, còn 54.000 đồng.")
        assert host._points_offered is True

    asyncio.run(run())


def test_codex_is_told_to_use_say():
    checkout = next(t for t in TOOLS if t["name"] == "kiosk_checkout")["description"]
    assert len(checkout) < 2300, len(checkout)
    from trendcoffee.codex_voice import INSTRUCTIONS

    assert "`say`" in INSTRUCTIONS and len(INSTRUCTIONS.split()) < 1700


def test_a_drink_codex_names_again_is_not_said_as_added(svc):
    async def run():
        host = voucher_host(svc, VoucherShop())
        await hold(host, "coffee", fulfillment="takeaway")
        both = await hold(host, "coffee", "tea")
        tea = next(line["item"]["name"] for line in host.cart if line["item"]["id"] == "tea")
        assert both["say"] == f"Em thêm {tea.strip()} rồi. {PLACE}"

    asyncio.run(run())


def test_a_walk_in_guest_who_named_xu_hears_place_and_pays_with_xu(svc):
    async def run():
        host = host_for(svc)
        held = await hold(host, "coffee", fulfillment="takeaway", method="xu")
        name = host.cart[0]["item"]["name"].strip()
        assert held["say"] == f"Em thêm {name} rồi. {PLACE}"
        await host._tool("kiosk_checkout", {})
        assert host._open_order()["payment_method"] == "xu"

    asyncio.run(run())


def test_a_member_is_still_asked_how_to_pay(svc):
    async def run():
        with_member(svc, MEMBER)
        host = host_for(svc)
        walk_in = await hold(host, "coffee", fulfillment="takeaway")
        assert walk_in["say"].endswith(PLACE)
        await act(host, type="member_phone", value=PHONE)
        again = await host._tool("kiosk_checkout", {"hold": True})
        assert again["say"].endswith(PAY)

    asyncio.run(run())
