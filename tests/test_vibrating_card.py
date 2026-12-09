"""Every new order gets a pickup card 1-10, rotating (user decisions 2026-11-06; 16 cards until
the user cut them to 10 on 2026-11-16).

Staff make the card vibrate by hand; the kiosk only records which card goes with which
order. Fixtures only: no merchant, payment or printer.
"""

import json

from trendcoffee.service import Service

LINE = {"item_id": "coffee", "quantity": 1, "options": {"ice": "ít"}, "note": ""}


def order(svc, checkout_id="1", fulfillment="takeaway", table=None, token=None):
    token = token or svc.new_session()
    return svc.checkout(token, [LINE], fulfillment, table, checkout_id=checkout_id)


def test_cards_rotate_one_to_ten_across_takeaway_and_dine_in(svc):
    cards = [
        order(svc, fulfillment="at_table" if i % 2 else "takeaway", table="05")["vibrating_card"]
        for i in range(11)
    ]
    assert cards == [*range(1, 11), 1]


def test_a_retried_checkout_keeps_its_card(svc):
    token = svc.new_session()
    first = order(svc, token=token)
    again = order(svc, token=token)
    assert again["id"] == first["id"]
    assert again["vibrating_card"] == first["vibrating_card"] == 1


def test_the_rotation_survives_a_restart(svc):
    for _ in range(3):
        order(svc)
    restarted = Service(svc.store.path)
    assert order(restarted)["vibrating_card"] == 4


def test_two_services_on_one_database_hand_out_distinct_cards(svc):
    other = Service(svc.store.path)  # the API and the MCP server share one database
    cards = [order(svc if i % 2 else other)["vibrating_card"] for i in range(4)]
    assert cards == [1, 2, 3, 4]


def test_orders_before_cards_do_not_break_the_rotation(svc):
    first = order(svc)
    with svc.store.connect(write=True) as db:
        db.execute(
            "INSERT INTO orders VALUES (?,?,?,?)",
            ("legacy", None, None, json.dumps({"id": "legacy", "status": "pending_acceptance"})),
        )
    assert first["vibrating_card"] == 1
    assert order(svc)["vibrating_card"] == 2


def test_payment_reports_the_card(svc):
    token = svc.new_session()
    placed = order(svc, token=token)
    assert svc.payment(token, placed["id"])["vibrating_card"] == placed["vibrating_card"]


NOTICE = "Khi thẻ rung, mời bạn đến quầy nhận món. Cảm ơn bạn!"


# 2026-11-06 21:50: the merchant prints the description as ONE run-on paragraph (newlines
# dropped, every word capitalised): "AI ORDER THẺ RUNG SỐ 3 · Mang Đi Khi Thẻ Rung ... Kiosk
# 556aef...". It must read well that way: what matters first, short sentences, the technical
# tag last.
def test_dine_in_description_reads_as_one_short_paragraph():
    from trendcoffee.merchant import order_description

    carded = {
        "id": "abc",
        "vibrating_card": 7,
        "fulfillment": "at_table",
        "table_label": "05",
        "order_note": "ít đá",
    }
    assert order_description(carded) == (
        f"THẺ SỐ 7 - Bàn 05. {NOTICE} Ghi chú của khách: ít đá. (AI ORDER)"
    )


def test_takeaway_description_says_mang_di():
    from trendcoffee.merchant import order_description

    carded = {"id": "abc", "vibrating_card": 12, "fulfillment": "takeaway", "table_label": None}
    assert order_description(carded) == f"THẺ SỐ 12 - Mang đi. {NOTICE} (AI ORDER)"


def test_dine_in_without_table_label_names_only_the_card():
    from trendcoffee.merchant import order_description

    carded = {"id": "abc", "vibrating_card": 3, "fulfillment": "at_table", "table_label": None}
    assert order_description(carded) == f"THẺ SỐ 3. {NOTICE} (AI ORDER)"


def test_the_description_has_no_line_breaks():
    from trendcoffee.merchant import order_description

    carded = {"id": "abc", "vibrating_card": 3, "fulfillment": "takeaway", "order_note": "a\nb"}
    assert "\n" not in order_description(carded).replace("a\nb", "")


def test_orders_without_a_card_keep_todays_description():
    from trendcoffee.merchant import order_description

    old = {"id": "abc", "fulfillment": "at_table", "table_label": "05"}
    assert order_description(old) == (
        "AI ORDER\nQuý khách vui lòng đợi khoảng 15 phút và nhận món tại quầy thanh toán. "
        "Cảm ơn quý khách!\nKiosk abc"
    )
    assert order_description(old, legacy=True) == "Kiosk abc"


def test_validate_accepts_a_carded_guest_order_echo(svc):
    from test_merchant import connect, remote_order
    from test_service import line

    from trendcoffee.merchant import MerchantClient, order_description

    body = {}

    def handler(request):
        if request.method == "POST":
            body.update(json.loads(request.content))
        remote = remote_order(description=body.get("description"), type=body.get("type"))
        remote.pop("branch")
        return __import__("httpx").Response(200, json={"result": remote})

    connect(svc, handler)
    placed = svc.checkout(svc.new_session(), [line(quantity=2)], "takeaway", checkout_id="c1")
    assert body["description"] == order_description(placed)
    assert body["description"].startswith("THẺ SỐ 1 - Mang đi. ")
    echo = remote_order(description=body["description"], type="take-out")
    echo.pop("branch")
    MerchantClient.validate(svc.merchant, echo, placed)  # does not raise


# User decision 2026-11-06 (later the same day): the number advances only past a PAID order.
# An unpaid order gives its number back once its QR has expired; a live QR keeps it.
NOW = 1_800_000_000.0


def merchant_order(card, paid=False, expires_in=-60, created_ago=1000, qr=True):
    order = {
        "id": f"o{card}-{paid}-{expires_in}",
        "vibrating_card": card,
        "payment_status": "paid" if paid else "unverified",
        "merchant": {"state": "created"},
        "created_at": __import__("datetime")
        .datetime.fromtimestamp(NOW - created_ago, __import__("datetime").UTC)
        .isoformat()
        .replace("+00:00", "Z"),
    }
    if qr:
        order["payment"] = {"status": "paid" if paid else "pending", "expires_at": NOW + expires_in}
    return order


def next_card_after(svc, *orders):
    from trendcoffee.service import _next_card

    with svc.store.connect(write=True) as db:
        for order in orders:
            db.execute(
                "INSERT INTO orders VALUES (?,?,?,?)", (order["id"], None, None, json.dumps(order))
            )
        return _next_card(db)


def test_the_afternoon_of_2026_11_06_gives_unpaid_numbers_back(svc):
    """As that afternoon, on 10 cards: paid 3, 4 and 8; every other order's QR expired unpaid ->
    the next order gets 9."""
    paid = {3, 4, 8}
    orders = [merchant_order(card, paid=card in paid) for card in range(1, 11)]
    assert next_card_after(svc, *orders) == 9


def test_a_paid_order_moves_the_number_on(svc):
    assert next_card_after(svc, merchant_order(7, paid=True)) == 8


def test_a_skipped_order_gives_its_number_to_the_next_guest(svc):
    assert next_card_after(svc, merchant_order(6, paid=True), merchant_order(7)) == 7


def test_a_live_unpaid_qr_does_not_move_the_number_on(svc):
    """User 2026-11-06 20:45: while a QR is still valid and unpaid, keep the current number."""
    live = merchant_order(7, expires_in=300)
    assert next_card_after(svc, merchant_order(6, paid=True), live) == 7


def test_an_order_still_waiting_for_its_qr_does_not_move_the_number_on(svc):
    creating = merchant_order(7, created_ago=20, qr=False)
    assert next_card_after(svc, merchant_order(6, paid=True), creating) == 7


def test_the_evening_of_2026_11_06_keeps_the_live_card(svc):
    """As that evening, on 10 cards: paid 7; then 8 and 9 were given while 8's QR was still live
    -> the next is 8."""
    orders = [
        merchant_order(7, paid=True),
        merchant_order(8, expires_in=500),
        merchant_order(9, expires_in=700),
    ]
    assert next_card_after(svc, *orders) == 8


def test_after_card_ten_comes_one(svc):
    assert next_card_after(svc, merchant_order(10, paid=True)) == 1


def test_a_card_from_the_sixteen_card_days_still_leads_to_a_card_from_one_to_ten(svc):
    """Orders paid before 2026-11-16 can carry cards 11-16; the next card stays within 1-10."""
    assert next_card_after(svc, merchant_order(14, paid=True)) == 5
    assert next_card_after(svc, merchant_order(16, paid=True)) in range(1, 11)


def test_orders_already_on_the_merchant_keep_validating_in_every_earlier_wording(svc):
    """Earlier descriptions stay valid: no card; "THẺ RUNG SỐ N"; "AI ORDER / THẺ SỐ N" with
    line breaks (all created today before the paragraph form)."""
    import pytest
    from test_merchant import connect, remote_order
    from test_service import line

    from trendcoffee.merchant import MerchantClient

    connect(svc, lambda request: __import__("httpx").Response(200, json={"result": remote_order()}))
    placed = svc.checkout(svc.new_session(), [line(quantity=2)], "takeaway", checkout_id="old")
    n, key = placed["vibrating_card"], f"Kiosk {placed['id']}"
    earlier = [
        f"AI ORDER\nTHẺ RUNG SỐ {n} · Mang đi\nKhi thẻ rung, mời quý khách đến quầy nhận món. "
        f"Cảm ơn quý khách!\n{key}",
        f"AI ORDER\nTHẺ SỐ {n} · Mang đi\nKhi thẻ rung, mời quý khách đến quầy nhận món. "
        f"Cảm ơn quý khách!\n{key}",
        # The paragraph form with the kiosk order id, until 2026-12-02 (the bill printed it).
        f"THẺ SỐ {n} - Mang đi. {NOTICE} (AI ORDER - {key})",
    ]
    for description in earlier:
        echo = remote_order(description=description, type="take-out")
        echo.pop("branch")
        MerchantClient.validate(svc.merchant, echo, placed)  # does not raise
        echo["description"] = description + " altered"
        with pytest.raises(Exception, match="merchant_order_mismatch"):
            MerchantClient.validate(svc.merchant, echo, placed)
