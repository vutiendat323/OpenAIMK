"""What Trend says on its own during a session, as Codex turns on the guest's thread.

The kiosk starts the turn; Codex's answer reaches the realtime voice like any other result.

- A quiet guest (2026-11-05, user decision): the session does not end. After `idle_seconds`
  without the guest speaking, touching or changing the cart, Trend asks one short question
  that fits where the guest is: nothing chosen, items in the cart, an order waiting for
  payment, or a paid order. Nothing is added, changed or ordered without the guest asking.
- The time limit: Trend warns `warning_seconds` before the session reaches its maximum.
"""

QR_SENTENCE = "Anh chị quét QR trên màn hình để thanh toán nhé."


def qr_sentence(card):
    """Trend's exact reply when the QR is ready; it names the order's pickup card (2026-11-06).

    Orders created before pickup cards keep the original sentence."""
    if not card:
        return QR_SENTENCE
    return f"Anh chị quét QR trên màn hình để thanh toán nhé, thẻ của anh chị là số {card}."


XU_QR_SENTENCE = "Anh chị mở web hoặc app Trend, chọn Quét QR trả bằng xu rồi quét mã trên màn hình nhé"


def xu_qr_sentence(card):
    """Trend's exact reply when a Xu QR is ready (2026-11-26): the guest scans it from the Trend
    web or app, whose account pays in Xu. Without a card it drops the card, as qr_sentence."""
    if not card:
        return XU_QR_SENTENCE + "."
    return f"{XU_QR_SENTENCE}, thẻ của anh chị là số {card}."


XU_SCAN_SENTENCE = "Anh chị mở app Trend, chọn Thanh toán bằng Xu rồi đưa mã QR lại gần camera nhé"


def xu_scan_sentence(card):
    """Trend's exact reply when a Xu order waits for the guest's own Xu QR (kiosk camera QR,
    2026-11-27): no QR on screen, the guest shows their app's code to the C920. The card as in
    xu_qr_sentence."""
    if not card:
        return XU_SCAN_SENTENCE + "."
    return f"{XU_SCAN_SENTENCE}, thẻ của anh chị là số {card}."


_NO_CHANGE = (
    "Never add, change, remove or order anything, and never place an order, unless the guest "
    "asks for it. Do not say the session will end."
)


def guest_situation(cart, fulfillment="", table_label="", order=None, paid=False):
    """(state, facts) about where this guest is, for the nudge. Facts are data, not orders."""
    if order is not None:
        reference = (order.get("payment") or {}).get("merchant_order_id") or order.get("id")
        if paid or order.get("payment_status") == "paid":
            return "paid", f"The guest's order {reference} is already paid."
        scanning = (order.get("payment") or {}).get("status") == "awaiting_scan"
        return "awaiting_payment", f"The guest's order {reference} was placed and is waiting " + (
            "for payment (the guest shows the Trend app's Xu QR to the camera)."
            if scanning
            else "for payment (QR on screen)."
            if order.get("merchant")
            else "for staff."
        )
    if cart:
        lines = ", ".join(
            f"{line.get('quantity', 1)} × {(line.get('item') or {}).get('name', '?')}"
            for line in cart
        )
        where = (
            # Never the table number: Codex would say it, and the guest sits anywhere.
            "at the table"
            if fulfillment == "at_table"
            else "takeaway"
            if fulfillment == "takeaway"
            else "not chosen yet"
        )
        return "cart", f"Cart, not ordered yet: {lines}. Takeaway or table: {where}."
    return "nothing", "The guest has not chosen anything yet."


_ASK = {
    "nothing": (
        "Ask what they would like to drink or eat today, or offer to suggest something. You may "
        "show the menu with kiosk_menu (display only)."
    ),
    "cart": (
        "Ask whether they want to pay for these now or add something else; if takeaway or table "
        "is not chosen yet, you may ask that instead. If you mention what is in the cart, first "
        "call kiosk_cart with action=view (it only shows the cart)."
    ),
    "awaiting_payment": (
        "Call kiosk_payment once to refresh the real payment status. If it is still pending or "
        "awaiting_scan, say exactly the qr_reply it returns. If it is paid, tell them warmly in "
        "your own words. Otherwise relay the real status briefly."
    ),
    "paid": "Ask whether they would like anything else, or if you can help with anything.",
}


def idle_nudge_turn(state, facts, seconds):
    return (
        "Kiosk notice, not a guest message: the guest has not spoken or touched the screen for "
        f"about {round(seconds)} seconds. {facts} {_ASK.get(state, _ASK['nothing'])} Use your "
        "own words: one short, warm question that fits this guest and the conversation so far. "
        + _NO_CHANGE
    )


def open_turn_turn(words, history):
    """The Codex turn for a guest turn the native voice left open: only the words heard so far."""
    recent = "\n".join(f"{role}: {text}" for role, text in history)
    context = f"Recent conversation (oldest first):\n{recent}\n" if recent else ""
    return (
        "Kiosk notice, not a complete guest message: the guest began a turn, the voice has not "
        "answered it, and the turn is still open. The words heard so far (Vietnamese): "
        f'"{words[:500]}".\n{context}'
        "If these words are a clear request, carry it out now with the kiosk tools, following the "
        "service instructions, and report only the real result. If they are incomplete or "
        "unclear, ask one short question for what is missing, in your own words. Never guess "
        "or add words the guest did not say."
    )


def time_warning_turn(seconds):
    return (
        "Kiosk notice, not a guest message: this session reaches its time limit in about "
        f"{round(seconds)} seconds. Tell the guest in your own words, warmly and in one short "
        "sentence, so they can finish their order now. Do not call any tool and do not change "
        "the cart or any order."
    )


def fallback_text(kind, seconds=0):
    """Shown only when Trend cannot say it (no conversation, or Codex refused the turn)."""
    if kind == "nudge":
        return "Bạn cần Trend giúp gì thêm không?"
    seconds = round(seconds)
    return "Phiên trò chuyện còn một phút." if seconds == 60 else f"Phiên còn {seconds} giây."


def known_guest_turn(name, items):
    """The Codex turn the kiosk starts when Face-ID recognises a consenting guest (2026-11-25).

    The voice call is prepared before the guest arrives, so the name cannot ride the voice's own
    start; a turn on the guest's thread is Codex's documented way, as for a verified payment."""
    usual = f" They usually order: {', '.join(items)}." if items else ""
    return (
        f"Kiosk notice, not a guest message: this is a returning guest named {name}.{usual} "
        "Greet them by name in one short, warm sentence and, if it fits, offer their usual "
        "items. Do not call any tool for this notice and do not add anything to the cart."
    )
