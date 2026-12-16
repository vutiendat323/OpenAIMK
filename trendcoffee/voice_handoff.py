"""Select speech for a delegated café request.

The rule follows `speak_completed_realtime_delegation` in
`codex-rs/tui/src/chatwidget/realtime.rs` (openai/codex, tag rust-v0.177.4): only a completed
agent message is spoken, never reasoning, commentary, BEM analysis/commentary text, an empty
answer or one that asks structured questions; a leading `[FINAL]` is dropped; an answer over
990 approximate tokens is not spoken.
"""

import asyncio
import re
import time
from dataclasses import dataclass, field

MAX_SPEAKABLE_TOKENS = 990
_FINAL = "[FINAL]"
_PRIVATE = ("[ANALYSIS]", "[COMMENTARY]")


@dataclass
class Delegation:
    """One voice request, distinct even if Codex steers an existing turn."""

    turn: str
    request: str
    input_generation: int
    source: str = "realtime"
    started: float = field(default_factory=time.monotonic)
    tools: int = 0
    menu_spoken: bool = False
    speaking: asyncio.Task | None = None


@dataclass
class VoiceInputs:
    """Speech ownership for one guest thread, following Codex CLI /voice."""

    input_generation: int = 0
    delegation: Delegation | None = None
    transcripts: set[str] = field(default_factory=set)
    seen_inputs: set[tuple[str, str]] = field(default_factory=set)
    # A correction can reuse a Codex turn. Keep the generation of each
    # message from item/started until completion. None marks a consumed item.
    agent_items: dict[tuple[str, str], int | None] = field(default_factory=dict)
    latest: str | None = None
    heard_at: float = 0.0
    handled: bool = False
    recovered: str = ""
    pending: dict[str, tuple[int, str, float]] = field(default_factory=dict)
    blocked: set[str] = field(default_factory=set)
    partial: set[str] = field(default_factory=set)
    turns: dict[str, Delegation] = field(default_factory=dict)

    def advance(self):
        self.input_generation += 1
        previous, self.delegation = self.delegation, None
        if previous and previous.speaking:
            # Native playback handles the cut. Release the speech lock without
            # waiting for the old appendSpeech acknowledgement.
            previous.speaking.cancel()

    def transcript(self, turn_id: str | None):
        # NativePeer gives all deltas and the final transcript the same ID.
        # A final with no preceding delta is also a new guest input.
        if turn_id:
            if turn_id in self.transcripts:
                return
            self.transcripts.add(turn_id)
        self.advance()
        self.latest = turn_id
        self.heard_at = time.monotonic()
        self.handled = False
        self.recovered = ""

    def delegate(self, turn: str, item_id: str, request: str, *, source="realtime", started=None):
        key = (turn, item_id)
        if key in self.seen_inputs:
            return
        self.seen_inputs.add(key)
        if source == "realtime":
            if self.recovered and words_key(request) == self.recovered:
                # A delayed native handoff may start a second turn or steer the first.
                if not self.delegation or self.delegation.turn != turn:
                    self.blocked.add(turn)
                return
            # A fresh native request may steer a previous turn.
            self.blocked.discard(turn)
            self.partial.discard(turn)
            self.handled = True
            started = self.heard_at or time.monotonic()
        if self.delegation is not None or self.input_generation == 0:
            self.advance()
        self.delegation = Delegation(
            turn, request, self.input_generation, source, started or time.monotonic()
        )
        self.turns[turn] = self.delegation

    def notice(self, turn, item_id, text):
        """Only the echo of a locally submitted turn can own a kiosk reply."""
        pending = self.pending.pop(text, None)
        if pending is None:
            return
        generation, source, started = pending
        if source == "partial":
            self.partial.add(turn)
        if generation != self.input_generation:
            if source != "notice":
                self.blocked.add(turn)
            return
        self.delegate(turn, item_id, "", source=source, started=started)

    def tool_rejection(self, turn, name, args):
        """Enforce partial-speech limits even if the agent ignores the recovery instruction."""
        if turn in self.blocked:
            return "duplicate_or_stale_request"
        owner = self.turns.get(turn)
        if owner and owner.source in ("partial", "recovery") and owner is not self.delegation:
            return "superseded_recovery"
        if turn in self.partial:
            allowed = (
                name == "kiosk_menu"
                or (name == "kiosk_checkout" and args.get("hold") is True)
                or (name == "kiosk_cart" and args.get("action") == "view")
                or (name == "kiosk_scan" and args.get("action") == "open")
            )
            if not allowed:
                return "incomplete_guest_input"
        return None

    def agent_item(self, turn: str, item_id: str, *, completed: bool) -> Delegation | None:
        current = self.delegation
        generation = current.input_generation if current and current.turn == turn else None
        if item_id:
            key = (turn, item_id)
            generation = self.agent_items.setdefault(key, generation)
            if completed:
                self.agent_items[key] = None
        if completed and generation == self.input_generation:
            return current
        return None


def words_key(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


# A backup for explicit café requests, never a general small-talk router.
_CAFE = re.compile(
    r"\b(?:cà phê|cafe|bạc xỉu|trà|latte|espresso|americano|menu|thực đơn|"
    r"(?:ít|không|thêm|bớt|nhiều) (?:đường|đá|sữa)|mang đi|tại (?:quán|bàn)|"
    r"thành viên|tích điểm|dùng điểm|trả bằng xu|thanh toán|"
    r"coffee|tea|no sugar|less ice|takeaway|to go|member|pay)\b"
)


def cafe_request(text):
    return bool(_CAFE.search(words_key(text)))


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
        r"(?:bạn |em |mình )?(?:(?:mở|vào|xem|hiện)(?: (?:cho|giúp) (?:mình|anh|chị|tôi))?"
        r"|cho (?:mình|anh|chị|tôi) xem)(?: thêm)? (.+?)(?: nhé| nha| ạ| đi)?",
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
