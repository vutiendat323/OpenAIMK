"""The voice's list of names guests say: menu names plus reviewed aliases and old names."""

import json
from pathlib import Path

from trendcoffee import menu_knowledge as mk
from trendcoffee.codex_voice import VOICE_CONTEXT, voice_context

FIXTURE = Path(__file__).parent / "fixtures" / "menu-2026-11-19.json"


def test_voice_context_adds_other_names_after_the_item_names(tmp_path):
    rows = json.loads(FIXTURE.read_text())
    yaourt = next(row for row in rows if row["name"].strip() == "Yaourt Xoài Đá Xay")
    path = tmp_path / "r.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "items": {
                    yaourt["product_id"]: {
                        "name": yaourt["name"],
                        "description": yaourt["description"],
                        "aliases": ["yogurt đá xay"],
                    }
                },
            },
            ensure_ascii=False,
        )
    )
    plain = voice_context(rows)
    context = voice_context(rows, mk.load(path))
    assert context.startswith(plain[: plain.index(". Guests also say")])
    assert "Other names guests use for them: yogurt đá xay." in context
    assert voice_context(rows, None) == plain
    assert "Other names" not in voice_context(rows, mk.load())
    assert voice_context(None, mk.load(path)) == VOICE_CONTEXT


def test_voice_context_names_the_pay_and_member_words():
    """2026-11-30: "thanh toán bằng Xu" was heard as "bằng số" five times in three sessions, with
    every packet kept by the voice gate; the voice's word list had no Xu or member words."""
    context = voice_context(json.loads(FIXTURE.read_text()))
    said = context[context.index("Guests also say") :]
    for word in ("Xu", "trả bằng Xu", "VietQR", "tích điểm", "thành viên", "voucher", "mã QR"):
        assert word in said, word
