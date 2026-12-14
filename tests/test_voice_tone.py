"""Warm, natural spoken replies without weakening the checkout and payment contract.

Since 2026-11-12 the realtime voice keeps Codex's own prompt plus the short `VOICE_CONTEXT`
(tests/test_voice_start_policy.py) and hands every request to Codex, so these rules live in Codex's
`INSTRUCTIONS`, which compose the answers the voice relays.
"""

import re

from trendcoffee.codex_voice import INSTRUCTIONS

QR_LINE = "Anh chị quét QR trên màn hình để thanh toán nhé, thẻ của anh chị là số 7."
PAID_LINE = "Đơn đã được thanh toán."


def test_exact_payment_sentences_stay_exact():
    """2026-11-06: the QR sentence names the pickup card; the tool gives it as qr_reply."""
    assert QR_LINE in INSTRUCTIONS
    assert "qr_reply" in INSTRUCTIONS
    assert "'Anh chị quét QR trên màn hình để thanh toán nhé.'" not in INSTRUCTIONS


def test_the_paid_result_is_worded_naturally_not_a_fixed_sentence():
    """User decision 2026-11-05: no hardcoded paid sentence."""
    flat = " ".join(INSTRUCTIONS.split())
    assert PAID_LINE not in INSTRUCTIONS
    assert "own words" in flat
    assert "status=paid" in flat or "payment_status is paid" in flat
    assert "without another QR/order" in flat or "Do not create another order" in flat


def test_checkout_replies_stay_short_and_unconfirmed():
    assert "ENTIRE final reply must be exactly" in INSTRUCTIONS
    assert "never over 20 words" not in INSTRUCTIONS, "the old blanket limit is replaced"


def test_conversation_replies_are_warm_and_a_little_longer():
    flat = " ".join(INSTRUCTIONS.split())
    assert re.search(r"warm, friendly", flat)
    # Owner, 2026-12-14: no fixed word counts (2026-12-03 had about 25 / 15 words); short enough
    # for one breath. A result's `say` is said as it is.
    assert "short enough to say in one breath" in flat
    assert "about 25 words" not in flat and "about 15 words" not in flat
    assert "reply with exactly `say` and add nothing" in flat
    assert "light emotion" in flat or "gentle emotion" in flat
    assert "Never read the menu" in flat


def test_no_prompt_grants_authority_to_invent_success():
    flat = " ".join(INSTRUCTIONS.split())
    assert "Never guess facts" in flat or "Never invent availability" in flat


def test_trend_calls_itself_em_and_the_guest_anh_chi():
    """Owner, 2026-12-14: one fixed form of address; live replies mixed em, con, tôi and mình."""
    from trendcoffee.codex_voice import VOICE_CONTEXT
    from trendcoffee.next_say import MEMBER_CAMERA, MEMBER_PHONE, PAY, PLACE, VOUCHER_POPUP
    from trendcoffee.session_notices import qr_sentence, xu_qr_sentence, xu_scan_sentence

    flat = " ".join(INSTRUCTIONS.split())
    assert "call yourself 'em' and the guest 'anh chị'" in flat
    assert 'call yourself "em" and the guest "anh chị"' in VOICE_CONTEXT
    assert 'start with "Dạ"' not in VOICE_CONTEXT, "no forced opening word"
    assert "in your own words" not in VOICE_CONTEXT, "Codex's answer is said as written"
    for sentence in (
        PAY,
        PLACE,
        VOUCHER_POPUP,
        MEMBER_CAMERA,
        MEMBER_PHONE,
        qr_sentence(7),
        xu_qr_sentence(7),
        xu_scan_sentence(7),
    ):
        words = re.findall(r"\w+", sentence.lower())
        assert "bạn" not in words and "mình" not in words, sentence
