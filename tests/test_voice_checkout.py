"""Ordering by voice: drinks wait in the cart until the guest says yes to paying (user decision
2026-11-13); an order placed is locked."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from test_kiosk_runtime import FakeCodex
from test_menu_batch import catalog as catalog
from test_merchant import PNG

from trendcoffee.api import create_app
from trendcoffee.kiosk import InteractionHost, KioskError
from trendcoffee.merchant import MerchantClient


@pytest.mark.parametrize("channel", ["voice", "touch", "http"])
def test_initial_checkout_submits_once_and_shows_qr(catalog, channel):
    posted = []
    remote = {
        "slug": "lychee-peach-test",
        "subtotal": 58000,
        "status": "pending",
        "orderItems": [{"variant": {"slug": "03d9fe8299"}, "quantity": 1}],
        "payment": {
            "qrCode": PNG,
            "amount": 58000,
            "paymentMethod": "bank-transfer",
            "statusCode": "pending",
        },
    }

    def merchant(request):
        if request.method == "POST":
            payload = json.loads(request.content)
            assert payload["type"] == "take-out"
            assert payload["orderItems"][0]["variant"] == "03d9fe8299"
            posted.append(payload)
            remote.update(description=payload["description"], type=payload["type"])
        return httpx.Response(200, json={"result": remote})

    catalog.merchant = MerchantClient(transport=httpx.MockTransport(merchant))
    if channel == "http":
        with TestClient(create_app(service=catalog)) as client:
            token = catalog.new_session()
            headers = {"Authorization": "Bearer " + token}
            payload = {
                "checkout_id": "first-intent",
                "lines": [{"item_id": "03d9fe8299", "quantity": 1, "options": {}}],
                "fulfillment": "takeaway",
            }
            response = client.post("/api/checkout", headers=headers, json=payload)
            assert response.status_code == 200
            order = response.json()
            assert order["payment"]["qr_image"] == PNG
            again = client.post("/api/checkout", headers=headers, json=payload)
            assert again.json()["id"] == order["id"]
            assert len(posted) == 1
        return

    async def run():
        events = []

        async def send(event):
            events.append(event)

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            await tool(
                {
                    "tool": "kiosk_cart",
                    "arguments": {"action": "add", "item_id": "03d9fe8299", "quantity": 1},
                }
            )
            await tool({"tool": "kiosk_fulfillment", "arguments": {"fulfillment": "takeaway"}})

            async def checkout():
                if channel == "voice":
                    return await tool({"tool": "kiosk_checkout", "arguments": {}})
                return await host.command({"type": "checkout", "generation": host.generation})

            order = await checkout()
            assert order["merchant"]["state"] == "created"
            assert order["total_vnd"] == 58000
            assert order["qr_available"]
            assert (await checkout())["id"] == order["id"]
            assert len(posted) == 1
            assert not any(event["type"] == "quote" for event in events)
            displayed = next(event["order"] for event in events if event["type"] == "order")
            assert displayed["payment"]["qr_image"] == PNG
        finally:
            await host.close()

    asyncio.run(run())


def test_one_checkout_call_adds_the_requested_drinks_and_places_them(catalog):
    """One tool call instead of kiosk_cart + kiosk_checkout: one model round trip less.

    Measured 2026-11-04: each extra sequential call costs the voice turn about 1.8 s.
    """
    posted = []

    def merchant(request):
        payload = json.loads(request.content) if request.method == "POST" else None
        if payload:
            posted.append(payload)
        lines = (payload or posted[-1])["orderItems"]
        total = sum(58000 * line["quantity"] for line in lines)
        return httpx.Response(
            200,
            json={
                "result": {
                    "slug": "one-call",
                    "subtotal": total,
                    "status": "pending",
                    "description": (payload or posted[-1])["description"],
                    "type": (payload or posted[-1])["type"],
                    "orderItems": [
                        {"variant": {"slug": line["variant"]}, "quantity": line["quantity"]}
                        for line in lines
                    ],
                    "payment": {
                        "qrCode": PNG,
                        "amount": total,
                        "paymentMethod": "bank-transfer",
                        "statusCode": "pending",
                    },
                }
            },
        )

    catalog.merchant = MerchantClient(transport=httpx.MockTransport(merchant))

    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            order = await tool(
                {
                    "tool": "kiosk_checkout",
                    "arguments": {
                        "lines": [{"item_id": "03d9fe8299", "quantity": 2}],
                        "fulfillment": "takeaway",
                    },
                    "callId": "one",
                }
            )
            assert order["qr_available"] and order["fulfillment"] == "takeaway"
            assert [(line["item_id"], line["quantity"]) for line in order["lines"]] == [
                ("03d9fe8299", 2)
            ], "the returned order lets Codex verify the requested drinks"
            assert host.cart == [] and len(posted) == 1
        finally:
            await host.close()

    asyncio.run(run())


PEACH, MILK_COFFEE = "03d9fe8299", "916658e604"


@pytest.mark.parametrize(
    "retry, expected",
    [
        # Live 2026-11-12 10:28: the same drink resent together with a newly named one.
        (
            [{"item_id": PEACH, "quantity": 1}, {"item_id": MILK_COFFEE, "quantity": 1}],
            [(PEACH, 1), (MILK_COFFEE, 1)],
        ),
        ([{"item_id": PEACH, "quantity": 1}], [(PEACH, 1)]),
        (None, [(PEACH, 1)]),  # retried without lines: the cart as shown
    ],
)
def test_a_failed_checkout_keeps_the_drink_shown_and_a_retry_does_not_double_it(
    catalog, retry, expected
):
    """Live 2026-11-12 10:27: checkout with lines but no fulfillment failed after adding the
    drink; Codex resent it with the fulfillment and the order had 2 instead of 1. Rollouts
    2026-11-06..12: 26 of 27 such retries doubled every drink. The drink stays on screen
    while Trend asks "mang đi hay tại quán?"."""

    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            with pytest.raises(KioskError) as failed:
                await tool(
                    {
                        "tool": "kiosk_checkout",
                        "arguments": {"lines": [{"item_id": PEACH, "quantity": 1}]},
                    }
                )
            assert failed.value.code == "fulfillment_required"
            assert [(line["item"]["id"], line["quantity"]) for line in host.cart] == [(PEACH, 1)], (
                "the drink stays in the cart on screen"
            )
            arguments = {"fulfillment": "takeaway", **({"lines": retry} if retry else {})}
            order = await tool({"tool": "kiosk_checkout", "arguments": arguments})
            assert sorted((line["item_id"], line["quantity"]) for line in order["lines"]) == sorted(
                expected
            )
        finally:
            await host.close()

    asyncio.run(run())


def test_a_resend_after_the_cart_changed_gives_the_drink_its_named_quantity(catalog):
    """Until 2026-11-13 a resend after a later cart change was added (peach 2). A line now names
    the drink in full, so the resend after the failed call keeps one peach; more of a drink is
    asked for with its new total."""

    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            with pytest.raises(KioskError):
                await tool(
                    {
                        "tool": "kiosk_checkout",
                        "arguments": {"lines": [{"item_id": PEACH, "quantity": 1}]},
                    }
                )
            await tool(
                {
                    "tool": "kiosk_cart",
                    "arguments": {"action": "add", "item_id": MILK_COFFEE, "quantity": 1},
                }
            )
            order = await tool(
                {
                    "tool": "kiosk_checkout",
                    "arguments": {
                        "lines": [{"item_id": PEACH, "quantity": 1}],
                        "fulfillment": "takeaway",
                    },
                }
            )
            assert sorted((line["item_id"], line["quantity"]) for line in order["lines"]) == [
                (PEACH, 1),
                (MILK_COFFEE, 1),
            ]
        finally:
            await host.close()

    asyncio.run(run())


def test_checkout_lines_follow_the_cart_tool_rules(catalog):
    from jsonschema import Draft202012Validator

    from trendcoffee.kiosk import TOOLS

    schema = next(t for t in TOOLS if t["name"] == "kiosk_checkout")["inputSchema"]
    valid = Draft202012Validator(schema).is_valid
    assert valid(
        {"lines": [{"item_id": "x", "quantity": 1, "note": "ít đá"}], "fulfillment": "takeaway"}
    )
    assert not valid({"lines": []}), "empty lines are not an order"
    assert not valid({"lines": [{"item_id": "x", "quantity": 0}]})
    assert not valid({"lines": [{"item_id": "x", "quantity": 1, "price": 1}]})


def test_the_prompt_asks_before_paying_and_locks_a_placed_order():
    """User decision 2026-11-13: after every add or change (drinks, quantity, note, how it is
    served) Trend asks whether the guest wants to pay, and orders only on a yes; a placed order is
    locked, and a change to it gets "đơn này đã chốt" and the pay question. Replaces the
    2026-11-06 rule that the first order request authorised checkout without asking."""
    from trendcoffee.codex_voice import INSTRUCTIONS

    flat = " ".join(INSTRUCTIONS.split())
    assert "ASK BEFORE PAYING" in flat
    # 2026-11-27: the pay question names both ways, so a guest who knows neither can choose.
    assert (
        "Bạn thanh toán luôn bằng VietQR qua app ngân hàng hay bằng Xu trong app Trend ạ?" in flat
    )
    assert "never place an order without the guest's yes" in flat.lower()
    assert "PLACED ORDERS ARE LOCKED" in flat
    assert "Dạ, đơn này đã chốt rồi ạ. Bạn có muốn thanh toán đơn này trước không ạ?" in flat
    assert "never ask for confirmation" not in flat.lower()
    assert "Never checkout an older cart instead of adding the customer's newly named" in flat


def test_the_prompt_gives_each_drink_in_full_and_has_one_lookup_rule():
    """2026-11-13 (output/instructions-ab-2026-11-13): to change one latte to two, Codex resent the
    lines with hold=true in 6 of 6 runs with the old prompt; they were added (latte 3). The kiosk
    now replaces a drink already waiting in the cart, so the prompt asks for the new total. The
    old prompt also said both "add a clearly named item directly" and "resolve EACH drink with
    kiosk_menu"."""
    from trendcoffee.codex_voice import INSTRUCTIONS

    flat = " ".join(INSTRUCTIONS.split())
    assert "give the new total quantity" in flat
    assert "never clear the cart to change a quantity" in flat.lower()
    assert "resolve EACH independently with kiosk_menu" not in flat
    assert "clearly named drink in the snapshot: use its ID directly" in flat
    # 1340 since 2026-11-14: +37 words so best sellers and new items come from the menu marks.
    # +150 words for the menu knowledge rules (ingredients, staff-like suggestions, alcohol,
    # allergy), 2026-11-19; other uncommitted rules had already reached 1,350. +32 words (13:26
    # live): suggest by item name when ingredients are unlisted, never kiosk_knowledge for menu.
    # 1594 on 2026-11-24 (user: raise the cap): a named item orders it, ingredients only when
    # asked (output/bare-name-order-2026-11-24). 1663 on 2026-11-25: the FACE-ID consent rule.
    assert len(INSTRUCTIONS.split()) < 1700, len(INSTRUCTIONS.split())


def test_the_prompt_swaps_a_drink_by_removing_the_old_one():
    """2026-11-13 15:09 (live, Katana): "đổi bánh tiramisu, bánh lạnh nè" got a hold with only the
    bánh lạnh, the tiramisu stayed in the cart (a line replaces only the drink it names) and Trend
    said "em đã đổi sang bánh lạnh"; the guest had to ask to drop the tiramisu."""
    from trendcoffee.codex_voice import INSTRUCTIONS

    flat = " ".join(INSTRUCTIONS.split())
    assert "SWAPPING a drink" in flat
    assert "call kiosk_cart action=remove for the old drink" in flat
    assert "a line never removes another drink" in flat.lower()
    assert "check the returned cart" in flat.lower()
    assert len(INSTRUCTIONS.split()) < 1700, len(INSTRUCTIONS.split())


def test_the_checkout_tool_says_it_replaces_a_waiting_drink_and_waits_for_a_yes():
    from trendcoffee.kiosk import TOOLS

    checkout = next(tool for tool in TOOLS if tool["name"] == "kiosk_checkout")
    assert "No approval or second customer turn is needed" not in checkout["description"]
    assert "replaces that drink's line" in checkout["description"]
    assert "only after the guest said yes to paying" in checkout["description"]


def test_the_cart_tool_says_set_and_remove_take_an_item_id():
    from trendcoffee.kiosk import TOOLS

    cart = next(tool for tool in TOOLS if tool["name"] == "kiosk_cart")
    assert "set/remove take the item_id" in cart["description"]


def test_qr_sentence_names_the_card():
    """User decision 2026-11-06: exact sentence, with the order's real pickup card."""
    from trendcoffee.session_notices import qr_sentence

    assert qr_sentence(7) == ("Bạn quét QR trên màn hình để thanh toán nhé, thẻ của bạn là số 7.")
    assert qr_sentence(None) == "Bạn quét QR trên màn hình để thanh toán nhé."


def test_checkout_and_payment_results_carry_the_exact_qr_reply(catalog):
    from trendcoffee.claim_guard import UNVERIFIED_PAID_NOTE
    from trendcoffee.session_notices import qr_sentence

    remote = {
        "slug": "card-test",
        "subtotal": 58000,
        "status": "pending",
        "orderItems": [{"variant": {"slug": "03d9fe8299"}, "quantity": 1}],
        "payment": {
            "qrCode": PNG,
            "amount": 58000,
            "paymentMethod": "bank-transfer",
            "statusCode": "pending",
        },
    }

    def merchant(request):
        if request.method == "POST":
            payload = json.loads(request.content)
            remote.update(description=payload["description"], type=payload["type"])
        return httpx.Response(200, json={"result": remote})

    catalog.merchant = MerchantClient(transport=httpx.MockTransport(merchant))

    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            await tool(
                {
                    "tool": "kiosk_cart",
                    "arguments": {"action": "add", "item_id": "03d9fe8299", "quantity": 1},
                }
            )
            order = await tool({"tool": "kiosk_checkout", "arguments": {"fulfillment": "takeaway"}})
            assert order["qr_available"] and order["vibrating_card"] == 1
            assert order["qr_reply"] == qr_sentence(1)
            again = await tool({"tool": "kiosk_checkout", "arguments": {}})
            assert again["qr_reply"] == qr_sentence(1)
            payment = await tool({"tool": "kiosk_payment", "arguments": {}})
            assert payment["qr_available"] and payment["qr_reply"] == qr_sentence(1)
        finally:
            await host.close()

    asyncio.run(run())
    assert "qr_reply" in UNVERIFIED_PAID_NOTE


def test_a_new_guest_is_always_asked_how_it_is_served_and_for_a_note():
    """User request 2026-11-12: every new guest (one conversation) is asked, before the first
    order is placed, whether it is tại quán or mang đi and whether the drinks have a note."""
    from trendcoffee.codex_voice import INSTRUCTIONS

    flat = " ".join(INSTRUCTIONS.split())
    assert "FIRST ORDER OF A NEW GUEST" in flat
    assert "Bạn dùng tại quán hay mang đi, và có ghi chú gì cho món không ạ?" in flat
    assert "Do not place the order until the guest answers yes to paying" in flat
    assert "Skip a part the guest already gave" in flat
    assert "never ask the note question again in this conversation" in flat.lower()
    assert "call kiosk_checkout with the requested lines and hold=true" in flat
    assert "kiosk_menu(item_ids=[...]) so they stay on screen" not in flat, "the cart shows them"


@pytest.mark.parametrize("fulfillment", [None, "takeaway"])
def test_held_drinks_show_in_the_cart_and_the_answer_orders_them_once_with_notes(
    catalog, fulfillment
):
    """2026-11-12 13:05: while Trend asked "tại quán hay mang đi, ghi chú…" the dock said the
    cart was empty. hold=true puts the drinks in the cart without ordering, even when the
    fulfillment is already known; the answer then resends them with notes and orders once."""

    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            held = await tool(
                {
                    "tool": "kiosk_checkout",
                    "arguments": {
                        "lines": [
                            {"item_id": PEACH, "quantity": 2},
                            {"item_id": MILK_COFFEE, "quantity": 1},
                        ],
                        "hold": True,
                        **({"fulfillment": fulfillment} if fulfillment else {}),
                    },
                }
            )
            assert held["held"] is True and not host.submitted, "nothing is ordered yet"
            assert sorted((line["item"]["id"], line["quantity"]) for line in host.cart) == sorted(
                [(PEACH, 2), (MILK_COFFEE, 1)]
            ), "the drinks are in the cart on screen"
            order = await tool(
                {
                    "tool": "kiosk_checkout",
                    "arguments": {
                        "lines": [
                            {"item_id": PEACH, "quantity": 2, "note": "ít đường"},
                            {"item_id": MILK_COFFEE, "quantity": 1},
                        ],
                        "fulfillment": "takeaway",
                    },
                }
            )
            assert sorted(
                (line["item_id"], line["quantity"], line["note"]) for line in order["lines"]
            ) == sorted([(PEACH, 2, "ít đường"), (MILK_COFFEE, 1, "")])
        finally:
            await host.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    ("edit", "answer", "ordered"),
    [
        # 2026-11-13 (output/instructions-ab-2026-11-13, 5 of 6 runs): a set after the hold, then
        # the answer resent every drink and the order had each drink twice.
        (
            {"action": "set", "item_id": PEACH, "quantity": 3},
            [
                {"item_id": PEACH, "quantity": 3, "note": "ít đường"},
                {"item_id": MILK_COFFEE, "quantity": 1},
            ],
            [(PEACH, 3, "ít đường"), (MILK_COFFEE, 1, "")],
        ),
        # the answer names only the drink that got a note: the other held drink stays as it is
        (
            None,
            [{"item_id": PEACH, "quantity": 2, "note": "ít đá"}],
            [(PEACH, 2, "ít đá"), (MILK_COFFEE, 1, "")],
        ),
        # a drink removed before the answer is not brought back
        (
            {"action": "remove", "item_id": MILK_COFFEE},
            [{"item_id": PEACH, "quantity": 2}],
            [(PEACH, 2, "")],
        ),
    ],
)
def test_the_answer_to_a_held_first_order_replaces_each_drink_it_names(
    catalog, edit, answer, ordered
):
    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            held = [{"item_id": PEACH, "quantity": 2}, {"item_id": MILK_COFFEE, "quantity": 1}]
            await tool({"tool": "kiosk_checkout", "arguments": {"lines": held, "hold": True}})
            if edit:
                await tool({"tool": "kiosk_cart", "arguments": edit})
            order = await tool(
                {
                    "tool": "kiosk_checkout",
                    "arguments": {"lines": answer, "fulfillment": "takeaway"},
                }
            )
            assert sorted(
                (line["item_id"], line["quantity"], line["note"]) for line in order["lines"]
            ) == sorted(ordered)
            later = await tool(
                {
                    "tool": "kiosk_checkout",
                    "arguments": {"lines": [{"item_id": PEACH, "quantity": 1}]},
                }
            )
            assert [(line["item_id"], line["quantity"]) for line in later["lines"]] == [
                (PEACH, 1)
            ], "a later order adds to an empty cart as before"
        finally:
            await host.close()

    asyncio.run(run())


def test_a_second_hold_with_a_new_total_replaces_the_drink_and_a_touch_line_is_kept(catalog):
    """With the old prompt Codex resent hold=true with the new total to change a quantity
    (2026-11-13, 6 of 6 runs): the kiosk added it (latte 3). A drink waiting in the cart is now
    replaced by the line that names it; other drinks, also ones added by touch, stay."""

    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            first = [{"item_id": PEACH, "quantity": 1}]
            await tool({"tool": "kiosk_checkout", "arguments": {"lines": first, "hold": True}})
            # as the touch screen adds it (InteractionHost.command "add"), between the two holds
            await host._tool("kiosk_cart", {"action": "add", "item_id": MILK_COFFEE, "quantity": 1})
            again = [{"item_id": PEACH, "quantity": 2, "note": "ít đá"}]
            await tool({"tool": "kiosk_checkout", "arguments": {"lines": again, "hold": True}})
            assert sorted(
                (line["item"]["id"], line["quantity"], line["note"]) for line in host.cart
            ) == sorted([(PEACH, 2, "ít đá"), (MILK_COFFEE, 1, "")])
            assert not host.submitted
        finally:
            await host.close()

    asyncio.run(run())


def test_a_drink_name_stands_for_its_id_when_exactly_one_item_has_it(catalog):
    """2026-11-13 (output/instructions-ab-2026-11-13, run 3): Codex passed "Latte" and "Trà vải
    đào" as item_id; every call failed with item_not_found and it never saw the error. A name
    that matches exactly one menu item (case, accents and a trailing dot ignored) is that item."""
    menu = {item["id"]: item for item in catalog.menu()}
    peach_name = menu[PEACH]["name"]

    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            held = await tool(
                {
                    "tool": "kiosk_checkout",
                    "arguments": {
                        "hold": True,
                        "lines": [
                            {"item_id": peach_name.upper(), "quantity": 2},
                            {"item_id": "ca phe sua", "quantity": 1},
                        ],
                    },
                }
            )
            assert held["held"] is True
            assert sorted((line["item"]["id"], line["quantity"]) for line in host.cart) == sorted(
                [(PEACH, 2), (MILK_COFFEE, 1)]
            )
            await tool(
                {
                    "tool": "kiosk_cart",
                    "arguments": {"action": "set", "item_id": peach_name, "quantity": 3},
                }
            )
            assert [line["quantity"] for line in host.cart if line["item"]["id"] == PEACH] == [3]
            with pytest.raises(KioskError, match="item_not_found"):
                await tool(
                    {
                        "tool": "kiosk_checkout",
                        "arguments": {
                            "hold": True,
                            "lines": [{"item_id": "a drink nobody sells", "quantity": 1}],
                        },
                    }
                )
        finally:
            await host.close()

    asyncio.run(run())


def test_a_name_shared_by_two_items_is_not_guessed(catalog):
    first, second = catalog.menu()[:2]
    twin = {**second, "name": first["name"]}

    async def run():
        async def send(event):
            pass

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        original = catalog.menu
        catalog.menu = lambda *a, **k: [first, twin]
        try:
            with pytest.raises(KioskError, match="ambiguous_item_name"):
                await tool(
                    {
                        "tool": "kiosk_cart",
                        "arguments": {"action": "add", "item_id": first["name"], "quantity": 1},
                    }
                )
        finally:
            catalog.menu = original
            await host.close()

    asyncio.run(run())


def test_hold_is_part_of_the_checkout_tool():
    from jsonschema import Draft202012Validator

    from trendcoffee.kiosk import TOOLS

    schema = next(t for t in TOOLS if t["name"] == "kiosk_checkout")["inputSchema"]
    assert Draft202012Validator(schema).is_valid(
        {"lines": [{"item_id": "x", "quantity": 1}], "hold": True}
    )
