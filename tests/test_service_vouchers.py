"""Vouchers through the kiosk's quote, checkout and payment switch (the Service).

Live facts behind these tests: docs/superpowers/specs/2026-11-27-kiosk-vouchers-design.md
("Design" 1-3, "Identity rule", "Validation path", "Live verification results"): the POS
takes the voucher first, then the points; a voucher is applied by its slug at create; the
validate route uses no voucher use. No requests reach the real coffee shop.
"""

import json
import logging

import httpx
import pytest
from test_merchant_vouchers import raw_voucher
from test_service import line
from test_service_loyalty import APPLY, MEMBER, MENU, Shop, connect, stored

from trendcoffee.service import ServiceError

TYPED = "vetaumetro"
HIDDEN = "TestAI"
V10 = {
    "slug": "v1",
    "title": "Vé tàu metro",
    "percent": 10,
    "source": "typed",
    "methods": ["bank-transfer", "point"],
}


@pytest.fixture
def shop_svc(svc):
    svc.ingest({"menu": {"items": MENU}})
    return svc


def metro(**changes):
    base = {"code": TYPED, "slug": "v1", "title": "Vé tàu metro", "value": 10, "minOrderValue": 0}
    return raw_voucher(**{**base, **changes})


def hidden_offer(**changes):
    base = {"code": HIDDEN, "slug": "h1", "title": "", "value": 10}
    return raw_voucher(**{**base, "isVerificationIdentity": False, **changes})


class VoucherShop(Shop):
    """The loyalty fake plus the voucher routes: code lookup, the member's eligible list and
    validate. A voucher slug sent at create is applied in the POS's own order: voucher first,
    then the points."""

    def __init__(self, *, codes=None, eligible=(), refusals=None, **kwargs):
        super().__init__(**kwargs)
        self.codes = dict(codes or {})  # code -> raw voucher, or an HTTP status
        self.eligible = eligible  # raw rows, or an HTTP status
        self.refusals = dict(refusals or {})  # slug -> (HTTP status, message)
        self.applied = None

    def percents(self):
        rows = [*self.codes.values(), *(self.eligible if isinstance(self.eligible, list) else [])]
        return {row["slug"]: row["value"] for row in rows if isinstance(row, dict)}

    def __call__(self, request):
        path = request.url.path.removeprefix("/api/latest")
        body = json.loads(request.content) if request.content else None
        if path == "/voucher/specific/public":
            self.calls.append((request.method, path, None))
            found = self.codes.get(request.url.params["code"])
            if found is None:
                return httpx.Response(400, json={"message": "Voucher not found"})
            if isinstance(found, int):
                return httpx.Response(found, json={"message": "down"})
            return self.answer(found)
        if path == "/voucher/order/eligible":
            self.calls.append((request.method, path, body))
            if isinstance(self.eligible, int):
                return httpx.Response(self.eligible, json={"message": "down"})
            return self.answer({"items": list(self.eligible)})
        if path == "/voucher/validate":
            self.calls.append((request.method, path, body))
            status, message = self.refusals.get(body["voucher"], (200, "validated"))
            return httpx.Response(status, json={"message": message})
        if request.method == "POST" and path in ("/orders", "/orders/public"):
            self.applied = body.get("voucher")
        return super().__call__(request)

    def remote(self):
        result = super().remote()
        percent = self.percents().get(self.applied)
        if percent is None:
            return result
        subtotal = self.total - self.total * percent // 100 - self.points
        result.update(subtotal=subtotal, voucher={"slug": self.applied})
        if result["payment"]:
            result["payment"]["amount"] = subtotal
        return result


def place(svc, token=None, checkout_id="c1", **kwargs):
    token = token or svc.new_session()
    return token, svc.checkout(token, [line()], "takeaway", checkout_id=checkout_id, **kwargs)


def order_rows(svc):
    with svc.store.connect() as db:
        return db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]


def with_hidden(svc, shop, staff=True):
    connect(svc, shop, staff=staff)
    svc.merchant.voucher_code = HIDDEN
    return svc


def test_quote_prices_voucher_then_points(shop_svc):
    connect(shop_svc, VoucherShop())
    token = shop_svc.new_session()
    quote = shop_svc.quote(
        token, [line()], "takeaway", member=MEMBER, points_used=1000, voucher=V10
    )
    assert quote["voucher"] == V10
    assert quote["voucher_discount_vnd"] == 3500
    assert quote["points_used"] == 1000 and quote["payable_vnd"] == 30500
    every = shop_svc.quote(
        token, [line()], "takeaway", member=MEMBER, points_used="all", voucher=V10
    )
    assert every["points_used"] == 30500 and every["payable_vnd"] == 1000, "31500 − 1000"
    plain = shop_svc.quote(token, [line()], "takeaway", member=MEMBER, points_used=1000)
    assert "voucher" not in plain and "voucher_discount_vnd" not in plain
    assert plain["payable_vnd"] == 34000


def test_quote_refuses_a_bad_or_unusable_voucher(shop_svc):
    connect(shop_svc, VoucherShop())
    token = shop_svc.new_session()
    for voucher, kwargs, code in (
        ({**V10, "slug": "bad slug/"}, {"member": MEMBER}, "invalid_voucher"),
        ({**V10, "percent": 0}, {"member": MEMBER}, "invalid_voucher"),
        ({**V10, "percent": True}, {"member": MEMBER}, "invalid_voucher"),
        ({**V10, "source": "hidden"}, {"member": MEMBER}, "invalid_voucher"),
        ({**V10, "methods": "point"}, {"member": MEMBER}, "invalid_voucher"),
        ("v1", {"member": MEMBER}, "invalid_voucher"),
        (V10, {}, "voucher_needs_member"),
        ({**V10, "methods": ["point"]}, {"member": MEMBER}, "voucher_dropped"),
    ):
        with pytest.raises(ServiceError) as caught:
            shop_svc.quote(token, [line()], "takeaway", voucher=voucher, **kwargs)
        assert caught.value.code == code, voucher
    shop_svc.merchant = None
    with pytest.raises(ServiceError) as caught:
        shop_svc.quote(token, [line()], "takeaway", member=MEMBER, voucher=V10)
    assert caught.value.code == "voucher_unavailable"


def test_a_retry_with_another_voucher_is_a_changed_checkout(shop_svc):
    connect(shop_svc, VoucherShop())
    token = shop_svc.new_session()
    shop_svc.quote(token, [line()], "takeaway", checkout_id="c1", member=MEMBER, voucher=V10)
    again = shop_svc.quote(
        token, [line()], "takeaway", checkout_id="c1", member=MEMBER, voucher=V10
    )
    assert again["voucher"] == V10
    for voucher in (None, {**V10, "slug": "v2"}):
        with pytest.raises(ServiceError) as caught:
            shop_svc.quote(
                token, [line()], "takeaway", checkout_id="c1", member=MEMBER, voucher=voucher
            )
        assert (caught.value.code, caught.value.status) == ("checkout_changed", 409)


def test_checkout_revalidates_and_places_nothing_when_dropped(shop_svc):
    shop = VoucherShop(codes={TYPED: metro()}, refusals={"v1": (400, "Voucher has expired")})
    connect(shop_svc, shop)
    token = shop_svc.new_session()
    with pytest.raises(ServiceError) as caught:
        place(shop_svc, token, member=MEMBER, voucher=V10)
    assert (caught.value.code, caught.value.status) == ("voucher_dropped", 409)
    assert ("POST", "/voucher/validate") in shop.merchant_calls()
    assert ("POST", "/orders") not in shop.merchant_calls()
    assert order_rows(shop_svc) == 0
    # The guest hears the new total and places again, without the voucher, on the same cart.
    _, order = place(shop_svc, token, member=MEMBER)
    assert order["payment"]["amount_vnd"] == 35000 and shop.bodies("/orders")[0]["voucher"] is None


def test_an_unverifiable_voucher_places_nothing(shop_svc):
    for refusal in ((503, "Service unavailable"), (500, "boom")):
        shop = VoucherShop(refusals={"v1": refusal})
        connect(shop_svc, shop)
        with pytest.raises(ServiceError) as caught:
            place(shop_svc, member=MEMBER, voucher=V10)
        assert (caught.value.code, caught.value.status) == ("voucher_unverified", 503)
        assert ("POST", "/orders") not in shop.merchant_calls()
    shop = VoucherShop(login_status=401)
    connect(shop_svc, shop)
    with pytest.raises(ServiceError) as caught:
        place(shop_svc, member=MEMBER, voucher=V10)
    assert caught.value.code == "voucher_unverified"
    assert order_rows(shop_svc) == 0
    # The guest gives the voucher up and places the same cart (the same checkout id).
    shop = VoucherShop(refusals={"v1": (503, "down")})
    connect(shop_svc, shop)
    token = shop_svc.new_session()
    with pytest.raises(ServiceError):
        place(shop_svc, token, member=MEMBER, voucher=V10)
    _, order = place(shop_svc, token, member=MEMBER)
    assert order["payment"]["amount_vnd"] == 35000 and order["payment"]["qr_image"]


def test_member_order_sends_the_voucher_and_validates_the_amount(shop_svc):
    shop = VoucherShop(codes={TYPED: metro()})
    connect(shop_svc, shop)
    token, order = place(shop_svc, member=MEMBER, points_used=1000, voucher=V10)
    calls = shop.merchant_calls()
    assert calls.index(("POST", "/voucher/validate")) < calls.index(("POST", "/orders"))
    assert shop.bodies("/voucher/validate") == [
        {"voucher": "v1", "user": "member1", "orderItems": [{"quantity": 1, "variant": "coffee"}]}
    ]
    assert shop.bodies("/orders")[0]["voucher"] == "v1"
    assert shop.bodies(APPLY) == [{"pointsToUse": 1000}]
    saved = stored(shop_svc, token, order)
    assert saved["merchant"]["voucher"] == "v1"
    assert saved["merchant"]["voucher_percent"] == 10
    assert saved["merchant"]["voucher_methods"] == ["bank-transfer", "point"]
    assert order["payment"]["amount_vnd"] == 30500 and order["payment"]["qr_image"]
    assert shop_svc.payment(token, order["id"])["amount_vnd"] == 30500


def test_a_checkout_retry_never_validates_again(shop_svc):
    """A placed order holds one of the voucher's uses: the retry of a lost answer must find
    the order, not a voucher that the order itself used up."""
    shop = VoucherShop(codes={TYPED: metro()})
    connect(shop_svc, shop)
    token, order = place(shop_svc, member=MEMBER, voucher=V10)
    shop.refusals["v1"] = (400, "Voucher has no remaining usage")
    _, again = place(shop_svc, token, member=MEMBER, voucher=V10)
    assert again["id"] == order["id"]
    assert len(shop.bodies("/voucher/validate")) == 1
    assert len(shop.bodies("/orders")) == 1


def test_typed_code_without_member_needs_a_member(shop_svc):
    shop = VoucherShop(codes={TYPED: metro()})
    connect(shop_svc, shop)
    result = shop_svc.voucher_options([line()], member=None, code=TYPED, payment_method="vietqr")
    assert result == {"options": [], "code_error": "voucher_needs_member"}
    assert shop.calls == []
    assert shop_svc.voucher_options([line()], member=None, code=None, payment_method="vietqr") == {
        "options": [],
        "code_error": None,
    }


def test_larger_group_or_typed_voucher_comes_first(shop_svc, caplog):
    caplog.set_level(logging.DEBUG, logger="trendcoffee")
    group = raw_voucher(slug="vip1", title="Ưu đãi VIP", value=20)
    shop = VoucherShop(codes={TYPED: metro()}, eligible=[group, metro(slug="other", value=5)])
    connect(shop_svc, shop)
    result = shop_svc.voucher_options(
        [line()], member=MEMBER, code=f"  {TYPED} ", payment_method="vietqr"
    )
    assert result["code_error"] is None
    assert [o["percent"] for o in result["options"]] == [20, 10, 5]
    assert result["options"][:2] == [
        {
            "slug": "vip1",
            "title": "Ưu đãi VIP",
            "percent": 20,
            "source": "group",
            "methods": ["bank-transfer", "point"],
        },
        {**V10, "source": "typed"},
    ]
    assert TYPED not in json.dumps(result, ensure_ascii=False)
    assert TYPED not in caplog.text
    validated = shop.bodies("/voucher/validate")
    assert validated == [
        {"voucher": "v1", "user": "member1", "orderItems": [{"quantity": 1, "variant": "coffee"}]}
    ]
    assert shop.bodies("/voucher/order/eligible")[0]["user"] == "member1"


def test_a_voucher_listed_twice_is_offered_once(shop_svc):
    shop = VoucherShop(codes={TYPED: metro()}, eligible=[metro()])
    connect(shop_svc, shop)
    result = shop_svc.voucher_options([line()], member=MEMBER, code=TYPED, payment_method="vietqr")
    assert [(o["slug"], o["source"]) for o in result["options"]] == [("v1", "typed")]


def test_typed_code_errors_come_from_the_pos(shop_svc, caplog):
    caplog.set_level(logging.DEBUG, logger="trendcoffee")
    cases = (
        ({}, TYPED, "voucher_not_found"),
        ({TYPED: metro(type="fixed_order")}, TYPED, "voucher_type_unsupported"),
        ({TYPED: metro(isActive=False)}, TYPED, "voucher_not_applicable"),
        (
            {TYPED: metro(voucherPaymentMethods=[{"paymentMethod": "point"}])},
            TYPED,
            "voucher_not_applicable",
        ),
        ({TYPED: 500}, TYPED, "voucher_unavailable"),
        ({}, "x" * 51, "voucher_not_found"),
    )
    for codes, code, error in cases:
        shop = VoucherShop(codes=codes)
        connect(shop_svc, shop)
        result = shop_svc.voucher_options(
            [line()], member=MEMBER, code=code, payment_method="vietqr"
        )
        assert result == {"options": [], "code_error": error}, codes
    shop = VoucherShop(codes={TYPED: metro()}, refusals={"v1": (400, "Voucher has expired")})
    connect(shop_svc, shop)
    result = shop_svc.voucher_options([line()], member=MEMBER, code=TYPED, payment_method="vietqr")
    assert result == {"options": [], "code_error": "voucher_rejected:Voucher has expired"}
    shop = VoucherShop(codes={TYPED: metro()}, refusals={"v1": (503, "down")})
    connect(shop_svc, shop)
    result = shop_svc.voucher_options([line()], member=MEMBER, code=TYPED, payment_method="vietqr")
    assert result == {"options": [], "code_error": "voucher_unavailable"}
    assert TYPED not in caplog.text


def test_no_vouchers_without_the_merchant_or_its_staff_sign_in(shop_svc):
    for code in (TYPED, None):
        expected = {"options": [], "code_error": "voucher_unavailable" if code else None}
        assert (
            shop_svc.voucher_options([line()], member=MEMBER, code=code, payment_method="vietqr")
            == expected
        )
        shop = VoucherShop(codes={TYPED: metro()}, eligible=[metro()])
        connect(shop_svc, shop, staff=False)
        assert (
            shop_svc.voucher_options([line()], member=MEMBER, code=code, payment_method="vietqr")
            == expected
        )
        assert shop.calls == []
        shop = VoucherShop(codes={TYPED: metro()}, eligible=[metro()], login_status=401)
        connect(shop_svc, shop)
        # A failing sign-in is a failed lookup: the kiosk keeps the vouchers it already showed.
        assert shop_svc.voucher_options(
            [line()], member=MEMBER, code=code, payment_method="vietqr"
        ) == {**expected, "group_failed": True}
        assert shop_svc.voucher_options(
            [line()], member=None, code=None, payment_method="vietqr"
        ) == {"options": [], "code_error": None}
        shop_svc.merchant = None


def test_eligible_failure_keeps_the_sale_with_the_hidden_voucher(shop_svc):
    for status in (500, 503):
        shop = VoucherShop(codes={HIDDEN: hidden_offer()}, eligible=status)
        with_hidden(shop_svc, shop)
        result = shop_svc.voucher_options(
            [line()], member=MEMBER, code=None, payment_method="vietqr"
        )
        assert result == {"options": [], "code_error": None, "group_failed": True}
        _, order = place(shop_svc, checkout_id=f"c{status}", member=MEMBER)
        assert shop.bodies("/orders")[0]["voucher"] == "h1"
        assert order["payment"]["amount_vnd"] == 31500 and order["payment"]["qr_image"]


def test_switch_refused_when_the_voucher_excludes_vietqr(shop_svc):
    only_xu = {**V10, "methods": ["point"]}
    shop = VoucherShop(codes={TYPED: metro()})
    connect(shop_svc, shop)
    token, order = place(shop_svc, member=MEMBER, payment_method="xu", voucher=only_xu)
    assert order["payment"]["qr_image"] and order["payment"]["amount_vnd"] == 31500
    with pytest.raises(ServiceError) as caught:
        shop_svc.switch_payment(token, order["id"], "vietqr")
    assert (caught.value.code, caught.value.status) == ("voucher_method_locked", 409)
    assert len(shop.bodies("/payment/initiate")) == 1
    assert stored(shop_svc, token, order)["payment_method"] == "xu"
    # A voucher that also takes bank transfers switches as before, at the voucher's amount.
    shop = VoucherShop(codes={TYPED: metro()})
    connect(shop_svc, shop)
    token, order = place(
        shop_svc, checkout_id="c2", member=MEMBER, payment_method="xu", voucher=V10
    )
    payment = shop_svc.switch_payment(token, order["id"], "vietqr")
    assert payment["amount_vnd"] == 31500 and payment["qr_image"]


def test_hidden_voucher_now_applies_with_points(shop_svc):
    shop = VoucherShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    token, order = place(shop_svc, member=MEMBER, points_used=1000)
    assert shop.bodies("/orders")[0]["voucher"] == "h1"
    assert shop.bodies("/voucher/validate")[0]["voucher"] == "h1", "a member order is validated"
    assert shop.bodies(APPLY) == [{"pointsToUse": 1000}]
    saved = stored(shop_svc, token, order)
    assert saved["merchant"]["voucher"] == "h1" and saved["merchant"]["voucher_percent"] == 10
    assert "voucher" not in order, "the guest is never shown the hidden voucher"
    assert order["payment"]["amount_vnd"] == 30500 and order["payment"]["qr_image"]


def test_hidden_voucher_with_all_points_still_leaves_1000_to_pay(shop_svc):
    """The quote clamps the points on the full total; the hidden voucher found at placing
    lowers the total, so the points are clamped again (the guest keeps the difference)."""
    shop = VoucherShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    token, order = place(shop_svc, member=MEMBER, points_used="all")
    assert shop.bodies(APPLY) == [{"pointsToUse": 30500}]
    assert stored(shop_svc, token, order)["points_used"] == 30500
    assert order["payment"]["amount_vnd"] == 1000 and order["payment"]["qr_image"]


def test_a_refused_hidden_voucher_on_a_member_order_is_dropped_silently(shop_svc):
    for refusal in ((400, "User not in user group that can use voucher"), (503, "down")):
        shop = VoucherShop(codes={HIDDEN: hidden_offer()}, refusals={"h1": refusal})
        with_hidden(shop_svc, shop)
        _, order = place(shop_svc, checkout_id=str(refusal[0]), member=MEMBER, points_used=1000)
        assert shop.bodies("/orders")[0]["voucher"] is None
        assert "voucher" not in order["merchant"]
        assert order["payment"]["amount_vnd"] == 34000 and order["payment"]["qr_image"]


def test_a_non_member_order_keeps_the_public_hidden_read(shop_svc):
    shop = VoucherShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    _, order = place(shop_svc)
    assert shop.bodies("/orders")[0]["voucher"] == "h1"
    assert shop.bodies("/voucher/validate") == []
    assert order["payment"]["amount_vnd"] == 31500


def test_a_member_order_without_the_staff_sign_in_skips_an_identity_hidden_voucher(shop_svc):
    """Without the sign-in the order goes public with no owner, and the POS refuses an
    identity voucher there (143416): the order goes on at full price."""
    shop = VoucherShop(codes={HIDDEN: hidden_offer(isVerificationIdentity=True)}, login_status=401)
    with_hidden(shop_svc, shop)
    _, order = place(shop_svc, member=MEMBER)
    assert shop.bodies("/orders/public")[0]["voucher"] is None
    assert order["payment"]["amount_vnd"] == 35000 and order["payment"]["qr_image"]


def test_a_refusal_that_echoes_the_code_never_returns_it(shop_svc):
    refusal = (400, f"Voucher {TYPED.upper()} has no remaining usage")
    shop = VoucherShop(codes={TYPED: metro()}, refusals={"v1": refusal})
    connect(shop_svc, shop)
    result = shop_svc.voucher_options([line()], member=MEMBER, code=TYPED, payment_method="vietqr")
    assert result["code_error"] == "voucher_rejected:Voucher ··· has no remaining usage"


def test_recheck_voucher_keeps_a_typed_voucher_only_while_it_applies(shop_svc):
    """A typed voucher is checked again on a cart, member or method change without its code
    (the kiosk keeps none): by its slug, for the new lines and this member."""
    shop = VoucherShop()
    connect(shop_svc, shop)
    lines = [line(), line(item_id="tea")]
    assert shop_svc.recheck_voucher(V10, lines, member=MEMBER, payment_method="vietqr") == V10
    assert shop.bodies("/voucher/validate") == [
        {
            "voucher": "v1",
            "user": "member1",
            "orderItems": [{"quantity": 1, "variant": "coffee"}, {"quantity": 1, "variant": "tea"}],
        }
    ]
    shop.refusals["v1"] = (400, "Voucher has expired")  # the merchant refuses: dropped
    assert shop_svc.recheck_voucher(V10, lines, member=MEMBER, payment_method="vietqr") is None
    shop.refusals["v1"] = (503, "down")  # uncertain: kept, checkout validates again
    assert shop_svc.recheck_voucher(V10, lines, member=MEMBER, payment_method="vietqr") == V10
    calls = len(shop.calls)
    only_bank = {**V10, "methods": ["bank-transfer"]}
    assert shop_svc.recheck_voucher(only_bank, lines, member=MEMBER, payment_method="xu") is None
    # 10 % of 35,005 đ is not a whole amount: the kiosk never rounds money.
    shop_svc.ingest({"menu": {"items": [*MENU, {**MENU[0], "id": "odd", "price_vnd": 35005}]}})
    odd = [line(item_id="odd")]
    assert shop_svc.recheck_voucher(V10, odd, member=MEMBER, payment_method="vietqr") is None
    assert shop_svc.recheck_voucher(V10, lines, member=None, payment_method="vietqr") is None
    assert len(shop.calls) == calls, "nothing asked when the voucher cannot apply anyway"
    shop_svc.merchant = None
    assert shop_svc.recheck_voucher(V10, lines, member=MEMBER, payment_method="vietqr") is None


# Final whole-change review fixes (2026-11-27).


class IgnoringShop(VoucherShop):
    """A POS that takes the voucher slug at create and drops it: the listed price."""

    def percents(self):
        return {}


def test_a_pos_that_ignores_the_hidden_voucher_keeps_the_sale_at_the_listed_price(shop_svc):
    """The guest never heard of the hidden voucher: the price they were told is still right."""
    shop = IgnoringShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    token, order = place(shop_svc, member=MEMBER, points_used=1000)
    assert shop.bodies("/orders")[0]["voucher"] == "h1"
    saved = stored(shop_svc, token, order)
    assert saved["merchant"]["voucher_hidden"] is True
    assert order["payment"]["amount_vnd"] == 34000 and order["payment"]["qr_image"]
    assert shop_svc.payment(token, order["id"])["amount_vnd"] == 34000


def test_a_pos_that_ignores_a_voucher_the_guest_saw_is_not_trusted(shop_svc):
    shop = IgnoringShop(codes={TYPED: metro()})
    connect(shop_svc, shop)
    token, order = place(shop_svc, member=MEMBER, voucher=V10)
    assert shop.bodies("/orders")[0]["voucher"] == "v1"
    assert "voucher_hidden" not in stored(shop_svc, token, order)["merchant"]
    assert order["payment"]["status"] == "review_required"


def test_an_ignored_hidden_voucher_never_asks_more_than_the_guest_was_told(shop_svc):
    """All points: the hidden voucher cut the points at placing; the POS dropping the voucher
    would then ask 4,500 đ where the guest was told 1,000 đ."""
    shop = IgnoringShop(codes={HIDDEN: hidden_offer()})
    with_hidden(shop_svc, shop)
    _, order = place(shop_svc, member=MEMBER, points_used="all")
    assert order["payment"]["status"] == "review_required"


def test_a_voucher_leaving_under_1000_dong_is_never_quoted(shop_svc):
    connect(shop_svc, VoucherShop())
    token = shop_svc.new_session()
    with pytest.raises(ServiceError) as caught:
        shop_svc.quote(token, [line()], "takeaway", member=MEMBER, voucher={**V10, "percent": 98})
    assert (caught.value.code, caught.value.status) == ("voucher_dropped", 409)
    quote = shop_svc.quote(
        token, [line()], "takeaway", member=MEMBER, voucher={**V10, "percent": 97}
    )
    assert quote["payable_vnd"] == 1050
    big = {**V10, "percent": 98}
    assert shop_svc.recheck_voucher(big, [line()], member=MEMBER, payment_method="vietqr") is None


def test_a_point_only_hidden_voucher_locks_the_switch_to_vietqr(shop_svc):
    offer = hidden_offer(voucherPaymentMethods=[{"paymentMethod": "point"}])
    shop = VoucherShop(codes={HIDDEN: offer})
    with_hidden(shop_svc, shop)
    token, order = place(shop_svc, member=MEMBER, payment_method="xu")
    assert shop.bodies("/orders")[0]["voucher"] == "h1"
    assert stored(shop_svc, token, order)["merchant"]["voucher_methods"] == ["point"]
    with pytest.raises(ServiceError) as caught:
        shop_svc.switch_payment(token, order["id"], "vietqr")
    assert caught.value.code == "voucher_method_locked"


def test_the_group_voucher_switch_turns_the_eligible_lookup_off(shop_svc):
    shop = VoucherShop(codes={TYPED: metro()}, eligible=[raw_voucher(slug="vip1", value=20)])
    connect(shop_svc, shop)
    shop_svc.merchant.group_vouchers_enabled = False
    result = shop_svc.voucher_options([line()], member=MEMBER, code=None, payment_method="vietqr")
    assert result == {"options": [], "code_error": None}
    result = shop_svc.voucher_options([line()], member=MEMBER, code=TYPED, payment_method="vietqr")
    assert [o["slug"] for o in result["options"]] == ["v1"], "a typed code still works"
    assert shop.bodies("/voucher/order/eligible") == []


def test_a_refusal_that_echoes_the_code_never_reaches_the_log(shop_svc, caplog):
    caplog.set_level(logging.DEBUG, logger="trendcoffee")
    refusal = (400, f"Voucher {TYPED.upper()} has no remaining usage")
    shop = VoucherShop(codes={TYPED: metro()}, refusals={"v1": refusal})
    connect(shop_svc, shop)
    shop_svc.voucher_options([line()], member=MEMBER, code=TYPED, payment_method="vietqr")
    assert "no remaining usage" in caplog.text
    assert TYPED not in caplog.text.lower()
    # A code typed with spaces around it, echoed next to punctuation.
    caplog.clear()
    shop.refusals["v1"] = (400, f"Voucher {TYPED.upper()}: has expired")
    shop_svc.voucher_options([line()], member=MEMBER, code=f" {TYPED} ", payment_method="vietqr")
    assert "has expired" in caplog.text
    assert TYPED not in caplog.text.lower()


def test_a_typed_voucher_titled_with_its_code_gets_a_plain_title(shop_svc):
    """A private code must never reach the screen or Trend's voice through its title."""
    for title in (TYPED, f"Mã {TYPED.upper()} giảm 10%"):
        shop = VoucherShop(codes={TYPED: metro(title=title)})
        connect(shop_svc, shop)
        result = shop_svc.voucher_options(
            [line()], member=MEMBER, code=TYPED, payment_method="vietqr"
        )
        assert result["options"][0]["title"] == "Mã giảm giá", title
        assert TYPED not in json.dumps(result).lower()
    # A group voucher the member is offered anyway keeps its own public title.
    public = raw_voucher(code="VIP20", slug="vip1", title="VIP20", value=20)
    shop = VoucherShop(codes={"VIP20": public}, eligible=[public])
    connect(shop_svc, shop)
    result = shop_svc.voucher_options(
        [line()], member=MEMBER, code="VIP20", payment_method="vietqr"
    )
    assert [(o["title"], o["source"]) for o in result["options"]] == [("VIP20", "typed")]
