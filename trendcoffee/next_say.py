"""The next sentence for Trend, decided by the kiosk (owner, 2026-12-03).

Tool results carry it as `say`, as `qr_reply` already did: Codex says it and need not pick a rule.
Wording: docs/superpowers/specs/2026-12-03-kiosk-agent-say-design.md.
"""

PAY = "Anh chị trả bằng VietQR hay Xu ạ?"
PLACE = "Em đặt đơn luôn nhé?"
VOUCHER_POPUP = "Anh chị đưa mã QR voucher vào camera, hoặc chạm ô để gõ mã nhé."
MEMBER_CAMERA = "Anh chị đưa Mã QR của tôi trước camera, hoặc đọc số điện thoại ạ."
MEMBER_PHONE = "Anh chị đọc số điện thoại giúp em ạ."
SERVED = {"takeaway": "mang đi", "at_table": "tại quán"}
NEXT = {
    "points_applied": (
        "Nothing was placed: say this and wait for the guest's answer. Yes: kiosk_checkout without "
        "hold. They refuse the points: kiosk_points(action=cancel) first."
    ),
    "total_changed": (
        "Nothing was placed: say this and wait for the guest's answer. Yes: kiosk_checkout without "
        "hold."
    ),
}
NEXT["voucher_dropped"] = NEXT["total_changed"]


def _number(value):
    return f"{value:,}".replace(",", ".")


def _drinks(added):
    named = [f"{count} {name.strip()}" if count > 1 else name.strip() for name, count in added]
    return " và ".join(named) if len(named) <= 2 else "các món"


def held_say(
    added,
    fulfillment,
    *,
    note_asked,
    verb="thêm",
    voucher=None,
    points=0,
    payable=None,
    member=False,
):
    """A held cart: what was done, a voucher or points not said yet, then the one question owed.
    `added`: (name, quantity) of this call's drinks; `verb`: "thêm", or for drinks the cart
    held already "đổi thành" (the quantity is the new total) or "cập nhật" (a note); `voucher`: {"title", "percent"} or None.
    `member`: a member is asked how to pay; a walk-in guest is asked to place, with VietQR unless
    they named Xu (owner, 2026-12-05)."""
    if added:
        parts = [f"Dạ, đã {verb} {_drinks(added)}."]
    else:
        parts = [f"Dạ, {SERVED[fulfillment]} ạ." if fulfillment else "Dạ."]
    money = [f"giảm {voucher['percent']}% theo ưu đãi {voucher['title']}"] if voucher else []
    money += [f"đã dùng {_number(points)} điểm"] if points else []
    if money:
        text = ", ".join([*money, f"còn {_number(payable)} đồng"])
        parts.append(text[0].upper() + text[1:] + ".")
    if fulfillment:
        parts.append(PAY if member else PLACE)
    elif note_asked:
        parts.append("Anh chị dùng tại quán hay mang đi ạ?")
    else:
        parts.append("Anh chị dùng tại quán hay mang đi, có ghi chú gì không ạ?")
    return " ".join(parts)


def stop_say(error, *, payable, points=0, method=None, member=False):
    """A checkout that placed nothing (`error`, a key of NEXT): why, and the question."""
    total = _number(payable)
    if error == "total_changed":
        return f"Tổng giờ là {total} đồng. Em đặt luôn nhé?"
    if error == "voucher_dropped":
        return f"Voucher không còn dùng được, tổng là {total} đồng. Em đặt luôn nhé?"
    used = f"Đã dùng {_number(points)} điểm, còn" if points else "Tổng là"
    return f"{used} {total} đồng. {PLACE if method or not member else PAY}"
