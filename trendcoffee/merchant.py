"""Trend Coffee's published guest checkout contract; never manufactures payment QR data."""

import base64
import json
import logging
import os
import re
import threading
import time
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, quote_plus, urlparse

import httpx

from .receipt_gift import SHOP_TZ, gift_menu, voucher_sentence
from .service import MIN_PAID_VND, ServiceError, normalize, timestamp

# httpx logs every request URL at INFO: a code lookup's query carries the typed code and a member
# lookup's the phone. Pinned so that no logging setup can ever print them (final review 2026-11-27).
logging.getLogger("httpx").setLevel(logging.WARNING)

BASE = "https://trendcoffee.net/api/latest"
BRANCH = "ba9355f797"
# Leads the merchant order description, which the merchant prints on the invoice
# (user decision 2026-11-04). Not verified on paper yet.
AI_ORDER_NOTICE = (
    "AI ORDER\n"
    "Quý khách vui lòng đợi khoảng 15 phút và nhận món tại quầy thanh toán. "
    "Cảm ơn quý khách!"
)


# With a pickup card (user decisions 2026-11-06) the description names the card, and the table
# or takeaway, so staff can match the order to the card they make vibrate.
#
# The merchant prints the description as ONE run-on paragraph on the bill (newlines dropped,
# each word capitalised), so it is written as short sentences with the guest's information
# first and the technical tag last (user, 2026-11-06 21:50, after seeing a printed bill).
CARD_NOTICE = "Khi thẻ rung, mời bạn đến quầy nhận món. Cảm ơn bạn!"
CARD_NOTICE_FORMAL = "Khi thẻ rung, mời quý khách đến quầy nhận món. Cảm ơn quý khách!"


def _card_place(order):
    if order.get("fulfillment") == "takeaway":
        return "Mang đi"
    return "Bàn " + str(order["table_label"]) if order.get("table_label") else ""


def card_notice(order, *, old_wording=False):
    """The two-line form used earlier on 2026-11-06 (before the paragraph form); orders
    created then keep it on the merchant. `old_wording`: "THẺ RUNG SỐ N" before the noun was
    shortened to "thẻ"."""
    card = ("THẺ RUNG SỐ " if old_wording else "THẺ SỐ ") + str(order["vibrating_card"])
    place = _card_place(order)
    return "AI ORDER\n" + card + (" · " + place if place else "") + "\n" + CARD_NOTICE_FORMAL


def order_description(order, *, legacy=False, old_wording=False, line_breaks=False, kiosk_id=False):
    """The kiosk's merchant description.

    `legacy`: before the AI ORDER notice. `old_wording` / `line_breaks`: the two earlier card
    forms (see `card_notice`). `kiosk_id`: the paragraph form ended "(AI ORDER - Kiosk <id>)"
    until 2026-12-02, when the owner asked for "(AI ORDER)" alone on the printed note. Without a
    card the AI ORDER notice form is kept."""
    note = order.get("order_note")
    # The receipt gift's one sentence, in every form so that `validate` can compare them all.
    gift = order.get("gift") or {}
    percent = gift.get("percent")
    if isinstance(percent, bool) or not isinstance(percent, int) or not 1 <= percent <= 100:
        percent = 15  # a gift saved before the percent was kept, or an unusable one
    gift = voucher_sentence(percent) if gift.get("kind") == "voucher" else ""
    if not legacy and order.get("vibrating_card") and not (old_wording or line_breaks):
        place = _card_place(order)
        text = f"THẺ SỐ {order['vibrating_card']}" + (f" - {place}" if place else "") + ". "
        text += CARD_NOTICE
        if note:
            text += f" Ghi chú của khách: {note.strip().rstrip('.')}."
        if gift:
            text += " " + gift
        return text + (f" (AI ORDER - Kiosk {order['id']})" if kiosk_id else " (AI ORDER)")
    if legacy:
        notice = ""
    elif order.get("vibrating_card"):
        notice = card_notice(order, old_wording=old_wording) + "\n"
    else:
        notice = AI_ORDER_NOTICE + "\n"
    text = notice + "Kiosk " + order["id"]
    text += "\n" + note if note else ""
    return text + ("\n" + gift if gift else "")


# A hidden voucher on every order (user decision 2026-11-06): the shop's private voucher is
# attached while usable and guests are not told. The merchant applies it only by slug (a real
# probe: code "Testmon" was ignored, slug "2b155921ee" charged 31500 of 35000). The kiosk
# accepts a merchant amount exactly as the voucher's own percentage computes it (voucher first,
# then points: spec 2026-11-27-kiosk-vouchers-design.md), never another amount.
# 2026-11-12 (user): "TestAI" (10 %, 30 uses, until 2026-11-15) replaces "Testmon", which the
# merchant reports inactive with no uses left.
# 2026-11-28 (user): "TestAI2611" replaces "TestAI" (inactive, 0 uses left). Public read that day:
# active, percent_order 10 %, 1000 uses, 2026-11-26 to 2026-12-31, no identity check. Staff can
# change it in Settings → Kiosk (hidden_voucher.py), which wins over TREND_HIDDEN_VOUCHER_CODE.
HIDDEN_VOUCHER_CODE = "TestAI2611"
# The hidden voucher is never applied above this percentage; it is also the ceiling the old
# payable rule accepts for orders stored before voucher_percent was recorded.
MAX_VOUCHER_PERCENT = 10
VOUCHER_CACHE_SECONDS = 60
VOUCHER_CODE_CHARS = 50
VOUCHER_PAYMENT_METHODS = {"vietqr": "bank-transfer", "xu": "point"}


def voucher_discount(total, percent):
    """`percent` % of `total` in whole đồng, or None when it is not a whole number: the kiosk
    never rounds a money amount (an exact match with the merchant is the only safe check)."""
    if type(total) is not int or type(percent) is not int:
        return None
    amount, rest = divmod(total * percent, 100)
    return None if rest else amount


class MerchantError(ServiceError):
    def __init__(self, code, *, uncertain=False, http_status=None, reason="", merchant_code=None):
        super().__init__(code, 502)
        self.uncertain = uncertain
        self.http_status = http_status  # the merchant's HTTP status when it answered
        self.reason = reason  # the merchant's own `message` ("Order not found"), "" when unknown
        # The merchant's own numeric `statusCode` of a rejection (160205), None when it has none.
        self.merchant_code = merchant_code
        self.order_post = False  # set by `MerchantClient.create` on an error of the POST /orders


# The merchant's payment codes for a Xu QR token (live 2026-11-27, kiosk camera QR design).
XU_TOKEN_REFUSED = {160201, 160206, 160208}  # the token itself is not usable
XU_NOT_OWNER = 160205  # the token belongs to another member than the order's owner
XU_ALREADY_PAID = 160207
XU_NOT_PAYABLE = {160209, 160210, 160211}  # the order cannot be paid in Xu now


PHONE_PATTERN = re.compile(r"0[35789]\d{8}")


def normalize_phone(text):
    """A Vietnamese mobile number as 10 digits, or ServiceError("invalid_phone")."""
    digits = re.sub(r"[\s.\-]", "", text) if isinstance(text, str) else ""
    if digits.startswith("+84"):
        digits = "0" + digits[3:]
    elif digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    if not PHONE_PATTERN.fullmatch(digits):
        raise ServiceError("invalid_phone")
    return digits


# Nine or more digits in a row, with the separators a number is written with.
LONG_NUMBER = re.compile(r"\+?\d(?:(?:%20|[\s.\-])?\d){8,}")


def _masked(text):
    """`text` on one line with every phone-like number hidden: the merchant echoes request
    paths (with the query) and may name a member's number in its message."""
    return LONG_NUMBER.sub("···", " ".join(text.split()))


def _message(body):
    """The merchant's own `message` from an error body, numbers hidden; "" when none."""
    try:
        message = json.loads(body).get("message")
    except (ValueError, AttributeError):
        return ""
    return _masked(message)[:REJECTION_LOG_CHARS] if isinstance(message, str) else ""


def _merchant_code(body):
    """The merchant's numeric top-level `statusCode` of an error body, None when it has none."""
    try:
        code = json.loads(body).get("statusCode")
    except (ValueError, AttributeError):
        return None
    return code if type(code) is int else None


def from_environment():
    if os.environ.get("TREND_MERCHANT_ENABLED") != "1":
        return None
    phone = os.environ.get("TREND_MERCHANT_PHONE", "").strip()
    password = os.environ.get("TREND_MERCHANT_PASSWORD", "")
    staff = StaffLogin(phone, password) if phone and password else None
    # TREND_HIDDEN_VOUCHER_CODE replaces the built-in code; set empty it turns the hidden voucher off.
    code = os.environ.get("TREND_HIDDEN_VOUCHER_CODE", HIDDEN_VOUCHER_CODE).strip() or None
    client = MerchantClient(voucher_code=code, staff=staff)
    # TREND_GROUP_VOUCHERS=0 turns the members' group vouchers off (no eligible lookup) until a
    # staff order with one is verified live (plan Task 0); typed codes and the hidden voucher stay.
    client.group_vouchers_enabled = os.environ.get("TREND_GROUP_VOUCHERS", "1").strip() != "0"
    return client


STAFF_RENEW_SECONDS = 120  # a token this close to its expiry is renewed before use
STAFF_RETRY_SECONDS = 60  # after a failed sign-in the public routes serve this long


class StaffLogin:
    """The kiosk's own merchant staff account ("NV kiosk", role WAITER; owner decision
    2026-11-26). With it the kiosk places orders as that staff member (POST /orders,
    owner/approvalBy = its slug) and initiates their payment through the staff route, because
    /payment/initiate/public refuses a staff order. A failed sign-in falls back to the public
    routes. The password and tokens are never logged; see docs/research/trendcoffee-system-api.md.
    """

    def __init__(self, phone, password):
        self._phone, self._password = phone, password
        self._token, self._expires, self.slug = None, 0.0, None
        self._failed_at = -STAFF_RETRY_SECONDS
        self._lock = threading.Lock()

    def __repr__(self):
        return f"StaffLogin(signed_in={self._token is not None}, slug={self.slug!r})"

    def forget(self):
        """Drop the token (the merchant refused it) and any wait after a failed sign-in."""
        with self._lock:
            self._token, self._failed_at = None, -STAFF_RETRY_SECONDS

    def token(self, client):
        """A valid access token, signing in when needed; None while signing in fails."""
        with self._lock:
            if self._token and time.time() < self._expires - STAFF_RENEW_SECONDS:
                return self._token
            self._token = None
            if time.monotonic() - self._failed_at < STAFF_RETRY_SECONDS:
                return None
            try:
                result = client._request(
                    "POST",
                    "/auth/login",
                    {"phonenumber": self._phone, "password": self._password},
                )
                token = result["accessToken"]
                if not isinstance(token, str) or not token:
                    raise ValueError("no access token")
                profile = client._request("GET", "/auth/profile", token=token)
                slug = profile["slug"]
                if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", slug):
                    raise ValueError("no staff slug")
            except (MerchantError, KeyError, TypeError, ValueError) as exc:
                self._failed_at = time.monotonic()
                logging.getLogger(__name__).warning(
                    "Merchant staff sign-in failed at %s (%s); the public routes serve for %d s",
                    time.strftime("%H:%M:%S"),
                    getattr(exc, "code", type(exc).__name__),
                    STAFF_RETRY_SECONDS,
                )
                return None
            self._token, self._expires, self.slug = token, _token_expiry(token), slug
            return token


def _token_expiry(token):
    """The JWT's `exp` claim; 50 minutes from now when it cannot be read (tokens live 1 h)."""
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return float(claims["exp"])
    except (IndexError, KeyError, TypeError, ValueError):
        return time.time() + 3000


def table_key(label):
    value = normalize(label).strip().removeprefix("ban ").strip()
    return str(int(value)) if value.isascii() and value.isdigit() else value


INITIATE_TIMEOUT = 8  # seconds; payment initiation is the slow merchant step (1.5-4.2 s seen)
# Live 2026-11-27: POST /voucher/validate took a median 1.79 s, up to 3.55 s (5 calls), close to
# the 4 s default; a timeout at checkout means voucher_unverified and nothing placed.
VOUCHER_VALIDATE_TIMEOUT = 8
REJECTION_LOG_CHARS = 300  # of the merchant's error body kept in the log
BEST_SELLER_CACHE_SECONDS = 600
# A failed ranking is not asked again for this long: while the POS is slow, each "bán chạy"
# question would wait for it again (final review 2026-11-26).
BEST_SELLER_RETRY_SECONDS = 60
GIFT_MENU_CACHE_SECONDS = 60  # a successful staff-menu read of the gift items is reused this long
GIFT_MENU_TIMEOUT = 3  # seconds; the read must not hold up a payment
SHOP_TIMEZONE = "Asia/Ho_Chi_Minh"
SLUG_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,100}")


def _whole_amount(value):
    """A non-negative amount from the merchant as a whole number, or None. Live 2026-11-28:
    /balance `points` came as a decimal, not an int; a fraction is cut down so the kiosk never
    shows more than the member has."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, (float, str)):
        try:
            amount = Decimal(str(value).strip())
        except InvalidOperation:
            return None
        if amount.is_finite() and amount >= 0:
            return int(amount)  # int() of a Decimal cuts toward zero
    return None


class MerchantClient:
    def __init__(self, *, transport=None, voucher_code=None, staff=None):
        self.transport = transport
        self.voucher_code = voucher_code  # the kiosk's own client sets HIDDEN_VOUCHER_CODE
        # (code, offer, looked up at): keyed by code, so a code staff change in Settings never
        # serves the old code's offer, even from a lookup still under way.
        self._voucher = (None, None, -VOUCHER_CACHE_SECONDS)
        self.staff = staff  # StaffLogin, or None: public guest routes only
        self._best_sellers = {}  # days -> (product ids, looked up at)
        self._best_sellers_failed = {}  # days -> when the last lookup failed
        # (shop day, staff-menu items, read at): only a successful read is kept, so a failure
        # is retried; `gift_menu_items` reads from it.
        self._gift_menu = (None, [], 0.0)
        self.group_vouchers_enabled = True  # from_environment reads TREND_GROUP_VOUCHERS

    def _staff_request(self, method, path, data, timeout=4, empty_ok=False, secret=None):
        """(True, answer) through a staff route, or (False, None) when not signed in, so the
        caller takes the public route. `data` may be a function of the staff slug. A token the
        merchant refuses (401: nothing was done) is renewed once and the call repeated."""
        if self.staff is None:
            return False, None
        for attempt in (1, 2):
            token = self.staff.token(self)
            if token is None:
                return False, None
            body = data(self.staff.slug) if callable(data) else data
            try:
                return True, self._request(
                    method,
                    path,
                    body,
                    timeout=timeout,
                    token=token,
                    empty_ok=empty_ok,
                    secret=secret,
                )
            except MerchantError as exc:
                if exc.http_status != 401 or attempt == 2:
                    raise
                self.staff.forget()
        return False, None

    def staff_signed_in(self):
        """True when the staff routes can be used now (signing in when needed); False with no
        staff account or while a failed sign-in lets the public routes serve."""
        return self.staff is not None and self.staff.token(self) is not None

    def _staff_only(self, method, path, data=None, empty_ok=False, timeout=4, secret=None):
        """The answer of a staff-only route; MerchantError("merchant_staff_required") when the
        kiosk is not signed in (these routes have no public form)."""
        signed, result = self._staff_request(
            method, path, data, timeout=timeout, empty_ok=empty_ok, secret=secret
        )
        if not signed:
            raise MerchantError("merchant_staff_required")
        return result

    def _gift_menu_read(self):
        """The flattened items of today's staff menu, from the cache for GIFT_MENU_CACHE_SECONDS.
        Raises ServiceError when not signed in or the read fails or is malformed; only a
        successful read is cached. A transport error already arrives from `_request` as
        MerchantError."""
        day = datetime.now(SHOP_TZ).date().isoformat()
        cached_day, cached, at = self._gift_menu
        if cached_day == day and time.monotonic() - at < GIFT_MENU_CACHE_SECONDS:
            return cached
        result = self._staff_only(
            "GET", f"/menu/specific?branch={BRANCH}&date={day}", timeout=GIFT_MENU_TIMEOUT
        )
        pages = result.get("items") if isinstance(result, dict) and "items" in result else [result]
        if not isinstance(pages, list) or not all(isinstance(page, dict) for page in pages):
            raise MerchantError("merchant_invalid_response", uncertain=True)
        menu_items = []
        for page in pages:
            items = page.get("menuItems")
            if not isinstance(items, list):
                raise MerchantError("merchant_invalid_response", uncertain=True)
            menu_items.extend(items)
        self._gift_menu = (day, menu_items, time.monotonic())
        return menu_items

    def gift_menu_items(self):
        """Every gift item on today's staff menu by product slug ({"variant", "name",
        "available"}, see receipt_gift.gift_menu); None (not {}, which is "no gift items") when
        not signed in or the read fails. Never raises; only a successful read is cached, for
        GIFT_MENU_CACHE_SECONDS."""
        try:
            return gift_menu(self._gift_menu_read())
        except ServiceError as exc:
            self._log_gift_read_failure(exc)
            return None

    @staticmethod
    def _log_gift_read_failure(exc):
        logging.getLogger(__name__).warning(
            "Gift menu read failed at %s (%s)", time.strftime("%H:%M:%S"), exc.code
        )

    @staticmethod
    def _rows(result):
        """The rows of a merchant list answer, paged ({"items": [...]}) or bare."""
        if isinstance(result, dict):
            result = result.get("items")
        if not isinstance(result, list) or not all(isinstance(row, dict) for row in result):
            raise MerchantError("merchant_invalid_response", uncertain=True)
        return result

    def find_member(self, phone):
        """The member whose number is exactly `phone`, or None. The merchant's search matches
        substrings, so other members it returns are dropped and never shown."""
        phone = normalize_phone(phone)
        rows = self._rows(
            self._staff_only(
                "GET", f"/user?role=CUSTOMER&phonenumber={phone}&page=1&size=20&hasPaging=true"
            )
        )
        for row in rows:
            if row.get("phonenumber") != phone:
                continue
            return self._member(row, "Thành viên ···" + phone[-3:])
        return None

    def find_member_by_slug(self, slug):
        """The member whose slug is exactly `slug` (from their Trend-app QR), or None. The
        merchant's search may match more, so other rows are dropped. The slug is the guest's
        QR text: it is masked from the log and the error's reason."""
        if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
            raise ServiceError("invalid_member")
        rows = self._rows(
            self._staff_only(
                "GET",
                f"/user?role=CUSTOMER&slug={quote(slug, safe='')}&page=1&size=20&hasPaging=true",
                secret=slug,
            )
        )
        for row in rows:
            if row.get("slug") == slug:
                return self._member(row, "Thành viên")
        return None

    @staticmethod
    def _member(row, fallback_label):
        """The member dict (`slug`, `label`, `points`) of a merchant /user row."""
        slug = row.get("slug")
        if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
            raise MerchantError("merchant_invalid_response", uncertain=True)
        given = row.get("firstName")
        words = given.split() if isinstance(given, str) else []
        # A "name" with a digit may be a phone number typed as the name: never shown.
        name = words[-1] if words and not any(c.isdigit() for c in words[-1]) else None
        card = row.get("accumulatedPoint")
        points = card.get("totalPoints") if isinstance(card, dict) else 0
        return {
            "slug": slug,
            "label": name or fallback_label,
            "points": points if type(points) is int and points > 0 else 0,
        }

    def usual_items(self, slug, catalog_ids, limit=3):
        """The member's most ordered menu items (variant ids) over their last 20 orders."""
        if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
            raise ServiceError("invalid_member")
        rows = self._rows(
            self._staff_only(
                "GET",
                f"/orders?owner={slug}&page=1&size=20&hasPaging=true&order=DESC",
                secret=slug,  # the slug of a member ID QR (find_member_by_slug)
            )
        )
        count = Counter()
        for row in rows:
            for line in row.get("orderItems") or []:
                variant = line.get("variant") if isinstance(line, dict) else None
                ident = variant.get("slug") if isinstance(variant, dict) else variant
                quantity = line.get("quantity") if isinstance(line, dict) else None
                if ident in catalog_ids and type(quantity) is int and quantity > 0:
                    count[ident] += quantity
        return [ident for ident, _ in count.most_common(limit)]

    def xu_balance(self, slug):
        """The member's Xu (the wallet a Xu payment takes from), as the Trend web app reads it:
        `points` of GET /balance?userSlug= (its use-balance hook, 2026-11-28). None for an
        answer of another shape."""
        if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
            raise ServiceError("invalid_member")
        result = self._staff_only("GET", f"/balance?userSlug={slug}", secret=slug)
        raw = result.get("points") if isinstance(result, dict) else None
        xu = _whole_amount(raw)
        if xu is not None:
            return xu
        # Field names and the type only, never values or the slug: enough to read the log.
        shape = sorted(result) if isinstance(result, dict) else type(result).__name__
        logging.getLogger(__name__).warning(
            "GET /balance answered an unexpected shape: %s; points is a %s",
            shape,
            type(raw).__name__,
        )
        return None

    def best_sellers(self, days=7):
        """Product ids of the last `days` days, most sold first; cached for 10 minutes, and a
        failure for a minute."""
        cached, at = self._best_sellers.get(days, (None, 0))
        if cached is not None and time.monotonic() - at < BEST_SELLER_CACHE_SECONDS:
            return list(cached)
        failed = self._best_sellers_failed.get(days)
        if failed is not None and time.monotonic() - failed < BEST_SELLER_RETRY_SECONDS:
            raise MerchantError("merchant_unreachable", uncertain=True)
        from zoneinfo import ZoneInfo

        today = datetime.now(ZoneInfo(SHOP_TIMEZONE)).date()
        start = today - timedelta(days=days - 1)
        try:
            rows = self._rows(
                self._staff_only(
                    "GET",
                    f"/product-analysis/top-sell/branch/{BRANCH}?type=day"
                    f"&startDate={start.isoformat()}&endDate={today.isoformat()}"
                    "&page=1&size=100&hasPaging=true",
                )
            )
        except MerchantError:
            self._best_sellers_failed[days] = time.monotonic()
            raise
        sold = Counter()
        for row in rows:
            product, quantity = row.get("product"), row.get("totalQuantity")
            ident = product.get("slug") if isinstance(product, dict) else None
            if isinstance(ident, str) and type(quantity) is int and quantity > 0:
                sold[ident] += quantity
        ranked = [ident for ident, _ in sold.most_common()]
        self._best_sellers[days] = (ranked, time.monotonic())
        return list(ranked)

    def apply_points(self, order, points):
        """Reserve `points` (1 point = 1 đ) on the merchant order; only before its QR exists."""
        if type(points) is not int or points <= 0:
            raise ServiceError("invalid_points")
        slug = order["merchant"]["order_slug"]
        self._staff_only(
            "POST", f"/accumulated-point/order/{slug}/apply-points", {"pointsToUse": points}
        )

    def _voucher_offer(self):
        code = self.voucher_code
        if not code:
            return None
        cached, offer, at = self._voucher
        if cached == code and time.monotonic() - at < VOUCHER_CACHE_SECONDS:
            return offer
        try:
            # Quoted and kept out of the log as a typed code is: staff may now type it.
            offer = self._request(
                "GET", "/voucher/specific/public?code=" + quote(code, safe=""), secret=code
            )
        except MerchantError:
            offer = None
        offer = offer if isinstance(offer, dict) else None
        self._voucher = (code, offer, time.monotonic())
        return offer

    def voucher_record(self, raw, *, total, item_ids, payment_method):
        """What the kiosk may apply from the merchant's voucher `raw` for this cart, or None.
        Only an active `percent_order` voucher with uses left, inside its dates, with the cart's
        minimum met, the payment method and every drink allowed, and a whole-đồng discount.
        The merchant's own validation still decides before an order is created."""
        try:
            percent = raw.get("value")
            slug = raw.get("slug")
            methods = {m.get("paymentMethod") for m in raw.get("voucherPaymentMethods", [])}
            eligible = {
                variant.get("slug")
                for entry in raw.get("voucherProducts", [])
                for variant in (entry.get("product") or {}).get("variants", [])
            }
            if (
                raw.get("isActive") is not True
                or raw.get("type") != "percent_order"
                or type(percent) is not int
                or not 0 < percent <= 100
                or not raw.get("remainingUsage", 0) > 0
                or not timestamp(raw["startDate"]) <= time.time() <= timestamp(raw["endDate"])
                or raw.get("minOrderValue", 0) > total
                or VOUCHER_PAYMENT_METHODS.get(payment_method) not in methods
                or not item_ids <= eligible
                or not isinstance(slug, str)
                or not SLUG_PATTERN.fullmatch(slug)
                or voucher_discount(total, percent) is None
                or total - voucher_discount(total, percent) < MIN_PAID_VND
            ):
                return None
            title, code = raw.get("title"), raw.get("code")
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        return {
            "slug": slug,
            "code": code if isinstance(code, str) else "",
            "title": title if isinstance(title, str) else "",
            "percent": percent,
            "identity": raw.get("isVerificationIdentity") is True,
            "methods": methods,
        }

    def voucher_by_code(self, code):
        """The merchant's voucher for a typed `code`, or None when it has none. Private
        vouchers answer here too; the caller validates before applying one."""
        code = code.strip() if isinstance(code, str) else ""
        if not code or len(code) > VOUCHER_CODE_CHARS:
            raise ServiceError("invalid_voucher_code")
        try:
            raw = self._request(
                "GET", "/voucher/specific/public?code=" + quote(code, safe=""), secret=code
            )
        except MerchantError as exc:
            if exc.http_status == 400 and "not found" in exc.reason.lower():
                return None
            raise
        if not isinstance(raw, dict):
            raise MerchantError("merchant_invalid_response", uncertain=True)
        return raw

    def voucher_by_qr(self, identifier):
        """The merchant's voucher for the id a voucher QR holds, or None. Looked up as the POS
        does (web bundle, 2026-12-02): by slug, then by code. The id is kept out of the log."""
        from .voucher_qr import VOUCHER_QR_CHARS

        identifier = identifier.strip() if isinstance(identifier, str) else ""
        if not identifier or len(identifier) > VOUCHER_QR_CHARS:
            raise ServiceError("invalid_voucher_code")
        for key in ("slug", "code"):
            if key == "code" and len(identifier) > VOUCHER_CODE_CHARS:
                return None
            try:
                raw = self._request(
                    "GET",
                    f"/voucher/specific/public?{key}=" + quote(identifier, safe=""),
                    secret=identifier,
                )
            except MerchantError as exc:
                if exc.http_status == 400 and "not found" in exc.reason.lower():
                    continue
                raise
            if not isinstance(raw, dict):
                raise MerchantError("merchant_invalid_response", uncertain=True)
            return raw
        return None

    @staticmethod
    def _voucher_items(lines):
        return [{"quantity": line["quantity"], "variant": line["item_id"]} for line in lines]

    def group_vouchers(self, lines, member_slug, total):
        """The vouchers the merchant lists for this member and cart (their group's), raw rows.
        Private vouchers are never listed; a guest with no member gets none."""
        if not isinstance(member_slug, str) or not SLUG_PATTERN.fullmatch(member_slug):
            raise ServiceError("invalid_member")
        return self._rows(
            self._staff_only(
                "POST",
                "/voucher/order/eligible",
                {
                    "orderItems": self._voucher_items(lines),
                    "branch": BRANCH,
                    "user": member_slug,
                    "minOrderValue": total,
                    "page": 1,
                    "size": 20,
                    "hasPaging": True,
                },
                secret=member_slug,
            )
        )

    def validate_voucher(self, slug, member_slug, lines, secret=None):
        """None when the merchant accepts the voucher for this member and cart (it uses no
        voucher use); MerchantError("voucher_rejected") with the merchant's reason when it
        refuses. A server fault or an expired sign-in stays what it is. A `secret` (the code the
        guest typed) is hidden from the log and the reason, as for the code lookup, and so is the
        member's slug. With no member (`member_slug` None) the public route checks the voucher
        for any guest, `user` "" as the POS sends it (live 2026-12-02: it accepts a voucher that
        verifies no identity, uses no voucher use, and refuses one that does with 143416)."""
        hidden = secret if isinstance(secret, tuple) else (secret,)  # a code, or several
        checked = ((slug, "invalid_voucher"),)
        if member_slug is not None:
            checked += ((member_slug, "invalid_member"),)
        for value, error in checked:
            if not isinstance(value, str) or not SLUG_PATTERN.fullmatch(value):
                raise ServiceError(error)
        body = {
            "voucher": slug,
            "user": member_slug or "",
            "orderItems": self._voucher_items(lines),
        }
        try:
            if member_slug is None:
                self._request(
                    "POST",
                    "/voucher/validate/public",
                    body,
                    empty_ok=True,
                    timeout=VOUCHER_VALIDATE_TIMEOUT,
                    secret=hidden,
                )
            else:
                self._staff_only(
                    "POST",
                    "/voucher/validate",
                    body,
                    empty_ok=True,
                    timeout=VOUCHER_VALIDATE_TIMEOUT,
                    secret=(member_slug, *hidden),
                )
        except MerchantError as exc:
            status = exc.http_status
            if status is not None and 400 <= status < 500 and status != 401:
                raise MerchantError(
                    "voucher_rejected", http_status=exc.http_status, reason=exc.reason
                ) from None
            raise

    def hidden_voucher(self, order):
        """{"slug", "percent", "methods"} of the hidden voucher when it can apply to this order,
        else None. A voucher that verifies identity applies only to an order a member owns. The
        methods (sorted) lock a placed order's payment switch as for a guest's voucher."""
        offer = self._voucher_offer()
        if not isinstance(offer, dict) or offer.get("code") != self.voucher_code:
            return None
        try:
            found = self.voucher_record(
                offer,
                total=order["total_vnd"],
                item_ids={line["item_id"] for line in order["lines"]},
                payment_method=order.get("payment_method", "vietqr"),
            )
        except (KeyError, TypeError):
            return None
        if (
            found is None
            or found["percent"] > MAX_VOUCHER_PERCENT
            or (found["identity"] and not (order.get("member") or {}).get("slug"))
        ):
            return None
        methods = sorted(m for m in found["methods"] if isinstance(m, str))
        return {"slug": found["slug"], "percent": found["percent"], "methods": methods}

    def payable(self, remote, order):
        """What the guest pays. With a voucher of known percentage the merchant computes the
        voucher first, then the points: the listed total less the voucher's exact discount less
        the points, and nothing else is accepted. For orders stored before the percentage was
        recorded: the listed total less the points, or the merchant's total after our voucher
        (at most MAX_VOUCHER_PERCENT off). The merchant must hold the same points: after a
        cancelled reservation its subtotal is back at the full price while the QR still asks the
        reduced amount. A hidden voucher (never told to the guest) that the merchant ignores
        leaves the listed price less the points, accepted when it is no more than the guest was
        told (`payable_vnd`); a voucher the guest saw is never given up silently."""
        points = order.get("points_used", 0)
        merchant = order.get("merchant") or {}
        subtotal = remote.get("subtotal")
        if (remote.get("accumulatedPointsToUse") or 0) != points:
            raise MerchantError("merchant_order_mismatch")
        voucher, percent = merchant.get("voucher"), merchant.get("voucher_percent")
        if voucher and type(percent) is int:
            listed = order["total_vnd"]
            discount = voucher_discount(listed, percent)
            applied = remote.get("voucher")
            expected = None if discount is None else listed - discount - points
            if (
                expected is not None
                and expected > 0
                and isinstance(applied, dict)
                and applied.get("slug") == voucher
                and remote.get("originalSubtotal") == listed
                and subtotal == expected
            ):
                return expected
            told = order.get("payable_vnd")
            if (
                merchant.get("voucher_hidden") is True
                and not applied
                and remote.get("originalSubtotal", listed) == listed
                and subtotal == listed - points
                and type(told) is int
                and 0 < subtotal <= told
            ):
                return subtotal
            raise MerchantError("merchant_order_mismatch")
        total = order["total_vnd"] - points
        if type(subtotal) is not int or subtotal == total or not voucher:
            if points and type(subtotal) is int and subtotal != total:
                raise MerchantError("merchant_order_mismatch")
            return total
        applied = remote.get("voucher")
        if (
            not isinstance(applied, dict)
            or applied.get("slug") != voucher
            or remote.get("originalSubtotal", total) != total
            or not 0 < total - subtotal <= total * MAX_VOUCHER_PERCENT // 100
        ):
            raise MerchantError("merchant_order_mismatch")
        return subtotal

    def _request(self, method, path, data=None, timeout=4, token=None, empty_ok=False, secret=None):
        """The merchant's `result`. With `empty_ok` a 2xx answer without one (voucher validate,
        order delete) is None instead of merchant_invalid_response. A `secret` (a typed voucher
        code, a member's slug, a Xu QR token, or a tuple of them) is hidden from the logged text
        and the error's reason, in any form it is echoed."""
        headers = {"Authorization": "Bearer " + token} if token else None
        try:
            with httpx.Client(
                timeout=timeout, transport=self.transport, follow_redirects=False
            ) as client:
                with client.stream(method, BASE + path, json=data, headers=headers) as response:
                    if not 200 <= response.status_code < 300:
                        # The merchant's own reason, cut short on one line (2026-11-12: two
                        # rejected orders kept only "merchant_rejected").
                        values = (secret,) if isinstance(secret, str) else (secret or ())
                        forms = {
                            form
                            for value in values
                            if value
                            for form in (value, quote(value, safe=""), quote_plus(value))
                        }
                        # Read past the cut so a secret straddling it is whole when hidden.
                        want = REJECTION_LOG_CHARS + 3 * max((len(f) for f in forms), default=0)
                        head = b""
                        try:
                            for chunk in response.iter_bytes():
                                head += chunk
                                if len(head) >= want:
                                    break
                        except httpx.HTTPError:
                            pass  # the log must not turn a rejection into "unreachable"
                        text = head.decode("utf-8", "replace")
                        for form in sorted(forms, key=len, reverse=True):
                            text = re.sub(re.escape(form), "···", text, flags=re.IGNORECASE)
                        head = text.encode()
                        # No phone reaches the log: the path loses its query and the body's
                        # long numbers are masked, whatever the merchant echoes.
                        reason = _masked(head.decode("utf-8", "replace"))
                        logging.getLogger(__name__).warning(
                            "Merchant %s %s rejected at %s with HTTP %d: %s",
                            method,
                            path.split("?")[0],
                            time.strftime("%H:%M:%S"),
                            response.status_code,
                            reason[:REJECTION_LOG_CHARS],
                        )
                        raise MerchantError(
                            "merchant_rejected",
                            uncertain=response.status_code >= 500,
                            http_status=response.status_code,
                            reason=_message(head),
                            merchant_code=_merchant_code(head),
                        )
                    chunks, size = [], 0
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > 2_000_000:
                            raise MerchantError("merchant_invalid_response", uncertain=True)
                        chunks.append(chunk)
                    import json

                    body = json.loads(b"".join(chunks))
                    if not isinstance(body, dict):
                        raise MerchantError("merchant_invalid_response", uncertain=True)
                    if "result" not in body:
                        if empty_ok:
                            return None
                        raise MerchantError("merchant_invalid_response", uncertain=True)
                    return body["result"]
        except httpx.HTTPError:
            raise MerchantError("merchant_unreachable", uncertain=True) from None
        except (ValueError, TypeError):
            raise MerchantError("merchant_invalid_response", uncertain=True) from None

    def tables(self, table_label=None):
        """Read current public table state in merchant order; selecting is not reserving."""
        if table_label is not None and (
            not isinstance(table_label, str) or not 1 <= len(table_label.strip()) <= 50
        ):
            raise ServiceError("invalid_table_label")
        remote = self._request("GET", "/tables?branch=" + BRANCH)
        if not isinstance(remote, list):
            raise MerchantError("merchant_invalid_response")
        tables, ids, names = [], set(), set()
        for row in remote:
            if not isinstance(row, dict):
                raise MerchantError("merchant_invalid_response")
            name, ident = row.get("name"), row.get("slug")
            status, location = row.get("status", "unknown"), row.get("location") or ""
            if (
                not isinstance(name, str)
                or not 1 <= len(name.strip()) <= 50
                or not isinstance(ident, str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", ident)
                or ident in ids
                or table_key(name) in names
                or not isinstance(status, str)
                or not 1 <= len(status) <= 50
                or not isinstance(location, str)
                or len(location) > 200
            ):
                raise MerchantError("merchant_invalid_response")
            ids.add(ident)
            names.add(table_key(name))
            tables.append(
                {
                    "id": ident,
                    "name": name.strip(),
                    "status": status,
                    "available": status == "available",
                    "location": location,
                }
            )
        if table_label is not None:
            tables = [t for t in tables if table_key(t["name"]) == table_key(table_label)]
        available = [t for t in tables if t["available"]]
        from .service import now_iso

        return {
            "source": "merchant_api",
            "source_url": BASE + "/tables?branch=" + BRANCH,
            "branch": BRANCH,
            "live": True,
            "fetched_at": now_iso(),
            "tables": tables,
            "total": len(tables),
            "available_count": len(available),
            "first_available": available[0] if available else None,
            "reservation_created": False,
        }

    @staticmethod
    def _gift_lines(order):
        """The receipt gift's own zero-price line (a cup or keychain), after the guest's lines.
        A voucher gift has no variant and sends no line."""
        variant = (order.get("gift") or {}).get("variant")
        if not variant:
            return []
        return [{"quantity": 1, "variant": variant, "promotion": None, "note": ""}]

    def create(self, order, catalog, voucher=None):
        table = ""
        if order["fulfillment"] == "at_table":
            tables = self.tables(order["table_label"])["tables"]
            if len(tables) != 1:
                raise MerchantError("merchant_table_not_found")
            table = tables[0]["id"]
        for line in order["lines"]:
            item = catalog[line["item_id"]]
            if item.get("branch_id", BRANCH) != BRANCH or any(
                k != "size" or v != item.get("variant_name") for k, v in line["options"].items()
            ):
                raise MerchantError("merchant_unsupported_options")
        payload = {
            "type": "take-out" if order["fulfillment"] == "takeaway" else "at-table",
            "timeLeftTakeOut": 0,
            "deliveryTo": "",
            "deliveryPhone": "",
            "table": table,
            "branch": BRANCH,
            "owner": "",
            "approvalBy": "",
            "orderItems": [
                {
                    "quantity": line["quantity"],
                    "variant": line["item_id"],
                    "promotion": None,
                    "note": line.get("note", ""),
                }
                for line in order["lines"]
            ]
            + self._gift_lines(order),
            "voucher": voucher,
            "description": order_description(order),
        }
        # A member owns the order, so the points land on them (the owner cannot change after
        # creation); the kiosk staff account still approves it. The public route has no owner.
        member = (order.get("member") or {}).get("slug")
        try:
            signed, remote = self._staff_request(
                "POST",
                "/orders",
                lambda slug: {**payload, "owner": member or slug, "approvalBy": slug},
                secret=member,  # a member's slug may come from their ID QR
            )
            return remote if signed else self._request("POST", "/orders/public", payload)
        except MerchantError as exc:
            exc.order_post = True  # the table read and the checks above raise without it
            raise

    def reference(self, remote):
        slug = remote.get("slug") if isinstance(remote, dict) else None
        if not isinstance(slug, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", slug):
            raise MerchantError("merchant_invalid_response", uncertain=True)
        return slug

    def validate(self, remote, order):
        if self.reference(remote) != order["merchant"]["order_slug"]:
            raise MerchantError("merchant_order_mismatch")
        branch = remote.get("branch")
        if isinstance(branch, dict):
            branch = branch.get("slug")
        branch_matches = branch == BRANCH
        if "branch" not in remote:
            # Guest order responses omit branch; bind them to our echoed creation request.
            # Orders placed before the AI ORDER notice still carry the legacy form.
            expected = (
                order_description(order),
                order_description(order, legacy=True),
                order_description(order, old_wording=True),
                order_description(order, line_breaks=True),
                order_description(order, kiosk_id=True),
            )
            branch_matches = remote.get("description") in expected and remote.get("type") == (
                "take-out" if order["fulfillment"] == "takeaway" else "at-table"
            )
        expected = Counter()
        actual = Counter()
        for line in order["lines"]:
            expected[line["item_id"]] += line["quantity"]
        # The POS echoes the receipt gift's zero line once, or leaves it out.
        gift_variant = (order.get("gift") or {}).get("variant")
        gift_line = Counter({gift_variant: 1}) if gift_variant else Counter()
        lines = remote.get("orderItems")
        if not isinstance(lines, list):
            raise MerchantError("merchant_order_mismatch")
        for line in lines:
            if not isinstance(line, dict):
                raise MerchantError("merchant_order_mismatch")
            variant = line.get("variant", {})
            ident = variant.get("slug") if isinstance(variant, dict) else variant
            qty = line.get("quantity")
            if not isinstance(ident, str) or type(qty) is not int or qty <= 0:
                raise MerchantError("merchant_order_mismatch")
            actual[ident] += qty
        if (
            not branch_matches
            or type(remote.get("subtotal")) is not int
            or remote["subtotal"] != self.payable(remote, order)
            or not (actual == expected or actual == expected + gift_line)
        ):
            raise MerchantError("merchant_order_mismatch")

    def fetch(self, order):
        return self._request("GET", "/orders/" + order["merchant"]["order_slug"])

    def initiate(self, order):
        body = {"orderSlug": order["merchant"]["order_slug"], "paymentMethod": "bank-transfer"}
        if order.get("payment_method", "vietqr") == "xu":
            # The merchant's QR for the guest's Xu wallet; no public route, so no fallback.
            body = {**body, "paymentMethod": "point", "pointPaymentType": "qr"}
            signed, result = self._staff_request(
                "POST", "/payment/initiate", body, timeout=INITIATE_TIMEOUT
            )
            if not signed:
                raise MerchantError("merchant_xu_unavailable")
            return result
        # 2026-11-06 and 2026-11-10: initiate answered in just over 4 s after creating the
        # payment, so the 4 s limit left the guest without a QR (merchant_unreachable).
        # The staff route pays staff and guest orders alike (live 2026-11-26).
        signed, result = self._staff_request(
            "POST", "/payment/initiate", body, timeout=INITIATE_TIMEOUT
        )
        if signed:
            return result
        return self._request("POST", "/payment/initiate/public", body, timeout=INITIATE_TIMEOUT)

    def initiate_xu_self(self, order, qr_token):
        """Pay the order in Xu from the guest's own payment QR (`qr_token`, 64 characters): the
        merchant debits the token's wallet when it belongs to the order's owner. Staff-only;
        the token is masked from the log and the error's reason."""
        body = {
            "orderSlug": order["merchant"]["order_slug"],
            "paymentMethod": "point",
            "pointPaymentType": "self",
            "qrToken": qr_token,
        }
        signed, result = self._staff_request(
            "POST", "/payment/initiate", body, timeout=INITIATE_TIMEOUT, secret=qr_token
        )
        if not signed:
            raise MerchantError("merchant_xu_unavailable")
        return result

    def _image(self, value):
        if not isinstance(value, str) or not value or len(value) > 1_500_000:
            raise MerchantError("merchant_invalid_qr")
        if value.startswith("https://"):
            try:
                url = urlparse(value)
                port = url.port
            except ValueError:
                raise MerchantError("merchant_invalid_qr") from None
            if (
                url.hostname
                not in {"trendcoffee.net", "trendcoffee.s3.ap-southeast-1.amazonaws.com"}
                or port not in (None, 443)
                or url.username
                or url.password
            ):
                raise MerchantError("merchant_invalid_qr")
            try:
                with httpx.Client(
                    timeout=4, transport=self.transport, follow_redirects=False
                ) as client:
                    with client.stream("GET", value) as response:
                        if response.status_code != 200:
                            raise MerchantError("merchant_invalid_qr")
                        chunks, size = [], 0
                        for chunk in response.iter_bytes():
                            size += len(chunk)
                            if size > 1_000_000:
                                raise MerchantError("merchant_invalid_qr")
                            chunks.append(chunk)
                        raw = b"".join(chunks)
            except httpx.HTTPError:
                raise MerchantError("merchant_invalid_qr") from None
        else:
            match = re.fullmatch(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=\r\n]+)", value)
            if not match:
                raise MerchantError("merchant_invalid_qr")
            try:
                raw = base64.b64decode(match[2], validate=True)
            except ValueError:
                raise MerchantError("merchant_invalid_qr") from None
        kind = (
            "png"
            if raw.startswith(b"\x89PNG\r\n\x1a\n")
            else "jpeg"
            if raw.startswith(b"\xff\xd8\xff")
            else None
        )
        if kind is None or len(raw) > 1_000_000:
            raise MerchantError("merchant_invalid_qr")
        return f"data:image/{kind};base64," + base64.b64encode(raw).decode()

    def payment(self, remote, order):
        self.validate(remote, order)
        created = remote.get("createdAt") or order["created_at"]
        if not isinstance(created, str):
            raise MerchantError("merchant_invalid_response")
        try:
            created_at = timestamp(created)
        except (ValueError, AttributeError):
            try:
                created_at = datetime.strptime(
                    created.split(" (")[0], "%a %b %d %Y %H:%M:%S GMT%z"
                ).timestamp()
            except ValueError:
                raise MerchantError("merchant_invalid_response") from None
        expires = min(created_at, timestamp(order["created_at"])) + 900
        amount = self.payable(remote, order)
        result = {
            "order_id": order["id"],
            "merchant_order_id": order["merchant"]["order_slug"],
            "amount_vnd": amount,
            "expires_at": expires,
            "status": "pending",
            "qr_image": None,
            "source": "merchant",
            "payment_connected": True,
        }
        payment = remote.get("payment") or {}
        if not isinstance(payment, dict):
            raise MerchantError("merchant_invalid_response")
        state = remote.get("status", "")
        if not isinstance(state, str):
            raise MerchantError("merchant_invalid_response")
        if state in {"cancelled", "failed"} or payment.get("statusCode") == "cancelled":
            result["status"] = "cancelled"
        elif state == "paid" or payment.get("statusCode") == "completed":
            if payment.get("amount") != amount:
                raise MerchantError("merchant_payment_mismatch")
            result["status"] = "paid"
            # How the guest paid, in the shop's words, for the staff dashboard's totals.
            method = payment.get("paymentMethod")
            if isinstance(method, str) and method:
                result["shop_method"] = method
        elif time.time() >= expires:
            result["status"] = "expired"
        elif payment.get("qrCode"):
            method = "point" if order.get("payment_method") == "xu" else "bank-transfer"
            if payment.get("amount") != amount or payment.get("paymentMethod") != method:
                raise MerchantError("merchant_payment_mismatch")
            result["qr_image"] = self._image(payment["qrCode"])
        return result

    def invoice_pdf(self, remote, order):
        """Official invoice only after validated merchant completion; no invented receipt."""
        verified = self.payment(remote, order)
        payment = remote.get("payment") or {}
        if (
            verified["status"] != "paid"
            or remote.get("status") not in {"paid", "completed"}
            or payment.get("statusCode") != "completed"
            or payment.get("statusMessage") != "completed"
        ):
            return None
        invoice = remote.get("invoice")
        if invoice is None:
            return None
        if (
            not isinstance(invoice, dict)
            or not isinstance(invoice.get("slug"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", invoice["slug"])
        ):
            raise MerchantError("merchant_invoice_mismatch")
        try:
            with httpx.Client(
                timeout=10, transport=self.transport, follow_redirects=False
            ) as client:
                with client.stream(
                    "POST",
                    BASE + "/invoice/export/public",
                    json={"order": order["merchant"]["order_slug"]},
                    headers={"Accept": "application/pdf"},
                ) as response:
                    if (
                        response.status_code != 200
                        or response.headers.get("content-type", "").split(";")[0]
                        != "application/pdf"
                    ):
                        raise MerchantError("merchant_invoice_unavailable")
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        data.extend(chunk)
                        if len(data) > 5 * 1024 * 1024:
                            raise MerchantError("merchant_invoice_invalid")
            if not data.startswith(b"%PDF-"):
                raise MerchantError("merchant_invoice_invalid")
            return invoice["slug"], bytes(data)
        except httpx.HTTPError:
            raise MerchantError("merchant_invoice_unavailable") from None
