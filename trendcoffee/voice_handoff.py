"""Which Codex answers the kiosk voice says, as Codex CLI `/voice` decides it.

The rule follows `speak_completed_realtime_delegation` in
`codex-rs/tui/src/chatwidget/realtime.rs` (openai/codex, tag rust-v0.177.4): only a completed
agent message is spoken, never reasoning, commentary, BEM analysis/commentary text, an empty
answer or one that asks structured questions; a leading `[FINAL]` is dropped; an answer over
990 approximate tokens is not spoken.
"""

MAX_SPEAKABLE_TOKENS = 990
_FINAL = "[FINAL]"
_PRIVATE = ("[ANALYSIS]", "[COMMENTARY]")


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
