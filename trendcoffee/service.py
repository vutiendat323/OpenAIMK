"""Business rules shared by HTTP, MCP and the local customer agent."""

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import unicodedata
from datetime import UTC, datetime
from uuid import uuid4

from . import menu_knowledge
from .menu_matching import SORTS, in_category, match_menu, resolve_category
from .store import Store


class ServiceError(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def _menu_filters(
    category,
    min_price_vnd,
    max_price_vnd,
    sort,
    ingredient=None,
    without_ingredient=None,
    categories=None,
):
    """Validated menu filters that were given; an empty dict when there are none."""
    filters = {}
    if ingredient is not None and without_ingredient is not None:
        raise ServiceError("invalid_menu_filter")
    for name, value in (("ingredient", ingredient), ("without_ingredient", without_ingredient)):
        if value is not None:
            if not isinstance(value, str) or not 0 < len(value.strip()) <= 100:
                raise ServiceError("invalid_menu_filter")
            filters[name] = value.strip()
    if category is not None:
        if not isinstance(category, str) or not 0 < len(category.strip()) <= 100:
            raise ServiceError("invalid_menu_filter")
        filters["category"] = category.strip()
    if categories is not None:
        if (
            not isinstance(categories, list)
            or not 1 <= len(categories) <= 20
            or any(
                not isinstance(value, str) or not 0 < len(value.strip()) <= 100
                for value in categories
            )
        ):
            raise ServiceError("invalid_menu_filter")
        filters["categories"] = [value.strip() for value in categories]
    for name, value in (("min_price_vnd", min_price_vnd), ("max_price_vnd", max_price_vnd)):
        if value is not None:
            if type(value) is not int or not 0 <= value <= 10000000:
                raise ServiceError("invalid_menu_filter")
            filters[name] = value
    if filters.get("min_price_vnd", 0) > filters.get("max_price_vnd", 10000000):
        raise ServiceError("invalid_menu_filter")
    if sort is not None:
        if sort not in (*SORTS, "best_sellers"):
            raise ServiceError("invalid_menu_filter")
        filters["sort"] = sort
    return filters


def normalize(value):
    value = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    return "".join(c for c in value if unicodedata.category(c) != "Mn")


def now_iso():
    return datetime.now(UTC).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# Pickup cards (user decisions 2026-11-06): every new order takes one of 10 cards, rotating
# 1..10 (16 until the user cut them to 10 on 2026-11-16); staff make the card vibrate by hand. The number moves on only past a PAID order: an
# unpaid order, even one whose QR is still valid, leaves the number where it is, so the next
# order gets the same card. Local-queue orders (no merchant payment) keep the number they got.
CARD_COUNT = 10

# After a payment initiation whose answer was lost (timeout, dropped connection), the merchant's
# order is read up to this many times, this far apart, for the QR it may already have made.
QR_RECHECKS = 4
QR_RECHECK_SECONDS = 1.0

# A SELF Xu payment whose answer was lost may still land: until this long after its last read,
# no other payment of the order starts. A claim older than the merchant's initiate timeout plus
# this is a crashed attempt, not a running one.
XU_LOST_WAIT_SECONDS = 30


def _xu_attempt_running(merchant, now=None):
    """Whether a SELF payment or the shop-QR fallback of this order may still be in flight at
    the merchant: it holds a recent claim, or lost its answer less than XU_LOST_WAIT_SECONDS ago."""
    from .merchant import INITIATE_TIMEOUT

    now = time.time() if now is None else now
    for key in ("xu_self_pending_at", "xu_fallback_pending_at"):
        at = merchant.get(key)
        if type(at) in (int, float) and now - at <= INITIATE_TIMEOUT + XU_LOST_WAIT_SECONDS:
            return True
    lost = merchant.get("xu_self_lost_at")
    return type(lost) in (int, float) and now - lost < XU_LOST_WAIT_SECONDS


def _next_card(db):
    """The card after the latest paid order, inside the caller's write transaction."""
    rows = db.execute(
        "SELECT data FROM orders WHERE json_extract(data,'$.vibrating_card') IS NOT NULL"
        " ORDER BY rowid DESC"
    )
    for (data,) in rows:
        order = json.loads(data)
        if order.get("payment_status") == "paid" or "merchant" not in order:
            return order["vibrating_card"] % CARD_COUNT + 1
    return 1


PAYMENT_METHODS = ("vietqr", "xu")


def _loyalty(member, points_used, payment_method):
    """The checkout's member ({"slug", "label"} or None), the points asked for (an int or
    "all") and the payment method, checked before any database work."""
    if payment_method not in PAYMENT_METHODS:
        raise ServiceError("invalid_payment_method")
    if member is not None:
        if (
            not isinstance(member, dict)
            or not isinstance(member.get("slug"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", member["slug"])
            or not isinstance(member.get("label"), str)
            or not 1 <= len(member["label"].strip()) <= 100
        ):
            raise ServiceError("invalid_member")
        member = {"slug": member["slug"], "label": member["label"].strip()}
    if points_used != "all" and (type(points_used) is not int or points_used < 0):
        raise ServiceError("invalid_points")
    if points_used and member is None:
        raise ServiceError("points_need_member")
    return member, points_used, payment_method


# Points never pay a whole order: a 0 đ order was never verified live (ruling 2026-11-26).
MIN_PAID_VND = 1000


def _clamped(points, total):
    """The points an order spends (1 point = 1 đ): at most its listed total less 1,000 đ, and
    none on a smaller order. The member's own balance is the merchant's to enforce: a refusal
    keeps the sale at full price."""
    cap = max(total - MIN_PAID_VND, 0)
    return cap if points == "all" else min(points, cap)


# Where a voucher the guest sees comes from: a code they typed, or their member group's.
VOUCHER_SOURCES = ("typed", "group")
# The title of a typed voucher whose own title names its code (final review 2026-11-27).
TYPED_VOUCHER_TITLE = "Mã giảm giá"


def _voucher_option(found, source):
    """A voucher as the kiosk offers it: never its code, which only the guest typed."""
    methods = sorted(m for m in found["methods"] if isinstance(m, str))
    return {
        "slug": found["slug"],
        "title": found["title"],
        "percent": found["percent"],
        "source": source,
        "methods": methods,
        # Only a voucher that verifies no identity says so; a missing key means it does (every
        # stored quote and order before 2026-12-02). Any guest may use one without (owner B).
        **({"identity": False} if found.get("identity") is False else {}),
    }


def _chosen_voucher(voucher):
    """The guest's chosen voucher as the quote keeps it, or None; checked before any work."""
    if voucher is None:
        return None
    from .merchant import SLUG_PATTERN

    try:
        slug, title, percent = voucher["slug"], voucher["title"], voucher["percent"]
        source, methods = voucher["source"], voucher["methods"]
        identity = voucher.get("identity", True)
    except (AttributeError, KeyError, TypeError):
        raise ServiceError("invalid_voucher") from None
    if (
        not isinstance(slug, str)
        or not SLUG_PATTERN.fullmatch(slug)
        or not isinstance(title, str)
        or len(title) > 200
        or type(percent) is not int
        or not 0 < percent <= 100
        or source not in VOUCHER_SOURCES
        or not isinstance(methods, list | tuple | set)
        or not all(isinstance(m, str) for m in methods)
        or not isinstance(identity, bool)
    ):
        raise ServiceError("invalid_voucher")
    found = {
        "slug": slug,
        "title": title,
        "percent": percent,
        "methods": methods,
        "identity": identity,
    }
    return _voucher_option(found, source)


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


# The lab receipt-gift switches, replaced by stored campaigns (TREND_CAMPAIGNS) on 2026-12-09.
OLD_GIFT_ENV = (
    "TREND_GIFTS",
    "TREND_GIFTS_FROM",
    "TREND_GIFTS_UNTIL",
    "TREND_GIFT_CUP_PRODUCT",
    "TREND_GIFT_KEYCHAIN_PRODUCT",
)
PAID_BEFORE = ("paid", "refund_pending", "refunded")  # states only a paid order reaches


def _first_paid(before, after):
    """True when an order becomes paid for the first time: its gift is counted out of stock
    then, and never again (a refund that staff take back was counted already)."""
    return after == "paid" and before not in PAID_BEFORE


class Service:
    catalog_max_age = 24 * 3600

    def __init__(self, path, merchant=None, printer=None, menu_knowledge_paths=()):
        self.store = Store(path)
        # Item knowledge files, first one winning (menu_knowledge.py); none unless passed.
        self.menu_knowledge_paths = tuple(menu_knowledge_paths)
        self.merchant = merchant
        from .invoices import InvoicePrinter
        from .printer import CupsPrinter

        queue = os.environ.get("TREND_PRINT_QUEUE", "")
        if printer is None and queue:
            printer = CupsPrinter(queue)
        self.invoices = InvoicePrinter(self, printer) if printer else None
        # Called as listener(session_id, order), from any thread, once per order when a
        # merchant-verified payment first marks it paid (QR poll, invoice worker or a tool).
        self.paid_listeners = []
        # Reward campaigns: the one running campaign gives each order its receipt gift. The
        # gift-item check reads the merchant set at call time (tests and the API swap it).
        from .campaign_store import Campaigns

        self.campaigns = Campaigns(
            self.store,
            gift_items=lambda: getattr(self.merchant, "gift_menu_items", lambda: None)(),
        )
        self.campaigns.seed()
        if any(name in os.environ for name in OLD_GIFT_ENV):
            logging.getLogger(__name__).warning(
                "TREND_GIFTS* is no longer read; run campaigns from the dashboard "
                "(TREND_CAMPAIGNS=1 allows them)"
            )

    @staticmethod
    def session_id(token):
        return hashlib.sha256(str(token).encode()).hexdigest()

    def _session(self, db, token):
        sid = self.session_id(token)
        row = db.execute("SELECT expires FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row or row["expires"] < time.time():
            raise ServiceError("invalid_session", 401)
        return sid

    def new_session(self):
        token = secrets.token_urlsafe(32)
        sid = hashlib.sha256(token.encode()).hexdigest()
        with self.store.connect(write=True) as db:
            # Expired guest data is removed on new-session creation, at most daily lifetime.
            expired = [
                r[0] for r in db.execute("SELECT id FROM sessions WHERE expires<?", (time.time(),))
            ]
            for old in expired:
                if not self._keep_sales(db, old):
                    continue
                for table in ["events", "handoffs", "orders", "quotes", "working", "memory"]:
                    db.execute(f"DELETE FROM {table} WHERE session=?", (old,))
                db.execute("DELETE FROM sessions WHERE id=?", (old,))
            db.execute("INSERT INTO sessions VALUES (?,?)", (sid, time.time() + 30 * 86400))
        return token

    def _keep_sales(self, db, sid):
        """Copy an expiring session's paid orders into sales_history before they are purged
        (staff dashboard). False when one cannot be copied: the session then stays whole."""
        from .dashboard import sales_record

        order_id = None
        try:
            # The print state is read now: deleting the order also deletes its print job.
            rows = db.execute(
                "SELECT o.id, o.data, p.state FROM orders o "
                "LEFT JOIN print_jobs p ON p.order_id=o.id WHERE o.session=?",
                (sid,),
            ).fetchall()
            for row in rows:
                order_id = row["id"]
                order = json.loads(row["data"])
                if order.get("payment_status") != "paid":
                    continue
                record = sales_record(order, row["state"])
                db.execute(
                    "INSERT OR IGNORE INTO sales_history VALUES (?,?,?)",
                    (record["id"], record["created_at"], encode(record)),
                )
        except Exception:
            logging.getLogger(__name__).exception(
                "Paid order %s was not copied; its session is kept", order_id
            )
            return False
        return True

    def ingest(self, bundle):
        """Operator-only import of curated source data; never a customer tool."""
        with self.store.connect(write=True) as db:
            for doc in bundle.get("knowledge", []):
                if not all(
                    doc.get(k) for k in ["id", "title", "text", "source_url", "verified_at"]
                ):
                    raise ServiceError("invalid_knowledge")
                if not doc["source_url"].startswith("https://trendcoffee.net/"):
                    raise ServiceError("untrusted_source")
                doc = dict(doc)
                verified = timestamp(doc["verified_at"])
                if verified > time.time() + 300:
                    raise ServiceError("future_evidence")
                maximum = verified + (86400 if doc["id"] == "menu_snapshot" else 30 * 86400)
                expires = (
                    min(timestamp(doc["expires_at"]), maximum) if doc.get("expires_at") else maximum
                )
                doc["expires_at"] = datetime.fromtimestamp(expires, UTC).isoformat()
                db.execute(
                    "INSERT OR REPLACE INTO knowledge VALUES (?,?,?,?)",
                    (doc["id"], encode(doc), doc.get("approved") is True, expires),
                )
                db.execute("DELETE FROM knowledge_fts WHERE id=?", (doc["id"],))
                db.execute(
                    "INSERT INTO knowledge_fts VALUES (?,?)",
                    (doc["id"], normalize(doc["title"] + " " + doc["text"])),
                )
            if "menu" in bundle:
                items = bundle["menu"].get("items", [])
                db.execute("DELETE FROM menu")
                db.execute("DELETE FROM menu_categories")
                categories = bundle["menu"].get("categories", [])
                if not isinstance(categories, list):
                    raise ServiceError("invalid_menu_categories")
                seen = set()
                for position, category in enumerate(categories):
                    if not isinstance(category, dict):
                        raise ServiceError("invalid_menu_categories")
                    category = {
                        "source_url": bundle["menu"].get("source_url", ""),
                        "verified_at": bundle["menu"].get("verified_at"),
                        **category,
                    }
                    if (
                        not isinstance(category.get("id"), str)
                        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", category["id"])
                        or category["id"] in seen
                        or not isinstance(category.get("name"), str)
                        or not 1 <= len(category["name"].strip()) <= 200
                        or not isinstance(category.get("source_url"), str)
                        or not category["source_url"].startswith("https://trendcoffee.net/")
                        or not isinstance(category.get("verified_at"), str)
                    ):
                        raise ServiceError("invalid_menu_categories")
                    timestamp(category["verified_at"])
                    seen.add(category["id"])
                    category = {**category, "name": category["name"].strip()}
                    db.execute(
                        "INSERT INTO menu_categories VALUES (?,?,?)",
                        (category["id"], position, encode(category)),
                    )
                for item in items:
                    price = item.get("price_vnd")
                    if (
                        type(price) is not int
                        or not 0 <= price <= 10000000
                        or not item.get("id")
                        or not item.get("name")
                        or not item.get("source_url", "").startswith("https://trendcoffee.net/")
                        or item.get("availability") not in ["unknown", "available", "sold_out"]
                    ):
                        raise ServiceError("invalid_catalog_item")
                    timestamp(item["verified_at"])
                    db.execute("INSERT INTO menu VALUES (?,?)", (item["id"], encode(item)))

    def search(self, query, limit=4):
        tokens = re.findall(r"[a-z0-9]+", normalize(query))[:24]
        if not tokens:
            return []
        match = " OR ".join('"' + token + '"' for token in tokens)
        with self.store.connect() as db:
            rows = db.execute(
                """SELECT k.data FROM knowledge_fts f
                JOIN knowledge k ON k.id=f.id WHERE knowledge_fts MATCH ?
                AND k.approved=1 AND k.expires>?
                ORDER BY bm25(knowledge_fts) LIMIT ?""",
                (match, time.time(), min(max(limit, 1), 8)),
            )
            return [json.loads(row[0]) for row in rows]

    def menu(self, query=""):
        return self.menu_search(query)["items"]

    def menu_knowledge(self):
        """The item knowledge Codex reads, read fresh: the refresh may have changed it."""
        return menu_knowledge.load(*self.menu_knowledge_paths)

    def tables(self, table_label=None):
        if not self.merchant:
            raise ServiceError("live_tables_unavailable", 503)
        return self.merchant.tables(table_label)

    def resolve_table(self, table_label=None):
        if table_label is not None and (
            not isinstance(table_label, str) or len(table_label.strip()) > 50
        ):
            raise ServiceError("invalid_table_label")
        label = (table_label or "").strip()
        if not self.merchant:
            if not label:
                raise ServiceError("table_required")
            return label
        result = self.tables(label or None)
        if label:
            if not result["tables"]:
                raise ServiceError("merchant_table_not_found", 404)
            return result["tables"][0]["name"]
        if not result["first_available"]:
            raise ServiceError("no_available_tables", 409)
        return result["first_available"]["name"]

    def menu_search(
        self,
        query="",
        queries=None,
        *,
        item_ids=None,
        category=None,
        categories=None,
        min_price_vnd=None,
        max_price_vnd=None,
        sort=None,
        ingredient=None,
        without_ingredient=None,
    ):
        with self.store.connect() as db:
            db.execute("BEGIN")  # Read products and category metadata from one snapshot.
            items = [json.loads(row[0]) for row in db.execute("SELECT data FROM menu ORDER BY id")]
            catalog_categories = [
                json.loads(row[0])
                for row in db.execute("SELECT data FROM menu_categories ORDER BY position")
            ]
        if not catalog_categories:
            # Legacy/local snapshots have no category list; retain their actual product groups.
            groups = {}
            for item in items:
                name = item.get("category", "").strip()
                if name:
                    ident = item.get("category_id") or name
                    groups.setdefault(ident, {"id": ident, "name": name})
            catalog_categories = list(groups.values())
        for item in items:
            item["stale"] = time.time() - timestamp(item["verified_at"]) > self.catalog_max_age
        filters = _menu_filters(
            category,
            min_price_vnd,
            max_price_vnd,
            sort,
            ingredient,
            without_ingredient,
            categories=categories,
        )
        if item_ids is not None and filters:
            raise ServiceError("invalid_menu_selection")
        if item_ids is not None:
            if (
                not isinstance(item_ids, list)
                or not 1 <= len(item_ids) <= 20
                or any(not isinstance(ident, str) for ident in item_ids)
            ):
                raise ServiceError("invalid_menu_selection")
            by_id = {item["id"]: item for item in items}
            if any(ident not in by_id for ident in item_ids):
                raise ServiceError("item_not_found", 404)
            return {
                **match_menu([], []),
                "categories": catalog_categories,
                "items": [by_id[ident] for ident in dict.fromkeys(item_ids)],
                "selection": "agent",
            }
        unknown_cats = []
        if "categories" in filters:
            wanted_names = ([filters["category"]] if "category" in filters else []) + filters[
                "categories"
            ]
            resolved_cats, seen_cats, seen_unknown = [], set(), set()
            for name in wanted_names:
                found = resolve_category(name, catalog_categories)
                if found is None:
                    if name not in seen_unknown:
                        seen_unknown.add(name)
                        unknown_cats.append(name)
                    continue
                key = (found.get("id"), found.get("name"))
                if key not in seen_cats:
                    seen_cats.add(key)
                    resolved_cats.append(found)
            if not resolved_cats:
                return {
                    **match_menu([], []),
                    "categories": catalog_categories,
                    "filters": filters,
                    "unknown_categories": unknown_cats,
                }
            items = [item for item in items if any(in_category(item, cat) for cat in resolved_cats)]
            filters.pop("category", None)
            filters["categories"] = [cat["name"] for cat in resolved_cats]
        elif filters.get("category") is not None:
            found = resolve_category(filters["category"], catalog_categories)
            if found is None:
                # Name the real categories so the next call can use one of them.
                return {
                    **match_menu([], []),
                    "categories": catalog_categories,
                    "filters": filters,
                    "unknown_category": filters["category"],
                }
            filters["category"] = found["name"]
            items = [item for item in items if in_category(item, found)]
        if filters.get("min_price_vnd") is not None:
            items = [item for item in items if item["price_vnd"] >= filters["min_price_vnd"]]
        if filters.get("max_price_vnd") is not None:
            items = [item for item in items if item["price_vnd"] <= filters["max_price_vnd"]]
        knowledge = self.menu_knowledge()
        unlisted = None
        word = filters.get("ingredient") or filters.get("without_ingredient")
        if word:
            # The kiosk finds every item with (or without) the ingredient; Codex only words
            # the answer (2026-11-19: scanning the snapshot itself missed Matcha Đá Xay).
            without = "without_ingredient" in filters
            ids, unlisted = menu_knowledge.ingredient_search(
                items, knowledge, word, without=without
            )
            wanted = set(ids)
            items = [item for item in items if item["id"] in wanted]
        terms = ([query] if query.strip() else []) + (queries or [])
        if len(terms) > 20 or any(not isinstance(q, str) or len(q) > 500 for q in terms):
            raise ServiceError("invalid_menu_queries")
        hints = menu_knowledge.name_hints(knowledge, items)
        result = match_menu(items, terms, *hints)
        result["categories"] = catalog_categories
        if unknown_cats:
            result["unknown_categories"] = unknown_cats
        if unlisted is not None and "without_ingredient" in filters:
            result["unlisted_item_ids"] = unlisted
        if terms and result["requires_clarification"]:
            # An unmatched phrase can be a preference rather than a product name.
            # Let the model inspect the full source instead of inferring absence.
            result.update(catalog=items, requires_catalog_review=True)
        if filters:
            if filters.get("sort") == "best_sellers":
                self._rank_best_sellers(result)
            elif filters.get("sort"):
                descending = filters["sort"] == "price_desc"
                result["items"].sort(
                    key=lambda item: -item["price_vnd"] if descending else item["price_vnd"]
                )
            result["filters"] = filters
        return result

    def _rank_best_sellers(self, result):
        """The items in the merchant's ranking of this week's sales by product, unranked items
        after them in their order; the top five products' items marked best_seller. Without
        the ranking the items keep their order and the result says so."""
        from .merchant import MerchantError

        try:
            ranked = self.merchant.best_sellers() if self.merchant else None
        except MerchantError:
            ranked = None
        if ranked is None:
            result["best_sellers_unavailable"] = True
            return
        rank = {product: n for n, product in enumerate(ranked)}
        result["items"].sort(key=lambda item: rank.get(item.get("product_id"), len(rank)))
        for item in result["items"]:
            if rank.get(item.get("product_id"), 5) < 5:
                item["best_seller"] = True

    def remember(self, token, key, value, consent=False):
        if consent is not True:
            raise ServiceError("consent_required")
        if (
            key not in ["taste", "preferred_name"]
            or not isinstance(value, str)
            or not 0 < len(value.strip()) <= 200
        ):
            raise ServiceError("invalid_preference")
        with self.store.connect(write=True) as db:
            sid = self._session(db, token)
            db.execute("INSERT OR REPLACE INTO memory VALUES (?,?,?)", (sid, key, value.strip()))
        return {"saved": True, "scope": "this_guest_session", "expires_in_days_at_most": 30}

    def memory(self, token):
        with self.store.connect() as db:
            sid = self._session(db, token)
            return dict(db.execute("SELECT key,value FROM memory WHERE session=?", (sid,)))

    def forget(self, token):
        with self.store.connect(write=True) as db:
            sid = self._session(db, token)
            db.execute("DELETE FROM memory WHERE session=?", (sid,))
        return {"deleted": True}

    def _lines(self, db, lines):
        if not isinstance(lines, list) or not 1 <= len(lines) <= 20:
            raise ServiceError("invalid_lines")
        result = []
        for line in lines:
            if not isinstance(line, dict):
                raise ServiceError("invalid_lines")
            quantity = line.get("quantity")
            if type(quantity) is not int or not 1 <= quantity <= 100:
                raise ServiceError("invalid_quantity")
            row = db.execute("SELECT data FROM menu WHERE id=?", (line.get("item_id"),)).fetchone()
            if not row:
                raise ServiceError("item_not_found")
            item = json.loads(row[0])
            if time.time() - timestamp(item["verified_at"]) > self.catalog_max_age:
                raise ServiceError("stale_catalog")
            if item["availability"] == "sold_out":
                raise ServiceError("sold_out")
            options = line.get("options", {})
            if not isinstance(options, dict) or any(
                key not in item.get("options", {}) or value not in item["options"][key]
                for key, value in options.items()
            ):
                raise ServiceError("invalid_options")
            note = line.get("note", "")
            if not isinstance(note, str) or len(note) > 300:
                raise ServiceError("invalid_note")
            note = note.strip()
            result.append(
                {
                    "item_id": item["id"],
                    "name": item["name"],
                    "quantity": quantity,
                    "options": options,
                    "note": note,
                    "unit_price_vnd": item["price_vnd"],
                    "subtotal_vnd": item["price_vnd"] * quantity,
                    "catalog_fingerprint": hashlib.sha256(row[0].encode()).hexdigest(),
                }
            )
        if sum(line["quantity"] for line in result) > 100:
            raise ServiceError("quantity_limit")
        return result

    def quote(
        self,
        token,
        lines,
        fulfillment=None,
        table_label=None,
        *,
        checkout_id=None,
        order_note="",
        member=None,
        points_used=0,
        payment_method="vietqr",
        voucher=None,
        xu_scan=False,
    ):
        """The priced cart. A voucher ({"slug", "title", "percent", "source", "methods"}, from
        voucher_options) comes off first, then the points, as the merchant computes them."""
        from .merchant import VOUCHER_PAYMENT_METHODS

        if not isinstance(order_note, str) or len(order_note) > 1000:
            raise ServiceError("invalid_note")
        order_note = order_note.strip()
        member, points_used, payment_method = _loyalty(member, points_used, payment_method)
        voucher = _chosen_voucher(voucher)
        xu_scan = xu_scan is True and payment_method == "xu"
        if voucher:
            # A voucher that verifies identity applies only to an order a member owns.
            if member is None and voucher.get("identity", True):
                raise ServiceError("voucher_needs_member")
            if not self.merchant:
                raise ServiceError("voucher_unavailable", 503)
            if VOUCHER_PAYMENT_METHODS[payment_method] not in voucher["methods"]:
                raise ServiceError("voucher_dropped", 409)
        if fulfillment is None:
            raise ServiceError("fulfillment_required")
        auto_table = fulfillment == "at_table" and (
            table_label is None or isinstance(table_label, str) and not table_label.strip()
        )
        if auto_table:
            # Reuse the durable selection on a lost-response retry, even if the merchant is down.
            previous = None
            with self.store.connect() as db:
                sid = self._session(db, token)
                if checkout_id:
                    quote_id = hashlib.sha256((sid + ":" + checkout_id).encode()).hexdigest()
                    row = db.execute(
                        "SELECT data FROM quotes WHERE id=? AND session=?", (quote_id, sid)
                    ).fetchone()
                    previous = json.loads(row[0]) if row else None
            if previous:
                if not previous.get("table_auto_selected"):
                    raise ServiceError("checkout_changed", 409)
                table_label = previous["table_label"]
            else:
                table_label = self.resolve_table()
        elif fulfillment == "at_table" and (
            not isinstance(table_label, str) or not 1 <= len(table_label.strip()) <= 50
        ):
            raise ServiceError("table_required")
        if fulfillment not in ["takeaway", "at_table"]:
            raise ServiceError("delivery_quote_requires_live_route")
        with self.store.connect(write=True) as db:
            sid = self._session(db, token)
            quote_id = (
                hashlib.sha256((sid + ":" + checkout_id).encode()).hexdigest()
                if checkout_id
                else uuid4().hex
            )
            if checkout_id:
                row = db.execute(
                    "SELECT data FROM quotes WHERE id=? AND session=?", (quote_id, sid)
                ).fetchone()
                if row:
                    previous = json.loads(row[0])
                    fields = ("item_id", "quantity", "options", "note")
                    requested = []
                    for line in lines:
                        if not isinstance(line, dict):
                            continue
                        note = line.get("note", "")
                        if not isinstance(note, str) or len(note) > 300:
                            raise ServiceError("invalid_note")
                        requested.append(
                            {
                                "item_id": line.get("item_id"),
                                "quantity": line.get("quantity"),
                                "options": line.get("options", {}),
                                "note": note.strip(),
                            }
                        )
                    if (
                        len(requested) != len(lines)
                        or requested
                        != [
                            {
                                k: line.get(k, "" if k == "note" else {})
                                if k in ("options", "note")
                                else line[k]
                                for k in fields
                            }
                            for line in previous["lines"]
                        ]
                        or previous["fulfillment"] != fulfillment
                        or previous.get("table_auto_selected", False) != auto_table
                        or (
                            not auto_table
                            and previous["table_label"]
                            != (table_label if fulfillment == "at_table" else None)
                        )
                        or previous.get("order_note", "") != order_note
                        or previous.get("member") != member
                        or previous.get("points_used", 0)
                        != _clamped(
                            points_used,
                            previous["total_vnd"] - previous.get("voucher_discount_vnd", 0),
                        )
                        or previous.get("payment_method", "vietqr") != payment_method
                        or (previous.get("voucher") or {}).get("slug")
                        != (voucher or {}).get("slug")
                        or bool(previous.get("xu_scan")) != xu_scan
                    ):
                        raise ServiceError("checkout_changed", 409)
                    return previous
            priced = self._lines(db, lines)
            mode = "merchant_api" if self.merchant else "local_queue_only"
            total = sum(x["subtotal_vnd"] for x in priced)
            discount = 0
            if voucher:
                from .merchant import voucher_discount

                discount = voucher_discount(total, voucher["percent"])
                # Not a whole amount (the kiosk never rounds money), or under 1,000 đ left to pay.
                if discount is None or total - discount < MIN_PAID_VND:
                    raise ServiceError("voucher_dropped", 409)
            points_used = _clamped(points_used, total - discount)
            quote = {
                "id": quote_id,
                "confirmation_token": secrets.token_urlsafe(24),
                "lines": priced,
                "order_note": order_note,
                **({"member": member} if member else {}),
                "points_used": points_used,
                # Only a voucher the guest sees is named here; the hidden one stays out.
                **({"voucher": voucher, "voucher_discount_vnd": discount} if voucher else {}),
                "payable_vnd": total - discount - points_used,
                "payment_method": payment_method,
                **({"xu_scan": True} if xu_scan else {}),
                "total_vnd": total,
                "currency": "VND",
                "fulfillment": fulfillment,
                "table_label": table_label if fulfillment == "at_table" else None,
                "table_auto_selected": auto_table,
                "total_kind": "listed_items_only",
                "notice": "Tạm tính theo giá niêm yết; chưa đối soát ưu đãi/phí và còn món. Chờ nhân viên xác nhận.",
                "expires_at": time.time() + 300,
                "mode": mode,
            }
            db.execute(
                "INSERT INTO quotes VALUES (?,?,?,?,?)",
                (quote["id"], sid, quote["confirmation_token"], encode(quote), quote["expires_at"]),
            )
        return quote

    def checkout(
        self,
        token,
        lines,
        fulfillment=None,
        table_label=None,
        *,
        checkout_id,
        order_note="",
        member=None,
        points_used=0,
        payment_method="vietqr",
        voucher=None,
        xu_scan=False,
    ):
        """Place the chosen cart and return its QR in one idempotent customer action. The
        member, the points spent, the voucher and the payment method are fixed here, before
        the QR. The merchant checks the voucher again right before the order is placed.
        A Xu order with `xu_scan` and a member waits for the guest's own Xu QR (payment status
        "awaiting_scan", see pay_xu_self) instead of getting the shop's Xu QR."""
        if not isinstance(checkout_id, str) or not 1 <= len(checkout_id) <= 100:
            raise ServiceError("invalid_checkout_id")
        if payment_method == "xu" and self.merchant:
            # Xu has no public route: without the staff sign-in the order would go public and
            # its Xu QR could never be made. Nothing is placed; VietQR can be chosen at once.
            signed_in = getattr(self.merchant, "staff_signed_in", None)
            if signed_in is None or not signed_in():
                raise ServiceError("xu_unavailable", 503)
        quote = self.quote(
            token,
            lines,
            fulfillment,
            table_label,
            checkout_id=checkout_id,
            order_note=order_note,
            member=member,
            points_used=points_used,
            payment_method=payment_method,
            voucher=voucher,
            xu_scan=xu_scan,
        )
        if quote.get("voucher"):
            self._recheck_voucher(token, quote)
        return self.submit(token, quote["id"], quote["confirmation_token"], True)

    def _recheck_voucher(self, token, quote):
        """Ask the merchant whether the quote's voucher still applies, before anything is
        placed: voucher_dropped, or voucher_unverified when it cannot say. Either way the quote
        is forgotten, so the guest can place the same cart again with or without it. A retry
        whose order exists
        is not asked again: that order holds one of the voucher's uses."""
        from .merchant import MerchantError

        with self.store.connect() as db:
            sid = self._session(db, token)
            if db.execute("SELECT 1 FROM orders WHERE quote=?", (quote["id"],)).fetchone():
                return
        try:
            # No member: the public route, for a voucher that verifies no identity (quote).
            self.merchant.validate_voucher(
                quote["voucher"]["slug"], (quote.get("member") or {}).get("slug"), quote["lines"]
            )
        except ServiceError as exc:  # MerchantError included
            rejected = getattr(exc, "code", None) == "voucher_rejected"
            with self.store.connect(write=True) as db:
                db.execute(
                    "DELETE FROM quotes WHERE id=? AND session=?"
                    " AND NOT EXISTS (SELECT 1 FROM orders WHERE quote=?)",
                    (quote["id"], sid, quote["id"]),
                )
            if rejected and isinstance(exc, MerchantError):
                raise ServiceError("voucher_dropped", 409) from None
            raise ServiceError("voucher_unverified", 503) from None

    def _event(self, db, sid, entity, event):
        db.execute(
            "INSERT INTO events(session,entity,type,created_at) VALUES (?,?,?,?)",
            (sid, entity, event, now_iso()),
        )

    def submit(self, token, quote_id, confirmation_token, user_confirmed=False):
        if user_confirmed is not True:
            raise ServiceError("confirmation_required")
        with self.store.connect(write=True) as db:
            sid = self._session(db, token)
            row = db.execute(
                "SELECT * FROM quotes WHERE id=? AND session=?", (quote_id, sid)
            ).fetchone()
            if not row or not hmac.compare_digest(
                row["token"].encode(), str(confirmation_token).encode()
            ):
                raise ServiceError("invalid_confirmation", 403)
            existing = db.execute("SELECT data FROM orders WHERE quote=?", (quote_id,)).fetchone()
            if existing:
                return json.loads(existing[0])
            if row["expires"] < time.time():
                raise ServiceError("quote_expired", 409)
            quote = json.loads(row["data"])
            current = self._lines(db, quote["lines"])
            legacy_compatible_lines = [
                {**line, "note": line.get("note", "")} for line in quote["lines"]
            ]
            if current != legacy_compatible_lines:
                raise ServiceError("catalog_changed", 409)
            order = {
                k: v
                for k, v in quote.items()
                if k not in ["confirmation_token", "expires_at", "xu_scan"]
            }
            order.update(
                id=uuid4().hex,
                quote_id=quote_id,
                status="pending_acceptance",
                payment_status="unverified",
                delivery="local_queue_only",
                created_at=now_iso(),
                vibrating_card=_next_card(db),
            )
            if self.merchant and quote.get("mode") == "merchant_api":
                order["merchant"] = {
                    "state": "creating",
                    **({"xu_scan": True} if quote.get("xu_scan") else {}),
                }
            db.execute(
                "INSERT INTO orders VALUES (?,?,?,?)", (order["id"], quote_id, sid, encode(order))
            )
            self._event(db, sid, order["id"], "pending_acceptance")
        return self._send_merchant(order) if "merchant" in order else order

    def _save_order(self, order, *, drop: tuple[str, ...] = (), **updates):
        """The stored order with `updates` merged in, after deleting its `drop` keys."""
        with self.store.connect(write=True) as db:
            row = db.execute(
                "SELECT session,data FROM orders WHERE id=?", (order["id"],)
            ).fetchone()
            current = json.loads(row["data"])
            for key in drop:
                current.pop(key, None)
            before = current.get("payment_status")
            was_paid = before == "paid"
            if (
                current.get("payment", {}).get("status") == "paid"
                and current["payment"].get("source") == "merchant"
            ):
                updates.pop("payment", None)
                updates.pop("payment_status", None)
            if isinstance(updates.get("payment"), dict):
                # Whoever saves it (the invoice worker reads a raw pending payment), a Xu order
                # that waits for the guest's scan keeps saying so.
                updates["payment"] = self._scan_status({**current, **updates}, updates["payment"])
            current.update(updates)
            db.execute("UPDATE orders SET data=? WHERE id=?", (encode(current), order["id"]))
            if self.invoices and updates.get("merchant", {}).get("state") == "created":
                self.invoices.track(current, db=db)
            if _first_paid(before, current.get("payment_status")):
                self._take_stock(db, current)
        if not was_paid and current.get("payment_status") == "paid":
            self._paid(row["session"], current)
        return current

    @staticmethod
    def _take_stock(db, order):
        """Count the order's gift item out of its campaign's stock, inside the write that first
        marks it paid (`_save_order`, `staff_update`); the gift never fails that write."""
        from .campaign_store import take_stock

        try:
            take_stock(db, order)
        except Exception as error:
            logging.getLogger(__name__).warning(
                "Gift stock not counted for order %s (%s)", order.get("id"), type(error).__name__
            )

    def _paid(self, session, order):
        """Tell listeners, after the paid state is committed; a listener never fails a save."""
        for listener in list(self.paid_listeners):
            try:
                listener(session, json.loads(encode(order)))
            except Exception:
                logging.getLogger(__name__).exception("Paid-order listener failed")

    def _send_merchant(self, order):
        """Create the merchant order and its QR, logging how long each merchant step took."""
        steps, began = [], time.monotonic()

        def step(name, call, *args, **kwargs):
            started = time.monotonic()
            try:
                return call(*args, **kwargs)
            finally:
                steps.append(f"{name} {time.monotonic() - started:.2f}")

        outcome = "error"  # an unexpected exception keeps this
        gift = order.get("gift")
        try:
            result = self._send_merchant_steps(order, step)
            outcome = (result.get("merchant") or {}).get("error") or "ok"
            gift = result.get("gift")
            return result
        finally:
            from .receipt_gift import gift_note

            if note := gift_note(gift):  # a silent fallback to the voucher shows here
                steps.append(note)
            # 2026-11-06: kiosk_checkout took 2.9 s median, up to 10.5 s, all in merchant calls.
            logging.getLogger(__name__).warning(
                "Merchant checkout at %s took %.1f s (%s): %s",
                time.strftime("%H:%M:%S"),
                time.monotonic() - began,
                outcome,
                ", ".join(steps),
            )

    def _send_merchant_steps(self, order, step):
        from .merchant import MerchantError

        def create(voucher):
            """The POS order. A definite refusal by the POS of the POST /orders itself (it answered,
            no POS order exists) of an order carrying a gift item is sent once more with the
            campaign's fallback voucher instead, or with no gift when it has none; an uncertain
            answer may have created the order, so it is never resent, and a check or read before
            the POST (options, the table read) fails as before."""
            nonlocal order
            kwargs = {"voucher": voucher} if voucher else {}
            try:
                return step("create", self.merchant.create, order, catalog, **kwargs)
            except MerchantError as exc:
                gift = order.get("gift")
                if (
                    exc.uncertain
                    or exc.http_status is None
                    or not exc.order_post
                    or not isinstance(gift, dict)
                    or not gift.get("variant")
                ):
                    raise
                from .campaigns import voucher_gift

                percent = gift.get("fallback_percent")
                # Saved before the second POST: validation reads the description from it.
                if isinstance(percent, int) and not isinstance(percent, bool):
                    fallback = voucher_gift(
                        gift.get("campaign"),
                        gift.get("tier"),
                        percent,
                        percent,
                        fallback="create_refused",
                    )
                    order = self._save_order(order, gift=fallback)
                    resent = "resent with the voucher sentence"
                else:
                    order = self._save_order(order, drop=("gift",))
                    resent = "resent without a gift"
                logging.getLogger(__name__).warning(
                    "Gift item refused by the POS at %s (%s); %s",
                    time.strftime("%H:%M:%S"),
                    exc.code,
                    resent,
                )
                return step("create", self.merchant.create, order, catalog, **kwargs)

        try:
            order = self._choose_gift(order, step)
            catalog = {i["id"]: i for i in self.menu()}
            points = order.get("points_used", 0)
            # The guest's voucher, checked at checkout; else the shop's hidden one.
            found = order.get("voucher")
            hidden = not found
            found = found or self._hidden_voucher(order, step)
            if found:
                from .merchant import voucher_discount

                # The hidden voucher was not in the quote's points cap: at least 1,000 đ is
                # still left to pay after it, and the member keeps the points not needed.
                discount = voucher_discount(order["total_vnd"], found["percent"]) or 0
                clamped = _clamped(points, order["total_vnd"] - discount)
                merchant = {
                    **order["merchant"],
                    "voucher": found["slug"],
                    "voucher_percent": found["percent"],
                }
                if found.get("methods") is not None:
                    merchant["voucher_methods"] = sorted(found["methods"])
                if hidden:  # never told to the guest: a merchant that ignores it is no loss
                    merchant["voucher_hidden"] = True
                # Recorded before the POST: validation must know the merchant's exact discount.
                order = self._save_order(
                    order,
                    merchant=merchant,
                    **({"points_used": clamped} if clamped != points else {}),
                )
                points = clamped
                remote = create(found["slug"])
            else:
                remote = create(None)
            slug = self.merchant.reference(remote)
            # "created" enrols the invoice job, whose worker validates the order at once: with
            # points it waits until they are settled, or it fails for good as a mismatch.
            order = self._save_order(
                order,
                merchant={
                    **order["merchant"],
                    "state": "applying_points" if points else "created",
                    "order_slug": slug,
                },
                delivery="merchant_api",
            )
            member = (order.get("member") or {}).get("slug")
            needed = ("branch", "subtotal", "orderItems") + (("owner",) if member else ())
            if not all(key in remote for key in needed):
                remote = step("fetch", self.merchant.fetch, order)
            if member:
                owner = remote.get("owner")
                attached = (owner.get("slug") if isinstance(owner, dict) else owner) == member
                order = self._save_order(
                    order, merchant={**order["merchant"], "member_attached": attached}
                )
                if points and attached:
                    order, remote = self._apply_points(order, points, step)
                elif points:
                    # A public order has no owner, so no points: the sale goes on at full price.
                    order = self._save_order(order, points_used=0)
            if points:
                order = self._save_order(order, merchant={**order["merchant"], "state": "created"})
            payment = step("payment", self.merchant.payment, remote, order)
            if order["merchant"].get("xu_scan") and not order["merchant"].get("member_attached"):
                # SELF Xu is accepted only when the token's user owns the order (live
                # 2026-11-27): an order the shop owns takes the shop's Xu QR as before.
                order = self._save_order(order, merchant={**order["merchant"], "xu_scan": False})
            scanning = order["merchant"].get("xu_scan")  # the guest's own Xu QR pays, no shop QR
            if payment["status"] == "pending" and not payment["qr_image"] and not scanning:
                # Record the attempt BEFORE the POST; reads/retries must never re-initiate blindly.
                order = self._save_order(
                    order, merchant={**order["merchant"], "payment_initiated": True}
                )
                try:
                    step("initiate", self.merchant.initiate, order)
                except MerchantError as exc:
                    if not exc.uncertain:
                        raise
                    payment = self._recheck_payment(order, step)
                    if payment is None:
                        raise
                else:
                    remote = step("fetch", self.merchant.fetch, order)
                    payment = step("payment", self.merchant.payment, remote, order)
            return self._save_order(
                order,
                payment=self._scan_status(order, payment),
                payment_status="paid" if payment["status"] == "paid" else "unverified",
            )
        except MerchantError as exc:
            state = (
                "review_required"
                if order["merchant"].get("order_slug")
                else "uncertain"
                if exc.uncertain
                else "rejected"
            )
            return self._save_order(
                order,
                merchant={**order["merchant"], "state": state, "error": exc.code},
                payment={"status": state, "qr_image": None},
            )

    def _choose_gift(self, order, step):
        """The order with its receipt gift saved, before the POS order is made (validation must
        know what was sent), from the one running reward campaign. An order that already has one
        keeps it; with no running campaign (or the owner's switch off), below its lowest tier, or
        with no gift to give, the order is unchanged. Only an item tier reads the staff menu; a
        failed or missing read means the item is unavailable (the fallback voucher). The gift
        never fails an order: anything else that goes wrong leaves the order without one."""
        if "gift" in order:
            return order
        log = logging.getLogger(__name__)
        try:
            running = self.campaigns.running()
            if running is None:
                return order
            from .campaigns import choose, pick_tier

            campaign_id, data = running
            tier = pick_tier(data, order["total_vnd"])
            if tier is None:
                return order
            available = {}
            if tier["reward"]["type"] == "item":
                gift_items = getattr(self.merchant, "gift_menu_items", None)
                try:
                    available = (step("gift menu", gift_items) if gift_items else None) or {}
                except Exception as exc:
                    log.warning(
                        "Gift menu read failed at %s (%s)",
                        time.strftime("%H:%M:%S"),
                        type(exc).__name__,
                    )
            gift = choose(campaign_id, data, tier, available, self.campaigns.stock(campaign_id))
        except Exception as exc:  # only the type: never a code or slug in the log
            log.warning(
                "Gift choice failed at %s (%s); the order has no gift",
                time.strftime("%H:%M:%S"),
                type(exc).__name__,
            )
            return order
        if gift is None:
            return order
        return self._save_order(order, gift=gift)

    def _hidden_voucher(self, order, step):
        """The shop's hidden voucher ({"slug", "percent"}) for this order, or None. A member
        order with the staff sign-in is also validated for that member and cart; a refusal or
        an unclear answer just leaves it off (the guest was never told of it). Without the
        sign-in the order goes public with no owner, so it is read as a non-member order.
        None for an order with a receipt gift: the gift takes its place."""
        if order.get("gift"):
            return None
        hidden = getattr(self.merchant, "hidden_voucher", None)
        if hidden is None:
            return None
        member = (order.get("member") or {}).get("slug")
        signed_in = getattr(self.merchant, "staff_signed_in", None)
        signed_in = bool(member and signed_in and signed_in())
        if member and not signed_in:
            order = {k: v for k, v in order.items() if k != "member"}
        found = step("voucher", hidden, order)
        if found and signed_in:
            validate = getattr(self.merchant, "validate_voucher", None)
            if validate is None:
                return None
            try:
                step("voucher check", validate, found["slug"], member, order["lines"])
            except ServiceError:  # a refusal, an unclear answer or an odd slug
                return None
        return found

    def _apply_points(self, order, points, step):
        """(order, merchant order) after spending the member's points, before the first
        validation: the stored points must equal what the merchant holds. A refusal keeps the
        sale at full price; an unknown outcome stays a failure (review_required), because a QR
        must not appear while the points are unknown."""
        from .merchant import MerchantError

        order = self._save_order(order, merchant={**order["merchant"], "points_applying": True})
        try:
            step("points", self.merchant.apply_points, order, points)
        except MerchantError as exc:
            if exc.uncertain:
                raise
            order = self._save_order(
                order, points_used=0, merchant={**order["merchant"], "points_error": exc.code}
            )
        return order, step("fetch", self.merchant.fetch, order)

    def _recheck_payment(self, order, step):
        """The verified payment once the merchant's order shows its QR (or a final state), else
        None. Initiation is never repeated: live 2026-11-16 13:46 its answer came after the 8 s
        limit, the merchant had made the QR (the screen showed it at once), and the checkout
        still said merchant_unreachable, so Trend told the guest there was no QR."""
        from .merchant import MerchantError

        for attempt in range(QR_RECHECKS):
            if attempt:
                time.sleep(QR_RECHECK_SECONDS)
            try:
                remote = step("recheck", self.merchant.fetch, order)
                payment = step("payment", self.merchant.payment, remote, order)
            except MerchantError as exc:
                if not exc.uncertain:
                    raise
                continue
            if payment["qr_image"] or payment["status"] != "pending":
                return payment
        return None

    def payment(self, token, order_id):
        """The order's payment state, with its pickup card for the screen and Trend."""
        result = self._payment(token, order_id)  # checks the order belongs to this session
        with self.store.connect() as db:
            row = db.execute(
                "SELECT json_extract(data,'$.vibrating_card') FROM orders WHERE id=?", (order_id,)
            ).fetchone()
        return {**result, "vibrating_card": row[0] if row else None}

    def _payment(self, token, order_id):
        with self.store.connect() as db:
            sid = self._session(db, token)
            row = db.execute(
                "SELECT data FROM orders WHERE id=? AND session=?", (order_id, sid)
            ).fetchone()
            if not row:
                raise ServiceError("order_not_found", 404)
            order = json.loads(row[0])
        merchant = order.get("merchant", {})
        if not self.merchant or not merchant.get("order_slug"):
            state = merchant.get("state", "not_connected")
            if state == "creating" and time.time() - timestamp(order["created_at"]) > 30:
                state = "uncertain"
            return {
                "order_id": order_id,
                "status": state,
                "qr_image": None,
                "payment_connected": False,
            }
        if merchant["state"] == "vanished":
            return order["payment"]  # final: the merchant is not asked again
        if merchant["state"] == "review_required" and merchant.get("error") in {
            "merchant_order_mismatch",
            "merchant_payment_mismatch",
        }:
            return {
                "order_id": order_id,
                "status": "review_required",
                "qr_image": None,
                "payment_connected": True,
            }
        from .merchant import MerchantError

        try:
            remote = self.merchant.fetch(order)
            adopted = self._adopt_switch(order, remote)
            if adopted:
                return adopted["payment"]
            payment = self._scan_status(order, self.merchant.payment(remote, order))
            saved = self._save_order(
                order,
                payment=payment,
                payment_status="paid" if payment["status"] == "paid" else order["payment_status"],
            )
            if payment["status"] == "paid" and self.invoices:
                # Print now: do not wait for this order's turn in the polling queue.
                self.invoices.wake(order_id)
            return saved["payment"]
        except MerchantError as exc:
            if (
                exc.http_status == 400
                and "Order not found" in exc.reason
                and order.get("payment_status") != "paid"
            ):
                # Live 2026-11-26: the merchant removes unpaid orders after a while, unasked.
                # The order is cancelled for good; polling stops here.
                saved = self._save_order(
                    order,
                    merchant={**merchant, "state": "vanished"},
                    payment={
                        "order_id": order_id,
                        "merchant_order_id": merchant["order_slug"],
                        "status": "cancelled",
                        "qr_image": None,
                        "source": "merchant",
                        "payment_connected": True,
                    },
                )
                return saved["payment"]
            return {
                "order_id": order_id,
                "status": "unavailable",
                "qr_image": None,
                "payment_connected": True,
            }

    def switch_payment(self, token, order_id, method):
        """Move this guest's unpaid Xu order to VietQR and return the new payment. A replaced
        Xu QR is refused when scanned (live 2026-11-26), but a bank transfer to a replaced
        VietQR cannot be refused, so this is the only switch: payment_method_locked otherwise,
        xu_attempt_running while the guest's own Xu QR or the shop-QR fallback may still be in
        flight (the guest only has to wait)."""
        from .merchant import VOUCHER_PAYMENT_METHODS, MerchantError

        locked = ServiceError("payment_method_locked", 409)
        order = self._invoice_order(token, order_id)
        merchant = order.get("merchant") or {}
        if (
            method != "vietqr"
            or order.get("payment_method") != "xu"
            or order.get("payment_status") == "paid"
            or not self.merchant
            or not merchant.get("order_slug")
            or order.get("payment") is None  # the checkout has not finished yet
            or merchant.get("state") == "vanished"
            or merchant.get("error") in {"merchant_order_mismatch", "merchant_payment_mismatch"}
        ):
            raise locked
        if _xu_attempt_running(merchant):  # the guest's own Xu QR is being paid, or the fallback
            raise ServiceError("xu_attempt_running", 409)
        methods = merchant.get("voucher_methods")
        if methods is not None and VOUCHER_PAYMENT_METHODS["vietqr"] not in methods:
            # The order's voucher takes no bank transfer: the merchant may refuse that QR or
            # recompute the amount, so the Xu QR stays the way to pay.
            raise ServiceError("voucher_method_locked", 409)
        remote = self.merchant.fetch(order)
        adopted = self._adopt_switch(order, remote)
        if adopted:  # an earlier switch whose answer was lost has gone through since
            return {**adopted["payment"], "vibrating_card": adopted.get("vibrating_card")}
        if merchant.get("switch_pending"):
            # The lost request may still be in flight at the merchant: a second one could leave
            # two VietQRs, so only wait for the first. The Xu QR keeps working meanwhile.
            payment = self._recheck_switch({**order, "payment_method": "vietqr"})
            if payment is None:
                raise locked
            saved = self._switched(order, merchant, payment)
            return {**saved["payment"], "vibrating_card": saved.get("vibrating_card")}
        current = self.merchant.payment(remote, order)
        if current["status"] != "pending":
            paid = current["status"] == "paid"
            self._save_order(
                order, payment=current, payment_status="paid" if paid else order["payment_status"]
            )
            if paid and self.invoices:
                self.invoices.wake(order_id)
            raise locked
        with self.store.connect(write=True) as db:
            # Claimed in one write: a second switch never initiates a second VietQR.
            row = db.execute("SELECT data FROM orders WHERE id=?", (order_id,)).fetchone()
            order = json.loads(row[0])
            if (
                order.get("payment_method") != "xu"
                or order.get("payment_status") == "paid"
                or order["merchant"].get("switching")
                or order["merchant"].get("switch_pending")
            ):
                raise locked
            if _xu_attempt_running(order["merchant"]):
                raise ServiceError("xu_attempt_running", 409)
            order["merchant"] = {**order["merchant"], "switching": True}
            db.execute("UPDATE orders SET data=? WHERE id=?", (encode(order), order_id))
        merchant = {k: v for k, v in order["merchant"].items() if k != "switching"}
        # The stored order says Xu until the merchant holds the bank transfer: the invoice
        # worker fails an order for good when the two disagree.
        target = {**order, "payment_method": "vietqr"}
        lost = False
        try:
            try:
                self.merchant.initiate(target)
            except MerchantError as exc:
                if not exc.uncertain:
                    raise  # refused: the Xu QR stays
                lost = True
                payment = self._recheck_switch(target)
                if payment is None:
                    raise  # the lost answer itself, not what the rechecks saw
            else:
                self._save_order(order, payment_method="vietqr")
                payment = self.merchant.payment(self.merchant.fetch(target), target)
        except MerchantError:
            # After a lost answer the merchant may still switch: a later read adopts its QR.
            self._save_order(
                order, merchant={**merchant, "switch_pending": True} if lost else merchant
            )
            raise
        saved = self._switched(order, merchant, payment)
        return {**saved["payment"], "vibrating_card": saved.get("vibrating_card")}

    def _recheck_switch(self, target):
        """After a lost bank-transfer answer: the VietQR payment once the merchant shows it,
        else None. While the merchant still shows the Xu payment it has not switched yet, which
        is no mismatch (live 2026-11-16: an initiation made its QR after the time limit)."""
        from .merchant import MerchantError

        for attempt in range(QR_RECHECKS):
            if attempt:
                time.sleep(QR_RECHECK_SECONDS)
            try:
                remote = self.merchant.fetch(target)
            except MerchantError as exc:
                if not exc.uncertain:
                    raise
                continue
            if (remote.get("payment") or {}).get("paymentMethod") != "bank-transfer":
                continue
            payment = self.merchant.payment(remote, target)
            if payment["qr_image"] or payment["status"] != "pending":
                return payment
        return None

    def _adopt_switch(self, order, remote):
        """The saved order once the merchant shows the VietQR of this order's switch whose
        answer was lost, else None. Only that case: an unpaid order still stored as Xu."""
        payment = remote.get("payment") if isinstance(remote, dict) else None
        merchant = order.get("merchant") or {}
        if (
            not merchant.get("switch_pending")
            or merchant.get("switching")
            or order.get("payment_method") != "xu"
            or order.get("payment_status") == "paid"
            or not isinstance(payment, dict)
            or payment.get("paymentMethod") != "bank-transfer"
        ):
            return None
        target = {**order, "payment_method": "vietqr"}
        return self._switched(order, merchant, self.merchant.payment(remote, target))

    def _switched(self, order, merchant, payment):
        """Save the order as switched to VietQR with its verified payment."""
        drop = ("error", "switching", "switch_pending")
        saved = self._save_order(
            order,
            merchant={
                **{k: v for k, v in merchant.items() if k not in drop},
                "state": "created",
                "payment_initiated": True,
            },
            payment_method="vietqr",
            payment=payment,
            payment_status="paid" if payment["status"] == "paid" else order["payment_status"],
        )
        if payment["status"] == "paid" and self.invoices:
            self.invoices.wake(order["id"])
        return saved

    @staticmethod
    def _scan_status(order, payment):
        """The payment, as "awaiting_scan" while a Xu order waits for the guest's own Xu QR:
        pending, and no shop QR to show ("review_required" once the merchant said the order
        cannot be paid in Xu). The amount stays: the panel shows it."""
        merchant = order.get("merchant") or {}
        if (
            merchant.get("xu_scan")
            and order.get("payment_method") == "xu"
            and payment.get("status") == "pending"
            and not payment.get("qr_image")
        ):
            # An order the merchant said cannot be paid in Xu no longer waits: staff handle it.
            review = merchant.get("state") == "review_required"
            return {**payment, "status": "review_required" if review else "awaiting_scan"}
        return payment

    def _claim_scan(self, order_id, cleared_lost=None, **claim):
        """The order of a waiting Xu scan with `claim` set on its merchant data, in one write:
        a second attempt, the shop-QR fallback or the switch never runs beside the first (as
        switch_payment claims `switching`). xu_scan_closed when nothing waits any more,
        xu_attempt_running while a SELF payment or the fallback is under way, or lost its
        answer less than XU_LOST_WAIT_SECONDS ago. A lost answer on record (xu_self_lost_at)
        goes in this write only when it is `cleared_lost`, the one a read just showed unpaid
        (_read_after_lost); any other is xu_attempt_running: nothing is sent past it unread."""
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT data FROM orders WHERE id=?", (order_id,)).fetchone()
            order = json.loads(row[0])
            merchant = order.get("merchant") or {}
            if (
                not self.merchant
                or not merchant.get("xu_scan")
                or order.get("payment_method") != "xu"
                or not merchant.get("order_slug")
                or order.get("payment_status") == "paid"
                or merchant.get("state") == "review_required"  # the merchant said: not payable
                or merchant.get("switching")
                or merchant.get("switch_pending")
            ):
                raise ServiceError("xu_scan_closed", 409)
            if _xu_attempt_running(merchant):
                raise ServiceError("xu_attempt_running", 409)
            if "xu_self_lost_at" in merchant:
                if merchant["xu_self_lost_at"] != cleared_lost:
                    raise ServiceError("xu_attempt_running", 409)
                merchant = {k: v for k, v in merchant.items() if k != "xu_self_lost_at"}
            order["merchant"] = {**merchant, **claim}
            db.execute("UPDATE orders SET data=? WHERE id=?", (encode(order), order_id))
        return order

    def _update_merchant(self, order_id, drop=(), **fields):
        """Change only these fields of the stored order's merchant data, read afresh in the
        same write: a claim's copy is never written back over what changed since."""
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT data FROM orders WHERE id=?", (order_id,)).fetchone()
            order = json.loads(row[0])
            merchant = {k: v for k, v in order["merchant"].items() if k not in drop}
            merchant.update(fields)
            if merchant != order["merchant"]:
                order["merchant"] = merchant
                db.execute("UPDATE orders SET data=? WHERE id=?", (encode(order), order_id))

    def pay_xu_self(self, token, order_id, qr_token):
        """Pay this guest's waiting Xu order with the guest's own Xu QR (`qr_token`) and return
        the payment. Refusals leave the order waiting: xu_scan_closed, xu_attempt_running,
        xu_token_refused, xu_not_owner (the QR is another member's), xu_order_not_payable (the
        order goes to review), xu_self_forbidden, xu_uncertain (the answer was lost and the
        order is not paid) or xu_failed. The token is never stored; its length is logged.
        After a lost answer the order is read before anything is sent (_read_after_lost)."""
        order = self._invoice_order(token, order_id)  # this guest's own order
        if not isinstance(qr_token, str) or not qr_token:
            raise ServiceError("xu_token_refused", 409)
        from .merchant import MerchantError

        paid, cleared = self._read_after_lost(order)
        if paid is not None:
            return paid  # the lost payment went through: this QR is never sent
        order = self._claim_scan(order_id, cleared, xu_self_pending_at=time.time())
        outcome = "error"
        try:
            try:
                self.merchant.initiate_xu_self(order, qr_token)
            except MerchantError as exc:
                payment = self._xu_self_failed(order, exc)
            else:
                payment = self._xu_read(order)
                if payment is None or payment["status"] != "paid":
                    # Accepted, but not read paid (live V2 read paid within 1 s): it may still
                    # be under way, so it is held as after a lost answer, never paid twice.
                    payment = self._xu_self_lost(order)
            outcome = payment["status"]
            return payment
        except ServiceError as exc:
            outcome = exc.code
            raise
        finally:
            self._update_merchant(order_id, drop=("xu_self_pending_at",))
            logging.getLogger(__name__).warning(
                "Xu SELF payment at %s: %s (token of %d characters)",
                time.strftime("%H:%M:%S"),
                outcome,
                len(qr_token),
            )

    def _xu_self_failed(self, order, exc):
        """The paid payment when a failed SELF answer hides a paid order, else a ServiceError."""
        from .merchant import XU_ALREADY_PAID, XU_NOT_OWNER, XU_NOT_PAYABLE, XU_TOKEN_REFUSED

        code = exc.merchant_code
        if code in XU_TOKEN_REFUSED:
            raise ServiceError("xu_token_refused", 409) from None
        if code == XU_NOT_OWNER:
            raise ServiceError("xu_not_owner", 409) from None
        if code == XU_ALREADY_PAID:
            payment = self._xu_read(order)
            if payment is not None and payment["status"] == "paid":
                return payment
            raise ServiceError("xu_token_refused", 409) from None
        if code in XU_NOT_PAYABLE:
            self._update_merchant(
                order["id"], state="review_required", error="merchant_xu_self_failed"
            )
            raise ServiceError("xu_order_not_payable", 409) from None
        if exc.http_status == 403:
            raise ServiceError("xu_self_forbidden", 403) from None
        if exc.uncertain:
            return self._xu_self_lost(order)  # the answer was lost
        raise ServiceError("xu_failed", 409) from None

    def _xu_self_lost(self, order):
        """After a SELF answer that was lost, or accepted while the order could not be read or
        read unpaid: it may be paid, or become so a moment later. Read it as _recheck_payment does, never POST
        again: the paid payment, else xu_self_lost_at is recorded (with the claim still held)
        and xu_uncertain. Every other payment then waits XU_LOST_WAIT_SECONDS, and after that
        reads the order first (_read_after_lost)."""
        for attempt in range(QR_RECHECKS):
            if attempt:
                time.sleep(QR_RECHECK_SECONDS)
            payment = self._xu_read(order)
            if payment is not None and payment["status"] == "paid":
                return payment
        self._update_merchant(order["id"], xu_self_lost_at=time.time())
        raise ServiceError("xu_uncertain", 409) from None

    def _read_after_lost(self, order):
        """(paid, cleared) before a new SELF payment or the shop-QR fallback while a lost SELF
        answer is on record and its hold is over: the order is read first (the spec's "fetch
        first"). `paid` is the payment when the lost one went through (nothing is sent then);
        `cleared` is the record when the read shows the order unpaid, for _claim_scan to drop.
        xu_attempt_running while the order cannot be read. (None, None) with no record, or
        while the hold or a claim lasts or nothing waits: _claim_scan refuses then."""
        merchant = order.get("merchant") or {}
        if (
            not self.merchant
            or "xu_self_lost_at" not in merchant
            or not merchant.get("xu_scan")
            or _xu_attempt_running(merchant)
        ):
            return None, None
        payment = self._xu_read(order)
        if payment is None:
            raise ServiceError("xu_attempt_running", 409)
        if payment["status"] == "paid":
            return payment, None
        return None, merchant["xu_self_lost_at"]

    def _xu_read(self, order):
        """The payment read from the merchant and saved, with its pickup card, or None when
        the merchant cannot be read."""
        from .merchant import MerchantError

        try:
            payment = self._scan_status(
                order, self.merchant.payment(self.merchant.fetch(order), order)
            )
        except MerchantError:
            return None
        paid = payment["status"] == "paid"
        saved = self._save_order(
            order,
            payment=payment,
            payment_status="paid" if paid else order["payment_status"],
        )
        if paid and self.invoices:
            self.invoices.wake(order["id"])
        return {**saved["payment"], "vibrating_card": saved.get("vibrating_card")}

    def show_shop_xu_qr(self, token, order_id):
        """The fallback of a waiting Xu order: the shop's Xu QR, as a Xu order without a scan
        gets it, and the payment with its `qr_image`. The order stops waiting for a scan.
        xu_scan_closed or xu_attempt_running when it cannot. While it runs, the switch to
        VietQR is refused (xu_attempt_running): two initiations never run on one order. After a
        lost SELF answer the order is read first, and a paid one gets no shop QR."""
        from .merchant import MerchantError

        order = self._invoice_order(token, order_id)  # this guest's own order
        paid, cleared = self._read_after_lost(order)
        if paid is not None:
            return paid  # the lost SELF payment went through
        # Recorded before the POST, as at checkout: the initiation is never repeated blindly.
        order = self._claim_scan(
            order_id,
            cleared,
            xu_scan=False,
            payment_initiated=True,
            xu_fallback_pending_at=time.time(),
        )
        try:
            try:
                self.merchant.initiate(order)
            except MerchantError as exc:
                if not exc.uncertain:
                    # Refused: no QR was made, so the order still waits for the guest's scan.
                    self._update_merchant(order_id, drop=("payment_initiated",), xu_scan=True)
                    raise
                payment = self._recheck_payment(order, lambda name, call, *a, **k: call(*a, **k))
                if payment is None:
                    raise  # a later read shows the QR when the merchant made it
            else:
                payment = self.merchant.payment(self.merchant.fetch(order), order)
            paid = payment["status"] == "paid"
            saved = self._save_order(
                order,
                payment=payment,
                payment_status="paid" if paid else order["payment_status"],
            )
        finally:
            self._update_merchant(order_id, drop=("xu_fallback_pending_at",))
        if paid and self.invoices:
            self.invoices.wake(order_id)
        return {**saved["payment"], "vibrating_card": saved.get("vibrating_card")}

    def voucher_options(self, lines, *, member, code=None, payment_method, scanned=None):
        """{"options": [...], "code_error": None | reason} for this cart: the voucher of a
        typed `code` or of a `scanned` voucher QR id (voucher_qr_id) the merchant validated for
        this guest and cart, and the member's group vouchers, largest first. Without a member
        only a voucher that verifies no identity applies (owner B, 2026-12-02). The code and the
        id go only to the merchant's lookup; they are never returned or logged. A failed group
        lookup (the merchant slow or down, or its staff sign-in failing) adds
        "group_failed": True, so the caller keeps what it had."""
        member, _, payment_method = _loyalty(member, 0, payment_method)
        asked = code or scanned
        unavailable = {"options": [], "code_error": "voucher_unavailable" if asked else None}
        if not self.merchant or getattr(self.merchant, "staff", None) is None:
            return unavailable
        with self.store.connect() as db:
            priced = self._lines(db, lines)
        if not self.merchant.staff_signed_in():
            return {**unavailable, "group_failed": True} if member else unavailable
        cart = {
            "total": sum(line["subtotal_vnd"] for line in priced),
            "item_ids": {line["item_id"] for line in priced},
            "payment_method": payment_method,
        }
        options, code_error, failed = [], None, False
        if asked:
            typed, code_error = self._typed_voucher(
                code, member, priced, cart, scanned=None if code else scanned
            )
            options += [typed] if typed else []
        # TREND_GROUP_VOUCHERS=0 (merchant.from_environment): no eligible lookup at all.
        if member and getattr(self.merchant, "group_vouchers_enabled", True):
            try:
                rows = self.merchant.group_vouchers(priced, member["slug"], cart["total"])
            except ServiceError:  # slow, down or an odd answer: the sale goes on without
                rows, failed = [], True
            for row in rows:
                found = self.merchant.voucher_record(row, **cart)
                options += [_voucher_option(found, "group")] if found else []
        unique, listed = {}, {o["slug"]: o["title"] for o in options if o["source"] == "group"}
        for option in options:
            if option["slug"] in listed:  # a voucher the member is offered anyway: its own title
                option = {**option, "title": listed[option["slug"]]}
            unique.setdefault(option["slug"], option)
        ranked = sorted(unique.values(), key=lambda option: -option["percent"])
        return {
            "options": ranked,
            "code_error": code_error,
            **({"group_failed": True} if failed else {}),
        }

    def _typed_voucher(self, code, member, priced, cart, *, scanned=None):
        """(option, None) for a typed code, or a `scanned` voucher QR id, the merchant accepts
        for this guest and cart, else (None, reason): voucher_not_found,
        voucher_type_unsupported, voucher_not_applicable, voucher_needs_member,
        voucher_rejected:<the merchant's reason> or voucher_unavailable."""
        from .merchant import MerchantError

        secret = (scanned if scanned is not None else code).strip()
        try:
            if scanned is not None:
                raw = self.merchant.voucher_by_qr(scanned)
            else:
                raw = self.merchant.voucher_by_code(code)
        except MerchantError:
            return None, "voucher_unavailable"
        except ServiceError:  # empty or longer than any code
            return None, "voucher_not_found"
        if raw is None:
            return None, "voucher_not_found"
        found = self.merchant.voucher_record(raw, **cart)
        if found is None:
            supported = raw.get("type") == "percent_order"
            return None, "voucher_not_applicable" if supported else "voucher_type_unsupported"
        if member is None and found["identity"]:
            return None, "voucher_needs_member"
        try:
            # No member: the public route (it refuses a voucher that verifies identity too).
            # Both the text the guest gave and the voucher's own code stay private (final
            # review M4: a scanned slug's refusal may name the code).
            hidden = tuple({secret, str(found.get("code") or "").strip()} - {""})
            self.merchant.validate_voucher(
                found["slug"], (member or {}).get("slug"), priced, secret=hidden
            )
        except MerchantError as exc:
            if exc.code != "voucher_rejected":
                return None, "voucher_unavailable"
            # The reason reaches the screen and Trend: never with the code in it.
            reason = exc.reason
            for text in sorted(hidden, key=len, reverse=True):
                reason = re.sub(re.escape(text), "···", reason, flags=re.IGNORECASE)
            return None, f"voucher_rejected:{reason}" if reason else "voucher_rejected"
        except ServiceError:
            return None, "voucher_unavailable"
        private = {secret.lower(), str(found.get("code") or "").strip().lower()} - {""}
        if any(text in found["title"].lower() for text in private):
            # A private code must never show or be spoken through the voucher's title.
            found = {**found, "title": TYPED_VOUCHER_TITLE}
        return _voucher_option(found, "typed"), None

    def recheck_voucher(self, option, lines, *, member, payment_method):
        """A typed voucher `option` checked again for new lines, member or payment method,
        without its code (the kiosk keeps none): the option while the merchant still accepts
        it, None once it cannot apply. An uncertain answer keeps it: checkout validates again
        before anything is placed."""
        from .merchant import VOUCHER_PAYMENT_METHODS, MerchantError, voucher_discount

        option = _chosen_voucher(option)
        member, _, payment_method = _loyalty(member, 0, payment_method)
        if option is None or not self.merchant:
            return None
        if member is None and option.get("identity", True):
            return None
        with self.store.connect() as db:
            priced = self._lines(db, lines)
        total = sum(line["subtotal_vnd"] for line in priced)
        discount = voucher_discount(total, option["percent"])
        if (
            VOUCHER_PAYMENT_METHODS[payment_method] not in option["methods"]
            or discount is None
            or total - discount < MIN_PAID_VND
        ):
            return None
        try:
            self.merchant.validate_voucher(option["slug"], (member or {}).get("slug"), priced)
        except MerchantError as exc:
            return None if exc.code == "voucher_rejected" else option
        except ServiceError:
            return option
        return option

    def find_member(self, phone):
        """The member whose number is exactly `phone`, with their usual menu items, or
        {"found": False}. The number itself is never kept, logged or returned."""
        return self._member_lookup("find_member", phone)

    def find_member_by_slug(self, slug):
        """The member whose slug is exactly `slug` (read from their Trend-app QR): the same
        answer and errors as find_member. The slug is never kept, logged or returned."""
        return self._member_lookup("find_member_by_slug", slug)

    def _member_lookup(self, method, key):
        from .merchant import MerchantError

        if not self.merchant or getattr(self.merchant, "staff", None) is None:
            raise ServiceError("member_lookup_unavailable", 503)
        try:
            member = getattr(self.merchant, method)(key)
        except MerchantError:
            raise ServiceError("member_lookup_unavailable", 503) from None
        if member is None:
            return {"found": False}
        names = {item["id"]: item["name"] for item in self.menu()}
        try:
            usual = self.merchant.usual_items(member["slug"], set(names))
        except (MerchantError, TypeError, ValueError, KeyError):
            # The member and points still count without their history; an odd merchant shape
            # must not close the guest's socket.
            usual = []
        try:
            # The menu greets the member with their Xu (owner 2026-11-28); without it they
            # still count.
            xu = self.merchant.xu_balance(member["slug"])
        except (MerchantError, ServiceError, TypeError, ValueError, AttributeError):
            xu = None
        return {
            "found": True,
            **member,
            "xu": xu,
            "usual_items": [{"id": ident, "name": names[ident]} for ident in usual],
        }

    def _invoice_order(self, token, order_id):
        with self.store.connect() as db:
            sid = self._session(db, token)
            row = db.execute(
                "SELECT data FROM orders WHERE id=? AND session=?", (order_id, sid)
            ).fetchone()
            if not row:
                raise ServiceError("order_not_found", 404)
            return json.loads(row[0])

    def print_invoice(self, token, order_id):
        """Idempotently request this guest's official paid invoice; never force/reprint."""
        order = self._invoice_order(token, order_id)
        if self.invoices is None:
            raise ServiceError("invoice_printing_disabled", 503)
        if not self.merchant or not order.get("merchant", {}).get("order_slug"):
            raise ServiceError("merchant_order_required", 409)
        self.invoices.track(order)
        return self.invoices.status(order_id)

    def invoice_status(self, token, order_id):
        self._invoice_order(token, order_id)
        return (
            self.invoices.status(order_id)
            if self.invoices
            else {
                "order_id": order_id,
                "state": "disabled",
            }
        )

    def progress(self, token):
        with self.store.connect() as db:
            sid = self._session(db, token)
            return {
                "orders": [
                    json.loads(r[0])
                    for r in db.execute(
                        "SELECT data FROM orders WHERE session=? ORDER BY rowid DESC LIMIT 100",
                        (sid,),
                    )
                ],
                "handoffs": [
                    json.loads(r[0])
                    for r in db.execute(
                        "SELECT data FROM handoffs WHERE session=? ORDER BY rowid DESC LIMIT 100",
                        (sid,),
                    )
                ],
                "events": [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,entity,type,created_at FROM events WHERE session=? ORDER BY id DESC LIMIT 200",
                        (sid,),
                    )
                ],
                "mode": "merchant_api" if self.merchant else "local_queue_only",
            }

    def handoff(self, token, reason):
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 1000:
            raise ServiceError("invalid_reason")
        with self.store.connect(write=True) as db:
            sid = self._session(db, token)
            result = {
                "id": uuid4().hex,
                "reason": reason.strip(),
                "status": "queued_local",
                "delivered": False,
                "created_at": now_iso(),
            }
            db.execute("INSERT INTO handoffs VALUES (?,?,?)", (result["id"], sid, encode(result)))
            self._event(db, sid, result["id"], "handoff_queued_local")
        return result

    def staff_queue(self):
        with self.store.connect() as db:
            return {
                "orders": [
                    json.loads(r[0])
                    for r in db.execute("SELECT data FROM orders ORDER BY rowid DESC LIMIT 100")
                ],
                "handoffs": [
                    json.loads(r[0])
                    for r in db.execute("SELECT data FROM handoffs ORDER BY rowid DESC LIMIT 100")
                ],
            }

    def staff_update(self, order_id, status=None, payment_status=None):
        transitions = {
            "pending_acceptance": ["accepted", "rejected", "cancelled"],
            "accepted": ["preparing", "cancelled"],
            "preparing": ["ready", "cancelled"],
            "ready": ["completed", "cancelled"],
        }
        payments = {
            "unverified": ["paid", "failed"],
            "failed": ["paid"],
            "paid": ["refund_pending"],
            "refund_pending": ["refunded", "paid"],
        }
        if (status is None) == (payment_status is None):
            raise ServiceError("one_transition_required")
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT session,data FROM orders WHERE id=?", (order_id,)).fetchone()
            if not row:
                raise ServiceError("order_not_found", 404)
            order = json.loads(row["data"])
            key, target, allowed = (
                ("status", status, transitions)
                if status is not None
                else ("payment_status", payment_status, payments)
            )
            if target not in allowed.get(order[key], []):
                raise ServiceError("invalid_transition", 409)
            before = order.get("payment_status")
            order[key] = target
            db.execute("UPDATE orders SET data=? WHERE id=?", (encode(order), order_id))
            if _first_paid(before, order.get("payment_status")):
                self._take_stock(db, order)
            self._event(db, row["session"], order_id, key + ":" + target)
        return order

    def staff_handoff(self, handoff_id, status):
        transitions = {"queued_local": ["acknowledged"], "acknowledged": ["resolved"]}
        with self.store.connect(write=True) as db:
            row = db.execute(
                "SELECT session,data FROM handoffs WHERE id=?", (handoff_id,)
            ).fetchone()
            if not row:
                raise ServiceError("handoff_not_found", 404)
            result = json.loads(row["data"])
            if status not in transitions.get(result["status"], []):
                raise ServiceError("invalid_transition", 409)
            result.update(status=status, delivered=True, updated_at=now_iso())
            db.execute("UPDATE handoffs SET data=? WHERE id=?", (encode(result), handoff_id))
            self._event(db, row["session"], handoff_id, "handoff:" + status)
        return result

    def working_draft(self, token, lines=None, clear=False):
        """Short-lived conversation state, separate from opt-in retained preferences."""
        with self.store.connect(write=True) as db:
            sid = self._session(db, token)
            if clear:
                db.execute("DELETE FROM working WHERE session=?", (sid,))
                return None
            if lines is not None:
                self._lines(db, lines)
                db.execute(
                    "INSERT OR REPLACE INTO working VALUES (?,?,?)",
                    (sid, encode(lines), time.time() + 900),
                )
                return lines
            row = db.execute("SELECT data,expires FROM working WHERE session=?", (sid,)).fetchone()
            return json.loads(row["data"]) if row and row["expires"] > time.time() else None
