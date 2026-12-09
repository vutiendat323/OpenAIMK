"""Receipt gift helpers: the voucher sentence, the staff menu's gift items and the log note.

Pure functions only. Which gift an order earns comes from the running reward campaign
(`campaigns`, `campaign_store`); the staff-menu read, the POS payload and the Service wiring live
elsewhere.
"""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

SHOP_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def voucher_sentence(percent: int) -> str:
    """The one receipt sentence that tells staff to hand over a voucher of `percent`."""
    return f"Quà Trend AI 1 voucher {percent}% cho đơn."


VOUCHER_SENTENCE = voucher_sentence(15)


def _gift_entry(item: Any) -> tuple[str, dict[str, str], bool] | None:
    """(product slug, {"variant", "name"}, available) of a menu item, or None when it is
    malformed. A locked or inactive item, or one out of tracked stock, is well formed but not
    available."""
    if not isinstance(item, dict):
        return None
    product = item.get("product")
    if not isinstance(product, dict):
        return None
    slug = product.get("slug")
    variants = product.get("variants")
    if not isinstance(slug, str) or not slug:
        return None
    if not isinstance(variants, list) or not variants or not isinstance(variants[0], dict):
        return None
    variant = variants[0].get("slug")
    name = product.get("name")
    if not isinstance(variant, str) or not variant or not isinstance(name, str) or not name:
        return None
    available = not (item.get("isLocked") is True or product.get("isActive") is not True)
    if item.get("isLimit") is True or product.get("isLimit") is True:
        stock = item.get("currentStock")
        if isinstance(stock, bool) or not isinstance(stock, int | float) or stock <= 0:
            available = False
    return slug, {"variant": variant, "name": name}, available


def gift_menu(menu_items: list) -> dict[str, dict]:
    """Every gift item on the staff menu by product slug: {"variant", "name", "available"}.

    A gift item is a product flagged `isGift` whose first variant costs 0. Malformed entries are
    skipped; one that is locked, inactive or out of stock is kept with available False. When
    several menu items share a product the first available one wins, else the first."""
    found: dict[str, dict] = {}
    for item in menu_items if isinstance(menu_items, list) else []:
        entry = _gift_entry(item)
        if entry is None:
            continue
        slug, gift, available = entry
        product = item["product"]
        price = product["variants"][0].get("price")
        if product.get("isGift") is not True or isinstance(price, bool):
            continue
        if not isinstance(price, int | float) or price != 0:
            continue
        if slug not in found or (available and not found[slug]["available"]):
            found[slug] = {**gift, "available": available}
    return found


def gift_note(gift: dict | None) -> str:
    """The gift for the checkout log line: its kind, and why when it fell back ("cup",
    "voucher (create_refused)"); "" when the order has none. Never a variant, slug or code."""
    if not isinstance(gift, dict) or gift.get("kind") not in ("item", "cup", "keychain", "voucher"):
        return ""
    fallback = gift.get("fallback")
    return f"gift {gift['kind']}" + (f" ({fallback})" if isinstance(fallback, str) else "")
