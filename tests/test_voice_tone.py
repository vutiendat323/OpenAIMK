"""Warm, natural spoken replies without weakening the checkout and payment contract.

Since 2026-11-12 the realtime voice keeps Codex's own prompt plus the short `VOICE_CONTEXT`
(tests/test_voice_start_policy.py) and hands every request to Codex, so these rules live in Codex's
`INSTRUCTIONS`, which compose the answers the voice relays.
"""

import re

from trendcoffee.codex_voice import INSTRUCTIONS

QR_LINE = "Bạn quét QR trên màn hình để thanh toán nhé, thẻ của bạn là số 7."
PAID_LINE = "Đơn đã được thanh toán."


def test_exact_payment_sentences_stay_exact():
    """2026-11-06: the QR sentence names the pickup card; the tool gives it as qr_reply."""
    assert QR_LINE in INSTRUCTIONS
    assert "qr_reply" in INSTRUCTIONS
    assert "'Bạn quét QR trên màn hình để thanh toán nhé.'" not in INSTRUCTIONS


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
    # Owner, 2026-12-03: shorter; a result's `say` is said as it is.
    assert "one or two short sentences, about 25 words" in flat
    assert "reply with exactly `say` and add nothing" in flat
    assert "light emotion" in flat or "gentle emotion" in flat
    assert "Never read the menu" in flat


def test_no_prompt_grants_authority_to_invent_success():
    flat = " ".join(INSTRUCTIONS.split())
    assert "Never guess facts" in flat or "Never invent availability" in flat
