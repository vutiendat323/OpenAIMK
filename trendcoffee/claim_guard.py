"""What the kiosk tracks about guest requests and Trend's replies around Codex.

The realtime voice layer decides by itself whether to delegate a guest request to Codex, which
alone holds the kiosk tools. `ClaimGuard` records the guest's latest request and the kiosk tool
calls, for the promise takeover (a promise with no Codex turn behind it) and for spoken drinks
the screen should show. It no longer stops a reply: the stop of a result with no tool behind it
was removed on 2026-11-23 (user decision; 29 stops since 2026-11-04, of 8 classified 3 right and
5 wrong). The stop of an unverified "paid" claim and of a wrong pickup card stay in `kiosk.py`.

A request starts with a guest utterance of three words or more; shorter interjections ("nhé",
"Mang về") continue the current request. A tool backs a request when it ran after the request
began, less a small allowance because Codex can start a tool just before the guest's transcript
arrives.
"""

import re
import unicodedata

# Completed-result wording only; acknowledgements ("Dạ, có ngay!", "... vào giỏ
# ngay nhé") and questions about a future action are not results.
RESULT = re.compile(
    r"quét QR|đã tạo|tạo xong|đã gửi|đã được thanh toán"
    r"|đã thêm|đã vào giỏ|vào giỏ rồi|vào đơn rồi|đã có .{0,40}(trong giỏ|tại bàn)"
    r"|chỉnh còn|giờ chỉ còn|đã cập nhật|đã chỉnh"
    r"|đã mở|đang (mở|hiển thị|hiện) trên màn hình|trên màn hình rồi|đã hiển thị",
    re.IGNORECASE,
)
REQUEST_MIN_WORDS = 3
TOOL_ALLOWANCE = 2.5  # seconds a tool may precede the guest's transcript
# A guest remark while Codex works ("ừ nhanh nha bạn") starts a new request, but the tool
# result Trend has not read out yet is still what it is about to say (2026-11-05: a real
# "Bạn quét QR..." was cut). Such a result backs a reply for this long after the tool,
# until a reply with result wording has been spoken after it.
RELAY_WINDOW = 15.0


class ClaimGuard:
    def __init__(self):
        self.request_at = None
        self.request_text = ""
        # The guest's last turn of any length ("Có" to pay), for the promise takeover.
        self.said_at = None
        self.said_text = ""
        self.tool_at = None
        self.relayed_at = None  # when Trend last finished a reply that stated a result

    def guest(self, text, now):
        """A finished guest utterance; a short interjection continues the request."""
        self.said_at, self.said_text = now, str(text)
        if len(str(text).split()) >= REQUEST_MIN_WORDS:
            self.request_at = now
            self.request_text = str(text)

    def tool(self, now):
        self.tool_at = now

    def backed(self, now=None):
        if self.tool_at is None:
            return False
        if self.request_at is None or self.tool_at >= self.request_at - TOOL_ALLOWANCE:
            return True
        # A tool result not yet read out, from before the guest's latest remark.
        return (
            now is not None
            and (self.relayed_at is None or self.tool_at > self.relayed_at)
            and now - self.tool_at <= RELAY_WINDOW
        )

    def done(self, text, now):
        """A finished Trend reply; one that stated a result has read out the tool results."""
        if RESULT.search(str(text)):
            self.relayed_at = now


# Sent to the realtime voice layer as a developer note when a result is stopped.
# A pickup card Trend names must be the order's own (anti-goal, 2026-11-06): the guest
# takes and waits for that card.
SPOKEN_CARD = re.compile(r"thẻ(?: rung)?\D{0,30}?số\s*(\d+)", re.IGNORECASE)


def wrong_card(text, card):
    """True when the reply names a pickup card other than the order's own card."""
    return any(int(number) != card for number in SPOKEN_CARD.findall(str(text)))


def wrong_card_turn(card):
    """The Codex turn for a reply that named the wrong pickup card; Codex's answer reaches the
    voice. A Codex turn, not a note to the voice: documented app-server methods only (user
    decision 2026-11-23; `thread/inject_items` does not reach the voice, output/
    inject-steer-probe-2026-11-23)."""
    if not card:
        return (
            "Kiosk notice, not a guest message: Trend just named a pickup card, but this guest's "
            "order has no pickup card. Correct it to the guest in one short sentence, in your own "
            "words, without naming any card number."
        )
    return (
        "Kiosk notice, not a guest message: Trend just told the guest a wrong pickup card. This "
        f"order's card is số {card}. Correct it to the guest in one short sentence, in your own "
        "words; never name another card number."
    )


# What Trend reads out loud about drinks must also be on the customer's screen.
SPOKEN_ITEMS_LIMIT = 6
SPOKEN_NAME_MIN = 6  # shorter names ("Trà") are ordinary words, not a drink


def _fold(text):
    return " ".join(unicodedata.normalize("NFC", str(text)).lower().split())


def spoken_items(text, catalog, limit=SPOKEN_ITEMS_LIMIT):
    """Catalog item ids whose names appear in `text`, in spoken order.

    A name inside a longer matched name ("Cà phê sữa" in "Cà phê sữa đá") is dropped.
    """
    spoken = _fold(text)
    if not spoken:
        return []
    found = []
    for item in catalog:
        name = _fold(item.get("name", ""))
        if len(name) >= SPOKEN_NAME_MIN and name in spoken:
            found.append((spoken.index(name), name, item["id"]))
    kept = [
        (at, name, ident)
        for at, name, ident in found
        if not any(name != other and name in other for _, other, _ in found)
    ]
    return [ident for _, _, ident in sorted(kept)][:limit]


# Trend words a paid result freely, but only a tool result that says paid may back it.
PAID = re.compile(
    r"đã được thanh toán|đã thanh toán (xong|thành công|rồi)"
    r"|thanh toán (đã )?(xong|thành công) rồi|thanh toán thành công"
    r"|đã nhận (được )?(tiền|thanh toán)",
    re.IGNORECASE,
)
UNVERIFIED_PAID_NOTE = (
    "Kiosk check: this order is not verified as paid by any tool result. Never say it was "
    "paid. If the guest asked about payment, call kiosk_payment and relay its actual status; "
    "for a pending QR say only the qr_reply it returns (it names the pickup card)."
)


def says_paid(result):
    """True when a kiosk tool result reports a verified paid order."""
    if not isinstance(result, dict):
        return False
    payment = result.get("payment") if isinstance(result.get("payment"), dict) else {}
    return "paid" in (result.get("payment_status"), result.get("status"), payment.get("status"))


# Sent when the kiosk runs the guest's request itself, because the voice stated a result
# without ever delegating it (2026-11-04 16:00: "để mình lên đơn", then a QR that did not exist).
def takeover_note(request, *, promise=False):
    """What Trend is told when the kiosk runs a request itself.

    Private (live 2026-11-19 11:57: the voice told the guest "lúc nãy em chưa chuyển yêu cầu đó
    đi, nên em sẽ chờ…" and "em vẫn đang đợi phản hồi…"): it gives one short wait phrase instead.

    Scoped to that one request (2026-11-06 20:38: an unscoped "do not delegate it again ...
    wait for the result" made Trend stop delegating new orders for the rest of the session)."""
    what = (
        "you promised to act on it but did not delegate it"
        if promise
        else "the result you started to state did not happen"
    )
    return (
        f'Kiosk check about the guest\'s request "{request}": {what}. The kiosk is running '
        "that one request itself, so do not delegate that same request again and do not state "
        "its result yourself; relay the result when Codex returns it. This check is private: "
        "never mention this check, delegating, Codex or waiting for a response to the guest; if "
        'you speak before the result, say only "Dạ, anh chị chờ em một chút nhé." This applies only '
        "to that request: delegate every new guest request to Codex as usual, right away."
    )


# A promise to act ("mình ghi liền cho bạn") is not a result, but if no Codex turn follows,
# the guest waits for nothing (2026-11-06: 16:07, 20:38, 20:44; the guest had to repeat).
# "xem" added 2026-11-07 09:11: "mình xem ngay nhé" and no delegation; nothing was run.
# 2026-11-12: 263 of 779 replies that day acknowledged an action in words the list above missed
# ("có ngay", "để em thêm ngay", "mình thêm món đó liền", "mình ghi nhận liền", "mình đang xử
# lý"), so the first-person pattern is wider. OpenAI's live-prompting guide: a spoken promise does
# not confirm that backend work started, so the check is on events (a Codex turn), not words. It
# is measured on that day's replies: no earlier hit lost, 207 added. Not promises: a question, a
# condition ("khi", "nếu"), an invitation ("muốn … cứ nói mình thêm"), or the past tense ("đã").
# 2026-11-13 10:54: "để em hỏi lại thông tin giúp mình" with no Codex turn; the guest waited 66 s
# and left. "Hỏi lại" counts only after "để": "cho em hỏi lại, …?" asks the guest. "Bổ sung",
# "chọn … liền" and "bạn đợi mình một chút" missed the same way on 2026-11-12.
# 2026-11-14 21:24: "em hỏi lại món bán chạy của quán giúp mình ạ" with no Codex turn and no
# takeover, so "hỏi lại" also counts after "mình/em" (not "cho em hỏi lại"); with it "tiếp nhận",
# "cập nhật lại" and "tìm/hỏi giúp", said that day before requests Codex had not taken up yet.
PROMISE_ACTION = r"(?:thêm|bổ sung|ghi nhận|ghi chú|ghi|chuẩn bị|chốt|chọn|chuyển|gửi|đặt|tạo|lên đơn|làm|xử lý|kiểm tra|xem|mở|cập nhật)"
PROMISE_SELF = r"(?<!muốn )(?<!nói )(?:mình|em)"
PROMISE = re.compile(
    r"(?:làm|gửi|ghi|đặt|tạo|lên đơn|xử lý|kiểm tra|xem)\s*(?:ngay|liền)"
    r"|để (?:mình|em) (?:làm|gửi|ghi|đặt|tạo|lên đơn|xử lý|kiểm tra|xem)"
    r"|đang chờ hệ thống"
    r"|\bđể (?:mình|em) hỏi lại\b"
    r"|\bđợi (?:mình|em) (?:một )?(?:chút|lát|xíu)\b"
    r"|\bcó ngay\b"
    rf"|\bđể (?:mình|em) {PROMISE_ACTION}\b"
    rf"|{PROMISE_SELF} (?:sẽ |đang ){PROMISE_ACTION}\b"
    rf"|{PROMISE_SELF} {PROMISE_ACTION}\b[^?.!]{{0,40}}?\b(?:ngay|liền|luôn)\b"
    r"|(?<!muốn )(?<!nói )(?:mình|em) ghi nhận\b"
    r"|(?<!cho )\b(?:mình|em) (?:hỏi lại|tiếp nhận|cập nhật lại|tìm giúp|hỏi giúp)\b",
    re.IGNORECASE,
)
_CONDITIONAL = re.compile(r"\b(?:khi|nếu|hễ)\b", re.IGNORECASE)


def promises(text):
    """True when Trend says it is about to act on a request (an acknowledgement, not a result)."""
    for sentence in re.split(r"(?<=[.!?])\s+", str(text)):
        if sentence.rstrip().endswith("?") or _CONDITIONAL.search(sentence):
            continue
        if PROMISE.search(sentence):
            return True
    return False


def recovery_turn(request, history, *, payment=False):
    """The text of the Codex turn the kiosk starts for a request nobody delegated."""
    recent = "\n".join(f"{role}: {text}" for role, text in history)
    context = f"Recent conversation (oldest first):\n{recent}\n" if recent else ""
    task = (
        "The guest asks whether the order is paid. Call kiosk_payment and report its real status."
        if payment
        else "No kiosk tool has run for this request yet. Carry it out now with the kiosk tools, "
        "following the service instructions, and report only the real result."
    )
    return f'The guest just said (Vietnamese): "{request}"\n{context}{task}'


def paid_summary(order):
    """A short, factual description of a paid order, for Trend's own context."""
    lines = []
    for line in order.get("lines") or []:
        text = f"{line.get('quantity', 1)} × {line.get('name', line.get('item_id', ''))}"
        options = ", ".join(str(v) for v in (line.get("options") or {}).values())
        if options:
            text += f" ({options})"
        if line.get("note"):
            text += f" — ghi chú: {line['note']}"
        lines.append(text)
    if order.get("fulfillment") == "at_table":
        where = "tại bàn"
    elif order.get("fulfillment") == "takeaway":
        where = "mang đi"
    else:
        where = str(order.get("fulfillment") or "")
    parts = ["; ".join(lines) or "no lines"]
    if order.get("total_vnd") is not None:
        parts.append(f"total {order['total_vnd']} VND")
    if where:
        parts.append(where)
    reference = (order.get("payment") or {}).get("merchant_order_id")
    if reference:
        parts.append(f"merchant order {reference}")
    return ", ".join(parts)


def paid_turn(order):
    """The Codex turn the kiosk starts when the merchant verifies a guest's payment."""
    return (
        "Kiosk notice, not a guest message: the merchant has just verified payment for this "
        f"guest's order ({paid_summary(order)}). Call kiosk_payment once to confirm its real "
        "status. If it reports paid, confirm warmly in your own words, following the PAYMENT "
        "STATUS reply rules: no table number, and always finish with the card/pickup reminder. "
        "Otherwise relay its real status as the service "
        "instructions say. Do not create another order or payment. Keep this paid order in "
        "mind for the guest's next questions."
    )
