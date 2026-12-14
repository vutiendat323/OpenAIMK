from trendcoffee.voice_handoff import MAX_SPEAKABLE_TOKENS, approx_tokens, speakable_text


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
