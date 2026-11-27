"""The kiosk signs in as its own merchant staff account ("NV kiosk", role WAITER, 2026-11-26).

Live facts behind these tests (docs/research/trendcoffee-system-api.md): a staff order is
POST /orders with owner/approvalBy = the staff slug; /payment/initiate/public refuses a staff
order ("Initiate public payment denied") while the staff /payment/initiate pays both kinds; the
public GET /orders/{slug} and /invoice/export/public still work for staff orders.
No requests reach the real coffee shop.
"""

import base64
import json
import time

import httpx
from test_merchant import PNG, place, remote_order

from trendcoffee.merchant import MerchantClient, StaffLogin

PHONE, PASSWORD, SLUG = "0900000000", "secret-pass-1", "kiosk1"


def jwt(exp):
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    return part({"alg": "HS256"}) + "." + part({"exp": exp, "sub": "u1"}) + ".sig"


class Shop:
    """A merchant fake: records calls, signs in, takes staff or public orders."""

    def __init__(self, *, login_status=200, token_life=3600, qr_on_create=True, stale_once=False):
        self.calls, self.logins = [], 0
        self.login_status, self.token_life = login_status, token_life
        self.qr_on_create, self.stale_once = qr_on_create, stale_once
        self.token, self.initiated = None, False

    def __call__(self, request):
        path = request.url.path.removeprefix("/api/latest")
        auth = request.headers.get("authorization")
        self.calls.append((request.method, path, auth))
        if path == "/auth/login":
            body = json.loads(request.content)
            assert body == {"phonenumber": PHONE, "password": PASSWORD}
            if self.login_status != 200:
                return httpx.Response(self.login_status, json={"message": "Invalid credentials"})
            self.logins += 1
            self.token = jwt(int(time.time()) + self.token_life) + str(self.logins)
            return httpx.Response(200, json={"result": {"accessToken": self.token}})
        if path == "/auth/profile":
            assert auth == "Bearer " + self.token
            return httpx.Response(200, json={"result": {"slug": SLUG, "role": {"name": "WAITER"}}})
        if path == "/orders" and request.method == "POST":
            if self.stale_once:
                self.stale_once = False
                return httpx.Response(401, json={"message": "Unauthorized"})
            assert auth == "Bearer " + self.token
            body = json.loads(request.content)
            assert body["owner"] == SLUG and body["approvalBy"] == SLUG
            return self.order()
        if path == "/orders/public":
            assert auth is None
            return self.order()
        if path in ("/payment/initiate", "/payment/initiate/public"):
            assert json.loads(request.content)["paymentMethod"] == "bank-transfer"
            self.initiated = True
            return httpx.Response(200, json={"result": {}})
        if path.startswith("/orders/"):
            return httpx.Response(200, json={"result": remote_order()})
        return httpx.Response(404, json={"message": "unexpected " + path})

    def order(self):
        ready = self.qr_on_create or self.initiated
        return httpx.Response(
            200, json={"result": remote_order(**({} if ready else {"payment": None}))}
        )

    def paths(self, method=None):
        return [p for m, p, _ in self.calls if method in (None, m)]


def connect(svc, shop, staff=True):
    login = StaffLogin(PHONE, PASSWORD) if staff else None
    svc.merchant = MerchantClient(transport=httpx.MockTransport(shop), staff=login)
    return svc


def test_the_kiosk_signs_in_and_places_the_order_as_its_staff_account(svc):
    shop = Shop()
    connect(svc, shop)
    _, _, order = place(svc)
    assert order["payment"]["qr_image"] == PNG
    assert shop.paths("POST") == ["/auth/login", "/orders"]
    assert "/orders/public" not in shop.paths()


def test_the_staff_order_is_paid_through_the_staff_route(svc):
    shop = Shop(qr_on_create=False)
    connect(svc, shop)
    _, _, order = place(svc)
    assert order["payment"]["qr_image"] == PNG
    initiate = [c for c in shop.calls if c[1].startswith("/payment/initiate")]
    assert initiate == [("POST", "/payment/initiate", "Bearer " + shop.token)]


def test_one_sign_in_serves_many_orders_until_the_token_is_near_its_end(svc):
    shop = Shop()
    connect(svc, shop)
    place(svc)
    place(svc)
    assert shop.logins == 1
    shop.token_life = 30  # the next token is already inside the renewal margin
    svc.merchant.staff.forget()
    place(svc)
    place(svc)
    assert shop.logins == 3, "a token about to expire is renewed before use"


def test_a_token_the_merchant_refuses_is_renewed_once_and_the_order_retried(svc):
    shop = Shop(stale_once=True)
    connect(svc, shop)
    _, _, order = place(svc)
    assert order["payment"]["qr_image"] == PNG
    assert shop.paths("POST") == ["/auth/login", "/orders", "/auth/login", "/orders"]


def test_a_failed_sign_in_falls_back_to_the_public_routes(svc):
    shop = Shop(login_status=401, qr_on_create=False)
    connect(svc, shop)
    _, _, order = place(svc)
    assert order["payment"]["qr_image"] == PNG
    assert "/orders/public" in shop.paths() and "/payment/initiate/public" in shop.paths()
    assert "/orders" not in shop.paths("POST")
    before = shop.paths().count("/auth/login")
    place(svc)
    assert shop.paths().count("/auth/login") == before, "no new sign-in right after a failure"


def test_the_password_and_token_never_reach_the_log(svc, caplog):
    shop = Shop(login_status=401)
    connect(svc, shop)
    place(svc)
    shop.login_status = 200
    svc.merchant.staff.forget()
    place(svc)
    assert "Merchant staff sign-in failed" in caplog.text
    for secret in (PHONE, PASSWORD, shop.token):
        assert secret not in caplog.text


def test_without_staff_settings_the_kiosk_keeps_the_public_routes(svc):
    shop = Shop()
    connect(svc, shop, staff=False)
    place(svc)
    assert shop.logins == 0 and "/orders/public" in shop.paths()


def test_staff_settings_come_from_the_environment(monkeypatch):
    from trendcoffee.merchant import from_environment

    monkeypatch.setenv("TREND_MERCHANT_ENABLED", "1")
    monkeypatch.delenv("TREND_MERCHANT_PHONE", raising=False)
    monkeypatch.delenv("TREND_MERCHANT_PASSWORD", raising=False)
    assert from_environment().staff is None
    monkeypatch.setenv("TREND_MERCHANT_PHONE", PHONE)
    monkeypatch.setenv("TREND_MERCHANT_PASSWORD", PASSWORD)
    staff = from_environment().staff
    assert staff is not None and PASSWORD not in repr(staff)
