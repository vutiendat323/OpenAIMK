import json
import logging
import time
from datetime import date, datetime
from urllib.parse import parse_qs

import httpx
import pytest
from test_merchant_staff import PASSWORD, PHONE, SLUG, jwt
from test_service import line
from test_service_loyalty import MEMBER, MENU, connect, stored
from test_service_vouchers import (
    HIDDEN,
    TYPED,
    V10,
    VoucherShop,
    hidden_offer,
    metro,
    with_hidden,
)

from trendcoffee import receipt_gift as g
from trendcoffee.merchant import BRANCH, GIFT_MENU_TIMEOUT, MerchantClient, StaffLogin

CUP = {"variant": "e4a512239f", "name": "Ly TrendAI"}
KEY = {"variant": "54257c6745", "name": "Móc khóa TrendAI"}
BOTH = {"cup": CUP, "keychain": KEY}


def menu_item(product_slug, variant, name, **flags):
    product = {
        "slug": product_slug,
        "name": name,
        "isActive": True,
        "isLimit": False,
        "variants": [{"slug": variant, "price": 0}],
    }
    product.update(flags.pop("product", {}))
    return {
        "slug": "m-" + variant,
        "isLocked": False,
        "currentStock": None,
        "isLimit": None,
        "product": product,
        **flags,
    }


def gift_menu_item(product_slug, variant, name, **flags):
    item = menu_item(product_slug, variant, name, **flags)
    item["product"].setdefault("isGift", True)
    return item


CUP_PRODUCT, KEY_PRODUCT = "2f43d72362", "b28f719e0f"
# What MerchantClient.gift_menu_items reads from Pos.items().
BOTH = {
    CUP_PRODUCT: {**CUP, "available": True},
    KEY_PRODUCT: {**KEY, "available": True},
}


def test_no_gift_switch_leaks_in_from_the_shell():
    """tests/conftest.py clears them for every test; a test sets what it needs afterwards."""
    import os

    from conftest import GIFT_ENV

    assert "TREND_CAMPAIGNS" in GIFT_ENV
    assert not [name for name in GIFT_ENV if name in os.environ]


def test_the_environment_switch_names_are_gone():
    for name in (
        "campaign_on",
        "choose_gift",
        "gift_products",
        "available_gifts",
        "CUP_MIN_VND",
        "KEYCHAIN_MIN_VND",
        "VOUCHER_GIFT",
    ):
        assert not hasattr(g, name), name
    assert not hasattr(MerchantClient, "gift_items")


class Pos:
    """A merchant fake for GET /menu/specific: the kiosk's staff sign-in, then the menu answer."""

    def __init__(self, menu=None, *, login_status=200, menu_status=200, menu_error=None):
        self.menu = menu if menu is not None else self.paged()
        self.login_status, self.menu_status, self.menu_error = login_status, menu_status, menu_error
        self.requests = []  # (path, query) of each menu read
        self.timeouts = []  # the timeout httpx carried to the transport for each menu read

    @staticmethod
    def items():
        return [
            gift_menu_item(CUP_PRODUCT, CUP["variant"], CUP["name"]),
            gift_menu_item(KEY_PRODUCT, KEY["variant"], KEY["name"]),
        ]

    @classmethod
    def paged(cls):
        return {"items": [{"menuItems": cls.items()[:1]}, {"menuItems": cls.items()[1:]}]}

    def __call__(self, request):
        path = request.url.path.removeprefix("/api/latest")
        if path == "/auth/login":
            if self.login_status != 200:
                return httpx.Response(self.login_status, json={"message": "Invalid credentials"})
            return httpx.Response(
                200, json={"result": {"accessToken": jwt(int(time.time()) + 3600)}}
            )
        if path == "/auth/profile":
            return httpx.Response(200, json={"result": {"slug": SLUG}})
        if path == "/menu/specific":
            self.requests.append(parse_qs(request.url.query.decode()))
            self.timeouts.append(request.extensions["timeout"])
            if self.menu_error is not None:
                raise self.menu_error
            if self.menu_status != 200:
                return httpx.Response(self.menu_status, json={"message": "down"})
            return httpx.Response(200, json={"result": self.menu})
        return httpx.Response(404, json={"message": "unexpected " + path})


def client(pos, staff=True):
    login = StaffLogin(PHONE, PASSWORD) if staff else None
    return MerchantClient(transport=httpx.MockTransport(pos), staff=login)


def test_gift_menu_items_reads_todays_staff_menu_on_the_branch():
    pos = Pos()
    assert client(pos).gift_menu_items() == BOTH
    today = datetime.now(g.SHOP_TZ).date().isoformat()
    assert pos.requests == [{"branch": [BRANCH], "date": [today]}]


def test_the_staff_menu_read_reaches_the_http_layer_with_the_3_second_timeout():
    """httpx applies this per phase (connect, read, write, pool), not as a total."""
    pos = Pos()
    client(pos).gift_menu_items()
    assert GIFT_MENU_TIMEOUT == 3
    assert pos.timeouts == [{"connect": 3, "read": 3, "write": 3, "pool": 3}]


# Task 3: the POS payload carries the gift (create, order_description, validate).
SENTENCE = "Quà Trend AI 1 voucher 15% cho đơn."
VOUCHER = {"kind": "voucher", "variant": None, "name": "Voucher 15%"}
CUP_GIFT = {"kind": "cup", "variant": "e4a512239f", "name": "Ly TrendAI"}


def gift_order(gift=None, **changes):
    placed = {
        "id": "abc",
        "vibrating_card": 5,
        "fulfillment": "takeaway",
        "table_label": None,
        "total_vnd": 60000,
        "lines": [{"item_id": "coffee", "quantity": 2, "options": {}, "note": ""}],
        "merchant": {"order_slug": "merchant123"},
        **changes,
    }
    if gift is not None:
        placed["gift"] = gift
    return placed


def test_a_voucher_gift_adds_the_sentence_before_the_ai_order_tag():
    from trendcoffee.merchant import order_description

    placed = gift_order(VOUCHER, order_note="ít đá")
    notice = "Khi thẻ rung, mời bạn đến quầy nhận món. Cảm ơn bạn!"
    assert order_description(placed) == (
        f"THẺ SỐ 5 - Mang đi. {notice} Ghi chú của khách: ít đá. {SENTENCE} (AI ORDER)"
    )
    assert order_description(placed, kiosk_id=True).endswith(f" {SENTENCE} (AI ORDER - Kiosk abc)")


def test_a_voucher_gift_without_a_card_ends_the_description_on_its_own_line():
    from trendcoffee.merchant import order_description

    placed = gift_order(VOUCHER, vibrating_card=None, order_note="ít đá")
    assert order_description(placed).endswith("\n" + SENTENCE)
    assert order_description(placed, legacy=True) == "Kiosk abc\nít đá\n" + SENTENCE
    carded = gift_order(VOUCHER)
    for form in ({"old_wording": True}, {"line_breaks": True}):
        text = order_description(carded, **form)
        assert text.endswith("Kiosk abc\n" + SENTENCE)
        assert text.count(SENTENCE) == 1


def test_no_gift_leaves_every_description_form_unchanged():
    from trendcoffee.merchant import order_description

    carded = gift_order(None, order_note="ít đá")
    plain = {k: v for k, v in carded.items() if k != "gift"}
    assert "gift" not in plain
    for kwargs in ({}, {"legacy": True}, {"old_wording": True}, {"line_breaks": True}):
        assert SENTENCE not in order_description(plain, **kwargs)
    notice = "Khi thẻ rung, mời bạn đến quầy nhận món. Cảm ơn bạn!"
    assert (
        order_description(plain)
        == f"THẺ SỐ 5 - Mang đi. {notice} Ghi chú của khách: ít đá. (AI ORDER)"
    )
    assert order_description(plain, legacy=True) == "Kiosk abc\nít đá"
    # A cup or keychain gift, or a missing gift, adds no sentence either.
    for gift in (CUP_GIFT, {}):
        assert order_description({**plain, "gift": gift}) == order_description(plain)


def posted(order, catalog=None):
    """The body `create` posts for `order`, with no table lookup (takeaway)."""
    import json

    body = {}

    def handler(request):
        body.update(json.loads(request.content))
        return httpx.Response(200, json={"result": {"slug": "merchant123"}})

    MerchantClient(transport=httpx.MockTransport(handler)).create(
        order, catalog or {"coffee": {"variant_name": None}}
    )
    return body


def test_create_sends_a_cup_as_its_own_zero_line():
    placed = gift_order(CUP_GIFT)
    items = posted(placed)["orderItems"]
    assert items == [
        {"quantity": 2, "variant": "coffee", "promotion": None, "note": ""},
        {"quantity": 1, "variant": "e4a512239f", "promotion": None, "note": ""},
    ]
    # The gift is no catalog item and no order line.
    assert [line["item_id"] for line in placed["lines"]] == ["coffee"]
    assert SENTENCE not in posted(placed)["description"]


def test_create_sends_no_extra_line_for_a_voucher_gift():
    body = posted(gift_order(VOUCHER))
    assert body["orderItems"] == [
        {"quantity": 2, "variant": "coffee", "promotion": None, "note": ""}
    ]
    assert body["description"].endswith(f" {SENTENCE} (AI ORDER)")
    assert posted(gift_order(None))["orderItems"] == body["orderItems"]


def echo(order, items, **changes):
    from test_merchant import remote_order

    remote = remote_order(orderItems=items, **changes)
    remote.pop("branch")  # guest order answers omit it: the description binds the echo
    return remote


COFFEE = {"variant": {"slug": "coffee"}, "quantity": 2}


def test_validate_accepts_the_order_with_or_without_the_gift_line():
    from trendcoffee.merchant import order_description

    placed = gift_order(CUP_GIFT)
    description = order_description(placed)
    gift_line = {"variant": {"slug": "e4a512239f"}, "quantity": 1}
    merchant = MerchantClient()
    for items in ([COFFEE, gift_line], [COFFEE], [gift_line, COFFEE]):
        merchant.validate(echo(placed, items, description=description, type="take-out"), placed)
    # A voucher gift round trip, in every form the POS may echo.
    voucher = gift_order(VOUCHER)
    for form in (
        {},
        {"legacy": True},
        {"old_wording": True},
        {"line_breaks": True},
        {"kiosk_id": True},
    ):
        text = order_description(voucher, **form)
        merchant.validate(echo(voucher, [COFFEE], description=text, type="take-out"), voucher)
    # An order with no gift key still validates as before.
    plain = gift_order(None)
    merchant.validate(
        echo(plain, [COFFEE], description=order_description(plain), type="take-out"), plain
    )


def test_validate_refuses_another_extra_item_or_a_second_gift():
    import pytest

    from trendcoffee.merchant import MerchantError, order_description

    placed = gift_order(CUP_GIFT)
    description = order_description(placed)
    other = {"variant": {"slug": "54257c6745"}, "quantity": 1}
    cup = {"variant": {"slug": "e4a512239f"}, "quantity": 1}
    cup2 = {"variant": {"slug": "e4a512239f"}, "quantity": 2}
    merchant = MerchantClient()
    for items in ([COFFEE, other], [COFFEE, cup2], [COFFEE, cup, cup], [COFFEE, cup, other], [cup]):
        remote = echo(placed, items, description=description, type="take-out")
        with pytest.raises(MerchantError, match="merchant_order_mismatch"):
            merchant.validate(remote, placed)
    # A voucher gift (no variant) never excuses an extra item.
    voucher = gift_order(VOUCHER)
    remote = echo(voucher, [COFFEE, cup], description=order_description(voucher), type="take-out")
    with pytest.raises(MerchantError, match="merchant_order_mismatch"):
        merchant.validate(remote, voucher)


# The Service chooses, saves and falls back on the gift (`_send_merchant_steps`), from the one
# running campaign stored in the kiosk database (reward campaigns, Task 4).
GIFT_VARIANTS = {CUP["variant"], KEY["variant"]}
MENU_READ = ("GET", "/menu/specific")


@pytest.fixture
def shop_svc(svc):
    svc.ingest({"menu": {"items": MENU}})
    return svc


def campaign_data(**changes):
    """The seeded campaign: 0 -> voucher 15, 100,000 -> keychain, 200,000 -> cup, fallback 15."""
    from trendcoffee.campaigns import seed_data

    return {**seed_data(date(2026, 1, 1)), **changes}


def run_campaign(svc, monkeypatch, data=None):
    """Turn the owner's switch on and start a stored campaign (its view, tier ids included).
    It is started through a second `Campaigns` on the same database whose gift-item check needs
    no POS, so a test's shop sees no extra menu read and its cache stays empty."""
    from trendcoffee.campaign_store import Campaigns

    monkeypatch.setenv("TREND_CAMPAIGNS", "1")
    created = svc.campaigns.create(data or campaign_data())
    Campaigns(svc.store, gift_items=lambda: dict(BOTH)).act(created["id"], "start")
    return svc.campaigns.get(created["id"])


def tier(view, min_vnd):
    (found,) = [t["id"] for t in view["data"]["tiers"] if t["min_vnd"] == min_vnd]
    return found


def item(view, min_vnd=200_000):
    """The saved gift of an item tier, as the shop's menu offers it."""
    product, gift = (CUP_PRODUCT, CUP) if min_vnd == 200_000 else (KEY_PRODUCT, KEY)
    return {
        "kind": "item",
        "campaign": view["id"],
        "tier": tier(view, min_vnd),
        "product": product,
        "variant": gift["variant"],
        "name": gift["name"],
        "percent": None,
        "fallback_percent": view["data"]["fallback_percent"],
    }


def voucher(view, min_vnd=0, percent=15, fallback=None):
    from trendcoffee.campaigns import voucher_gift

    return voucher_gift(
        view["id"], tier(view, min_vnd), percent, view["data"]["fallback_percent"], fallback
    )


class GiftShop(VoucherShop):
    """The voucher fake plus today's staff menu with both gift items. A gift variant costs 0 at
    POST /orders; `refuse_gift` refuses an order carrying one (400 "Product not found"),
    `refuse_all` every create, and `create_error` (an HTTP status or an exception) answers
    every create with it. `tables` is the status GET /tables answers with (a 4xx is a refusal
    of the table read, not of the order)."""

    def __init__(
        self,
        *,
        menu=None,
        menu_status=200,
        refuse_gift=False,
        refuse_all=False,
        create_error=None,
        tables=200,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.tables = tables
        self.menu = Pos.items() if menu is None else menu
        self.menu_status = menu_status
        self.refuse_gift, self.refuse_all, self.create_error = refuse_gift, refuse_all, create_error

    def __call__(self, request):
        path = request.url.path.removeprefix("/api/latest")
        if path == "/menu/specific":
            self.calls.append((request.method, path, None))
            if self.menu_status != 200:
                return httpx.Response(self.menu_status, json={"message": "down"})
            return self.answer({"items": [{"menuItems": self.menu}]})
        if path == "/tables":
            self.calls.append((request.method, path, None))
            if self.tables != 200:
                return httpx.Response(self.tables, json={"message": "Branch not found"})
            return self.answer([{"name": "3", "slug": "table-three", "status": "available"}])
        if request.method == "POST" and path in ("/orders", "/orders/public"):
            body = json.loads(request.content)
            self.calls.append((request.method, path, body))
            variants = {x["variant"] for x in body["orderItems"]}
            if isinstance(self.create_error, int):
                return httpx.Response(self.create_error, json={"message": "Service unavailable"})
            if self.create_error is not None:
                raise self.create_error
            if self.refuse_all or (self.refuse_gift and variants & GIFT_VARIANTS):
                return httpx.Response(400, json={"message": "Product not found"})
            self.applied = body.get("voucher")
            self.items = [
                {"variant": {"slug": x["variant"]}, "quantity": x["quantity"]}
                for x in body["orderItems"]
            ]
            prices = {item["id"]: item["price_vnd"] for item in MENU}
            self.total = sum(
                (0 if x["variant"] in GIFT_VARIANTS else prices[x["variant"]]) * x["quantity"]
                for x in body["orderItems"]
            )
            self.owner = body["owner"] or None
            return self.answer(self.remote())
        return super().__call__(request)

    def menu_reads(self):
        return [call for call in self.merchant_calls() if call == MENU_READ]


def buy(svc, quantity, item="coffee", token=None, checkout_id="c1", **kwargs):
    token = token or svc.new_session()
    lines = [line(item_id=item, quantity=quantity)]
    return token, svc.checkout(token, lines, "takeaway", checkout_id=checkout_id, **kwargs)


def gift_lines(body):
    return [x for x in body["orderItems"] if x["variant"] in GIFT_VARIANTS]


TODAYS_DESCRIPTION = (
    "THẺ SỐ 1 - Mang đi. Khi thẻ rung, mời bạn đến quầy nhận món. Cảm ơn bạn! (AI ORDER)"
)


@pytest.mark.parametrize("stored_state", ["none_active", "switch_off_while_active"])
def test_no_running_campaign_sends_exactly_todays_order(shop_svc, monkeypatch, stored_state):
    """Review Focus 3: no active campaign (the seeded draft only), or the owner's switch taken
    away while a campaign is still `active`: the order goes exactly as without campaigns."""
    from trendcoffee.merchant import order_description

    if stored_state == "switch_off_while_active":
        view = run_campaign(shop_svc, monkeypatch)
        monkeypatch.delenv("TREND_CAMPAIGNS")
        assert shop_svc.campaigns.get(view["id"])["state"] == "active"
    else:
        monkeypatch.setenv("TREND_CAMPAIGNS", "1")
        assert [c["state"] for c in shop_svc.campaigns.list()["campaigns"]] == ["draft"]
    shop = GiftShop()
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 6)
    (body,) = shop.bodies("/orders")
    saved = stored(shop_svc, token, order)
    assert "gift" not in order and "gift" not in saved
    assert gift_lines(body) == []
    # A literal, not order_description(saved): the text sent today, word for word.
    assert body["description"] == TODAYS_DESCRIPTION
    assert order_description(saved) == body["description"]
    assert "Quà Trend AI" not in body["description"]
    assert shop.menu_reads() == [], "the menu route is never called"
    assert order["payment"]["status"] == "pending" and order["payment"]["qr_image"]
    # The hidden voucher applies as before.
    shop = GiftShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    _, order = buy(shop_svc, 1, checkout_id="h")
    assert "gift" not in order
    assert shop.bodies("/orders")[0]["voucher"] == "h1"
    assert order["payment"]["amount_vnd"] == 31500
    assert shop.menu_reads() == []


def test_a_small_order_gets_the_voucher_sentence(shop_svc, monkeypatch):
    view = run_campaign(shop_svc, monkeypatch)
    shop = GiftShop()
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 1)
    assert order["gift"] == voucher(view)
    assert stored(shop_svc, token, order)["gift"] == voucher(view)
    (body,) = shop.bodies("/orders")
    assert g.VOUCHER_SENTENCE in body["description"]
    assert gift_lines(body) == []
    assert shop.menu_reads() == [], "a voucher tier: no menu read"
    assert order["payment"]["amount_vnd"] == 35000 and order["payment"]["qr_image"]


def test_a_voucher_tier_never_reads_the_menu(shop_svc, monkeypatch):
    tiers = [
        {"min_vnd": 0, "reward": {"type": "voucher", "percent": 10}},
        {"min_vnd": 100_000, "reward": {"type": "voucher", "percent": 20}},
    ]
    view = run_campaign(shop_svc, monkeypatch, campaign_data(tiers=tiers))
    shop = GiftShop()
    connect(shop_svc, shop)
    _, order = buy(shop_svc, 10, item="tea")  # 200,000
    assert order["gift"] == voucher(view, 100_000, 20)
    (body,) = shop.bodies("/orders")
    assert "Quà Trend AI 1 voucher 20% cho đơn." in body["description"]
    assert gift_lines(body) == [] and shop.menu_reads() == []


def test_below_the_lowest_tier_there_is_no_gift_and_the_hidden_voucher_applies(
    shop_svc, monkeypatch
):
    tiers = [t for t in campaign_data()["tiers"] if t["min_vnd"] > 0]
    run_campaign(shop_svc, monkeypatch, campaign_data(tiers=tiers))
    shop = GiftShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    token, order = buy(shop_svc, 1)  # 35,000: under the keychain's 100,000
    assert "gift" not in order and "gift" not in stored(shop_svc, token, order)
    (body,) = shop.bodies("/orders")
    assert body["voucher"] == "h1" and "Quà Trend AI" not in body["description"]
    assert order["payment"]["amount_vnd"] == 31500
    assert shop.menu_reads() == []


def test_100k_gets_the_keychain_and_200k_the_cup(shop_svc, monkeypatch):
    view = run_campaign(shop_svc, monkeypatch)
    for quantity, min_vnd, gift in ((5, 100_000, KEY), (10, 200_000, CUP)):
        shop = GiftShop()
        connect(shop_svc, shop)
        token, order = buy(shop_svc, quantity, item="tea")
        assert order["total_vnd"] == quantity * 20000
        assert order["gift"] == item(view, min_vnd)
        (body,) = shop.bodies("/orders")
        assert gift_lines(body) == [
            {"quantity": 1, "variant": gift["variant"], "promotion": None, "note": ""}
        ]
        assert "Quà Trend AI" not in body["description"]
        assert order["merchant"]["state"] == "created"
        assert order["payment"]["amount_vnd"] == quantity * 20000, "the gift is 0 đ"
        assert order["payment"]["qr_image"]


def test_a_locked_cup_or_a_failed_menu_read_gives_the_voucher(shop_svc, monkeypatch):
    view = run_campaign(shop_svc, monkeypatch)
    locked = [
        gift_menu_item(CUP_PRODUCT, CUP["variant"], CUP["name"], isLocked=True),
        gift_menu_item(KEY_PRODUCT, KEY["variant"], KEY["name"]),
    ]
    for shop in (GiftShop(menu=locked), GiftShop(menu_status=500)):
        connect(shop_svc, shop)
        token, order = buy(shop_svc, 10, item="tea")  # 200,000: the cup, never the keychain
        assert order["gift"] == voucher(view, 200_000, 15, "unavailable")
        assert shop.menu_reads() == [MENU_READ]
        (body,) = shop.bodies("/orders")
        assert gift_lines(body) == [] and g.VOUCHER_SENTENCE in body["description"]
        # The menu read changes nothing else: the order is created and its QR shown.
        assert order["merchant"]["state"] == "created" and "error" not in order["merchant"]
        assert order["payment"]["status"] == "pending" and order["payment"]["qr_image"]


def test_a_refused_gift_is_resent_once_as_the_voucher_sentence(shop_svc, monkeypatch, caplog):
    caplog.set_level(logging.WARNING, logger="trendcoffee")
    view = run_campaign(shop_svc, monkeypatch)
    shop = GiftShop(refuse_gift=True)
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 6, member=MEMBER)  # 210,000: the cup
    first, second = shop.bodies("/orders")
    assert gift_lines(first) == [
        {"quantity": 1, "variant": CUP["variant"], "promotion": None, "note": ""}
    ]
    assert "Quà Trend AI" not in first["description"]
    assert gift_lines(second) == [] and g.VOUCHER_SENTENCE in second["description"]
    fallback = voucher(view, 200_000, 15, "create_refused")
    assert order["gift"] == fallback
    assert stored(shop_svc, token, order)["gift"] == fallback
    assert order["merchant"]["state"] == "created"
    assert order["payment"]["status"] == "pending" and order["payment"]["qr_image"]
    refused = [r for r in caplog.records if "Gift item refused by the POS" in r.getMessage()]
    assert len(refused) == 1 and refused[0].levelno == logging.WARNING
    assert "merchant_rejected" in refused[0].getMessage()
    assert "resent with the voucher sentence" in refused[0].getMessage()
    assert MEMBER["slug"] not in refused[0].getMessage()


def test_a_refused_line_without_a_fallback_voucher_is_resent_with_no_gift(
    shop_svc, monkeypatch, caplog
):
    caplog.set_level(logging.WARNING, logger="trendcoffee")
    run_campaign(shop_svc, monkeypatch, campaign_data(fallback_percent=None))
    shop = GiftShop(refuse_gift=True)
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 6)  # 210,000: the cup
    first, second = shop.bodies("/orders")
    assert [x["variant"] for x in gift_lines(first)] == [CUP["variant"]]
    assert gift_lines(second) == [] and "Quà Trend AI" not in second["description"]
    assert second["description"] == TODAYS_DESCRIPTION
    assert "gift" not in order and "gift" not in stored(shop_svc, token, order)
    assert order["merchant"]["state"] == "created"
    assert order["payment"]["status"] == "pending" and order["payment"]["qr_image"]
    (refused,) = [r for r in caplog.records if "Gift item refused by the POS" in r.getMessage()]
    assert "resent without a gift" in refused.getMessage()
    # The POS order validates against the saved order (no gift): payment reads go on.
    assert shop_svc.payment(token, order["id"])["status"] == "pending"


def test_a_refused_line_without_a_fallback_voucher_gets_no_hidden_voucher_either(
    shop_svc, monkeypatch
):
    # Ruling 2026-12-09: no gift and no hidden voucher after a refused gift line
    lookup = ("GET", "/voucher/specific/public")
    run_campaign(shop_svc, monkeypatch, campaign_data(fallback_percent=None))
    shop = GiftShop(refuse_gift=True, codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    token, order = buy(shop_svc, 6)  # 210,000: the cup
    first, second = shop.bodies("/orders")
    assert first["voucher"] is None, "a gift order skips the hidden voucher"
    assert [x["variant"] for x in gift_lines(first)] == [CUP["variant"]]
    assert gift_lines(second) == [] and "Quà Trend AI" not in second["description"]
    assert second["voucher"] is None
    assert lookup not in shop.merchant_calls(), "the hidden voucher is never looked up"
    assert "gift" not in order and "gift" not in stored(shop_svc, token, order)
    assert order["total_vnd"] == 210000
    assert order["payment"]["amount_vnd"] == order["total_vnd"], "no discount"


def test_a_second_refusal_fails_the_order_as_today(shop_svc, monkeypatch):
    view = run_campaign(shop_svc, monkeypatch)
    shop = GiftShop(refuse_all=True)
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 6)
    assert len(shop.bodies("/orders")) == 2
    assert order["merchant"]["state"] == "rejected"
    assert order["merchant"]["error"] == "merchant_rejected"
    assert order["payment"] == {"status": "rejected", "qr_image": None}
    assert order["gift"] == voucher(view, 200_000, 15, "create_refused")
    # A refused order with the voucher gift (no item) is never resent.
    shop = GiftShop(refuse_all=True)
    connect(shop_svc, shop)
    _, order = buy(shop_svc, 1, checkout_id="c2")
    assert len(shop.bodies("/orders")) == 1
    assert order["merchant"]["state"] == "rejected" and order["gift"] == voucher(view)


def test_an_uncertain_create_is_never_resent(shop_svc, monkeypatch):
    """A 5xx or a lost answer may have created the POS order: a resend could make two."""
    view = run_campaign(shop_svc, monkeypatch)
    for n, error in enumerate((503, httpx.ReadTimeout("the answer never came"))):
        shop = GiftShop(create_error=error)
        connect(shop_svc, shop)
        token, order = buy(shop_svc, 6, checkout_id=f"u{n}")
        assert len(shop.bodies("/orders")) == 1, error
        assert order["merchant"]["state"] == "uncertain"
        assert order["gift"] == item(view), "no fallback key"
        assert stored(shop_svc, token, order)["gift"] == item(view)


def test_a_checkout_retry_neither_chooses_nor_sends_again(shop_svc, monkeypatch):
    run_campaign(shop_svc, monkeypatch)
    shop = GiftShop()
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 6)
    _, again = buy(shop_svc, 6, token=token)
    assert again["id"] == order["id"] and again["gift"] == order["gift"]
    assert len(shop.bodies("/orders")) == 1
    assert shop.menu_reads() == [MENU_READ]
    # An order that already holds a gift keeps it: no menu read, no new choice.
    saved = stored(shop_svc, token, order)
    assert shop_svc._choose_gift(saved, lambda name, call, *a, **k: call(*a, **k)) is saved
    assert shop.menu_reads() == [MENU_READ]


def test_points_and_a_guest_voucher_beside_a_gift_keep_the_amount(shop_svc, monkeypatch):
    run_campaign(shop_svc, monkeypatch)
    amounts = {}
    for on in (False, True):
        if on:
            monkeypatch.setenv("TREND_CAMPAIGNS", "1")
        else:
            monkeypatch.delenv("TREND_CAMPAIGNS")
        shop = GiftShop(codes={TYPED: metro()})
        connect(shop_svc, shop)
        token, order = buy(shop_svc, 6, member=MEMBER, points_used=1000, voucher=V10)
        (body,) = shop.bodies("/orders")
        assert body["voucher"] == "v1"
        assert [x["variant"] for x in gift_lines(body)] == ([CUP["variant"]] if on else [])
        assert order["payment"]["qr_image"] and order["merchant"]["state"] == "created"
        assert shop_svc.payment(token, order["id"])["amount_vnd"] == order["payment"]["amount_vnd"]
        amounts[on] = order["payment"]["amount_vnd"]
        assert ("gift" in order) is on
    assert amounts[True] == amounts[False] == 210000 - 21000 - 1000


def test_a_paid_gift_order_stays_paid_with_or_without_the_gift_line(shop_svc, monkeypatch):
    run_campaign(shop_svc, monkeypatch)
    shop = GiftShop()
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 6)
    assert order["gift"]["kind"] == "item"
    shop.paid = True
    assert shop_svc.payment(token, order["id"])["status"] == "paid"
    shop.items = [x for x in shop.items if x["variant"]["slug"] not in GIFT_VARIANTS]
    assert len(shop.items) == 1, "staff removed the cup at the counter"
    assert shop_svc.payment(token, order["id"])["status"] == "paid"


def test_the_hidden_voucher_is_off_while_the_order_has_a_gift(shop_svc, monkeypatch):
    lookup = ("GET", "/voucher/specific/public")
    run_campaign(shop_svc, monkeypatch)
    shop = GiftShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    _, order = buy(shop_svc, 1)
    assert order["gift"]["kind"] == "voucher"
    assert shop.bodies("/orders")[0]["voucher"] is None
    assert lookup not in shop.merchant_calls(), "no hidden-voucher lookup"
    assert order["payment"]["amount_vnd"] == 35000
    monkeypatch.delenv("TREND_CAMPAIGNS")
    shop = GiftShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    _, order = buy(shop_svc, 1, checkout_id="c2")
    assert "gift" not in order
    assert shop.bodies("/orders")[0]["voucher"] == "h1"
    assert lookup in shop.merchant_calls()
    assert order["payment"]["amount_vnd"] == 31500


def test_the_gift_reaches_the_checkout_answer_the_store_and_the_page(shop_svc, monkeypatch):
    """`/api/checkout` returns `Service.checkout` as it is; `/api/progress` and the kiosk's
    order events pass orders through `public_order`, which keeps every key it does not hide;
    `Store` keeps the order as one JSON blob."""
    from trendcoffee.kiosk import public_order

    view = run_campaign(shop_svc, monkeypatch)
    connect(shop_svc, GiftShop())
    token, order = buy(shop_svc, 6, member=MEMBER)
    cup = item(view)
    assert order["gift"] == cup
    assert stored(shop_svc, token, order)["gift"] == cup
    (listed,) = shop_svc.progress(token)["orders"]
    assert listed["gift"] == cup
    assert public_order(listed)["gift"] == cup


def test_a_gift_read_that_raises_still_places_the_order_with_the_voucher(shop_svc, monkeypatch):
    view = run_campaign(shop_svc, monkeypatch)
    shop = GiftShop()
    connect(shop_svc, shop)

    def broken():
        raise RuntimeError("unexpected")

    monkeypatch.setattr(shop_svc.merchant, "gift_menu_items", broken)
    _, order = buy(shop_svc, 10, item="tea")
    assert order["gift"] == voucher(view, 200_000, 15, "unavailable")
    assert order["merchant"]["state"] == "created" and order["payment"]["qr_image"]


@pytest.mark.parametrize("corrupt", ["stored_data", "choice"])
def test_a_corrupt_campaign_never_fails_an_order(shop_svc, monkeypatch, caplog, corrupt):
    caplog.set_level(logging.WARNING, logger="trendcoffee")
    view = run_campaign(shop_svc, monkeypatch)
    if corrupt == "stored_data":
        with shop_svc.store.connect(write=True) as db:
            db.execute("UPDATE campaigns SET data='{\"tiers\": 5' WHERE id=?", (view["id"],))
    else:  # whatever breaks while choosing, the order goes on without a gift
        broken = (view["id"], {"tiers": [{"min_vnd": 0, "reward": "not a dict"}]})
        monkeypatch.setattr(shop_svc.campaigns, "running", lambda: broken)
    shop = GiftShop()
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 6)
    assert "gift" not in order and "gift" not in stored(shop_svc, token, order)
    (body,) = shop.bodies("/orders")
    assert body["description"] == TODAYS_DESCRIPTION and gift_lines(body) == []
    assert order["merchant"]["state"] == "created" and order["payment"]["qr_image"]
    if corrupt == "choice":
        (warned,) = [r for r in caplog.records if "Gift choice failed" in r.getMessage()]
        assert "TypeError" in warned.getMessage()


def test_an_edit_after_placing_does_not_change_the_placed_order(shop_svc, monkeypatch):
    """Review Focus 2: description, validation and pop-up use the gift saved on the order."""
    from trendcoffee.merchant import order_description

    view = run_campaign(shop_svc, monkeypatch)
    shop = GiftShop()
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 1)
    assert order["gift"]["percent"] == 15
    data = shop_svc.campaigns.get(view["id"])["data"]
    data["tiers"][0]["reward"]["percent"] = 20
    data["fallback_percent"] = 20
    edited = shop_svc.campaigns.save(view["id"], data)
    assert edited["data"]["tiers"][0]["id"] == tier(view, 0), "tier ids kept"
    payment = shop_svc.payment(token, order["id"])
    assert payment["status"] == "pending" and payment["qr_image"], "still valid"
    saved = stored(shop_svc, token, order)
    assert saved["gift"] == voucher(view) and saved["merchant"]["state"] == "created"
    assert "15%" in order_description(saved) and "20%" not in order_description(saved)
    assert "15%" in shop.bodies("/orders")[0]["description"]
    # The next order follows the edit.
    _, later = buy(shop_svc, 1, checkout_id="c2")
    assert later["gift"]["percent"] == 20


def test_a_check_failed_before_any_post_is_not_resent(shop_svc, monkeypatch, caplog):
    """Options or a table refused by the kiosk's own checks: the POS never answered, so the
    order fails as before, with the gift it was given and no "refused by the POS" line."""
    from trendcoffee.merchant import MerchantError

    caplog.set_level(logging.WARNING, logger="trendcoffee")
    view = run_campaign(shop_svc, monkeypatch)
    shop = GiftShop()
    connect(shop_svc, shop)
    tries = []

    def create(order, catalog, voucher=None):
        tries.append(order.get("gift"))
        raise MerchantError("merchant_unsupported_options")

    monkeypatch.setattr(shop_svc.merchant, "create", create)
    token, order = buy(shop_svc, 6)
    assert tries == [item(view)], "tried once"
    assert shop.bodies("/orders") == []
    assert order["merchant"]["state"] == "rejected"
    assert order["merchant"]["error"] == "merchant_unsupported_options"
    assert stored(shop_svc, token, order)["gift"] == item(view), "no fallback"
    assert "Gift item refused by the POS" not in caplog.text


def test_a_refused_table_read_is_not_a_refused_gift(shop_svc, monkeypatch, caplog):
    """A 4xx from GET /tables inside `create` comes before any POST: the gift is not blamed, no
    voucher sentence is sent and nothing says the POS refused the item."""
    caplog.set_level(logging.WARNING, logger="trendcoffee")
    view = run_campaign(shop_svc, monkeypatch)
    shop = GiftShop(tables=400)
    connect(shop_svc, shop)
    token = shop_svc.new_session()
    order = shop_svc.checkout(token, [line(quantity=6)], "at_table", "Bàn 3", checkout_id="t1")
    assert ("GET", "/tables", None) in shop.calls
    assert shop.bodies("/orders") == []
    assert order["merchant"]["state"] == "rejected"
    assert stored(shop_svc, token, order)["gift"] == item(view), "no fallback key"
    assert "Gift item refused by the POS" not in caplog.text
    # The same order whose POST is refused does fall back (the table read is fine).
    shop = GiftShop(refuse_gift=True)
    connect(shop_svc, shop)
    token = shop_svc.new_session()
    order = shop_svc.checkout(token, [line(quantity=6)], "at_table", "Bàn 3", checkout_id="t2")
    assert len(shop.bodies("/orders")) == 2 and order["gift"]["fallback"] == "create_refused"


def checkout_log(caplog):
    (text,) = [r.getMessage() for r in caplog.records if "Merchant checkout" in r.getMessage()]
    return text


def test_the_checkout_log_line_names_the_gift_kind_and_the_fallback(shop_svc, monkeypatch, caplog):
    caplog.set_level(logging.WARNING, logger="trendcoffee")
    run_campaign(shop_svc, monkeypatch)
    connect(shop_svc, GiftShop())
    buy(shop_svc, 6, checkout_id="l1")
    assert checkout_log(caplog).endswith(", gift item")
    caplog.clear()
    connect(shop_svc, GiftShop(menu=[]))  # an always-voucher fallback must not be silent
    buy(shop_svc, 6, checkout_id="l2")
    assert checkout_log(caplog).endswith(", gift voucher (unavailable)")
    caplog.clear()
    connect(shop_svc, GiftShop(refuse_gift=True))
    buy(shop_svc, 6, checkout_id="l3")
    assert checkout_log(caplog).endswith(", gift voucher (create_refused)")
    caplog.clear()
    connect(shop_svc, GiftShop())
    buy(shop_svc, 1, checkout_id="l4")
    assert checkout_log(caplog).endswith(", gift voucher")
    caplog.clear()
    monkeypatch.delenv("TREND_CAMPAIGNS")
    connect(shop_svc, GiftShop())
    buy(shop_svc, 6, checkout_id="l5")
    assert "gift" not in checkout_log(caplog).replace("gift menu", "")


def test_gift_note_never_holds_a_variant_slug_or_code():
    assert g.gift_note(None) == "" and g.gift_note({}) == ""
    placed = {"kind": "item", "campaign": "c1", "product": CUP_PRODUCT, **CUP}
    assert g.gift_note(placed) == "gift item"
    assert g.gift_note({"kind": "voucher", "percent": 15, "fallback": "create_refused"}) == (
        "gift voucher (create_refused)"
    )
    for secret in (CUP["variant"], CUP_PRODUCT, "c1"):
        assert secret not in g.gift_note(placed)


class PaidShop(GiftShop):
    """A shop whose paid order carries the official invoice, as the invoice worker needs."""

    def __call__(self, request):
        if request.url.path.endswith("/invoice/export/public"):
            return httpx.Response(
                200, content=b"%PDF-1.4\nfixture", headers={"content-type": "application/pdf"}
            )
        return super().__call__(request)

    def remote(self):
        result = super().remote()
        if self.paid and result["payment"]:
            result["payment"]["statusMessage"] = "completed"
            result["invoice"] = {"slug": "official-invoice-1"}
        return result


@pytest.mark.parametrize("gift_line_kept", [True, False])
def test_the_invoice_worker_prints_a_paid_gift_order_with_or_without_the_gift_line(
    shop_svc, monkeypatch, gift_line_kept
):
    """`InvoicePrinter._prepare`: fetch, invoice_pdf, payment, each validating the POS order."""
    from test_invoice_printing import Printer

    from trendcoffee.invoices import InvoicePrinter

    run_campaign(shop_svc, monkeypatch)
    shop = PaidShop()
    connect(shop_svc, shop)
    printer = Printer()
    shop_svc.invoices = InvoicePrinter(shop_svc, printer)
    token, order = buy(shop_svc, 6)
    assert order["gift"]["kind"] == "item" and len(gift_lines(shop.bodies("/orders")[0])) == 1
    shop.paid = True
    if not gift_line_kept:
        shop.items = [x for x in shop.items if x["variant"]["slug"] not in GIFT_VARIANTS]
        assert len(shop.items) == 1, "staff removed the cup at the counter"
    shop_svc.invoices.process_once(force=True)
    assert printer.holds == printer.releases == 1
    assert shop_svc.invoice_status(token, order["id"])["state"] == "submitted"


def test_stock_is_taken_once_when_paid(shop_svc, monkeypatch):
    """Review Focus 1: the payment poll, the invoice worker and staff marking it paid again
    count the gift once; a refund round trip does not count it again."""
    from test_invoice_printing import Printer

    from trendcoffee.invoices import InvoicePrinter

    view = run_campaign(shop_svc, monkeypatch)
    shop_svc.campaigns.set_stock(view["id"], {CUP_PRODUCT: 5, KEY_PRODUCT: None})

    def left():
        return shop_svc.campaigns.stock(view["id"])

    shop = PaidShop()
    connect(shop_svc, shop)
    shop_svc.invoices = InvoicePrinter(shop_svc, Printer())
    token, order = buy(shop_svc, 6)
    assert order["gift"] == item(view) and order["payment_status"] == "unverified"
    assert left() == {CUP_PRODUCT: 5, KEY_PRODUCT: None}, "choosing reserves nothing"
    shop.paid = True
    assert shop_svc.payment(token, order["id"])["status"] == "paid"
    assert left()[CUP_PRODUCT] == 4
    assert shop_svc.payment(token, order["id"])["status"] == "paid"
    shop_svc.invoices.process_once(force=True)
    assert shop_svc.invoice_status(token, order["id"])["state"] == "submitted"
    assert left()[CUP_PRODUCT] == 4
    # A refund that staff take back: the cup was handed over once.
    shop_svc.staff_update(order["id"], payment_status="refund_pending")
    shop_svc.staff_update(order["id"], payment_status="paid")
    assert left()[CUP_PRODUCT] == 4
    # Another cup order, marked paid by hand.
    shop.paid = False
    _, other = buy(shop_svc, 6, checkout_id="c2")
    assert other["gift"]["kind"] == "item" and other["payment_status"] == "unverified"
    assert left()[CUP_PRODUCT] == 4
    assert shop_svc.staff_update(other["id"], payment_status="paid")["payment_status"] == "paid"
    assert left() == {CUP_PRODUCT: 3, KEY_PRODUCT: None}
    # A voucher gift and a keychain with no limit count nothing.
    _, small = buy(shop_svc, 1, checkout_id="c3")
    shop_svc.staff_update(small["id"], payment_status="paid")
    _, keychain = buy(shop_svc, 5, item="tea", checkout_id="c4")
    assert keychain["gift"]["product"] == KEY_PRODUCT
    shop_svc.staff_update(keychain["id"], payment_status="paid")
    assert left() == {CUP_PRODUCT: 3, KEY_PRODUCT: None}


def test_a_gift_item_out_of_campaign_stock_gives_the_fallback_voucher(shop_svc, monkeypatch):
    view = run_campaign(shop_svc, monkeypatch)
    shop_svc.campaigns.set_stock(view["id"], {CUP_PRODUCT: 0})
    connect(shop_svc, GiftShop())
    _, order = buy(shop_svc, 6)
    assert order["gift"] == voucher(view, 200_000, 15, "unavailable")


def test_sales_history_keeps_the_gift(shop_svc, monkeypatch):
    from trendcoffee.dashboard import list_orders

    view = run_campaign(shop_svc, monkeypatch)
    shop = GiftShop()
    connect(shop_svc, shop)
    token, order = buy(shop_svc, 6)
    shop.paid = True
    assert shop_svc.payment(token, order["id"])["status"] == "paid"
    with shop_svc.store.connect(write=True) as db:
        db.execute("UPDATE sessions SET expires=0")
    shop_svc.new_session()  # purges the expired session, keeping its paid order
    with shop_svc.store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
        (kept,) = db.execute("SELECT data FROM sales_history").fetchall()
    record = json.loads(kept[0])
    assert record["gift"] == {
        "campaign": view["id"],
        "kind": "item",
        "name": "Ly TrendAI",
        "percent": None,
    }
    day = datetime.fromisoformat(record["created_at"]).astimezone(g.SHOP_TZ).date()
    (row,) = list_orders(shop_svc.store, day, day)["orders"]
    assert row["gift"]["campaign"] == view["id"]


def test_the_kept_gift_never_raises_for_odd_values():
    from trendcoffee.dashboard import sales_record

    placed = {
        "id": "o1",
        "created_at": "2026-12-09T03:00:00+00:00",
        "total_vnd": 35000,
        "lines": [],
    }
    assert sales_record(placed, None)["gift"] is None
    for odd in ("cup", 5, [], {}, None):
        assert sales_record({**placed, "gift": odd}, None)["gift"] is None
    assert sales_record({**placed, "gift": {"kind": 5}}, None)["gift"] == {
        "campaign": None,
        "kind": 5,
        "name": None,
        "percent": None,
    }
    lab = {"kind": "cup", "variant": "v", "name": "Ly TrendAI"}
    assert sales_record({**placed, "gift": lab}, None)["gift"] == {
        "campaign": None,
        "kind": "cup",
        "name": "Ly TrendAI",
        "percent": None,
    }


def test_an_old_environment_switch_is_named_once_at_start(tmp_path, monkeypatch, caplog):
    from trendcoffee.service import Service

    message = (
        "TREND_GIFTS* is no longer read; run campaigns from the dashboard "
        "(TREND_CAMPAIGNS=1 allows them)"
    )
    caplog.set_level(logging.WARNING, logger="trendcoffee")
    Service(tmp_path / "quiet.db")
    assert message not in caplog.text
    monkeypatch.setenv("TREND_GIFTS", "1")
    monkeypatch.setenv("TREND_GIFT_CUP_PRODUCT", "x")
    service = Service(tmp_path / "loud.db")
    assert [r.getMessage() for r in caplog.records].count(message) == 1
    assert service.campaigns.running() is None, "nothing runs from the old switch"


def test_the_service_seeds_one_draft(tmp_path):
    from trendcoffee.campaigns import SEED_NAME
    from trendcoffee.service import Service

    Service(tmp_path / "test.db")
    service = Service(tmp_path / "test.db")  # a restart
    (seeded,) = service.campaigns.list()["campaigns"]
    assert seeded["state"] == "draft" and seeded["data"]["name"] == SEED_NAME


def test_the_campaign_check_reads_the_current_merchants_gift_items(svc):
    assert svc.merchant is None
    assert svc.campaigns.gift_items() is None
    svc.merchant = client(Pos())
    assert svc.campaigns.gift_items() == BOTH


def keys(value):
    """Every dict key at any depth of a tool result."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


def test_codex_is_not_told_of_the_gift_but_the_screen_shows_it(svc, monkeypatch):
    """Spec 2026-12-09: the gift is the screen's pop-up; Trend's speech does not change. The
    voice tool bridge drops it; the page's order events and /api/progress keep it."""
    import asyncio

    from test_kiosk_runtime import FakeCodex

    from trendcoffee.kiosk import InteractionHost, public_order

    cup = {"kind": "cup", **CUP}
    place = svc.checkout

    def checkout(*args, **kwargs):  # a local-queue order with the gift a POS order would get
        return svc._save_order(place(*args, **kwargs), gift=cup)

    monkeypatch.setattr(svc, "checkout", checkout)

    async def run():
        events = []

        async def send(event):
            events.append(event)

        host = InteractionHost(svc, codex=FakeCodex())
        await host.attach(svc.new_session(), send)
        await host.begin(manual=True)
        tool, _ = host.codex.callbacks[host.thread_id]
        try:
            await tool({"tool": "kiosk_cart", "arguments": {"action": "add", "item_id": "coffee"}})
            placed = await tool(
                {"tool": "kiosk_checkout", "arguments": {"fulfillment": "takeaway"}, "callId": "c"}
            )
            cached = await tool({"tool": "kiosk_checkout", "arguments": {}, "callId": "c"})
            again = await tool({"tool": "kiosk_checkout", "arguments": {}})  # read again
            progress = await tool({"tool": "kiosk_progress", "arguments": {}})
            assert placed["id"] == again["id"] == progress["orders"][0]["id"]
            for result in (placed, cached, again, progress):
                assert "gift" not in keys(result)
            shown = [e["order"] for e in events if e["type"] == "order"]
            assert len(shown) == 2 and all(o["gift"] == cup for o in shown)
            (listed,) = svc.progress(host.token)["orders"]
            assert public_order(listed)["gift"] == cup
        finally:
            await host.close()

    asyncio.run(run())


def test_codex_is_not_told_of_a_campaign_gift_either():
    """kiosk.codex_result strips the reward-campaign gift shape too (top level and orders)."""
    from trendcoffee.kiosk import codex_result

    gifts = (
        {"kind": "item", "campaign": "c1", "tier": "t1", "product": CUP_PRODUCT, **CUP},
        {"kind": "voucher", "campaign": "c1", "tier": "t0", "name": "Voucher 15%", "percent": 15},
    )
    for gift in gifts:
        order = {"id": "o1", "gift": gift, "payment": {"status": "pending"}}
        assert "gift" not in keys(codex_result(order))
        progress = codex_result({"orders": [order, "odd"], "gift": gift})
        assert "gift" not in keys(progress) and progress["orders"][1] == "odd"
        assert order["gift"] is gift, "the screen's copy keeps it"


# Reward campaigns, Task 3: gift items by product, the voucher sentence by percent.
def gift_pos_items():
    return [
        gift_menu_item("2f43d72362", "e4a512239f", "Ly TrendAI"),
        gift_menu_item("b28f719e0f", "54257c6745", "Móc khóa TrendAI", isLocked=True),
    ]


def test_gift_menu_lists_every_gift_item_by_product():
    drink = gift_menu_item("coffee-slug", "v-coffee", "Cà phê", product={"isGift": False})
    drink["product"]["variants"][0]["price"] = 35000
    items = [*gift_pos_items(), drink, None, {"product": "x"}, {"slug": "y"}]
    assert g.gift_menu(items) == {
        "2f43d72362": {"variant": "e4a512239f", "name": "Ly TrendAI", "available": True},
        "b28f719e0f": {"variant": "54257c6745", "name": "Móc khóa TrendAI", "available": False},
    }


def test_gift_menu_needs_isgift_true_and_a_first_variant_priced_zero():
    paid = gift_menu_item("p1", "v1", "Paid")
    paid["product"]["variants"][0]["price"] = 5000
    no_price = gift_menu_item("p2", "v2", "NoPrice")
    del no_price["product"]["variants"][0]["price"]
    text_price = gift_menu_item("p3", "v3", "TextPrice")
    text_price["product"]["variants"][0]["price"] = "0"
    flagless = menu_item("p4", "v4", "NoFlag")
    truthy = gift_menu_item("p5", "v5", "Truthy", product={"isGift": 1})
    float_zero = gift_menu_item("p6", "v6", "FloatZero")
    float_zero["product"]["variants"][0]["price"] = 0.0
    broken = gift_menu_item("p7", "v7", "Broken")
    broken["product"]["variants"] = []
    items = [paid, no_price, text_price, flagless, truthy, float_zero, broken]
    assert g.gift_menu(items) == {"p6": {"variant": "v6", "name": "FloatZero", "available": True}}
    assert g.gift_menu("not a list") == {}  # type: ignore[arg-type]


def test_gift_menu_keeps_an_unavailable_item_flagged_not_dropped():
    items = [
        gift_menu_item("a", "va", "Out", isLimit=True, currentStock=0),
        gift_menu_item("b", "vb", "Inactive", product={"isActive": False}),
        gift_menu_item("c", "vc", "Stocked", isLimit=True, currentStock=3),
    ]
    assert {slug: gift["available"] for slug, gift in g.gift_menu(items).items()} == {
        "a": False,
        "b": False,
        "c": True,
    }


def test_gift_menu_prefers_the_first_available_item_of_a_shared_product():
    locked = gift_menu_item("p", "v-locked", "Ly", isLocked=True)
    first = gift_menu_item("p", "v-first", "Ly")
    second = gift_menu_item("p", "v-second", "Ly")
    assert g.gift_menu([locked, first, second])["p"]["variant"] == "v-first"
    assert g.gift_menu([first, second])["p"]["variant"] == "v-first"
    assert g.gift_menu([locked, gift_menu_item("p", "v-late", "Ly", isLocked=True)])["p"] == {
        "variant": "v-locked",
        "name": "Ly",
        "available": False,
    }


def test_the_voucher_sentence_names_the_percent():
    assert g.voucher_sentence(20) == "Quà Trend AI 1 voucher 20% cho đơn."
    assert g.VOUCHER_SENTENCE == g.voucher_sentence(15)


def test_gift_note_accepts_the_item_kind():
    assert g.gift_note({"kind": "item", "variant": "v"}) == "gift item"
    assert g.gift_note({"kind": "item", "fallback": "create_refused"}) == (
        "gift item (create_refused)"
    )
    for kind in ("cup", "keychain", "voucher"):
        assert g.gift_note({"kind": kind}) == f"gift {kind}"
    assert g.gift_note({"kind": "other"}) == ""


def test_gift_menu_items_reads_todays_staff_menu_by_product():
    pos = Pos({"items": [{"menuItems": gift_pos_items()[:1]}, {"menuItems": gift_pos_items()[1:]}]})
    assert client(pos).gift_menu_items() == {
        "2f43d72362": {"variant": "e4a512239f", "name": "Ly TrendAI", "available": True},
        "b28f719e0f": {"variant": "54257c6745", "name": "Móc khóa TrendAI", "available": False},
    }
    assert pos.timeouts == [{"connect": 3, "read": 3, "write": 3, "pool": 3}]
    assert client(Pos({"menuItems": gift_pos_items()})).gift_menu_items().keys() == {
        "2f43d72362",
        "b28f719e0f",
    }
    assert client(Pos({"menuItems": []})).gift_menu_items() == {}  # read fine, no gift items


def test_gift_menu_items_is_none_when_the_menu_cannot_be_read():
    assert client(Pos(login_status=401)).gift_menu_items() is None
    assert client(Pos(), staff=False).gift_menu_items() is None
    assert client(Pos(menu_status=500)).gift_menu_items() is None
    assert client(Pos(menu_error=httpx.ReadTimeout("slow"))).gift_menu_items() is None
    assert client(Pos({"items": "not a list"})).gift_menu_items() is None
    assert client(Pos({"items": [{"menuItems": "no"}]})).gift_menu_items() is None


def test_gift_menu_items_is_cached_and_a_failure_is_retried():
    pos = Pos({"menuItems": gift_pos_items()}, menu_status=500)
    merchant = client(pos)
    assert merchant.gift_menu_items() is None
    pos.menu_status = 200
    first = merchant.gift_menu_items()
    assert first is not None and len(pos.requests) == 2
    first["2f43d72362"]["name"] = "changed"  # a copy: the cache is not reachable
    assert merchant.gift_menu_items()["2f43d72362"]["name"] == "Ly TrendAI"
    assert len(pos.requests) == 2


def test_gift_menu_items_reads_again_after_the_cache_expires(monkeypatch):
    pos = Pos()
    merchant = client(pos)
    clock = [1000.0]
    monkeypatch.setattr("trendcoffee.merchant.time.monotonic", lambda: clock[0])
    merchant.gift_menu_items()
    clock[0] += 61
    merchant.gift_menu_items()
    assert len(pos.requests) == 2


def test_the_voucher_sentence_follows_the_saved_percent():
    from trendcoffee.merchant import order_description

    twenty = gift_order({**VOUCHER, "percent": 20}, order_note="ít đá")
    sentence = "Quà Trend AI 1 voucher 20% cho đơn."
    assert order_description(twenty).endswith(f" {sentence} (AI ORDER)")
    assert order_description(twenty, kiosk_id=True).endswith(f" {sentence} (AI ORDER - Kiosk abc)")
    assert order_description(twenty, legacy=True) == "Kiosk abc\nít đá\n" + sentence
    plain = gift_order({**VOUCHER, "percent": 20}, vibrating_card=None, order_note="ít đá")
    assert order_description(plain).endswith("\n" + sentence)
    # No usable percent: today's 15% text, unchanged.
    for gift in (
        VOUCHER,
        {**VOUCHER, "percent": None},
        {**VOUCHER, "percent": 0},
        {**VOUCHER, "percent": 101},
        {**VOUCHER, "percent": True},
        {**VOUCHER, "percent": "20"},
        {**VOUCHER, "percent": 12.5},
    ):
        assert order_description(gift_order(gift)).endswith(f" {SENTENCE} (AI ORDER)")


def test_a_percent_voucher_round_trips_through_validate_in_every_form():
    from trendcoffee.merchant import order_description

    voucher = gift_order({**VOUCHER, "percent": 20})
    merchant = MerchantClient()
    for form in (
        {},
        {"legacy": True},
        {"old_wording": True},
        {"line_breaks": True},
        {"kiosk_id": True},
    ):
        text = order_description(voucher, **form)
        merchant.validate(echo(voucher, [COFFEE], description=text, type="take-out"), voucher)
    assert posted(voucher)["orderItems"] == [
        {"quantity": 2, "variant": "coffee", "promotion": None, "note": ""}
    ]


ITEM_GIFT = {"kind": "item", "variant": "e4a512239f", "name": "Ly TrendAI"}


def test_an_item_gift_is_sent_and_validated_like_the_old_cup():
    from trendcoffee.merchant import MerchantError, order_description

    placed = gift_order(ITEM_GIFT)
    assert posted(placed)["orderItems"] == [
        {"quantity": 2, "variant": "coffee", "promotion": None, "note": ""},
        {"quantity": 1, "variant": "e4a512239f", "promotion": None, "note": ""},
    ]
    assert order_description(placed) == order_description(gift_order(None))
    description = order_description(placed)
    gift_line = {"variant": {"slug": "e4a512239f"}, "quantity": 1}
    merchant = MerchantClient()
    for items in ([COFFEE, gift_line], [COFFEE], [gift_line, COFFEE]):
        merchant.validate(echo(placed, items, description=description, type="take-out"), placed)
    other = {"variant": {"slug": "54257c6745"}, "quantity": 1}
    gift2 = {"variant": {"slug": "e4a512239f"}, "quantity": 2}
    for items in ([COFFEE, other], [COFFEE, gift2], [COFFEE, gift_line, gift_line]):
        remote = echo(placed, items, description=description, type="take-out")
        with pytest.raises(MerchantError, match="merchant_order_mismatch"):
            merchant.validate(remote, placed)


def test_a_voucher_gift_with_no_variant_sends_no_line_whatever_the_percent():
    body = posted(gift_order({**VOUCHER, "percent": 20}))
    assert [line["variant"] for line in body["orderItems"]] == ["coffee"]
