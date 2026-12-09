"""Reward campaigns in the kiosk database: states, the one-live-campaign rule, stock and a log.

The rules over a campaign's ``data`` live in ``campaigns``; this module stores them. Every write
is one ``Store.connect(write=True)`` transaction together with its log line. The log never holds
a staff code, member slug or voucher code (none reaches this class).
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from collections.abc import Callable, Mapping
from datetime import date, datetime
from uuid import uuid4

from .campaigns import in_schedule, seed_data, shown_state, switch_on, validate
from .receipt_gift import SHOP_TZ
from .service import ServiceError, now_iso

log = logging.getLogger(__name__)

# action -> (stored states it applies to, the state it leads to, its log action)
TRANSITIONS = {
    "start": (("draft",), "active", "started"),
    "pause": (("active",), "paused", "paused"),
    "resume": (("paused",), "active", "resumed"),
    "end": (("active", "paused"), "archived", "ended"),
}
ITEM_KINDS = ("item", "cup", "keychain")  # the lab receipt-gift kinds read as item


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _stored(row) -> dict:
    """The stored data, validated again (a hand edit may have broken it)."""
    return validate(_parse(row["data"]))


def _items(data) -> set[str]:
    """The gift-item products of (possibly malformed) campaign data."""
    found = set()
    tiers = data.get("tiers") if isinstance(data, dict) else None
    for tier in tiers if isinstance(tiers, list) else []:
        reward = tier.get("reward") if isinstance(tier, dict) else None
        if isinstance(reward, dict) and reward.get("type") == "item":
            if isinstance(reward.get("product"), str):
                found.add(reward["product"])
    return found


def _write_log(db, campaign: str, action: str, data: dict) -> None:
    db.execute(
        "INSERT INTO campaign_log(campaign, at, action, data) VALUES (?,?,?,?)",
        (campaign, now_iso(), action, json.dumps(data, ensure_ascii=False)),
    )


def _row(db, campaign_id: str):
    row = db.execute(
        "SELECT id, state, data, created_at, updated_at FROM campaigns WHERE id=?",
        (campaign_id,),
    ).fetchone()
    if row is None:
        raise ServiceError("campaign_not_found", 404)
    return row


def _stock(db, campaign_id: str) -> dict[str, int | None]:
    rows = db.execute(
        "SELECT product, remaining FROM campaign_stock WHERE campaign=? ORDER BY product",
        (campaign_id,),
    )
    return {product: remaining for product, remaining in rows}


def take_stock(db, order) -> None:
    """Count one gift item out of its campaign's stock, inside the caller's write transaction.

    Only an ``item`` gift (or a lab ``cup``/``keychain`` one) with a campaign and a product
    counts; a stock row with no limit (``NULL``) or no row at all is left alone. The count may go
    below 0.
    """
    gift = order.get("gift") if isinstance(order, dict) else None
    if not isinstance(gift, dict) or gift.get("kind") not in ITEM_KINDS:
        return
    campaign, product = gift.get("campaign"), gift.get("product")
    if not (isinstance(campaign, str) and campaign and isinstance(product, str) and product):
        return
    db.execute(
        "UPDATE campaign_stock SET remaining = remaining - 1 "
        "WHERE campaign=? AND product=? AND remaining IS NOT NULL",
        (campaign, product),
    )


class Campaigns:
    def __init__(
        self,
        store,
        gift_items: Callable[[], dict | None] | None = None,
        environ: Mapping[str, str] = os.environ,
    ):
        self.store = store
        self.gift_items = gift_items
        self.environ = environ

    def enabled(self) -> bool:
        return switch_on(self.environ)

    # Reading

    def _view(self, row, stock: dict, now: datetime, enabled: bool) -> dict:
        data = _parse(row["data"])
        try:
            shown = shown_state(row["state"], data, now, enabled)
        except Exception:  # a hand-edited row: show its stored state rather than fail
            shown = row["state"]
        return {
            "id": row["id"],
            "state": row["state"],
            "shown": shown,
            "data": data,
            "stock": stock,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list(self, now: datetime | None = None) -> dict:
        now, enabled = now or datetime.now(SHOP_TZ), self.enabled()
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT id, state, data, created_at, updated_at FROM campaigns "
                "ORDER BY created_at DESC, id"
            ).fetchall()
            stock: dict[str, dict] = {}
            for campaign, product, remaining in db.execute(
                "SELECT campaign, product, remaining FROM campaign_stock ORDER BY product"
            ):
                stock.setdefault(campaign, {})[product] = remaining
        return {
            "enabled": enabled,
            "campaigns": [self._view(r, stock.get(r["id"], {}), now, enabled) for r in rows],
        }

    def get(self, campaign_id: str, now: datetime | None = None) -> dict:
        with self.store.connect() as db:
            row = _row(db, campaign_id)
            stock = _stock(db, campaign_id)
        return self._view(row, stock, now or datetime.now(SHOP_TZ), self.enabled())

    def stock(self, campaign_id: str) -> dict[str, int | None]:
        with self.store.connect() as db:
            return _stock(db, campaign_id)

    def log(self, campaign_id: str) -> list[dict]:
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT at, action, data FROM campaign_log WHERE campaign=? ORDER BY id",
                (campaign_id,),
            ).fetchall()
        return [{"at": r["at"], "action": r["action"], "data": _parse(r["data"])} for r in rows]

    def running(self, now: datetime | None = None) -> tuple[str, dict] | None:
        """The active campaign when the switch is on and ``now`` is inside its schedule."""
        if not self.enabled():
            return None
        now = now or datetime.now(SHOP_TZ)
        with self.store.connect() as db:
            row = db.execute("SELECT id, data FROM campaigns WHERE state='active'").fetchone()
        if row is None:
            return None
        try:
            data = _stored(row)
            return (row["id"], data) if in_schedule(data, now) else None
        except Exception:
            log.warning("Stored campaign %s cannot be read; it gives no gift", row["id"])
            return None

    # Writing

    def seed(self, today: date | None = None) -> None:
        """Add the starting draft once: only with no campaign and no ``seeded`` log line.

        Log lines survive ``delete``, so a draft the manager deleted does not return.
        """
        data = validate(seed_data(today or datetime.now(SHOP_TZ).date()))
        with self.store.connect(write=True) as db:
            if db.execute("SELECT 1 FROM campaigns LIMIT 1").fetchone():
                return
            if db.execute("SELECT 1 FROM campaign_log WHERE action='seeded' LIMIT 1").fetchone():
                return
            self._insert(db, data, "seeded", {})

    def _insert(self, db, data: dict, action: str, details: dict) -> str:
        campaign_id, at = uuid4().hex[:12], now_iso()
        db.execute(
            "INSERT INTO campaigns(id, state, data, created_at, updated_at) VALUES (?,?,?,?,?)",
            (campaign_id, "draft", json.dumps(data, ensure_ascii=False), at, at),
        )
        _write_log(db, campaign_id, action, details)
        return campaign_id

    def create(self, data: dict) -> dict:
        data = validate(data)
        with self.store.connect(write=True) as db:
            campaign_id = self._insert(db, data, "created", {})
        return self.get(campaign_id)

    def save(self, campaign_id: str, data: dict) -> dict:
        """Replace the data of a draft, active or paused campaign (no gift-item check)."""
        data = validate(data)
        with self.store.connect(write=True) as db:
            row = _row(db, campaign_id)
            if row["state"] == "archived":
                raise ServiceError("invalid_transition", 409)
            before = _parse(row["data"])
            before = before if isinstance(before, dict) else {}
            changed = {
                key: {"before": before.get(key), "after": data.get(key)}
                for key in sorted(set(before) | set(data))
                if before.get(key) != data.get(key)
            }
            if changed:
                db.execute(
                    "UPDATE campaigns SET data=?, updated_at=? WHERE id=?",
                    (json.dumps(data, ensure_ascii=False), now_iso(), campaign_id),
                )
                _write_log(db, campaign_id, "saved", changed)
        return self.get(campaign_id)

    def _check_gift_items(self, data: dict) -> None:
        wanted = _items(data)
        if not wanted:
            return
        available = None
        if self.gift_items is not None:
            try:
                available = self.gift_items()
            except Exception as error:  # only the type: a POS error may carry request details
                log.warning("The gift items could not be read (%s)", type(error).__name__)
        if not isinstance(available, dict):
            raise ServiceError("campaign_items_unchecked", 503)
        if not wanted <= set(available):  # a locked or sold-out item is present and passes
            raise ServiceError("campaign_reward", 400)

    def act(self, campaign_id: str, action: str) -> dict:
        """``start``, ``pause``, ``resume``, ``end``, or ``copy`` (returns the new draft)."""
        if action == "copy":
            return self._copy(campaign_id)
        with self.store.connect() as db:
            row = _row(db, campaign_id)
        if action not in TRANSITIONS:
            raise ServiceError("invalid_transition", 409)
        sources, target, logged = TRANSITIONS[action]
        if target == "active":
            if not self.enabled():
                raise ServiceError("campaigns_disabled", 403)
            if row["state"] not in sources:
                raise ServiceError("invalid_transition", 409)
            data = _stored(row)
            if action == "start" and self._other_live(campaign_id):
                raise ServiceError("campaign_conflict", 409)
            self._check_gift_items(data)  # the POS read happens outside any write transaction
        elif row["state"] not in sources:
            raise ServiceError("invalid_transition", 409)
        with self.store.connect(write=True) as db:
            try:
                changed = db.execute(
                    "UPDATE campaigns SET state=?, updated_at=? WHERE id=? AND state=?",
                    (target, now_iso(), campaign_id, row["state"]),
                ).rowcount
            except sqlite3.IntegrityError:
                raise ServiceError("campaign_conflict", 409) from None
            if not changed:  # changed by someone else since it was read
                _row(db, campaign_id)
                raise ServiceError("invalid_transition", 409)
            _write_log(db, campaign_id, logged, {"from": row["state"], "to": target})
        return self.get(campaign_id)

    def _other_live(self, campaign_id: str) -> bool:
        with self.store.connect() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM campaigns WHERE state IN ('active','paused') AND id<>?",
                    (campaign_id,),
                ).fetchone()
            )

    def _copy(self, campaign_id: str) -> dict:
        with self.store.connect(write=True) as db:
            data = _stored(_row(db, campaign_id))
            new_id = self._insert(db, data, "created", {"copied_from": campaign_id})
        return self.get(new_id)

    def delete(self, campaign_id: str) -> None:
        """Delete a draft no order refers to; its stock goes with it, its log lines stay."""
        with self.store.connect(write=True) as db:
            if _row(db, campaign_id)["state"] != "draft":
                raise ServiceError("invalid_transition", 409)
            for table in ("orders", "sales_history"):
                used = db.execute(
                    f"SELECT 1 FROM {table} WHERE CASE WHEN json_valid(data) "
                    "THEN json_extract(data, '$.gift.campaign') END = ? LIMIT 1",
                    (campaign_id,),
                ).fetchone()
                if used:
                    raise ServiceError("campaign_in_use", 409)
            db.execute("DELETE FROM campaign_stock WHERE campaign=?", (campaign_id,))
            db.execute("DELETE FROM campaigns WHERE id=?", (campaign_id,))

    def set_stock(self, campaign_id: str, values: dict[str, int | None]) -> dict:
        """Set "còn N" (None = no limit) for gift items of a campaign that is not archived."""
        with self.store.connect(write=True) as db:
            row = _row(db, campaign_id)
            if row["state"] == "archived":
                raise ServiceError("invalid_transition", 409)
            items = _items(_parse(row["data"]))
            if not isinstance(values, dict) or not all(
                product in items and (value is None or (_is_int(value) and value >= 0))
                for product, value in values.items()
            ):
                raise ServiceError("campaign_reward", 400)
            before = _stock(db, campaign_id)
            changed = {}
            for product, value in sorted(values.items()):
                db.execute(
                    "INSERT INTO campaign_stock(campaign, product, remaining) VALUES (?,?,?) "
                    "ON CONFLICT(campaign, product) DO UPDATE SET remaining=excluded.remaining",
                    (campaign_id, product, value),
                )
                if before.get(product) != value:
                    changed[product] = {"before": before.get(product), "after": value}
            if changed:
                db.execute("UPDATE campaigns SET updated_at=? WHERE id=?", (now_iso(), campaign_id))
                _write_log(db, campaign_id, "stock_set", changed)
        return self.get(campaign_id)
