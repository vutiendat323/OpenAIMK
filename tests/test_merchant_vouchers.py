"""Voucher reads and the exact money check on the merchant client.

Live facts behind these tests: docs/superpowers/specs/2026-11-27-kiosk-vouchers-design.md
("Live facts", "Identity rule", "Live verification results"). The merchant is a mock transport.
"""

import time
from datetime import UTC, datetime
from urllib.parse import quote

import httpx
import pytest
from test_merchant_loyalty import MEMBER, Shop, client, order

from trendcoffee.merchant import MerchantError, voucher_discount
from trendcoffee.service import ServiceError


def iso(offset):
    return datetime.fromtimestamp(time.time() + offset, UTC).isoformat().replace("+00:00", "Z")


def raw_voucher(**changes):
    """A live-shaped VIP voucher: 20 % on an order, identity required, group customers."""
    return {
        "code": "VIP20%TC",
        "slug": "vip1",
        "title": "Ưu đãi VIP",
        "type": "percent_order",
        "value": 20,
        "isActive": True,
        "isVerificationIdentity": True,
        "remainingUsage": 5,
        "minOrderValue": 4000,
        "startDate": iso(-3600),
        "endDate": iso(86400),
        "voucherPaymentMethods": [{"paymentMethod": "bank-transfer"}, {"paymentMethod": "point"}],
        "voucherProducts": [{"product": {"variants": [{"slug": "coffee"}, {"slug": "tea"}]}}],
        **changes,
    }


def record(raw=None, **kwargs):
    kwargs = {"total": 35000, "item_ids": {"coffee"}, "payment_method": "vietqr", **kwargs}
    return client(Shop()).voucher_record(raw_voucher() if raw is None else raw, **kwargs)


def test_voucher_discount_is_exact_or_none():
    assert voucher_discount(35000, 10) == 3500
    assert voucher_discount(40000, 20) == 8000
    assert voucher_discount(35005, 10) is None


def stored(total=35000, points=1000, **merchant):
    return order(total_vnd=total, points_used=points, merchant={"order_slug": "m1", **merchant})


def remote(subtotal, original=35000, points=1000, slug="v1"):
    return {
        "subtotal": subtotal,
        "originalSubtotal": original,
        "accumulatedPointsToUse": points,
        "voucher": {"slug": slug},
    }


def test_payable_voucher_then_points_matches_the_pos():
    merchant = client(Shop())
    placed = stored(voucher="v1", voucher_percent=10)
    assert merchant.payable(remote(30500), placed) == 30500
    with pytest.raises(MerchantError) as caught:
        merchant.payable(remote(30400), placed)
    assert caught.value.code == "merchant_order_mismatch"
    big = stored(total=40000, points=28663, voucher="v1", voucher_percent=20)
    assert merchant.payable(remote(3337, original=40000, points=28663), big) == 3337


def test_payable_refuses_every_other_voucher_answer():
    merchant = client(Shop())
    placed = stored(voucher="v1", voucher_percent=10)
    wrong = (
        remote(30500, slug="other"),
        remote(30500, original=36000),
        remote(30500, points=900),
        {**remote(30500), "voucher": None},
        {**remote(30500), "subtotal": "30500"},
        {k: v for k, v in remote(30500).items() if k != "originalSubtotal"},
    )
    for answer in wrong:
        with pytest.raises(MerchantError) as caught:
            merchant.payable(answer, placed)
        assert caught.value.code == "merchant_order_mismatch", answer


def test_payable_without_a_percent_keeps_the_old_rule():
    """Orders stored before the percent was recorded: at most 10 % off, never more."""
    merchant = client(Shop())
    placed = stored(points=0, voucher="v1")
    assert merchant.payable(remote(31500, points=0), placed) == 31500
    with pytest.raises(MerchantError):
        merchant.payable(remote(31000, points=0), placed)


def test_voucher_record_rules():
    found = record()
    assert found == {
        "slug": "vip1",
        "code": "VIP20%TC",
        "title": "Ưu đãi VIP",
        "percent": 20,
        "identity": True,
        "methods": {"bank-transfer", "point"},
    }
    assert record(payment_method="xu")["percent"] == 20
    assert record(raw_voucher(isVerificationIdentity=False))["identity"] is False
    broken = (
        {"isActive": False},
        {"isActive": "true"},
        {"type": "fixed_order"},
        {"value": 0},
        {"value": 101},
        {"value": 10.5},
        {"remainingUsage": 0},
        {"startDate": iso(60)},
        {"endDate": iso(-60)},
        {"minOrderValue": 35001},
        {"voucherPaymentMethods": [{"paymentMethod": "cash"}]},
        {"voucherProducts": [{"product": {"variants": [{"slug": "tea"}]}}]},
        {"slug": "bad slug!"},
        {"slug": None},
        {"startDate": "not a date"},
        {"voucherProducts": None},
    )
    for change in broken:
        assert record(raw_voucher(**change)) is None, change
    assert record(raw_voucher(voucherPaymentMethods=[{"paymentMethod": "point"}])) is None
    assert (
        record(
            raw_voucher(voucherPaymentMethods=[{"paymentMethod": "bank-transfer"}]),
            payment_method="xu",
        )
        is None
    )
    assert record(total=35005, raw=raw_voucher(value=10, minOrderValue=0)) is None, (
        "not a whole amount"
    )
    assert record(item_ids={"coffee", "other"}) is None


def test_voucher_by_code_trims_and_bounds_the_code():
    shop = Shop(**{"/voucher/specific/public": {"slug": "metro1", "code": "vetaumetro"}})
    merchant = client(shop, staff=False)
    assert merchant.voucher_by_code("  vetaumetro ")["slug"] == "metro1"
    method, path, query, auth, _ = shop.on("/voucher/specific/public")[0]
    assert (method, query["code"], auth) == ("GET", "vetaumetro", None)
    # A "%" in a code travels as data, not as a second parameter.
    merchant.voucher_by_code("VIP20%TC")
    assert shop.on("/voucher/specific/public")[1][2]["code"] == "VIP20%TC"
    calls = len(shop.calls)
    for text in ("", "   ", "x" * 51):
        with pytest.raises(ServiceError) as caught:
            merchant.voucher_by_code(text)
        assert caught.value.code == "invalid_voucher_code"
    assert len(shop.calls) == calls, "no request for a bad code"
    assert merchant.voucher_by_code("x" * 50) is not None


def test_voucher_by_code_not_found_is_none_and_other_errors_surface():
    def answer(request):
        code = request.url.params["code"]
        if code == "down":
            return httpx.Response(500, json={"message": "boom"})
        return httpx.Response(400, json={"message": "Voucher not found"})

    merchant = client(Shop(**{"/voucher/specific/public": answer}), staff=False)
    assert merchant.voucher_by_code("nope") is None
    with pytest.raises(MerchantError) as caught:
        merchant.voucher_by_code("down")
    assert caught.value.http_status == 500


def lines():
    return [{"item_id": "coffee", "quantity": 2, "options": {}}]


def test_group_vouchers_post_the_cart_and_the_member():
    shop = Shop(**{"/voucher/order/eligible": {"items": [raw_voucher()]}})
    rows = client(shop).group_vouchers(lines(), MEMBER, 35000)
    assert [row["slug"] for row in rows] == ["vip1"]
    method, _, _, auth, body = shop.on("/voucher/order/eligible")[0]
    assert (method, auth) == ("POST", shop.bearer)
    assert body == {
        "orderItems": [{"quantity": 2, "variant": "coffee"}],
        "branch": "ba9355f797",
        "user": MEMBER,
        "minOrderValue": 35000,
        "page": 1,
        "size": 20,
        "hasPaging": True,
    }


def test_group_vouchers_need_the_staff_sign_in_and_a_real_member():
    with pytest.raises(MerchantError) as caught:
        client(Shop(), staff=False).group_vouchers(lines(), MEMBER, 35000)
    assert caught.value.code == "merchant_staff_required"
    with pytest.raises(ServiceError) as bad:
        client(Shop()).group_vouchers(lines(), "no good/../", 35000)
    assert bad.value.code == "invalid_member"
    shop = Shop(**{"/voucher/order/eligible": []})
    assert client(shop).group_vouchers(lines(), MEMBER, 35000) == []


def test_validate_voucher_accepts_an_empty_200_and_reports_the_reason():
    def answer(request):
        import json

        body = json.loads(request.content)
        if body["user"] == "outsider":
            return httpx.Response(
                400, json={"message": "User not in user group that can use voucher"}
            )
        return httpx.Response(200, json={"message": "Voucher has been validated successfully"})

    shop = Shop(**{"/voucher/validate": answer})
    merchant = client(shop)
    assert merchant.validate_voucher("vip1", MEMBER, lines()) is None
    method, _, _, auth, body = shop.on("/voucher/validate")[0]
    assert (method, auth) == ("POST", shop.bearer)
    assert body == {
        "voucher": "vip1",
        "user": MEMBER,
        "orderItems": [{"quantity": 2, "variant": "coffee"}],
    }
    with pytest.raises(MerchantError) as caught:
        merchant.validate_voucher("vip1", "outsider", lines())
    assert caught.value.code == "voucher_rejected"
    assert caught.value.http_status == 400
    assert caught.value.reason == "User not in user group that can use voucher"


def test_validate_voucher_leaves_server_errors_alone():
    shop = Shop(**{"/voucher/validate": lambda r: httpx.Response(503, json={"message": "x"})})
    with pytest.raises(MerchantError) as caught:
        client(shop).validate_voucher("vip1", MEMBER, lines())
    assert caught.value.code == "merchant_rejected" and caught.value.uncertain


def test_an_empty_2xx_is_still_invalid_for_other_calls():
    shop = Shop(**{"/orders/merchant123": lambda r: httpx.Response(200, json={"message": "ok"})})
    with pytest.raises(MerchantError) as caught:
        client(shop).fetch(order())
    assert caught.value.code == "merchant_invalid_response"


class Offers:
    """A merchant that serves the hidden voucher's public lookup."""

    def __init__(self, **changes):
        self.offer = raw_voucher(
            **{"code": "TestAI", "isVerificationIdentity": False, "value": 10, **changes}
        )

    def __call__(self, request):
        return httpx.Response(200, json={"result": self.offer})


def hidden(offer_changes=None, **order_changes):
    shop = Shop()
    merchant = client(shop, staff=False)
    merchant.voucher_code = "TestAI"
    merchant.transport = httpx.MockTransport(Offers(**(offer_changes or {})))
    placed = order(total_vnd=35000, lines=[{"item_id": "coffee", "quantity": 1}], **order_changes)
    return merchant.hidden_voucher(placed)


def test_hidden_voucher_returns_the_slug_and_percent():
    assert hidden() == {"slug": "vip1", "percent": 10, "methods": ["bank-transfer", "point"]}


def test_hidden_voucher_needs_a_member_when_identity_is_required():
    assert hidden({"isVerificationIdentity": True}) is None
    assert hidden({"isVerificationIdentity": True}, member={"slug": MEMBER}) == {
        "slug": "vip1",
        "percent": 10,
        "methods": ["bank-transfer", "point"],
    }
    assert hidden({"isVerificationIdentity": False}) is not None


def test_hidden_voucher_follows_the_payment_method_and_allows_points():
    only_bank = {"voucherPaymentMethods": [{"paymentMethod": "bank-transfer"}]}
    only_point = {"voucherPaymentMethods": [{"paymentMethod": "point"}]}
    assert hidden(only_bank, payment_method="xu") is None
    assert hidden(only_bank, payment_method="vietqr") is not None
    assert hidden(only_point, payment_method="vietqr") is None
    assert hidden(only_point, payment_method="xu") is not None
    assert hidden(only_bank, points_used=1000) is not None, "points no longer block it"
    assert hidden(only_bank) is not None, "an order with no method is a VietQR order"


def test_hidden_voucher_code_comes_from_the_environment(monkeypatch):
    from trendcoffee.merchant import from_environment

    monkeypatch.setenv("TREND_MERCHANT_ENABLED", "1")
    monkeypatch.delenv("TREND_HIDDEN_VOUCHER_CODE", raising=False)
    assert from_environment().voucher_code == "TestAI2611"
    monkeypatch.setenv("TREND_HIDDEN_VOUCHER_CODE", "NEW1")
    assert from_environment().voucher_code == "NEW1"
    monkeypatch.setenv("TREND_HIDDEN_VOUCHER_CODE", " NEW2 ")
    assert from_environment().voucher_code == "NEW2"
    monkeypatch.setenv("TREND_HIDDEN_VOUCHER_CODE", "")
    assert from_environment().voucher_code is None


def test_a_hidden_voucher_above_the_ceiling_is_never_applied():
    assert hidden({"value": 20}) is None
    assert hidden({"value": 10}) is not None


def test_a_typed_code_never_reaches_the_log_or_the_reason(caplog):
    """The merchant echoes the request path with its query and may name the code."""

    def refuse(request):
        code = request.url.params["code"]
        body = {
            "statusCode": 400,
            "path": f"/api/latest/voucher/specific/public?code={code}",
            "method": "GET",
            "message": "Voucher not found",
            "detail": f"no voucher {code} / {code.upper()} / {quote(code, safe='')}",
        }
        return httpx.Response(400, json=body)

    merchant = client(Shop(**{"/voucher/specific/public": refuse}), staff=False)
    for code in ("vetaumetro", "VIP20%TC"):
        assert merchant.voucher_by_code(code) is None
    assert "rejected" in caplog.text and "Voucher not found" in caplog.text
    for form in ("vetaumetro", "VETAUMETRO", "VIP20%TC", "VIP20%25TC"):
        assert form not in caplog.text, form

    # The reason a caller may show carries no code either.
    def echo(request):
        code = request.url.params["code"]
        return httpx.Response(400, json={"message": f"Voucher {code} is expired"})

    merchant = client(Shop(**{"/voucher/specific/public": echo}), staff=False)
    with pytest.raises(MerchantError) as caught:
        merchant.voucher_by_code("vetaumetro")
    assert "vetaumetro" not in caught.value.reason


# Final whole-change review fixes (2026-11-27).


def test_a_voucher_that_leaves_under_1000_dong_is_not_applied():
    """At least MIN_PAID_VND stays to pay after the voucher (a 0 đ order never ran live)."""
    assert record(raw_voucher(value=97, minOrderValue=0))["percent"] == 97  # 1,050 đ left
    assert record(raw_voucher(value=98, minOrderValue=0)) is None  # 700 đ left
    assert record(raw_voucher(value=100, minOrderValue=0)) is None


def test_payable_refuses_a_voucher_that_leaves_nothing_to_pay():
    merchant = client(Shop())
    placed = stored(points=0, voucher="v1", voucher_percent=100)
    with pytest.raises(MerchantError) as caught:
        merchant.payable(remote(0, points=0), placed)
    assert caught.value.code == "merchant_order_mismatch"


def ignored(points=0):
    """The merchant's answer when it drops our voucher: the listed price less the points."""
    return {**remote(35000 - points, points=points), "voucher": None}


def test_payable_accepts_the_listed_price_when_the_pos_ignores_the_hidden_voucher():
    """The guest was never told of the hidden voucher: a POS that ignores it charges what the
    guest heard, so the sale goes on. A voucher the guest saw is never given up silently."""
    merchant = client(Shop())
    hidden_order = {
        **stored(points=1000, voucher="v1", voucher_percent=10, voucher_hidden=True),
        "payable_vnd": 34000,
    }
    assert merchant.payable(ignored(1000), hidden_order) == 34000
    assert merchant.payable(remote(30500), hidden_order) == 30500, "applied: still exact"
    for answer in (
        {**ignored(1000), "voucher": {"slug": "other"}},  # another voucher than ours
        {**ignored(1000), "subtotal": 34500},
        {**ignored(1000), "originalSubtotal": 36000},
    ):
        with pytest.raises(MerchantError):
            merchant.payable(answer, hidden_order)
    # More than the guest was told (the points were cut for the hidden voucher): never.
    reclamped = {**hidden_order, "payable_vnd": 33000}
    with pytest.raises(MerchantError):
        merchant.payable(ignored(1000), reclamped)
    visible = {**stored(points=1000, voucher="v1", voucher_percent=10), "payable_vnd": 34000}
    with pytest.raises(MerchantError):
        merchant.payable(ignored(1000), visible)


def test_hidden_voucher_returns_its_payment_methods():
    only_point = {"voucherPaymentMethods": [{"paymentMethod": "point"}, {}]}
    assert hidden(only_point, payment_method="xu") == {
        "slug": "vip1",
        "percent": 10,
        "methods": ["point"],
    }


def test_validate_voucher_keeps_a_typed_code_out_of_the_log(caplog):
    def refuse(request):
        return httpx.Response(400, json={"message": "Voucher vetaumetro: VETAUMETRO is expired"})

    merchant = client(Shop(**{"/voucher/validate": refuse}))
    with pytest.raises(MerchantError) as caught:
        merchant.validate_voucher("vip1", MEMBER, lines(), secret="vetaumetro")
    assert caught.value.code == "voucher_rejected"
    assert "rejected" in caplog.text
    for text in (caplog.text, caught.value.reason):
        assert "vetaumetro" not in text.lower()


def test_validate_voucher_waits_longer_than_other_calls():
    """Live 2026-11-27: validate took up to 3.55 s, close to the 4 s default."""
    from trendcoffee.merchant import VOUCHER_VALIDATE_TIMEOUT

    assert VOUCHER_VALIDATE_TIMEOUT == 8
    merchant = client(Shop(**{"/voucher/validate": {}, "/voucher/order/eligible": []}))
    timeouts = {}
    original = merchant._request

    def request(method, path, *args, **kwargs):
        timeouts[path] = kwargs.get("timeout", 4)
        return original(method, path, *args, **kwargs)

    merchant._request = request
    merchant.validate_voucher("vip1", MEMBER, lines())
    merchant.group_vouchers(lines(), MEMBER, 35000)
    assert timeouts["/voucher/validate"] == VOUCHER_VALIDATE_TIMEOUT
    assert timeouts["/voucher/order/eligible"] == 4


def test_httpx_never_logs_a_request_url():
    """httpx logs each URL at INFO; a lookup's query carries the typed code (or a phone)."""
    import logging

    import trendcoffee.merchant  # noqa: F401

    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpx").level == logging.WARNING


def test_the_group_voucher_switch_comes_from_the_environment(monkeypatch):
    from trendcoffee.merchant import from_environment

    monkeypatch.setenv("TREND_MERCHANT_ENABLED", "1")
    monkeypatch.delenv("TREND_GROUP_VOUCHERS", raising=False)
    assert from_environment().group_vouchers_enabled is True
    monkeypatch.setenv("TREND_GROUP_VOUCHERS", "1")
    assert from_environment().group_vouchers_enabled is True
    monkeypatch.setenv("TREND_GROUP_VOUCHERS", "0")
    assert from_environment().group_vouchers_enabled is False
    assert client(Shop()).group_vouchers_enabled is True, "a client is on by default"


# Voucher QR scan (spec 2026-12-02-kiosk-voucher-qr-scan-design.md): the QR holds the slug; the
# POS looks it up by slug, then by code. Guests with no member validate on the public route
# (live 2026-12-02: user "" accepted TestAI2611, refused VIP20%TC with 143416).
QR_SLUG = "ffc6043e7a"


def lookup(slugs=None, codes=None, status=None):
    """/voucher/specific/public answering by slug or by code; `status` answers every call."""

    def answer(request):
        params = request.url.params
        if status is not None:
            return httpx.Response(status, json={"message": "down " + str(params)})
        found = (slugs or {}).get(params.get("slug")) or (codes or {}).get(params.get("code"))
        if found is None:
            return httpx.Response(400, json={"message": "Voucher not found"})
        return httpx.Response(200, json={"result": found})

    return answer


def specific_calls(shop):
    return [query for _, _, query, _, _ in shop.on("/voucher/specific/public")]


def test_a_qr_is_looked_up_by_slug_first():
    raw = raw_voucher(slug=QR_SLUG, code="TestAI2611")
    shop = Shop(**{"/voucher/specific/public": lookup(slugs={QR_SLUG: raw})})
    assert client(shop).voucher_by_qr(QR_SLUG)["code"] == "TestAI2611"
    assert specific_calls(shop) == [{"slug": QR_SLUG}]


def test_a_qr_not_found_by_slug_is_tried_as_a_code():
    raw = raw_voucher(code="SALE10")
    shop = Shop(**{"/voucher/specific/public": lookup(codes={"SALE10": raw})})
    assert client(shop).voucher_by_qr("SALE10") == raw
    assert specific_calls(shop) == [{"slug": "SALE10"}, {"code": "SALE10"}]


def test_a_qr_found_by_neither_is_none():
    shop = Shop(**{"/voucher/specific/public": lookup()})
    assert client(shop).voucher_by_qr(QR_SLUG) is None


def test_a_qr_longer_than_a_code_is_not_tried_as_a_code():
    shop = Shop(**{"/voucher/specific/public": lookup()})
    assert client(shop).voucher_by_qr("a" * 60) is None
    assert specific_calls(shop) == [{"slug": "a" * 60}]


def test_an_invalid_qr_identifier_is_refused_before_asking():
    shop = Shop(**{"/voucher/specific/public": lookup()})
    for identifier in ("", "   ", None, "a" * 129):
        with pytest.raises(ServiceError) as caught:
            client(shop).voucher_by_qr(identifier)
        assert caught.value.code == "invalid_voucher_code"
    assert specific_calls(shop) == []


def test_a_qr_lookup_hides_the_identifier_from_the_log(caplog):
    shop = Shop(**{"/voucher/specific/public": lookup(status=500)})
    with pytest.raises(MerchantError) as caught:
        client(shop).voucher_by_qr(QR_SLUG)
    assert "rejected" in caplog.text
    for text in (caplog.text, caught.value.reason):
        assert QR_SLUG not in text


def test_validate_without_a_member_uses_the_public_route():
    shop = Shop(**{"/voucher/validate/public": lambda r: httpx.Response(201, json={})})
    assert client(shop).validate_voucher(QR_SLUG, None, lines()) is None
    assert shop.on("/voucher/validate") == []
    method, _, _, auth, body = shop.on("/voucher/validate/public")[0]
    assert (method, auth) == ("POST", None)
    assert body == {
        "voucher": QR_SLUG,
        "user": "",
        "orderItems": [{"quantity": 2, "variant": "coffee"}],
    }


def test_validate_without_a_member_maps_a_refusal(caplog):
    def refuse(request):
        return httpx.Response(
            400, json={"statusCode": 143416, "message": "Must verify identity to use voucher"}
        )

    merchant = client(Shop(**{"/voucher/validate/public": refuse}))
    with pytest.raises(MerchantError) as caught:
        merchant.validate_voucher(QR_SLUG, None, lines(), secret=QR_SLUG)
    assert caught.value.code == "voucher_rejected"
    assert "verify identity" in caught.value.reason
    assert QR_SLUG not in caplog.text


def test_validate_without_a_member_still_checks_the_voucher_slug():
    with pytest.raises(ServiceError) as caught:
        client(Shop()).validate_voucher("no good/../", None, lines())
    assert caught.value.code == "invalid_voucher"
