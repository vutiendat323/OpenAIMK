"""Members, points, Xu and best sellers through the kiosk's checkout (the Service).

Live facts behind these tests: docs/superpowers/specs/2026-11-26-kiosk-loyalty-xu-design.md
("Live facts" and "Live verification results"). No requests reach the real coffee shop.
"""

import json
import time

import httpx
import pytest
from test_merchant import PNG, remote_order
from test_merchant_staff import PASSWORD, PHONE, SLUG, jwt
from test_service import line, stamp

from trendcoffee.merchant import MerchantClient, StaffLogin
from trendcoffee.service import ServiceError

MEMBER = {"slug": "member1", "label": "An"}
GUEST_PHONE = "0912000185"
ORDER = "/orders/merchant123"
APPLY = "/accumulated-point/order/merchant123/apply-points"
TOP = "/product-analysis/top-sell/branch/ba9355f797"


def menu_item(ident, price, product=None, name=None):
    item = {
        "id": ident,
        "name": name or ident.title(),
        "price_vnd": price,
        "options": {},
        "availability": "unknown",
        "source_url": "https://trendcoffee.net/api/latest/menu",
        "verified_at": stamp(),
    }
    return {**item, "product_id": product} if product else item


MENU = [
    menu_item("coffee", 35000, "p-coffee", "Cà phê sữa"),
    menu_item("tea", 20000, "p-tea", "Trà lựu nhãn"),
    menu_item("cake", 15000, "p-cake", "Bánh"),
    menu_item("juice", 25000, None, "Nước ép"),
    menu_item("water", 1000, None, "Nước suối"),
]


@pytest.fixture
def shop_svc(svc):
    svc.ingest({"menu": {"items": MENU}})
    return svc


class Shop:
    """A stateful merchant fake: one order whose points, payment method and paid state follow
    the kiosk's calls, plus the member, order history and best-seller routes."""

    def __init__(
        self,
        *,
        login_status=200,
        apply_status=200,
        refused_methods=(),
        lost_methods=(),
        users=(),
        history=(),
        top=(),
        xu=None,
    ):
        self.calls = []  # (method, path, body)
        self.login_status, self.apply_status = login_status, apply_status
        self.refused_methods = set(refused_methods)
        self.lost_methods = set(lost_methods)  # initiated, but the answer never arrives
        self.before_initiate = None  # called before the merchant changes the payment
        self.late = None  # [method, reads]: a lost initiate the merchant carries out later
        # Answers to the next SELF initiates, popped in order: a response, or a function that
        # returns one (None: success) or raises. An empty list means success.
        self.self_answers = []
        self.self_paid = False
        self.users, self.history, self.top = list(users), list(history), list(top)
        self.xu = xu  # the member's Xu balance on /balance; None: the route fails
        self.token = jwt(int(time.time()) + 3600)
        self.items, self.total, self.owner = [], 0, None
        self.points, self.method, self.paid, self.vanished = 0, None, False, False

    def __call__(self, request):
        path = request.url.path.removeprefix("/api/latest")
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, body))
        if path == "/auth/login":
            if self.login_status != 200:
                return httpx.Response(self.login_status, json={"message": "Invalid credentials"})
            return httpx.Response(200, json={"result": {"accessToken": self.token}})
        if path == "/auth/profile":
            return httpx.Response(200, json={"result": {"slug": SLUG}})
        if request.method == "POST" and path in ("/orders", "/orders/public"):
            self.items = [
                {"variant": {"slug": x["variant"]}, "quantity": x["quantity"]}
                for x in body["orderItems"]
            ]
            prices = {item["id"]: item["price_vnd"] for item in MENU}
            self.total = sum(prices[x["variant"]] * x["quantity"] for x in body["orderItems"])
            self.owner = body["owner"] or None
            return self.answer(self.remote())
        if path == APPLY:
            if self.apply_status != 200:
                return httpx.Response(self.apply_status, json={"message": "Not enough points"})
            self.points = body["pointsToUse"]
            return self.answer({})
        if path in ("/payment/initiate", "/payment/initiate/public"):
            if body.get("pointPaymentType") == "self":
                answer = self.self_answers.pop(0) if self.self_answers else None
                answer = answer() if callable(answer) else answer
                if answer is not None:
                    return answer
                self.pay_by_self()
                return self.answer({})
            if body["paymentMethod"] in self.refused_methods:
                return httpx.Response(400, json={"message": "Payment refused"})
            if self.before_initiate:
                self.before_initiate()
            if self.late is not None:
                self.late = [body["paymentMethod"], self.late]
                raise httpx.ReadTimeout("the answer never came")
            self.method = body["paymentMethod"]
            if body["paymentMethod"] in self.lost_methods:
                return httpx.Response(502, json={"message": "Bad gateway"})
            return self.answer({})
        if path == ORDER:
            if self.vanished:
                return httpx.Response(400, json={"message": "Order not found", "statusCode": 400})
            if isinstance(self.late, list):
                self.late[1] -= 1
                if self.late[1] == 0:
                    self.method, self.late = self.late[0], None
            return self.answer(self.remote())
        if path == "/balance":
            if self.xu is None:
                return httpx.Response(500, json={"message": "down"})
            return self.answer({"points": self.xu})
        if path == "/user":
            return self.answer({"items": self.users})
        if path == "/orders":
            return self.answer({"items": self.history})
        if path == TOP:
            return self.answer({"items": self.top})
        return httpx.Response(404, json={"message": "unexpected " + path})

    @staticmethod
    def answer(result):
        return httpx.Response(200, json={"result": result})

    def pay_by_self(self):
        """A SELF initiate that went through: final at once, with no QR (live 2026-11-27)."""
        self.method, self.paid, self.self_paid = "point", True, True

    def remote(self):
        subtotal = self.total - self.points
        payment = None
        if self.method:
            payment = {
                "qrCode": None if self.self_paid else PNG,
                "amount": subtotal,
                "paymentMethod": self.method,
                "statusCode": "completed" if self.paid else "pending",
            }
        return remote_order(
            subtotal=subtotal,
            originalSubtotal=self.total,
            accumulatedPointsToUse=self.points,
            orderItems=self.items,
            owner={"slug": self.owner} if self.owner else None,
            status="paid" if self.paid else "pending",
            payment=payment,
        )

    def merchant_calls(self):
        return [(m, p) for m, p, _ in self.calls if not p.startswith("/auth/")]

    def bodies(self, path):
        return [b for _, p, b in self.calls if p == path]


def connect(svc, shop, staff=True):
    login = StaffLogin(PHONE, PASSWORD) if staff else None
    svc.merchant = MerchantClient(transport=httpx.MockTransport(shop), staff=login)
    return svc


def checkout(svc, token=None, quantity=1, checkout_id="c1", **kwargs):
    token = token or svc.new_session()
    order = svc.checkout(
        token, [line(quantity=quantity)], "takeaway", checkout_id=checkout_id, **kwargs
    )
    return token, order


def stored(svc, token, order):
    return svc._invoice_order(token, order["id"])


def test_a_member_order_is_created_under_the_member_then_points_then_qr(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    _, order = checkout(shop_svc, member=MEMBER, points_used=1000)
    assert shop.merchant_calls()[:4] == [
        ("POST", "/orders"),
        ("POST", APPLY),
        ("GET", ORDER),
        ("POST", "/payment/initiate"),
    ]
    assert shop.bodies("/orders")[0]["owner"] == "member1"
    assert shop.bodies(APPLY) == [{"pointsToUse": 1000}]
    assert order["member"] == MEMBER
    assert order["merchant"]["member_attached"] is True
    assert order["points_used"] == 1000 and order["payment_method"] == "vietqr"
    assert order["payment"]["amount_vnd"] == order["total_vnd"] - 1000 == 34000
    assert order["payment"]["qr_image"] == PNG
    assert "points_error" not in order["merchant"]


def test_points_are_clamped_to_the_total_at_checkout(shop_svc):
    """Points never pay a whole order (a 0 đ order is unverified live): at least 1,000 đ is
    left to pay."""
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, member=MEMBER, points_used=50000)
    assert shop.bodies(APPLY) == [{"pointsToUse": 34000}]
    assert order["points_used"] == 34000 and order["payment"]["amount_vnd"] == 1000
    again = shop_svc.quote(
        token, [line()], "takeaway", checkout_id="c1", member=MEMBER, points_used=50000
    )
    assert again["points_used"] == 34000, "a retry with the same request is the same checkout"
    every = shop_svc.quote(token, [line()], "takeaway", member=MEMBER, points_used="all")
    assert every["points_used"] == 34000
    for points in (500, "all"):
        small = shop_svc.quote(
            token, [line(item_id="water")], "takeaway", member=MEMBER, points_used=points
        )
        assert small["total_vnd"] == 1000 and small["points_used"] == 0


def test_points_without_a_member_are_refused(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    with pytest.raises(ServiceError) as caught:
        checkout(shop_svc, points_used=1000)
    assert caught.value.code == "points_need_member"
    assert shop.calls == []


def test_bad_member_points_or_method_are_refused(shop_svc):
    token = shop_svc.new_session()
    for kwargs, code in (
        ({"payment_method": "cash"}, "invalid_payment_method"),
        ({"member": {"slug": "bad slug!", "label": "An"}}, "invalid_member"),
        ({"member": {"slug": "member1"}}, "invalid_member"),
        ({"member": MEMBER, "points_used": -1}, "invalid_points"),
        ({"member": MEMBER, "points_used": True}, "invalid_points"),
        ({"member": MEMBER, "points_used": "some"}, "invalid_points"),
    ):
        with pytest.raises(ServiceError) as caught:
            shop_svc.quote(token, [line()], "takeaway", **kwargs)
        assert caught.value.code == code, kwargs


def test_a_retry_with_other_member_points_or_method_is_a_changed_checkout(shop_svc):
    token = shop_svc.new_session()
    shop_svc.quote(token, [line()], "takeaway", checkout_id="c1", member=MEMBER, points_used=1000)
    for kwargs in (
        {"member": MEMBER, "points_used": 2000},
        {"member": {"slug": "member2", "label": "Bình"}, "points_used": 1000},
        {"member": MEMBER, "points_used": 1000, "payment_method": "xu"},
        {},
    ):
        with pytest.raises(ServiceError) as caught:
            shop_svc.quote(token, [line()], "takeaway", checkout_id="c1", **kwargs)
        assert (caught.value.code, caught.value.status) == ("checkout_changed", 409), kwargs


def test_a_failed_points_call_keeps_the_sale_at_full_price(shop_svc):
    shop = Shop(apply_status=400)
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, member=MEMBER, points_used=1000)
    assert order["merchant"]["member_attached"] is True
    assert order["points_used"] == 0
    assert order["merchant"]["points_error"] == "merchant_rejected"
    assert order["payment"]["qr_image"] == PNG and order["payment"]["amount_vnd"] == 35000
    assert shop_svc.payment(token, order["id"])["amount_vnd"] == 35000


def test_a_member_order_without_staff_sign_in_says_no_points(shop_svc):
    shop = Shop(login_status=401)
    connect(shop_svc, shop)
    _, order = checkout(shop_svc, member=MEMBER, points_used=1000)
    assert ("POST", "/orders/public") in shop.merchant_calls()
    assert ("POST", "/orders") not in shop.merchant_calls()
    assert order["merchant"]["member_attached"] is False
    assert order["points_used"] == 0 and shop.bodies(APPLY) == []
    assert order["payment"]["qr_image"] == PNG and order["payment"]["amount_vnd"] == 35000


def test_an_order_without_a_member_stays_as_before(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    _, order = checkout(shop_svc)
    assert "member" not in order and order["points_used"] == 0
    assert "member_attached" not in order["merchant"]
    assert shop.bodies("/orders")[0]["owner"] == SLUG
    assert order["payment"]["amount_vnd"] == 35000


def test_xu_checkout_shows_the_xu_qr(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    _, order = checkout(shop_svc, payment_method="xu")
    assert shop.bodies("/payment/initiate") == [
        {"orderSlug": "merchant123", "paymentMethod": "point", "pointPaymentType": "qr"}
    ]
    assert order["payment_method"] == "xu"
    assert order["payment"]["qr_image"] == PNG and order["payment"]["status"] == "pending"


def test_xu_can_switch_to_vietqr_but_not_back(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    payment = shop_svc.switch_payment(token, order["id"], "vietqr")
    assert shop.bodies("/payment/initiate")[-1] == {
        "orderSlug": "merchant123",
        "paymentMethod": "bank-transfer",
    }
    assert payment["qr_image"] == PNG and payment["amount_vnd"] == 35000
    assert stored(shop_svc, token, order)["payment_method"] == "vietqr"
    assert shop_svc.payment(token, order["id"])["qr_image"] == PNG
    for method in ("xu", "vietqr"):
        with pytest.raises(ServiceError) as caught:
            shop_svc.switch_payment(token, order["id"], method)
        assert (caught.value.code, caught.value.status) == ("payment_method_locked", 409)
    assert len(shop.bodies("/payment/initiate")) == 2

    paid_shop = Shop()
    connect(shop_svc, paid_shop)
    token, order = checkout(shop_svc, payment_method="xu", checkout_id="c2")
    paid_shop.paid = True
    with pytest.raises(ServiceError) as caught:
        shop_svc.switch_payment(token, order["id"], "vietqr")
    assert caught.value.code == "payment_method_locked"
    assert len(paid_shop.bodies("/payment/initiate")) == 1
    assert stored(shop_svc, token, order)["payment_status"] == "paid"


def test_a_vietqr_order_never_switches(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc)
    for method in ("xu", "vietqr", "cash"):
        with pytest.raises(ServiceError) as caught:
            shop_svc.switch_payment(token, order["id"], method)
        assert caught.value.code == "payment_method_locked"
    assert len(shop.bodies("/payment/initiate")) == 1


def test_a_refused_switch_keeps_the_xu_qr(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    shop.refused_methods = {"bank-transfer"}
    with pytest.raises(ServiceError) as caught:
        shop_svc.switch_payment(token, order["id"], "vietqr")
    assert caught.value.code == "merchant_rejected"
    assert stored(shop_svc, token, order)["payment_method"] == "xu"
    assert shop_svc.payment(token, order["id"])["qr_image"] == PNG


def test_a_failed_xu_initiation_can_still_pay_by_vietqr(shop_svc):
    shop = Shop(refused_methods={"point"})
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    assert not order["payment"]["qr_image"]
    assert order["payment_status"] != "paid"
    payment = shop_svc.switch_payment(token, order["id"], "vietqr")
    assert shop.bodies("/payment/initiate")[-1]["paymentMethod"] == "bank-transfer"
    assert payment["qr_image"] == PNG and payment["status"] == "pending"
    saved = stored(shop_svc, token, order)
    assert saved["merchant"]["state"] == "created" and "error" not in saved["merchant"]


@pytest.mark.parametrize("staff, login_status", [(False, 200), (True, 401)])
def test_xu_without_the_staff_sign_in_is_refused_before_any_order(shop_svc, staff, login_status):
    """Xu has no public route: without the staff sign-in (none, or a failed one) the order would
    go public and its Xu QR could never be made (final review 2026-11-26). Nothing is created;
    the guest can pay by VietQR at once."""
    shop = Shop(login_status=login_status)
    connect(shop_svc, shop, staff=staff)
    token = shop_svc.new_session()
    with pytest.raises(ServiceError) as caught:
        checkout(shop_svc, token, payment_method="xu")
    assert (caught.value.code, caught.value.status) == ("xu_unavailable", 503)
    assert shop.merchant_calls() == []
    assert shop_svc.progress(token)["orders"] == []
    _, order = checkout(shop_svc, token)  # the same checkout id, now VietQR
    assert order["payment_method"] == "vietqr" and order["payment"]["qr_image"] == PNG


def test_a_vanished_merchant_order_is_cancelled_once(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc)
    shop.vanished = True
    payment = shop_svc.payment(token, order["id"])
    assert payment["status"] == "cancelled" and payment["qr_image"] is None
    assert stored(shop_svc, token, order)["merchant"]["state"] == "vanished"
    before = len(shop.calls)
    assert shop_svc.payment(token, order["id"])["status"] == "cancelled"
    assert len(shop.calls) == before


def test_find_member_returns_usual_items_from_the_menu(shop_svc):
    def row(*items):
        return {"orderItems": [{"variant": {"slug": s}, "quantity": q} for s, q in items]}

    shop = Shop(
        users=[
            {
                "slug": "member1",
                "phonenumber": GUEST_PHONE,
                "firstName": "Nguyễn Văn An",
                "accumulatedPoint": {"totalPoints": 1288},
            }
        ],
        history=[row(("tea", 3), ("gone", 9)), row(("coffee", 1))],
        xu=50000,
    )
    connect(shop_svc, shop)
    found = shop_svc.find_member(GUEST_PHONE)
    assert found == {
        "found": True,
        "slug": "member1",
        "label": "An",
        "points": 1288,
        "xu": 50000,
        "usual_items": [
            {"id": "tea", "name": "Trà lựu nhãn"},
            {"id": "coffee", "name": "Cà phê sữa"},
        ],
    }
    assert GUEST_PHONE not in json.dumps(found)
    assert shop_svc.find_member("0912000180") == {"found": False}


def test_a_member_without_history_still_has_points(shop_svc):
    def broken(request):
        return httpx.Response(500, json={"message": "down"})

    shop = Shop(users=[{"slug": "member1", "phonenumber": GUEST_PHONE, "firstName": "An"}])
    connect(shop_svc, shop)
    shop_svc.merchant.transport = httpx.MockTransport(
        lambda request: (
            broken(request)
            if request.url.path.endswith("/orders") and request.method == "GET"
            else shop(request)
        )
    )
    found = shop_svc.find_member(GUEST_PHONE)
    assert found["found"] is True and found["usual_items"] == []


def test_a_member_whose_xu_cannot_be_read_still_counts(shop_svc):
    shop = Shop(users=[{"slug": "member1", "phonenumber": GUEST_PHONE, "firstName": "An"}])
    connect(shop_svc, shop)
    found = shop_svc.find_member(GUEST_PHONE)
    assert found["found"] is True and found["xu"] is None


def test_an_odd_order_history_never_fails_the_member_lookup(shop_svc):
    """An unexpected merchant shape in the history (final review 2026-11-26) must not close
    the guest's socket: the member and points still count, with no usual items."""
    history = [{"orderItems": [{"variant": ["coffee"], "quantity": 1}]}]
    shop = Shop(
        users=[{"slug": "member1", "phonenumber": GUEST_PHONE, "firstName": "An"}],
        history=history,
    )
    connect(shop_svc, shop)
    found = shop_svc.find_member(GUEST_PHONE)
    assert found["found"] is True and found["usual_items"] == []


def test_member_lookup_needs_the_merchant_and_its_staff_sign_in(shop_svc):
    with pytest.raises(ServiceError) as caught:
        shop_svc.find_member(GUEST_PHONE)
    assert (caught.value.code, caught.value.status) == ("member_lookup_unavailable", 503)
    for shop, staff in ((Shop(), False), (Shop(login_status=401), True)):
        connect(shop_svc, shop, staff=staff)
        with pytest.raises(ServiceError) as caught:
            shop_svc.find_member(GUEST_PHONE)
        assert (caught.value.code, caught.value.status) == ("member_lookup_unavailable", 503)
    connect(shop_svc, Shop())
    with pytest.raises(ServiceError) as caught:
        shop_svc.find_member("123")
    assert caught.value.code == "invalid_phone"


def test_best_seller_sort_ranks_by_product(shop_svc):
    items = [menu_item(f"item{n}", 10000 + n, f"p{n}") for n in range(1, 8)]
    items.append(menu_item("item1-large", 20000, "p1"))
    items.append(menu_item("loose", 9000))
    shop_svc.ingest({"menu": {"items": items}})
    sold = {"p3": 50, "p1": 40, "p7": 30, "p2": 20, "p5": 10, "p6": 5, "gone": 99}
    top = [{"product": {"slug": p}, "totalQuantity": q} for p, q in sold.items()]
    shop = Shop(top=top)
    connect(shop_svc, shop)
    result = shop_svc.menu_search(sort="best_sellers")
    assert [item["id"] for item in result["items"]] == [
        "item3",
        "item1",
        "item1-large",
        "item7",
        "item2",
        "item5",
        "item6",
        "item4",
        "loose",
    ]
    marked = {item["id"] for item in result["items"] if item.get("best_seller")}
    # The merchant's top five are gone, p3, p1, p7, p2: "gone" is no longer on the menu.
    assert marked == {"item3", "item1", "item1-large", "item7", "item2"}
    assert "best_sellers_unavailable" not in result
    assert result["filters"]["sort"] == "best_sellers"

    connect(shop_svc, Shop(), staff=False)
    result = shop_svc.menu_search(sort="best_sellers")
    assert result["best_sellers_unavailable"] is True
    assert [item["id"] for item in result["items"]] == sorted(i["id"] for i in items)
    assert not any(item.get("best_seller") for item in result["items"])


def test_the_invoice_job_starts_only_once_the_points_are_settled(shop_svc):
    """The invoice worker validates the order as soon as it is enrolled (every 2 s): enrolled
    while the stored points and the merchant's still differ, it would fail for good as
    merchant_order_mismatch and the paid order would never print its invoice."""

    class Tracker:
        def __init__(self, shop):
            self.shop, self.seen = shop, []

        def track(self, order, db=None):
            self.seen.append((order["points_used"], self.shop.points))

    for apply_status, settled in ((200, (1000, 1000)), (400, (0, 0))):
        shop = Shop(apply_status=apply_status)
        connect(shop_svc, shop)
        shop_svc.invoices = Tracker(shop)
        checkout(shop_svc, member=MEMBER, points_used=1000, checkout_id=f"c{apply_status}")
        assert shop_svc.invoices.seen and set(shop_svc.invoices.seen) == {settled}


def test_the_invoice_worker_never_sees_a_half_switched_order(shop_svc):
    """The invoice worker validates the stored order against the merchant every few seconds and
    fails it for good on a mismatch: while the merchant still holds the Xu payment, the stored
    order must still say Xu."""
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    checked = []

    def worker_check():
        current = stored(shop_svc, token, order)
        remote = shop_svc.merchant.fetch(current)
        checked.append(shop_svc.merchant.payment(remote, current)["qr_image"])

    shop.before_initiate = worker_check
    assert shop_svc.switch_payment(token, order["id"], "vietqr")["qr_image"] == PNG
    assert checked == [PNG]
    saved = stored(shop_svc, token, order)
    assert saved["payment_method"] == "vietqr" and "switching" not in saved["merchant"]


def test_a_lost_switch_answer_still_shows_the_vietqr(shop_svc, monkeypatch):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop(lost_methods={"bank-transfer"})
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    payment = shop_svc.switch_payment(token, order["id"], "vietqr")
    assert payment["qr_image"] == PNG and shop.method == "bank-transfer"
    assert stored(shop_svc, token, order)["payment_method"] == "vietqr"


def test_a_switch_the_merchant_makes_after_a_lost_answer_shows_the_vietqr(shop_svc, monkeypatch):
    """Live 2026-11-16: initiation answered after the time limit and made its QR later."""
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    shop.late = 3  # the merchant switches by the third read after the lost answer
    payment = shop_svc.switch_payment(token, order["id"], "vietqr")
    assert payment["qr_image"] == PNG and shop.method == "bank-transfer"
    saved = stored(shop_svc, token, order)
    assert saved["payment_method"] == "vietqr" and "switch_pending" not in saved["merchant"]
    assert len(shop.bodies("/payment/initiate")) == 2


def test_a_lost_switch_answer_without_a_new_qr_keeps_the_xu_order(shop_svc, monkeypatch):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    shop.late = 99  # not within the rechecks
    with pytest.raises(ServiceError) as caught:
        shop_svc.switch_payment(token, order["id"], "vietqr")
    assert caught.value.code == "merchant_unreachable"  # the lost answer, not a mismatch
    saved = stored(shop_svc, token, order)
    assert saved["payment_method"] == "xu" and "switching" not in saved["merchant"]
    assert saved["merchant"]["switch_pending"] is True
    assert shop_svc.payment(token, order["id"])["qr_image"] == PNG  # the Xu QR still works
    assert shop.method == "point"

    shop.method = "bank-transfer"  # the merchant carries out the lost switch later
    payment = shop_svc.payment(token, order["id"])
    assert payment["qr_image"] == PNG and payment["amount_vnd"] == 35000
    saved = stored(shop_svc, token, order)
    assert saved["payment_method"] == "vietqr" and "switch_pending" not in saved["merchant"]
    with pytest.raises(ServiceError) as caught:
        shop_svc.switch_payment(token, order["id"], "vietqr")
    assert caught.value.code == "payment_method_locked"
    assert len(shop.bodies("/payment/initiate")) == 2, "the VietQR is never initiated twice"


def test_a_tap_after_a_lost_switch_adopts_the_vietqr_without_a_second_one(shop_svc, monkeypatch):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    shop.late = 99
    with pytest.raises(ServiceError):
        shop_svc.switch_payment(token, order["id"], "vietqr")
    shop.late, shop.method = None, "bank-transfer"
    assert shop_svc.switch_payment(token, order["id"], "vietqr")["qr_image"] == PNG
    assert len(shop.bodies("/payment/initiate")) == 2
    assert stored(shop_svc, token, order)["payment_method"] == "vietqr"


def test_only_a_lost_switch_adopts_the_merchants_vietqr(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    shop.method = "bank-transfer"  # no switch on record: the kiosk never asked for this
    assert shop_svc.payment(token, order["id"])["status"] == "unavailable"
    assert stored(shop_svc, token, order)["payment_method"] == "xu"


def test_an_unknown_points_outcome_shows_no_qr(shop_svc):
    class Tracker:
        seen = []

        def track(self, order, db=None):
            self.seen.append(order["id"])

    shop = Shop(apply_status=500)
    connect(shop_svc, shop)
    shop_svc.invoices = Tracker()
    _, order = checkout(shop_svc, member=MEMBER, points_used=1000)
    assert order["merchant"]["state"] == "review_required"
    assert order["payment"]["qr_image"] is None
    assert shop.bodies("/payment/initiate") == [] and Tracker.seen == []


def test_a_tap_while_a_lost_switch_is_pending_never_initiates_again(shop_svc, monkeypatch):
    """The first bank-transfer request may still be in flight at the merchant (live slow QR):
    a second request could leave two VietQRs, and a replaced VietQR cannot be refused."""
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu")
    shop.late = 99
    with pytest.raises(ServiceError):
        shop_svc.switch_payment(token, order["id"], "vietqr")
    with pytest.raises(ServiceError) as caught:  # the merchant still shows Xu
        shop_svc.switch_payment(token, order["id"], "vietqr")
    assert caught.value.code == "payment_method_locked"
    transfers = [
        b for b in shop.bodies("/payment/initiate") if b["paymentMethod"] == "bank-transfer"
    ]
    assert len(transfers) == 1
    assert shop_svc.payment(token, order["id"])["qr_image"] == PNG  # the Xu QR still works
    shop.late, shop.method = None, "bank-transfer"  # the first request finally goes through
    assert shop_svc.switch_payment(token, order["id"], "vietqr")["qr_image"] == PNG
    assert len(shop.bodies("/payment/initiate")) == 2  # one Xu, one bank transfer


# --- Xu orders that wait for the guest's own Xu QR (kiosk camera QR, live 2026-11-27) ---

QR_TOKEN = "q" * 64
SELF_BODY = {
    "orderSlug": "merchant123",
    "paymentMethod": "point",
    "pointPaymentType": "self",
    "qrToken": QR_TOKEN,
}
SHOP_QR_BODY = {"orderSlug": "merchant123", "paymentMethod": "point", "pointPaymentType": "qr"}


def refusal(code, status=400, message="refused"):
    return httpx.Response(status, json={"message": message, "statusCode": code})


def scan_order(svc, shop, **kwargs):
    """A Xu order of a member that waits for the guest's own Xu QR."""
    connect(svc, shop)
    return checkout(svc, member=MEMBER, payment_method="xu", xu_scan=True, **kwargs)


def self_bodies(shop):
    return [b for b in shop.bodies("/payment/initiate") if b.get("pointPaymentType") == "self"]


def mark_merchant(svc, order, **fields):
    with svc.store.connect(write=True) as db:
        row = db.execute("SELECT data FROM orders WHERE id=?", (order["id"],)).fetchone()
        data = json.loads(row[0])
        data["merchant"] = {**data["merchant"], **fields}
        db.execute("UPDATE orders SET data=? WHERE id=?", (json.dumps(data), order["id"]))


def test_a_scan_xu_order_without_a_member_gets_the_shop_qr(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    token, order = checkout(shop_svc, payment_method="xu", xu_scan=True)
    # SELF needs the token's user to own the order: the staff-owned order takes the shop's QR.
    assert shop.bodies("/payment/initiate") == [SHOP_QR_BODY]
    assert order["payment"]["status"] == "pending" and order["payment"]["qr_image"] == PNG
    assert stored(shop_svc, token, order)["merchant"]["xu_scan"] is False


def test_a_scan_xu_order_waits_without_a_shop_qr(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    assert shop.bodies("/payment/initiate") == []
    assert order["payment"]["status"] == "awaiting_scan"
    assert order["payment"]["qr_image"] is None and order["payment"]["amount_vnd"] == 35000
    assert order["merchant"]["xu_scan"] is True
    assert order["payment_status"] == "unverified" and "xu_scan" not in order
    # The screen's poll keeps saying so.
    assert shop_svc.payment(token, order["id"])["status"] == "awaiting_scan"
    assert shop.bodies("/payment/initiate") == []


def test_a_non_scan_xu_order_still_shows_the_shop_qr(shop_svc):
    shop = Shop()
    connect(shop_svc, shop)
    _, order = checkout(shop_svc, member=MEMBER, payment_method="xu")
    assert shop.bodies("/payment/initiate") == [SHOP_QR_BODY]
    assert order["payment"]["status"] == "pending" and order["payment"]["qr_image"] == PNG
    assert "xu_scan" not in order["merchant"]


def test_the_guest_token_pays_the_order_once(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    heard = []
    shop_svc.paid_listeners.append(lambda session, paid: heard.append(paid["id"]))
    payment = shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert payment["status"] == "paid" and payment["amount_vnd"] == 35000
    assert payment["qr_image"] is None
    assert shop.bodies("/payment/initiate") == [SELF_BODY]
    assert heard == [order["id"]]
    saved = stored(shop_svc, token, order)
    assert saved["payment_status"] == "paid" and saved["payment"]["status"] == "paid"
    assert not saved["merchant"].get("xu_self_pending_at")
    assert QR_TOKEN not in json.dumps(saved)
    with pytest.raises(ServiceError, match="xu_scan_closed"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert len(self_bodies(shop)) == 1 and heard == [order["id"]]


def test_a_token_of_another_user_is_refused_as_not_owner(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    shop.self_answers = [refusal(160205, message="QR token does not belong to the order owner")]
    with pytest.raises(ServiceError, match="xu_not_owner") as caught:
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert caught.value.status == 409
    assert shop_svc.payment(token, order["id"])["status"] == "awaiting_scan"
    assert not stored(shop_svc, token, order)["merchant"].get("xu_self_pending_at")


@pytest.mark.parametrize("code", [160201, 160206, 160208])
def test_a_refused_token_keeps_the_order_waiting(shop_svc, code):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    shop.self_answers = [refusal(code)]
    with pytest.raises(ServiceError, match="xu_token_refused"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    saved = stored(shop_svc, token, order)
    assert saved["payment"]["status"] == "awaiting_scan" and saved["payment_status"] == "unverified"
    assert not saved["merchant"].get("xu_self_pending_at") and saved["merchant"]["xu_scan"] is True
    assert QR_TOKEN not in json.dumps(saved)
    # Another QR can be tried.
    assert shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)["status"] == "paid"
    assert len(self_bodies(shop)) == 2


def test_already_paid_reads_the_order(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    heard = []
    shop_svc.paid_listeners.append(lambda session, paid: heard.append(paid["id"]))

    def paid_meanwhile():
        shop.pay_by_self()
        return refusal(160207)

    shop.self_answers = [paid_meanwhile]
    assert shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)["status"] == "paid"
    assert heard == [order["id"]]
    assert stored(shop_svc, token, order)["payment_status"] == "paid"


def test_already_paid_but_unpaid_on_the_merchant_is_a_refused_token(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    shop.self_answers = [refusal(160207)]
    with pytest.raises(ServiceError, match="xu_token_refused"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert not stored(shop_svc, token, order)["merchant"].get("xu_self_pending_at")


@pytest.mark.parametrize("code", [160209, 160210, 160211])
def test_not_payable_goes_to_review(shop_svc, code):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    shop.self_answers = [refusal(code)]
    with pytest.raises(ServiceError, match="xu_order_not_payable") as caught:
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert caught.value.status == 409
    merchant = stored(shop_svc, token, order)["merchant"]
    assert merchant["state"] == "review_required" and merchant["error"] == "merchant_xu_self_failed"
    assert not merchant.get("xu_self_pending_at")
    # The order no longer waits for a scan: staff handle it.
    assert shop_svc.payment(token, order["id"])["status"] == "review_required"
    assert stored(shop_svc, token, order)["payment"]["status"] == "review_required"
    with pytest.raises(ServiceError, match="xu_scan_closed"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    with pytest.raises(ServiceError, match="xu_scan_closed"):
        shop_svc.show_shop_xu_qr(token, order["id"])
    assert len(self_bodies(shop)) == 1 and shop.bodies("/payment/initiate") == self_bodies(shop)


def test_forbidden_self_is_reported(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    shop.self_answers = [httpx.Response(403, json={"message": "Forbidden"})]
    with pytest.raises(ServiceError, match="xu_self_forbidden") as caught:
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert caught.value.status == 403
    assert shop_svc.payment(token, order["id"])["status"] == "awaiting_scan"
    assert not stored(shop_svc, token, order)["merchant"].get("xu_self_pending_at")


def test_another_refusal_is_a_failed_attempt(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    shop.self_answers = [httpx.Response(400, json={"message": "Bad request"})]
    with pytest.raises(ServiceError, match="xu_failed"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert shop_svc.payment(token, order["id"])["status"] == "awaiting_scan"
    assert not stored(shop_svc, token, order)["merchant"].get("xu_self_pending_at")


def lose_the_self_answer(shop, paid_on_read=None):
    """The next SELF initiate times out. The merchant has paid when the `paid_on_read`-th
    read after it happens (None: it never does)."""
    reads = []

    def lost():
        reads.append(0)
        raise httpx.ReadTimeout("the answer never came")

    real_remote = shop.remote

    def remote():
        if reads:
            reads.append(0)
            if paid_on_read is not None and len(reads) - 1 == paid_on_read:
                shop.pay_by_self()
        return real_remote()

    shop.remote = remote
    shop.self_answers = [lost]
    return reads


def test_an_uncertain_answer_reads_the_order_before_anything_else(shop_svc, monkeypatch):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)

    def lost_but_done():
        shop.pay_by_self()
        raise httpx.ReadTimeout("the answer never came")

    shop.self_answers = [lost_but_done]
    assert shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)["status"] == "paid"
    assert len(self_bodies(shop)) == 1  # never posted twice
    assert stored(shop_svc, token, order)["payment_status"] == "paid"


def test_a_lost_answer_paid_on_the_second_read_is_paid(shop_svc, monkeypatch):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    heard = []
    shop_svc.paid_listeners.append(lambda session, paid: heard.append(paid["id"]))
    lose_the_self_answer(shop, paid_on_read=2)
    assert shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)["status"] == "paid"
    assert len(self_bodies(shop)) == 1 and heard == [order["id"]]
    merchant = stored(shop_svc, token, order)["merchant"]
    assert not merchant.get("xu_self_pending_at") and "xu_self_lost_at" not in merchant


def test_a_lost_answer_never_paid_blocks_every_payment_for_30_seconds(shop_svc, monkeypatch):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    reads = lose_the_self_answer(shop)
    with pytest.raises(ServiceError, match="xu_uncertain"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert len(reads) - 1 == 4  # QR_RECHECKS reads, then it gives up
    merchant = stored(shop_svc, token, order)["merchant"]
    assert not merchant.get("xu_self_pending_at") and merchant["xu_self_lost_at"] > 0
    assert QR_TOKEN not in json.dumps(stored(shop_svc, token, order))

    def refused():
        with pytest.raises(ServiceError, match="xu_attempt_running"):
            shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
        with pytest.raises(ServiceError, match="xu_attempt_running"):
            shop_svc.show_shop_xu_qr(token, order["id"])
        with pytest.raises(ServiceError, match="xu_attempt_running"):
            shop_svc.switch_payment(token, order["id"], "vietqr")

    refused()
    assert len(shop.bodies("/payment/initiate")) == 1  # the lost SELF POST only
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 25)
    refused()
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 31)
    assert shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)["status"] == "paid"
    assert len(self_bodies(shop)) == 2


def test_a_lost_answer_leaves_the_fallback_and_the_switch_open_after_30_seconds(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 31)
    assert shop_svc.show_shop_xu_qr(token, order["id"])["qr_image"] == PNG
    shop = Shop()
    token, order = scan_order(shop_svc, shop, checkout_id="c2")
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 31)
    assert shop_svc.switch_payment(token, order["id"], "vietqr")["qr_image"] == PNG


def test_a_stale_claim_of_a_crashed_attempt_can_be_claimed_again(shop_svc):
    from trendcoffee.merchant import INITIATE_TIMEOUT

    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    mark_merchant(shop_svc, order, xu_self_pending_at=time.time() - INITIATE_TIMEOUT - 25)
    with pytest.raises(ServiceError, match="xu_attempt_running"):  # still within the bound
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    mark_merchant(shop_svc, order, xu_self_pending_at=time.time() - INITIATE_TIMEOUT - 31)
    assert shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)["status"] == "paid"
    assert len(self_bodies(shop)) == 1


def test_an_uncertain_answer_that_is_not_paid_is_reported_as_such(shop_svc, monkeypatch):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    lose_the_self_answer(shop)
    with pytest.raises(ServiceError, match="xu_uncertain"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert len(self_bodies(shop)) == 1
    assert not stored(shop_svc, token, order)["merchant"].get("xu_self_pending_at")


def test_a_second_attempt_while_one_runs_is_refused(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    mark_merchant(shop_svc, order, xu_self_pending_at=time.time())
    with pytest.raises(ServiceError, match="xu_attempt_running"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert self_bodies(shop) == []
    # The refused attempt leaves the running one's claim alone.
    assert stored(shop_svc, token, order)["merchant"].get("xu_self_pending_at") is not None


def test_switch_and_fallback_wait_for_a_running_attempt(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    mark_merchant(shop_svc, order, xu_self_pending_at=time.time())
    with pytest.raises(ServiceError, match="xu_attempt_running"):
        shop_svc.switch_payment(token, order["id"], "vietqr")
    with pytest.raises(ServiceError, match="xu_attempt_running"):
        shop_svc.show_shop_xu_qr(token, order["id"])
    assert shop.bodies("/payment/initiate") == []
    assert stored(shop_svc, token, order)["merchant"]["xu_scan"] is True


def test_a_switch_refused_for_another_reason_still_says_locked(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    mark_merchant(shop_svc, order, xu_self_pending_at=time.time(), state="vanished")
    with pytest.raises(ServiceError, match="payment_method_locked"):
        shop_svc.switch_payment(token, order["id"], "vietqr")


def reads_fail(shop, times=None):
    """Reads of the merchant's order time out while the returned switch is on (only the first
    `times` reads with a number)."""
    failing = {"on": True, "reads": 0}
    real_remote = shop.remote

    def remote():
        if failing["on"] and (times is None or failing["reads"] < times):
            failing["reads"] += 1
            raise httpx.ReadTimeout("the read never came back")
        return real_remote()

    shop.remote = remote
    return failing


def calls_since(shop, start):
    return [(m, p) for m, p, _ in shop.calls[start:] if not p.startswith("/auth/")]


def accepted_then_reads_fail(shop, times=None):
    """The next SELF initiate goes through (HTTP 200); reads of the order fail from then on."""
    failing = {}

    def paid_then_reads_fail():
        shop.pay_by_self()
        failing.update(switch=reads_fail(shop, times))
        return None  # the merchant's success answer

    shop.self_answers = [paid_then_reads_fail]
    return failing


def test_an_accepted_self_payment_that_cannot_be_read_is_held_like_a_lost_answer(
    shop_svc, monkeypatch
):
    """The merchant took the Xu (HTTP 200), then no read of the order worked: the guest is not
    told it failed, and no second SELF or shop QR goes out before a read shows the order."""
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    failing = accepted_then_reads_fail(shop)
    with pytest.raises(ServiceError, match="xu_uncertain"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert failing["switch"]["reads"] == 1 + 4  # the failed read, then QR_RECHECKS more
    merchant = stored(shop_svc, token, order)["merchant"]
    assert merchant["xu_self_lost_at"] > 0 and not merchant.get("xu_self_pending_at")
    assert QR_TOKEN not in json.dumps(stored(shop_svc, token, order))
    with pytest.raises(ServiceError, match="xu_attempt_running"):  # the 30 s hold
        shop_svc.pay_xu_self(token, order["id"], "r" * 64)
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 31)
    with pytest.raises(ServiceError, match="xu_attempt_running"):  # still unreadable
        shop_svc.pay_xu_self(token, order["id"], "r" * 64)
    with pytest.raises(ServiceError, match="xu_attempt_running"):
        shop_svc.show_shop_xu_qr(token, order["id"])
    assert len(shop.bodies("/payment/initiate")) == 1
    failing["switch"]["on"] = False
    assert shop_svc.pay_xu_self(token, order["id"], "r" * 64)["status"] == "paid"
    assert len(shop.bodies("/payment/initiate")) == 1, "no second SELF on a paid order"
    assert stored(shop_svc, token, order)["payment_status"] == "paid"


def test_an_accepted_self_payment_read_unpaid_is_held_like_a_lost_answer(shop_svc, monkeypatch):
    """Live V2 read a SELF payment paid within 1 s of its 200: an order still unpaid after the
    re-reads is held as after a lost answer, and never paid a second time unread."""
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    shop.self_answers = [lambda: Shop.answer({})]  # HTTP 200, but the merchant has not paid it
    start = len(shop.calls)
    with pytest.raises(ServiceError, match="xu_uncertain"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    # The read after the 200, then QR_RECHECKS more; nothing is sent again.
    assert calls_since(shop, start) == [("POST", "/payment/initiate")] + [("GET", ORDER)] * 5
    merchant = stored(shop_svc, token, order)["merchant"]
    assert merchant["xu_self_lost_at"] > 0 and not merchant.get("xu_self_pending_at")
    with pytest.raises(ServiceError, match="xu_attempt_running"):  # the 30 s hold
        shop_svc.pay_xu_self(token, order["id"], "r" * 64)
    assert len(self_bodies(shop)) == 1
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 31)
    start = len(shop.calls)
    assert shop_svc.pay_xu_self(token, order["id"], "r" * 64)["status"] == "paid"
    assert calls_since(shop, start)[:2] == [("GET", ORDER), ("POST", "/payment/initiate")]
    assert len(self_bodies(shop)) == 2


def test_the_unread_accepted_payment_is_read_again_before_any_hold(shop_svc, monkeypatch):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    accepted_then_reads_fail(shop, times=2)
    assert shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)["status"] == "paid"
    saved = stored(shop_svc, token, order)
    assert saved["payment_status"] == "paid" and "xu_self_lost_at" not in saved["merchant"]
    assert not saved["merchant"].get("xu_self_pending_at") and len(self_bodies(shop)) == 1


@pytest.mark.parametrize("attempt", ["self", "fallback"])
def test_after_the_hold_a_new_payment_reads_the_order_first(shop_svc, monkeypatch, attempt):
    """The spec's "fetch first": while a lost SELF answer is on record (any age past the 30 s
    hold), nothing goes out until a read of the order shows it unpaid."""
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    lose_the_self_answer(shop)
    with pytest.raises(ServiceError, match="xu_uncertain"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 3600)

    def pay():
        if attempt == "self":
            return shop_svc.pay_xu_self(token, order["id"], "r" * 64)
        return shop_svc.show_shop_xu_qr(token, order["id"])

    failing = reads_fail(shop)
    start = len(shop.calls)
    with pytest.raises(ServiceError, match="xu_attempt_running"):
        pay()
    assert calls_since(shop, start) == [("GET", ORDER)]
    merchant = stored(shop_svc, token, order)["merchant"]
    assert merchant["xu_self_lost_at"] > 0 and merchant["xu_scan"] is True
    assert not merchant.get("xu_self_pending_at") and not merchant.get("xu_fallback_pending_at")
    assert "payment_initiated" not in merchant

    failing["on"] = False  # readable, and the lost payment never landed
    start = len(shop.calls)
    payment = pay()
    assert calls_since(shop, start)[:2] == [("GET", ORDER), ("POST", "/payment/initiate")]
    assert "xu_self_lost_at" not in stored(shop_svc, token, order)["merchant"]
    if attempt == "self":
        assert payment["status"] == "paid" and len(self_bodies(shop)) == 2
    else:
        assert payment["qr_image"] == PNG and shop.bodies("/payment/initiate")[-1] == SHOP_QR_BODY


@pytest.mark.parametrize("attempt", ["self", "fallback"])
def test_a_lost_answer_paid_since_is_found_by_that_read(shop_svc, monkeypatch, attempt):
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    lose_the_self_answer(shop)
    with pytest.raises(ServiceError, match="xu_uncertain"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 31)
    shop.pay_by_self()  # the lost SELF payment went through after all
    start = len(shop.calls)
    if attempt == "self":
        payment = shop_svc.pay_xu_self(token, order["id"], "r" * 64)
    else:
        payment = shop_svc.show_shop_xu_qr(token, order["id"])
    assert payment["status"] == "paid"
    assert calls_since(shop, start) == [("GET", ORDER)]
    assert stored(shop_svc, token, order)["payment_status"] == "paid"
    assert len(shop.bodies("/payment/initiate")) == 1  # the lost SELF POST only


def test_a_lost_answer_recorded_during_that_read_holds_again(shop_svc, monkeypatch):
    """The claim drops only the record its read cleared: one written meanwhile still holds."""
    monkeypatch.setattr("trendcoffee.service.QR_RECHECK_SECONDS", 0)
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    lose_the_self_answer(shop)
    with pytest.raises(ServiceError, match="xu_uncertain"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 3600)
    real_remote = shop.remote

    def remote():
        mark_merchant(shop_svc, order, xu_self_lost_at=time.time() - 40)  # another lost answer
        return real_remote()

    shop.remote = remote
    with pytest.raises(ServiceError, match="xu_attempt_running"):
        shop_svc.pay_xu_self(token, order["id"], "r" * 64)
    assert len(self_bodies(shop)) == 1
    assert stored(shop_svc, token, order)["merchant"]["xu_self_lost_at"] > 0


def test_the_fallback_shows_the_shop_xu_qr(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    payment = shop_svc.show_shop_xu_qr(token, order["id"])
    assert shop.bodies("/payment/initiate") == [SHOP_QR_BODY]
    assert payment["status"] == "pending" and payment["qr_image"] == PNG
    saved = stored(shop_svc, token, order)
    assert saved["merchant"]["xu_scan"] is False and saved["merchant"]["payment_initiated"] is True
    assert saved["payment"]["qr_image"] == PNG
    with pytest.raises(ServiceError, match="xu_scan_closed"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    with pytest.raises(ServiceError, match="xu_scan_closed"):
        shop_svc.show_shop_xu_qr(token, order["id"])
    assert shop.bodies("/payment/initiate") == [SHOP_QR_BODY]
    assert shop_svc.payment(token, order["id"])["qr_image"] == PNG


def test_a_refused_fallback_leaves_the_order_waiting(shop_svc):
    shop = Shop(refused_methods={"point"})
    token, order = scan_order(shop_svc, shop)
    with pytest.raises(ServiceError, match="merchant_rejected"):
        shop_svc.show_shop_xu_qr(token, order["id"])
    saved = stored(shop_svc, token, order)
    assert saved["merchant"]["xu_scan"] is True and saved["payment"]["status"] == "awaiting_scan"


def test_scan_actions_are_this_guests_own(shop_svc):
    shop = Shop()
    _, order = scan_order(shop_svc, shop)
    other = shop_svc.new_session()
    with pytest.raises(ServiceError, match="order_not_found"):
        shop_svc.pay_xu_self(other, order["id"], QR_TOKEN)
    with pytest.raises(ServiceError, match="order_not_found"):
        shop_svc.show_shop_xu_qr(other, order["id"])
    assert shop.bodies("/payment/initiate") == []


def test_a_vietqr_switch_ends_the_wait_for_a_scan(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    payment = shop_svc.switch_payment(token, order["id"], "vietqr")
    assert payment["qr_image"] == PNG and payment["status"] == "pending"
    with pytest.raises(ServiceError, match="xu_scan_closed"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    assert shop_svc.payment(token, order["id"])["status"] == "pending"


def test_find_member_by_slug_matches_find_member(shop_svc):
    row = {
        "slug": "member1",
        "phonenumber": GUEST_PHONE,
        "firstName": "Nguyễn Văn An",
        "accumulatedPoint": {"totalPoints": 1288},
    }
    connect(shop_svc, Shop(users=[row], history=[]))
    by_phone = shop_svc.find_member(GUEST_PHONE)
    assert by_phone["found"] is True
    assert shop_svc.find_member_by_slug("member1") == by_phone
    assert shop_svc.find_member_by_slug("other-member") == {"found": False}


def test_find_member_by_slug_needs_the_staff_sign_in(shop_svc):
    connect(shop_svc, Shop(), staff=False)
    with pytest.raises(ServiceError, match="member_lookup_unavailable") as caught:
        shop_svc.find_member_by_slug("member1")
    assert caught.value.status == 503


def test_the_fallback_refuses_the_switch_while_it_initiates(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    seen = []

    def switch_meanwhile():
        with pytest.raises(ServiceError, match="xu_attempt_running"):
            shop_svc.switch_payment(token, order["id"], "vietqr")
        seen.append("refused")

    shop.before_initiate = switch_meanwhile
    assert shop_svc.show_shop_xu_qr(token, order["id"])["qr_image"] == PNG
    assert seen == ["refused"]
    assert [b["paymentMethod"] for b in shop.bodies("/payment/initiate")] == ["point"]
    merchant = stored(shop_svc, token, order)["merchant"]
    assert "xu_fallback_pending_at" not in merchant and not merchant.get("switching")


def test_the_switch_refuses_the_fallback_while_it_initiates(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    seen = []

    def fallback_meanwhile():
        with pytest.raises(ServiceError, match="xu_scan_closed"):
            shop_svc.show_shop_xu_qr(token, order["id"])
        with pytest.raises(ServiceError, match="xu_scan_closed"):
            shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
        seen.append("refused")

    shop.before_initiate = fallback_meanwhile
    assert shop_svc.switch_payment(token, order["id"], "vietqr")["qr_image"] == PNG
    assert seen == ["refused"]
    assert [b["paymentMethod"] for b in shop.bodies("/payment/initiate")] == ["bank-transfer"]


def test_a_refused_fallback_restores_only_its_own_fields(shop_svc):
    shop = Shop(refused_methods={"point"})
    token, order = scan_order(shop_svc, shop)
    real = shop_svc.merchant.initiate

    def initiate(target):
        mark_merchant(shop_svc, order, note="written meanwhile")  # not in the claim's copy
        return real(target)

    shop_svc.merchant.initiate = initiate
    with pytest.raises(ServiceError, match="merchant_rejected"):
        shop_svc.show_shop_xu_qr(token, order["id"])
    merchant = stored(shop_svc, token, order)["merchant"]
    assert merchant["note"] == "written meanwhile" and merchant["xu_scan"] is True
    assert "xu_fallback_pending_at" not in merchant and "payment_initiated" not in merchant


def test_a_raw_pending_payment_saved_by_another_saver_keeps_waiting(shop_svc):
    """The invoice worker saves merchant.payment() as read, from its own copy of the order."""
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    raw = {**order["payment"], "status": "pending"}
    shop_svc._save_order(order, payment=raw, payment_status=order["payment_status"])
    assert stored(shop_svc, token, order)["payment"]["status"] == "awaiting_scan"
    shop.self_answers = [refusal(160209)]
    with pytest.raises(ServiceError, match="xu_order_not_payable"):
        shop_svc.pay_xu_self(token, order["id"], QR_TOKEN)
    shop_svc._save_order(order, payment=raw)  # the stale copy still says it waits
    assert stored(shop_svc, token, order)["payment"]["status"] == "review_required"
    paid = {**raw, "status": "paid"}
    shop_svc._save_order(order, payment=paid, payment_status="paid")
    assert stored(shop_svc, token, order)["payment"]["status"] == "paid"


def test_a_vietqr_payment_of_a_switched_order_is_not_turned_into_a_wait(shop_svc):
    shop = Shop()
    token, order = scan_order(shop_svc, shop)
    shop_svc.switch_payment(token, order["id"], "vietqr")
    shop_svc._save_order(order, payment={**order["payment"], "status": "pending"})
    assert stored(shop_svc, token, order)["payment"]["status"] == "pending"
