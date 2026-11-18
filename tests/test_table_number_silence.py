"""The guest never hears or sees the table number (user decision 2026-11-18).

At-table orders get the first free table for the shop's order system; the guest sits anywhere, so
"bàn của bạn số 5" (said live, e.g. 2026-11-18 11:38 "bàn số 1 đã được chọn") only confuses.
"""

from trendcoffee.codex_voice import INSTRUCTIONS
from trendcoffee.session_notices import guest_situation


def test_codex_keeps_the_selected_table_to_itself():
    flat = " ".join(INSTRUCTIONS.split())
    assert "announce the returned table" not in flat
    assert "never say its number" in flat
    assert "never table numbers/labels" in flat  # the paid reply rule stays


def test_the_idle_nudge_does_not_hand_codex_the_table_number():
    latte = {"quantity": 2, "item": {"name": "Latte"}}
    state, facts = guest_situation([latte], "at_table", "7")
    assert state == "cart" and "at the table" in facts and "7" not in facts
