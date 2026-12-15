from trendcoffee.voice_handoff import (
    MAX_SPEAKABLE_TOKENS,
    approx_tokens,
    delegated_request,
    menu_reply,
    speakable_text,
)


def test_only_the_current_request_counts_for_display():
    envelope = (
        "<realtime_delegation><input>Cho mình xem món mới</input>"
        "<transcript_delta>user: Mở menu</transcript_delta></realtime_delegation>"
    )
    assert delegated_request({"content": [{"text": envelope}]}) == "Cho mình xem món mới"
    tail = envelope.replace("<input>", "<source>transcript_tail_flush</source><input>")
    assert delegated_request({"content": [{"text": tail}]}) is None


def test_short_replies_for_verified_displays():
    items = [{"id": "a", "category": "nước ép"}, {"id": "b", "category": "đá xay"}]
    result = {"items": items}
    assert menu_reply("Bạn vào thực đơn", {}, result) == "Thực đơn đây ạ."
    assert menu_reply("Show me the menu.", {}, result) == "Here's the menu."
    request = "Mở cho mình đá xay với lại nước ép"
    args = {"categories": ["đá xay", "nước ép"]}
    assert menu_reply(request, args, result) == "Anh chị xem đá xay và nước ép nhé."
    assert menu_reply(request, args, {"items": items[:1]}) is None
    assert (
        menu_reply("Cho mình xem nước ép đi", {"category": "nước ép"}, {"items": items[:1]})
        == "Anh chị xem nước ép nhé."
    )
    item = {"id": "c", "name": "Macha Sữa Gạo Rang", "price_vnd": 65000, "is_new": True}
    assert menu_reply("Cho mình xem món mới", {"item_ids": ["c"]}, {"items": [item]}) == (
        "Món mới là Macha Sữa Gạo Rang, giá 65.000 đồng ạ."
    )
    assert menu_reply("Cho mình xem món mới", {"item_ids": ["a"]}, result) is None
    assert menu_reply("Mình xem thêm món mới", {"item_ids": ["c"]}, {"items": [item]}) == (
        "Món mới là Macha Sữa Gạo Rang, giá 65.000 đồng ạ."
    )
    assert menu_reply("Mở món bán chạy", {"sort": "best_sellers"}, result) is None


def test_uncertain_results_questions_and_compound_requests_need_codex():
    result = {"items": [{"id": "a", "category": "cà phê"}]}
    for request in (
        "Mở menu rồi thêm một cà phê",
        "Xem menu có món nào ít ngọt?",
        "Món nào mới?",
        "Mở menu và cho mình biết giá",
        "Mình xem thêm món mới rồi thêm một cà phê",
        "Trà lê",
        "Đừng mở menu",
        "Cho mình xem món mới",
    ):
        assert menu_reply(request, {}, result) is None
    for invalid in (
        {},
        {"items": []},
        {"items": [{"id": "a", "stale": True}]},
        {**result, "requires_clarification": True},
        {**result, "error": "unavailable"},
        {**result, "unknown_categories": ["trà"]},
    ):
        assert menu_reply("Mở menu", {}, invalid) is None


def msg(text, phase="final_answer", **extra):
    return {"type": "agentMessage", "id": "m1", "text": text, "phase": phase, **extra}


def test_final_answer_is_spoken_word_for_word():
    assert speakable_text(msg("Dạ, đã thêm Trà Lê.")) == "Dạ, đã thêm Trà Lê."


def test_no_phase_is_spoken():
    assert speakable_text(msg("Dạ, có ạ.", phase=None)) == "Dạ, có ạ."


def test_commentary_questions_and_non_messages_are_not_spoken():
    assert speakable_text(msg("Mình xem menu", phase="commentary")) is None
    assert speakable_text(msg("Chọn món?", questions=[{"id": "q1"}])) is None
    assert speakable_text(msg("Dạ, có ạ.", questions=[])) == "Dạ, có ạ."
    assert speakable_text({"type": "reasoning", "id": "r1", "text": "x"}) is None


def test_bem_prefixes():
    assert speakable_text(msg("[ANALYSIS] x", phase=None)) is None
    assert speakable_text(msg("[COMMENTARY] x", phase=None)) is None
    assert speakable_text(msg("[FINAL] Dạ, xong rồi ạ.")) == "Dạ, xong rồi ạ."
    assert speakable_text(msg("[FINAL]")) is None
    assert speakable_text(msg("   ")) is None


def test_long_answer_is_not_spoken():
    assert approx_tokens("abcd") == 1
    assert approx_tokens("abcde") == 2
    assert speakable_text(msg("a" * (4 * MAX_SPEAKABLE_TOKENS))) is not None
    assert speakable_text(msg("a" * (4 * MAX_SPEAKABLE_TOKENS + 4))) is None
