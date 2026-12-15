"""Select speech for a delegated café request.

The rule follows `speak_completed_realtime_delegation` in
`codex-rs/tui/src/chatwidget/realtime.rs` (openai/codex, tag rust-v0.177.4): only a completed
agent message is spoken, never reasoning, commentary, BEM analysis/commentary text, an empty
answer or one that asks structured questions; a leading `[FINAL]` is dropped; an answer over
990 approximate tokens is not spoken.
"""

import asyncio
import re
from dataclasses import dataclass

MAX_SPEAKABLE_TOKENS = 990
_FINAL = "[FINAL]"
_PRIVATE = ("[ANALYSIS]", "[COMMENTARY]")


@dataclass
class Delegation:
    """One voice request, distinct even if Codex steers an existing turn."""

    turn: str
    request: str
    tools: int = 0
    guest_started: bool = False
    menu_spoken: bool = False
    speaking: asyncio.Task | None = None


def delegated_request(item: dict) -> str | None:
    for part in item.get("content") or []:
        text = str(part.get("text", "")) if isinstance(part, dict) else ""
        if not text.strip().startswith("<realtime_delegation>"):
            continue
        if "<source>transcript_tail_flush</source>" in text:
            continue
        match = re.search(r"<input>([^<>]+)</input>", text)
        # An unrecognised envelope can still receive a normal Codex final.
        return match[1].strip() if match else ""
    return None


def menu_reply(request: str, args: dict, result: dict) -> str | None:
    """Only shorten the wait for a complete, verified display request.

    Codex has already chosen and run the tool. Never route a tool or speak
    guest-supplied arguments here. Questions and compound requests need its final.
    """
    if (
        not isinstance(args, dict)
        or not isinstance(result, dict)
        or any(
            result.get(key)
            for key in (
                "error",
                "requires_clarification",
                "unmatched",
                "unknown_category",
                "unknown_categories",
                "best_sellers_unavailable",
                "stale",
            )
        )
    ):
        return None
    items = result.get("items")
    if (
        not isinstance(items, list)
        or not items
        or any(not isinstance(i, dict) or not i.get("id") or i.get("stale") for i in items)
    ):
        return None
    words = " ".join(request.casefold().split()).strip(" .!?")
    if not args and re.fullmatch(r"(?:please )?(?:show|open)(?: me)? (?:the )?menu", words):
        return "Here's the menu."
    match = re.fullmatch(
        r"(?:bạn |em )?(?:(?:mở|vào|xem|hiện)(?: (?:cho|giúp) (?:mình|anh|chị|tôi))?"
        r"|cho (?:mình|anh|chị|tôi) xem) (.+?)(?: nhé| nha| ạ)?",
        words,
    )
    if not match:
        return None
    target = match[1].removeprefix("các ")
    if not args and target in ("menu", "thực đơn"):
        return "Thực đơn đây ạ."
    if set(args) in ({"category"}, {"categories"}):
        categories = args.get("categories", [args.get("category")])
        if not isinstance(categories, list) or not 1 <= len(categories) <= 2:
            return None
        labels = [str(c).strip().casefold() for c in categories]
        shown = {str(i.get("category", "")).strip().casefold() for i in items}
        requested = re.split(r" (?:và|với lại|với) ", target)
        if requested == labels and set(labels) == shown:
            return f"Anh chị xem {' và '.join(labels)} nhé."
    if args == {"sort": "best_sellers"} and target in ("món bán chạy", "best seller"):
        if all(i.get("best_seller") for i in items):
            return "Đây là các món bán chạy ạ."
    if set(args) == {"item_ids"} and target == "món mới" and all(i.get("is_new") for i in items):
        if args["item_ids"] != [item["id"] for item in items]:
            return None
        if len(items) == 1:
            name = str(items[0].get("name") or "").strip(" .")
            price = items[0].get("price_vnd")
            if name and type(price) is int and price > 0:
                amount = f"{price:,}".replace(",", ".")
                return f"Món mới là {name}, giá {amount} đồng ạ."
        return "Món mới đây ạ."
    return None


def approx_tokens(text: str) -> int:
    """About four UTF-8 bytes per token, rounded up."""
    return (len(text.encode()) + 3) // 4


def speakable_text(item: dict) -> str | None:
    """The words to say for a completed Codex thread item, or None when it is not spoken."""
    if not isinstance(item, dict) or item.get("type") != "agentMessage":
        return None
    questions = item.get("questions")
    if isinstance(questions, list) and questions:
        return None
    phase = item.get("phase")
    if phase == "commentary":
        return None
    text = str(item.get("text") or "").strip()
    if text.startswith(_PRIVATE) and phase != "final_answer":
        return None
    if text.startswith(_FINAL):
        text = text[len(_FINAL) :].strip()
    if not text or approx_tokens(text) > MAX_SPEAKABLE_TOKENS:
        return None
    return text
