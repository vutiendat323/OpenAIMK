"""Staff dashboard: what the kiosk sold. It only reads; the sales_history rows are written where
orders are purged (Service.new_session) and by scripts/backfill_sales_history.py."""

import json
import logging
import math
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .service import ServiceError, normalize, now_iso

KIOSK_TZ = ZoneInfo("Asia/Ho_Chi_Minh")  # days and hours are the shop's, wherever the server is
METHODS = ("cash", "bank", "card", "xu")
MAX_DAYS = 366
PAGE_SIZE = 50

# The shop's paymentMethod, as the dashboard counts it.
SHOP_METHODS = {"cash": "cash", "credit-card": "card", "bank-transfer": "bank", "point": "xu"}


def method_of(order):
    """cash, bank, card or xu: the shop's method when the order kept it."""
    shop = (order.get("payment") or {}).get("shop_method")
    if shop in SHOP_METHODS:
        return SHOP_METHODS[shop]
    return "xu" if order.get("payment_method") == "xu" else "bank"


def charged(order):
    """What a paid order cost the guest. One marked paid by hand has no payment amount."""
    amount = (order.get("payment") or {}).get("amount_vnd")
    if amount is None:
        amount = order.get("payable_vnd")
    return order["total_vnd"] if amount is None else amount


def sales_record(order, print_state):
    """What is kept of a paid order after the purge: nothing about the guest (no session,
    member or note). Raises for an order without an id, a readable time or whole amounts."""
    datetime.fromisoformat(order["created_at"])
    if type(order["total_vnd"]) is not int or type(charged(order)) is not int:
        raise ValueError("amount_not_a_number")  # it could not be added up later
    return {
        "id": order["id"],
        "created_at": order["created_at"],
        "vibrating_card": order.get("vibrating_card"),
        "lines": [
            {
                "name": line.get("name"),
                "quantity": line.get("quantity"),
                "options": line.get("options") or {},
                "subtotal_vnd": line.get("subtotal_vnd"),
            }
            for line in order.get("lines") or []
        ],
        "total_vnd": order["total_vnd"],
        "charged_vnd": charged(order),
        "method": method_of(order),
        "voucher_discount_vnd": order.get("voucher_discount_vnd"),
        "points_used": order.get("points_used"),
        "fulfillment": order.get("fulfillment"),
        "table_label": order.get("table_label"),
        "print_state": print_state,
        "shop_slug": (order.get("merchant") or {}).get("order_slug"),
        "gift": _kept_gift(order.get("gift")),
    }


def _kept_gift(gift):
    """What the campaign report needs of an order's receipt gift, or None (never a variant or
    product slug). Any stored value is accepted: a paid order must always be kept."""
    if not isinstance(gift, dict) or not gift:
        return None
    return {key: gift.get(key) for key in ("campaign", "kind", "name", "percent")}


def parse_range(start, end):
    """The first and last day (inclusive) asked for, at most a year and a day."""
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError):
        raise ServiceError("invalid_date_range", 400) from None
    if first > last or (last - first).days >= MAX_DAYS:
        raise ServiceError("invalid_date_range", 400)
    return first, last


def _live_row(order, print_state):
    record = sales_record(order, print_state)
    paid = order.get("payment_status") == "paid"
    member = order.get("member")
    state = order.get("payment_status")
    # What staff set afterwards (a refund, a failure) wins over the shop's earlier answer.
    if state not in ("refund_pending", "refunded", "failed"):
        state = (order.get("payment") or {}).get("status") or state
    return {
        **record,
        "lines": [
            {**kept, "note": line.get("note") or ""}
            for kept, line in zip(record["lines"], order.get("lines") or [], strict=True)
        ],
        "charged_vnd": record["charged_vnd"] if paid else None,
        "paid": paid,
        "payment_state": state,
        "member": member.get("label") if isinstance(member, dict) else None,  # never the slug
    }


def _kept_row(record):
    return {
        **record,
        "lines": [{**line, "note": ""} for line in record["lines"]],
        "paid": True,
        "payment_state": "paid",
        "member": None,
    }


def _orders(store, start, end):
    """(local time, row) of the range's orders, stored and kept, each id once."""
    with store.connect() as db:
        # Stored orders first: a purge between the two reads then repeats an order (dropped
        # below) and never loses one.
        live = db.execute(
            "SELECT o.id, o.data, p.state FROM orders o LEFT JOIN print_jobs p ON p.order_id=o.id"
        ).fetchall()
        kept = db.execute("SELECT id, data FROM sales_history").fetchall()
    rows = {}
    for ident, data, print_state in live:
        try:
            rows[ident] = _live_row(json.loads(data), print_state)
        except (KeyError, TypeError, ValueError, AttributeError):
            logging.getLogger(__name__).warning("Order %s cannot be read; not counted", ident)
    for ident, data in kept:
        if ident not in rows:
            try:
                record = json.loads(data)
                datetime.fromisoformat(record["created_at"])  # a row with no time is skipped
                rows[ident] = _kept_row(record)
            except (KeyError, TypeError, ValueError, AttributeError):
                logging.getLogger(__name__).warning("Order %s cannot be read; not counted", ident)
    found = []
    for row in rows.values():
        moment = datetime.fromisoformat(row["created_at"]).astimezone(KIOSK_TZ)
        if start <= moment.date() <= end:
            found.append((moment, row))
    return found


def _empty_totals():
    return {
        "revenue_vnd": 0,
        "orders": 0,
        "methods": {method: {"orders": 0, "revenue_vnd": 0} for method in METHODS},
    }


def _add(totals, row):
    for bucket in (totals, totals["methods"][row["method"]]):
        bucket["orders"] += 1
        bucket["revenue_vnd"] += row["charged_vnd"]


def overview(store, start, end):
    """Paid totals of the range, with one row a day, or one an hour when it is a single day."""
    by_hour = start == end
    if by_hour:
        keys = [f"{hour:02}" for hour in range(24)]
    else:
        keys = [(start + timedelta(days=n)).isoformat() for n in range((end - start).days + 1)]
    rows = {key: _empty_totals() for key in keys}
    totals, unpaid = _empty_totals(), 0
    for moment, row in _orders(store, start, end):
        if not row["paid"]:
            unpaid += 1
            continue
        _add(totals, row)
        _add(rows[f"{moment.hour:02}" if by_hour else moment.date().isoformat()], row)
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "group": "hour" if by_hour else "day",
        "totals": totals,
        "unpaid_orders": unpaid,
        "rows": [{"key": key, **value} for key, value in rows.items()],
        "generated_at": now_iso(),
    }


def list_orders(store, start, end, paid="all", method="all", q="", page=1):
    """One page of the range's orders, newest first. `q` is a pickup card number or part of an
    item name, with or without accents."""
    wanted = normalize(q.strip())
    found = [
        (moment, row)
        for moment, row in _orders(store, start, end)
        if (paid == "all" or row["paid"] == (paid == "paid"))
        and (method == "all" or row["method"] == method)
        and (
            not wanted
            or wanted == str(row["vibrating_card"])
            or any(wanted in normalize(line["name"] or "") for line in row["lines"])
        )
    ]
    found.sort(key=lambda item: item[0], reverse=True)
    return {
        "orders": [row for _, row in found[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]],
        "total": len(found),
        "page": page,
        "pages": max(1, math.ceil(len(found) / PAGE_SIZE)),
    }


def campaign_report(store, campaign_id, first, last):
    """The paid orders whose receipt gift came from a campaign, counted by reward and shop day.

    `first` and `last` (inclusive days, or None for no bound). Orders are the stored and the kept
    ones, each id once; a damaged order is skipped and never raises."""
    totals, days, given = {}, {}, 0
    for moment, row in sorted(
        _orders(store, first or date.min, last or date.max), key=lambda item: item[0]
    ):
        gift = row.get("gift")
        if not row["paid"] or not isinstance(gift, dict) or gift.get("campaign") != campaign_id:
            continue
        label = gift.get("name")
        label = label if isinstance(label, str) and label else "Quà"
        totals[label] = totals.get(label, 0) + 1
        counts = days.setdefault(moment.date().isoformat(), {})
        counts[label] = counts.get(label, 0) + 1
        given += 1
    return {
        "rewards": list(totals),
        "days": [{"date": day, "counts": days[day]} for day in sorted(days)],
        "totals": totals,
        "given": given,
    }
