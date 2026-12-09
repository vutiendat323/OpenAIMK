"""Members, points, best sellers and Xu through the merchant's staff routes.

Live facts behind these tests: docs/superpowers/specs/2026-11-26-kiosk-loyalty-xu-design.md
("Live facts" and "Live verification results"). No requests reach the real coffee shop.
"""

import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from test_merchant import remote_order
from test_merchant_staff import PASSWORD, PHONE, SLUG, jwt

from trendcoffee.merchant import (
    XU_ALREADY_PAID,
    XU_NOT_OWNER,
    XU_NOT_PAYABLE,
    XU_TOKEN_REFUSED,
    MerchantClient,
    MerchantError,
    StaffLogin,
    normalize_phone,
)
from trendcoffee.service import ServiceError, now_iso

MEMBER = "member1"


class Shop:
    """A merchant fake that signs the kiosk in and answers the loyalty routes."""

    def __init__(self, **answers):
        self.calls = []  # (method, path, query, bearer, body)
        self.answers = answers  # path -> result or callable(request) -> httpx.Response
        self.token = jwt(int(time.time()) + 3600)

    def __call__(self, request):
        path = request.url.path.removeprefix("/api/latest")
        auth = request.headers.get("authorization")
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, dict(request.url.params), auth, body))
        if path == "/auth/login":
            return httpx.Response(200, json={"result": {"accessToken": self.token}})
        if path == "/auth/profile":
            return httpx.Response(200, json={"result": {"slug": SLUG}})
        answer = self.answers.get(path, {})
        if callable(answer):
            return answer(request)
        return httpx.Response(200, json={"result": answer})

    def on(self, path):
        return [c for c in self.calls if c[1] == path]

    @property
    def bearer(self):
        return "Bearer " + self.token


def client(shop, staff=True):
    login = StaffLogin(PHONE, PASSWORD) if staff else None
    return MerchantClient(transport=httpx.MockTransport(shop), staff=login)


def user(phone, first="", points=None):
    row = {"slug": "u" + phone[-3:], "phonenumber": phone, "firstName": first}
    if points is not None:
        row["accumulatedPoint"] = {"totalPoints": points}
    return row


def order(**changes):
    return {
        "id": "ord1",
        "fulfillment": "takeaway",
        "lines": [{"item_id": "coffee", "quantity": 2, "options": {}}],
        "total_vnd": 7000,
        "created_at": now_iso(),
        "merchant": {"order_slug": "merchant123"},
        **changes,
    }


def test_phone_forms_are_normalised():
    for text in ("0912 000 185", "+84 912 000 185", "84912000185", "0912.000.185", "0912-000-185"):
        assert normalize_phone(text) == "0912000185"
    for text in ("12345", "0169000185", "", "09120001851", "abc"):
        with pytest.raises(ServiceError) as caught:
            normalize_phone(text)
        assert caught.value.code == "invalid_phone"


def test_a_member_matches_only_the_exact_number():
    rows = [user("0912000185", "Nguyễn Văn An", 1288), user("0912000189", "Bình", 5)]
    shop = Shop(**{"/user": {"items": rows}})
    merchant = client(shop)
    assert merchant.find_member("0912000185") == {"slug": "u185", "label": "An", "points": 1288}
    assert merchant.find_member("0912000180") is None
    method, path, query, auth, _ = shop.on("/user")[0]
    assert (method, query["role"], query["phonenumber"]) == ("GET", "CUSTOMER", "0912000185")
    assert auth == shop.bearer


def test_a_member_answer_may_be_a_bare_list():
    shop = Shop(**{"/user": [user("0912000185", "An", 3)]})
    assert client(shop).find_member("0912000185")["points"] == 3


def test_the_member_label_is_the_given_name_or_masked():
    shop = Shop(
        **{
            "/user": {
                "items": [
                    user("0912000185", "Nguyễn Văn An", 1288),
                    user("0912000186", "", None),
                    user("0912000187", "   ", None),
                ]
            }
        }
    )
    merchant = client(shop)
    assert merchant.find_member("0912000185")["label"] == "An"
    masked = merchant.find_member("0912000186")
    assert masked == {"slug": "u186", "label": "Thành viên ···186", "points": 0}
    assert merchant.find_member("0912000187")["label"] == "Thành viên ···187"


def test_a_given_name_with_digits_is_never_shown():
    """A firstName like "Khách 0912000188" would show a number on screen (final review
    2026-11-26): a last word with a digit falls back to the masked label."""
    shop = Shop(
        **{
            "/user": {
                "items": [
                    user("0912000188", "Khách 0912000188", 10),
                    user("0912000189", "An2", 10),
                ]
            }
        }
    )
    merchant = client(shop)
    assert merchant.find_member("0912000188")["label"] == "Thành viên ···188"
    assert merchant.find_member("0912000189")["label"] == "Thành viên ···189"


def test_member_calls_need_the_staff_sign_in():
    shop = Shop()
    merchant = client(shop, staff=False)
    for call in (
        lambda: merchant.find_member("0912000185"),
        lambda: merchant.usual_items(MEMBER, {"a"}),
        lambda: merchant.best_sellers(),
        lambda: merchant.apply_points(order(), 1000),
    ):
        with pytest.raises(MerchantError) as caught:
            call()
        assert caught.value.code == "merchant_staff_required"
    assert shop.calls == []


def test_a_wrong_phone_never_reaches_the_merchant():
    shop = Shop()
    with pytest.raises(ServiceError) as caught:
        client(shop).find_member("123")
    assert caught.value.code == "invalid_phone" and shop.calls == []


def test_usual_items_are_the_most_ordered_drinks_still_on_the_menu():
    def row(*items):
        return {"orderItems": [{"variant": {"slug": s}, "quantity": q} for s, q in items]}

    rows = [row(("latte", 2), ("gone", 9))] * 4  # latte 8, gone 36
    rows += [row(("tea", 1), ("matcha", 3), ("cake", 1))] * 8  # tea 8, matcha 24, cake 8
    rows += [row(("mocha", 1))] * 8  # mocha 8
    assert len(rows) == 20
    shop = Shop(**{"/orders": {"items": rows}})
    merchant = client(shop)
    catalog = {"latte", "tea", "matcha", "cake", "mocha"}
    assert merchant.usual_items(MEMBER, catalog) == ["matcha", "latte", "tea"]
    assert merchant.usual_items(MEMBER, catalog, limit=1) == ["matcha"]
    assert merchant.usual_items(MEMBER, {"nothing"}) == []
    _, _, query, auth, _ = shop.on("/orders")[0]
    assert query["owner"] == MEMBER and query["size"] == "20" and query["order"] == "DESC"
    assert auth == shop.bearer


def test_xu_balance_is_the_result_points_of_balance():
    """The Trend web app reads a member's Xu as `result.points` of GET /balance?userSlug=
    (its use-balance hook, 2026-11-28); the menu greets the member with it."""
    shop = Shop(**{"/balance": {"points": 50000}})
    merchant = client(shop)
    assert merchant.xu_balance(MEMBER) == 50000
    _, _, query, auth, _ = shop.on("/balance")[0]
    assert query == {"userSlug": MEMBER} and auth == shop.bearer


def test_xu_balance_accepts_the_number_shapes_trend_sends():
    """Live 2026-11-28: GET /balance answered {createdAt, points, slug} and `points` was not a
    plain int, so the greeting showed no Xu. Numbers, decimals and numeric strings count; a
    fraction is cut down so the kiosk never shows more than the member has."""
    for points, expected in (
        (50000, 50000),
        (0, 0),
        (50000.0, 50000),
        ("50000", 50000),
        ("50000.00", 50000),
        (12.7, 12),
        ("12.70", 12),
    ):
        shop = Shop(**{"/balance": {"slug": MEMBER, "points": points, "createdAt": "x"}})
        assert client(shop).xu_balance(MEMBER) == expected, points


def test_an_odd_xu_balance_is_none():
    for answer in (
        {},
        {"points": None},
        {"points": "abc"},
        {"points": "NaN"},
        {"points": -1},
        {"points": "-5"},
        {"points": True},
        {"points": [5]},
    ):
        assert client(Shop(**{"/balance": answer})).xu_balance(MEMBER) is None, answer


def test_an_odd_xu_balance_logs_only_the_field_names(caplog):
    """So an unexpected /balance shape can be found from the log: names, never values."""
    with caplog.at_level("WARNING"):
        assert (
            client(Shop(**{"/balance": {"coins": 7, "owner": "secretvalue"}})).xu_balance(MEMBER)
            is None
        )
    text = caplog.text
    assert "coins" in text and "owner" in text
    assert "secretvalue" not in text and MEMBER not in text


def test_an_unreadable_points_value_logs_its_type_never_its_value(caplog):
    with caplog.at_level("WARNING"):
        assert client(Shop(**{"/balance": {"points": "12abc34"}})).xu_balance(MEMBER) is None
    assert "points is a str" in caplog.text and "12abc34" not in caplog.text


def test_xu_balance_needs_the_staff_sign_in_and_a_slug():
    with pytest.raises(MerchantError):
        client(Shop(), staff=False).xu_balance(MEMBER)
    with pytest.raises(ServiceError):
        client(Shop()).xu_balance("../user")


def top_row(product, quantity, day):
    return {"product": {"slug": product}, "totalQuantity": quantity, "date": day}


def test_best_sellers_sum_the_daily_rows_by_product():
    rows = [
        top_row("productA", 5, "d1"),
        top_row("productB", 4, "d1"),
        top_row("productB", 3, "d2"),
    ]
    shop = Shop(**{"/product-analysis/top-sell/branch/ba9355f797": {"items": rows}})
    merchant = client(shop)
    assert merchant.best_sellers() == ["productB", "productA"]
    assert merchant.best_sellers() == ["productB", "productA"]
    assert len(shop.on("/product-analysis/top-sell/branch/ba9355f797")) == 1
    _, _, query, auth, _ = shop.on("/product-analysis/top-sell/branch/ba9355f797")[0]
    today = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    assert query["endDate"] == today.isoformat()
    assert query["startDate"] == (today - timedelta(days=6)).isoformat()
    assert query["type"] == "day" and query["hasPaging"] == "true" and auth == shop.bearer


def test_best_sellers_are_asked_again_after_ten_minutes(monkeypatch):
    rows = [top_row("productA", 1, "d1")]
    path = "/product-analysis/top-sell/branch/ba9355f797"
    shop = Shop(**{path: {"items": rows}})
    merchant = client(shop)
    merchant.best_sellers()
    clock = time.monotonic() + 601
    monkeypatch.setattr("trendcoffee.merchant.time.monotonic", lambda: clock)
    merchant.best_sellers()
    assert len(shop.on(path)) == 2


def test_a_failed_best_seller_lookup_is_not_asked_again_for_a_minute(monkeypatch):
    """While the POS is slow every 'bán chạy' question must not wait for it again (final
    review 2026-11-26): a failure is remembered for 60 s."""
    path = "/product-analysis/top-sell/branch/ba9355f797"
    down = {"on": True}

    def top(request):
        if down["on"]:
            return httpx.Response(500, json={"message": "down"})
        return httpx.Response(200, json={"result": {"items": [top_row("productA", 1, "d1")]}})

    shop = Shop(**{path: top})
    merchant = client(shop)
    for _ in range(3):
        with pytest.raises(MerchantError):
            merchant.best_sellers()
    assert len(shop.on(path)) == 1
    assert len(shop.on("/auth/login")) == 1
    down["on"] = False
    clock = time.monotonic() + 61
    monkeypatch.setattr("trendcoffee.merchant.time.monotonic", lambda: clock)
    assert merchant.best_sellers() == ["productA"]
    assert len(shop.on(path)) == 2


def test_points_are_applied_with_the_staff_token():
    path = "/accumulated-point/order/merchant123/apply-points"
    shop = Shop(**{path: {}})
    assert client(shop).apply_points(order(), 1000) is None
    method, _, _, auth, body = shop.on(path)[0]
    assert (method, auth, body) == ("POST", shop.bearer, {"pointsToUse": 1000})
    for bad in (0, -5, True, "1000"):
        with pytest.raises(ServiceError) as caught:
            client(shop).apply_points(order(), bad)
        assert caught.value.code == "invalid_points"


def test_xu_is_initiated_as_point_qr():
    shop = Shop(**{"/payment/initiate": {}})
    client(shop).initiate(order(payment_method="xu"))
    method, _, _, auth, body = shop.on("/payment/initiate")[0]
    assert (method, auth) == ("POST", shop.bearer)
    assert body == {"orderSlug": "merchant123", "paymentMethod": "point", "pointPaymentType": "qr"}
    client(shop).initiate(order(payment_method="vietqr"))
    client(shop).initiate(order())
    assert [c[4] for c in shop.on("/payment/initiate")[1:]] == [
        {"orderSlug": "merchant123", "paymentMethod": "bank-transfer"}
    ] * 2


def test_xu_without_staff_is_unavailable_and_never_goes_public():
    shop = Shop()
    with pytest.raises(MerchantError) as caught:
        client(shop, staff=False).initiate(order(payment_method="xu"))
    assert caught.value.code == "merchant_xu_unavailable"
    assert shop.calls == []


def paid_by(method, **changes):
    remote = remote_order(subtotal=7000)
    remote["payment"] = {**remote["payment"], "amount": 7000, "paymentMethod": method}
    return {**remote, **changes}


def test_payment_checks_the_method_after_the_amount():
    merchant = client(Shop())
    assert merchant.payment(paid_by("bank-transfer"), order())["qr_image"]
    assert merchant.payment(paid_by("point"), order(payment_method="xu"))["qr_image"]
    for remote, local in (
        (paid_by("point"), order()),
        (paid_by("bank-transfer"), order(payment_method="xu")),
    ):
        with pytest.raises(MerchantError) as caught:
            merchant.payment(remote, local)
        assert caught.value.code == "merchant_payment_mismatch"


def test_the_payable_amount_follows_the_points_used():
    merchant = client(Shop())
    local = order(points_used=1000)
    remote = {"subtotal": 6000, "accumulatedPointsToUse": 1000, "originalSubtotal": 7000}
    assert merchant.payable(remote, local) == 6000
    assert merchant.payable({"subtotal": 7000}, order()) == 7000
    shown = paid_by("bank-transfer", subtotal=6000, accumulatedPointsToUse=1000)
    shown["payment"]["amount"] = 6000
    assert merchant.payment(shown, local)["amount_vnd"] == 6000


def test_an_order_that_lost_its_points_is_a_mismatch():
    """Live 2026-11-26: after cancel-reservation the subtotal is back at 7,000 while the QR
    still asks 6,000."""
    merchant = client(Shop())
    local = order(points_used=1000)
    for remote in (
        {"subtotal": 7000, "accumulatedPointsToUse": 0},
        {"subtotal": 7000, "accumulatedPointsToUse": 1000},
        {"subtotal": 6000},
        {"subtotal": 6000, "accumulatedPointsToUse": 500},
    ):
        with pytest.raises(MerchantError) as caught:
            merchant.payable(remote, local)
        assert caught.value.code == "merchant_order_mismatch"
    stale = paid_by("bank-transfer", subtotal=7000, accumulatedPointsToUse=0)
    with pytest.raises(MerchantError) as caught:
        merchant.payment(stale, local)
    assert caught.value.code == "merchant_order_mismatch"
    with pytest.raises(MerchantError) as caught:  # points the order never asked for
        merchant.payable({"subtotal": 7000, "accumulatedPointsToUse": 1000}, order())
    assert caught.value.code == "merchant_order_mismatch"


def test_the_member_is_the_owner_of_a_staff_order():
    shop = Shop(**{"/orders": remote_order()})
    catalog = {"coffee": {"branch_id": "ba9355f797"}}
    merchant = client(shop)
    merchant.create(order(member={"slug": MEMBER, "label": "An"}), catalog)
    merchant.create(order(), catalog)
    first, second = (c[4] for c in shop.on("/orders"))
    assert (first["owner"], first["approvalBy"]) == (MEMBER, SLUG)
    assert (second["owner"], second["approvalBy"]) == (SLUG, SLUG)


def test_a_member_order_without_staff_goes_public_without_an_owner():
    shop = Shop(**{"/orders/public": remote_order()})
    catalog = {"coffee": {"branch_id": "ba9355f797"}}
    client(shop, staff=False).create(order(member={"slug": MEMBER, "label": "An"}), catalog)
    assert shop.on("/orders/public")[0][4]["owner"] == ""


def test_a_rejection_keeps_the_merchant_reason(caplog):
    def refuse(request):
        return httpx.Response(400, json={"message": "Order not found"})

    shop = Shop(**{"/orders/merchant123": refuse})
    with pytest.raises(MerchantError) as caught:
        client(shop).fetch(order())
    assert caught.value.http_status == 400 and caught.value.reason == "Order not found"
    assert MerchantError("merchant_rejected").reason == ""


def test_the_phone_never_reaches_the_log(caplog):
    """The live merchant echoes the request path and may name the number in its message."""

    def refuse(request):
        body = {
            "statusCode": 400,
            "path": "/api/latest/user?role=CUSTOMER&phonenumber=0912000185",
            "method": "GET",
            "message": "User 0912000185 / 0912 000 185 / +84912000185 / 84.912.000.185 not ok",
        }
        return httpx.Response(400, json=body)

    shop = Shop(**{"/user": refuse})
    with pytest.raises(MerchantError) as caught:
        client(shop).find_member("0912000185")
    assert "rejected" in caplog.text and "not ok" in caplog.text
    for form in ("0912000185", "912000185", "0912 000 185", "84912000185", "84.912.000.185"):
        assert form not in caplog.text and form not in caught.value.reason
    assert shop.token not in caplog.text


# Camera QR (docs/superpowers/specs/2026-11-27-kiosk-camera-qr-design.md, "Live verification
# results"): a member found by the slug of their Trend-app QR, and Xu paid with their payment QR.
QR_TOKEN = "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90"


def test_a_member_is_found_by_the_exact_slug_only():
    rows = [
        {"slug": "u10", "firstName": "Bình", "accumulatedPoint": {"totalPoints": 5}},
        {"slug": "u1", "firstName": "Nguyễn Văn An", "accumulatedPoint": {"totalPoints": 1288}},
    ]
    shop = Shop(**{"/user": {"items": rows}})
    merchant = client(shop)
    assert merchant.find_member_by_slug("u1") == {"slug": "u1", "label": "An", "points": 1288}
    method, _, query, auth, _ = shop.on("/user")[0]
    assert (method, query["role"], query["slug"], auth) == ("GET", "CUSTOMER", "u1", shop.bearer)
    assert merchant.find_member_by_slug("u2") is None


def test_a_member_by_slug_without_a_usable_name_is_a_plain_member():
    rows = [{"slug": "u1"}, {"slug": "u2", "firstName": "Khách 0912000188"}]
    merchant = client(Shop(**{"/user": rows}))
    assert merchant.find_member_by_slug("u1") == {"slug": "u1", "label": "Thành viên", "points": 0}
    assert merchant.find_member_by_slug("u2")["label"] == "Thành viên"


def test_a_bad_slug_never_reaches_the_merchant():
    shop = Shop()
    for bad in ("a b", "x" * 101, "", "a/b", None):
        with pytest.raises(ServiceError) as caught:
            client(shop).find_member_by_slug(bad)
        assert caught.value.code == "invalid_member"
    assert shop.calls == []


def test_a_member_by_slug_needs_the_staff_sign_in():
    shop = Shop()
    with pytest.raises(MerchantError) as caught:
        client(shop, staff=False).find_member_by_slug("u1")
    assert caught.value.code == "merchant_staff_required" and shop.calls == []


def test_the_slug_is_masked_in_a_rejection_log(caplog):
    def refuse(request):
        body = {
            "statusCode": 400,
            "path": "/api/latest/user?role=CUSTOMER&slug=Secret-Slug_9",
            "message": "User secret-slug_9 not ok",
        }
        return httpx.Response(400, json=body)

    shop = Shop(**{"/user": refuse})
    with pytest.raises(MerchantError) as caught:
        client(shop).find_member_by_slug("Secret-Slug_9")
    assert "rejected" in caplog.text and "not ok" in caplog.text
    assert (
        "ecret-slug_9" not in caplog.text.lower()
        and "ecret-slug_9" not in caught.value.reason.lower()
    )


QR_SLUG = "Qr7Secret9"  # the member slug a Trend-app QR carries
CART = [{"item_id": "coffee", "quantity": 1}]


def echoing(status):
    """A rejection that echoes the request path and names the member, as the live one does."""

    def refuse(request):
        body = {
            "statusCode": status,
            "path": f"/api/latest/orders?owner={QR_SLUG}&page=1",
            "message": f"Member {QR_SLUG.lower()} / {QR_SLUG} not ok",
        }
        return httpx.Response(status, json=body)

    return refuse


@pytest.mark.parametrize(
    ("path", "call"),
    [
        ("/orders", lambda merchant: merchant.usual_items(QR_SLUG, {"coffee"})),
        ("/voucher/order/eligible", lambda merchant: merchant.group_vouchers(CART, QR_SLUG, 1)),
        ("/voucher/validate", lambda merchant: merchant.validate_voucher("vip1", QR_SLUG, CART)),
        (
            "/orders",
            lambda merchant: merchant.create(
                order(member={"slug": QR_SLUG, "label": "An"}),
                {"coffee": {"branch_id": "ba9355f797"}},
            ),
        ),
    ],
    ids=["usual_items", "group_vouchers", "validate_voucher", "create"],
)
@pytest.mark.parametrize("status", [400, 500])
def test_a_member_slug_never_reaches_the_log_through_a_follow_on_call(caplog, path, call, status):
    """A member found by the QR's slug is the same slug in every later call: each one that
    carries it masks it, as find_member_by_slug does."""
    rows = [{"slug": QR_SLUG, "firstName": "An"}]
    shop = Shop(**{"/user": {"items": rows}, path: echoing(status)})
    merchant = client(shop)
    assert merchant.find_member_by_slug(QR_SLUG)["slug"] == QR_SLUG
    with pytest.raises(MerchantError) as caught:
        call(merchant)
    assert "rejected" in caplog.text and "not ok" in caplog.text
    for text in (caplog.text.lower(), caught.value.reason.lower()):
        assert QR_SLUG.lower() not in text


def test_validate_voucher_masks_the_typed_code_and_the_member_slug(caplog):
    def refuse(request):
        message = f"Voucher vetaumetro for {QR_SLUG}: VETAUMETRO is expired"
        return httpx.Response(400, json={"message": message})

    merchant = client(Shop(**{"/voucher/validate": refuse}))
    with pytest.raises(MerchantError) as caught:
        merchant.validate_voucher("vip1", QR_SLUG, CART, secret="vetaumetro")
    assert caught.value.code == "voucher_rejected" and "expired" in caught.value.reason
    for text in (caplog.text.lower(), caught.value.reason.lower()):
        assert "vetaumetro" not in text and QR_SLUG.lower() not in text


def test_xu_self_sends_the_token_once_with_the_self_body():
    shop = Shop(**{"/payment/initiate": {"statusCode": "completed"}})
    result = client(shop).initiate_xu_self(order(payment_method="xu"), QR_TOKEN)
    assert result == {"statusCode": "completed"}
    assert len(shop.on("/payment/initiate")) == 1
    method, _, _, auth, body = shop.on("/payment/initiate")[0]
    assert (method, auth) == ("POST", shop.bearer)
    assert body == {
        "orderSlug": "merchant123",
        "paymentMethod": "point",
        "pointPaymentType": "self",
        "qrToken": QR_TOKEN,
    }


def test_xu_self_needs_the_staff_sign_in():
    shop = Shop()
    with pytest.raises(MerchantError) as caught:
        client(shop, staff=False).initiate_xu_self(order(payment_method="xu"), QR_TOKEN)
    assert caught.value.code == "merchant_xu_unavailable" and shop.calls == []


def test_the_token_is_masked_in_a_rejection_log(caplog):
    def refuse(request):
        body = {"statusCode": 160201, "message": f"Invalid token {QR_TOKEN.upper()} not ok"}
        return httpx.Response(400, json=body)

    shop = Shop(**{"/payment/initiate": refuse})
    with pytest.raises(MerchantError) as caught:
        client(shop).initiate_xu_self(order(payment_method="xu"), QR_TOKEN)
    assert "rejected" in caplog.text and "not ok" in caplog.text
    for text in (caplog.text.lower(), caught.value.reason.lower()):
        assert QR_TOKEN not in text and QR_TOKEN[:20] not in text


def test_a_rejection_carries_the_merchant_code():
    live = {
        "statusCode": 160205,
        "timestamp": "2026-11-27T04:00:00.000Z",
        "path": "/api/latest/payment/initiate",
        "method": "POST",
        "message": "QR token does not belong to the order owner",
    }
    shop = Shop(**{"/payment/initiate": lambda request: httpx.Response(400, json=live)})
    with pytest.raises(MerchantError) as caught:
        client(shop).initiate_xu_self(order(payment_method="xu"), QR_TOKEN)
    assert caught.value.merchant_code == XU_NOT_OWNER == 160205
    assert caught.value.reason == "QR token does not belong to the order owner"
    assert MerchantError("merchant_rejected").merchant_code is None
    assert {160201, 160206, 160208} == XU_TOKEN_REFUSED
    assert XU_ALREADY_PAID == 160207 and {160209, 160210, 160211} == XU_NOT_PAYABLE
    for body in ({"statusCode": "160205"}, {"statusCode": True}, {"message": "x"}):
        shop = Shop(**{"/orders/merchant123": lambda request, b=body: httpx.Response(400, json=b)})
        with pytest.raises(MerchantError) as caught:
            client(shop).fetch(order())
        assert caught.value.merchant_code is None
    other = Shop(**{"/orders/merchant123": lambda request: httpx.Response(502, text="bad gateway")})
    with pytest.raises(MerchantError) as caught:
        client(other).fetch(order())
    assert caught.value.merchant_code is None


def test_a_self_paid_order_reads_paid():
    """Live 2026-11-27: after a SELF initiate the order is `paid`, with a null QR."""
    remote = remote_order(
        subtotal=7000,
        status="paid",
        payment={
            "paymentMethod": "point",
            "statusCode": "completed",
            "amount": 7000,
            "qrCode": None,
            "pointPaymentQr": "x",
            "slug": "pay1",
            "transactionId": "t1",
        },
    )
    result = client(Shop()).payment(remote, order(payment_method="xu"))
    assert result["status"] == "paid" and result["amount_vnd"] == 7000
