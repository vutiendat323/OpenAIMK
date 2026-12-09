"""Receipt-gift campaign rules: validation, schedule, tier and gift choice.

Pure functions over the campaign ``data`` dict (see the reward-campaigns design). Dates and
hours are in shop time (``Asia/Ho_Chi_Minh``). Nothing here touches the database or the POS.
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime, time

from .receipt_gift import SHOP_TZ
from .service import ServiceError

MAX_TIERS = 6
SEED_NAME = "ORDER TREND AI – 100% TRÚNG QUÀ"
_ID = re.compile(r"[0-9a-f]{8}")
_HHMM = re.compile(r"(\d{2}):(\d{2})")


def switch_on(environ: Mapping[str, str] = os.environ) -> bool:
    """The owner's switch: exactly ``TREND_CAMPAIGNS=1``."""
    return environ.get("TREND_CAMPAIGNS") == "1"


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _date(value) -> date:
    if isinstance(value, datetime):
        raise ValueError(value)
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError(value)
    return date.fromisoformat(value.strip())


def _clock(value) -> time:
    match = _HHMM.fullmatch(value.strip()) if isinstance(value, str) else None
    if not match:
        raise ValueError(value)
    return time(int(match[1]), int(match[2]))  # ValueError beyond 23:59


def _percent(value, code: str) -> int:
    if not _is_int(value) or not 1 <= value <= 100:
        raise ServiceError(code, 400)
    return value


def _reward(reward) -> dict:
    if not isinstance(reward, dict):
        raise ServiceError("campaign_reward", 400)
    if reward.get("type") == "voucher":
        return {"type": "voucher", "percent": _percent(reward.get("percent"), "campaign_reward")}
    if reward.get("type") == "item":
        product, name = reward.get("product"), reward.get("name")
        if not (isinstance(product, str) and product.strip()):
            raise ServiceError("campaign_reward", 400)
        if not (isinstance(name, str) and name.strip()):
            raise ServiceError("campaign_reward", 400)
        return {"type": "item", "product": product.strip(), "name": name.strip()}
    raise ServiceError("campaign_reward", 400)


def _tiers(tiers) -> list[dict]:
    if not isinstance(tiers, list) or not 1 <= len(tiers) <= MAX_TIERS:
        raise ServiceError("campaign_tiers", 400)
    out, amounts, ids = [], set(), set()
    for tier in tiers:
        if not isinstance(tier, dict):
            raise ServiceError("campaign_tiers", 400)
        amount = tier.get("min_vnd")
        if not _is_int(amount) or amount < 0 or amount % 1000 or amount in amounts:
            raise ServiceError("campaign_tiers", 400)
        amounts.add(amount)
        out.append({"min_vnd": amount, "reward": _reward(tier.get("reward")), "id": tier.get("id")})
    for tier in out:  # keep a well-formed, unique id; give every other tier a new one
        given = tier["id"]
        if isinstance(given, str) and _ID.fullmatch(given) and given not in ids:
            ids.add(given)
        else:
            tier["id"] = None
    for tier in out:
        while tier["id"] is None:
            fresh = uuid.uuid4().hex[:8]
            if fresh not in ids:
                ids.add(fresh)
                tier["id"] = fresh
    out.sort(key=lambda tier: tier["min_vnd"])
    return [{"id": t["id"], "min_vnd": t["min_vnd"], "reward": t["reward"]} for t in out]


def validate(data: dict) -> dict:
    """Return the normalised campaign data, or raise ``ServiceError`` (400) with a campaign code.

    The input is not changed. Tiers come back sorted by ``min_vnd``, each with an ``id``.
    """
    if not isinstance(data, dict):
        raise ServiceError("campaign_name", 400)
    name = data.get("name")
    name = name.strip() if isinstance(name, str) else ""
    if not 1 <= len(name) <= 80:
        raise ServiceError("campaign_name", 400)
    try:
        starts = _date(data.get("starts_on"))
        ends_raw = data.get("ends_on")
        ends = None if ends_raw is None else _date(ends_raw)
    except ValueError:
        raise ServiceError("campaign_dates", 400) from None
    if ends is not None and ends < starts:
        raise ServiceError("campaign_dates", 400)
    days = data.get("weekdays")
    days = [] if days is None else days
    if not isinstance(days, list) or not all(_is_int(d) and 1 <= d <= 7 for d in days):
        raise ServiceError("campaign_dates", 400)
    hours = data.get("hours")
    if hours is not None:
        try:
            if not isinstance(hours, dict):
                raise ValueError(hours)
            start, end = _clock(hours.get("from")), _clock(hours.get("until"))
        except ValueError:
            raise ServiceError("campaign_hours", 400) from None
        if not start < end:
            raise ServiceError("campaign_hours", 400)
        hours = {"from": start.strftime("%H:%M"), "until": end.strftime("%H:%M")}
    tiers = _tiers(data.get("tiers"))
    fallback = data.get("fallback_percent")
    if fallback is not None:
        fallback = _percent(fallback, "campaign_reward")
    return {
        "name": name,
        "starts_on": starts.isoformat(),
        "ends_on": None if ends is None else ends.isoformat(),
        "weekdays": sorted(set(days)),
        "hours": hours,
        "tiers": tiers,
        "fallback_percent": fallback,
    }


def _shop_now(now: datetime) -> datetime:
    if now.tzinfo is None:  # naive times are taken as UTC, like ``now_iso``
        now = now.replace(tzinfo=UTC)
    return now.astimezone(SHOP_TZ)


def _in_dates(data: dict, today: date) -> bool:
    if today < date.fromisoformat(data["starts_on"]):
        return False
    return data.get("ends_on") is None or today <= date.fromisoformat(data["ends_on"])


def in_schedule(data: dict, now: datetime) -> bool:
    """True when ``now`` is inside the dates, weekday and hours (shop time; ``until`` excluded)."""
    local = _shop_now(now)
    if not _in_dates(data, local.date()):
        return False
    weekdays = data.get("weekdays") or []
    if weekdays and local.isoweekday() not in weekdays:
        return False
    hours = data.get("hours")
    if hours:
        return _clock(hours["from"]) <= local.time().replace(tzinfo=None) < _clock(hours["until"])
    return True


def shown_state(state: str, data: dict, now: datetime, enabled: bool) -> str:
    """The state staff see: the stored state refined by the switch and the schedule."""
    if state != "active":
        return state
    if not enabled:
        return "switch_off"
    today = _shop_now(now).date()
    if today < date.fromisoformat(data["starts_on"]):
        return "scheduled"
    if data.get("ends_on") is not None and today > date.fromisoformat(data["ends_on"]):
        return "ended"
    return "running" if in_schedule(data, now) else "off_hours"


def pick_tier(data: dict, total_vnd: int) -> dict | None:
    """The highest tier whose ``min_vnd`` the order total reaches, or None."""
    if not _is_int(total_vnd):
        return None
    reached = [t for t in data.get("tiers") or [] if t["min_vnd"] <= total_vnd]
    return max(reached, key=lambda t: t["min_vnd"]) if reached else None


def voucher_gift(
    campaign_id: str,
    tier_id: str,
    percent: int,
    fallback_percent: int | None,
    fallback: str | None = None,
) -> dict:
    gift = {
        "kind": "voucher",
        "campaign": campaign_id,
        "tier": tier_id,
        "product": None,
        "variant": None,
        "name": f"Voucher {percent}%",
        "percent": percent,
        "fallback_percent": fallback_percent,
    }
    if fallback:
        gift["fallback"] = fallback
    return gift


def _item_ready(product: str, available, stock) -> str | None:
    """The variant slug when the gift item can be given now, else None (malformed = unavailable)."""
    info = available.get(product) if isinstance(available, dict) else None
    if not isinstance(info, dict) or info.get("available") is not True:
        return None
    variant = info.get("variant")
    if not (isinstance(variant, str) and variant):
        return None
    left = stock.get(product) if isinstance(stock, dict) else None
    if left is not None and not (_is_int(left) and left > 0):
        return None
    return variant


def choose(
    campaign_id: str,
    data: dict,
    tier: dict,
    available: dict[str, dict],
    stock: dict[str, int | None],
) -> dict | None:
    """The gift to save for an order that reached ``tier``, or None when there is none to give.

    ``available`` maps a gift product slug to ``{"variant", "name", "available"}`` from the staff
    menu; ``stock`` maps it to the remaining count (missing or None = no limit).
    """
    reward = tier["reward"]
    fallback_percent = data.get("fallback_percent")
    if reward["type"] == "voucher":
        return voucher_gift(campaign_id, tier["id"], reward["percent"], fallback_percent)
    variant = _item_ready(reward["product"], available, stock)
    if variant is not None:
        return {
            "kind": "item",
            "campaign": campaign_id,
            "tier": tier["id"],
            "product": reward["product"],
            "variant": variant,
            "name": reward["name"],
            "percent": None,
            "fallback_percent": fallback_percent,
        }
    if fallback_percent is None:
        return None
    return voucher_gift(
        campaign_id, tier["id"], fallback_percent, fallback_percent, fallback="unavailable"
    )


def seed_data(today: date) -> dict:
    """The draft seeded on a kiosk with no campaign yet (nothing runs until staff start it)."""
    return {
        "name": SEED_NAME,
        "starts_on": today.isoformat(),
        "ends_on": None,
        "weekdays": [],
        "hours": None,
        "fallback_percent": 15,
        "tiers": [
            {"min_vnd": 0, "reward": {"type": "voucher", "percent": 15}},
            {
                "min_vnd": 100_000,
                "reward": {"type": "item", "product": "b28f719e0f", "name": "Móc khóa TrendAI"},
            },
            {
                "min_vnd": 200_000,
                "reward": {"type": "item", "product": "2f43d72362", "name": "Ly TrendAI"},
            },
        ],
    }
