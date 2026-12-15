"""Both native transports keep Codex's own realtime voice prompt and add the café context as an
initial item.

2026-11-12, A/B on synthetic speech (output/voice-config-ab-2026-11-12) and one live test: the
Codex CLI pattern (thread id, transport, V3, voice; Codex's own prompt) handed 11 of 12 guest
requests to Codex, the kiosk's long voice prompt 7 of 12. Replacing Codex's prompt with a short
café `prompt` (C2) lost the trained delegation: live, 0 of 7 guest turns were handed over and the
voice coached the guest's wording. Keeping Codex's prompt and giving the same café text as an
initial item, with no startup context (E), is the user's choice ("thay C2 bằng E trên kiosk").
"""

import asyncio

from trendcoffee.codex_voice import VOICE_CONTEXT, CodexVoice

LEFT_TO_CODEX = (
    "prompt",
    "delegationAckFiller",
    "codexResponseHandoffMode",
    "realtimeStartInstructions",
)


def test_both_transports_keep_codex_prompt_and_add_the_cafe_context_as_an_initial_item():
    async def run():
        voice = CodexVoice(".")
        voice.callbacks["fixture"] = (None, None)
        voice.voice = "maple"
        sent = []

        async def request(method, params, **kwargs):
            sent.append(params)
            if "fixture" in voice.started:
                voice.started["fixture"].set_result({})
            else:
                voice.sdp["fixture"].set_result("fixture-answer")
            return {}

        voice.request = request
        await voice.start_audio("fixture")
        await voice.start_voice("fixture", "fixture-offer")
        assert len(sent) == 2
        for params in sent:
            assert params["initialItems"] == [{"role": "developer", "text": VOICE_CONTEXT}]
            assert params["includeStartupContext"] is False
            assert params["version"] == "v3" and params["outputModality"] == "audio"
            assert params["voice"] == "maple"
            for key in LEFT_TO_CODEX:
                assert key not in params, f"{key}: Codex's own default (a prompt replaces its own)"

    asyncio.run(run())


def test_the_cafe_context_is_short_and_hands_every_request_to_codex():
    flat = " ".join(VOICE_CONTEXT.split())
    assert "hand every guest request to Codex right away" in flat
    assert 'one short acknowledgement such as "Dạ." No narration or promises.' in flat
    assert "Never say that something was shown, added, ordered or paid unless Codex said so" in flat
    # Owner 2026-12-14: Codex's answer is said as written, one form of address, no forced "Dạ".
    assert "say its answer as written, without adding facts" in flat
    assert "Reply in the guest's language, Vietnamese or English (Vietnamese when unsure)" in flat
    assert 'call yourself "em" and the guest "anh chị"' in flat
    assert len(flat.split()) < 150, "short: the 645-word voice prompt made the voice answer itself"


def test_a_thread_with_a_menu_gives_the_voice_the_item_names_guests_say():
    """2026-11-14 A/B (output/asr-eval-2026-11-14, 59 synthetic order clips, same WebRTC path):
    the menu's names in the initial item raised item words heard from 57 to 59 and whole
    sentences from 53 to 57 ("coffee chanh" -> "Coffee Trend", "trà lộ nhãn" -> "trà lựu nhãn");
    40 of 40 requests were still handed to Codex with and without them."""

    async def run():
        voice = CodexVoice(".")
        sent = []

        async def request(method, params, **kwargs):
            sent.append((method, params))
            if method == "thread/start":
                return {"thread": {"id": "fixture"}}
            voice.started["fixture"].set_result({})
            return {}

        async def start():
            return None

        voice.request = request
        voice.start = start
        catalog = [
            {"id": "1", "name": "Cam tươi.", "category": "sinh tố", "price_vnd": 1},
            {"id": "2", "name": "Bánh lạnh ", "category": "món bánh", "price_vnd": 1},
        ]
        await voice._create_thread([], None, None, catalog)
        await voice.start_audio("fixture")
        text = sent[-1][1]["initialItems"][0]["text"]
        assert text.startswith(VOICE_CONTEXT)
        assert "Bánh lạnh, Cam tươi." in text, "names trimmed, sorted"
        assert "món bán chạy" in text and "món mới" in text

    asyncio.run(run())


def test_warm_thread_not_reused_after_knowledge_change():
    """A thread prepared before a knowledge edit is never handed to a guest (2026-11-19)."""

    class Ready:
        failed = False
        peer = type("P", (), {"connectionState": "connected"})()
        channel = type("C", (), {"readyState": "open"})()

    def knowledge(vi):
        item = {"name": "A", "description": "", "vi": vi}
        return {"synonyms": [], "items": {"p1": item}, "reviewed": set()}

    async def run(prepared_with, guest_with):
        codex = CodexVoice(".")
        catalog = [{"id": "a", "product_id": "p1", "name": "A", "description": ""}]
        stopped = []

        async def fresh(*args, **kwargs):
            return "fresh"

        async def stop(thread):
            stopped.append(thread)

        codex._create_thread, codex.stop_voice = fresh, stop
        codex.peers["warm"] = Ready()
        codex._thread_voices["warm"] = codex.voice
        codex.prepared = ("warm", codex._snapshot(catalog, prepared_with))
        thread = await codex.create_thread([], None, None, catalog, guest_with)
        return thread, stopped

    assert asyncio.run(run(knowledge("a"), knowledge("a"))) == ("warm", [])
    assert asyncio.run(run(knowledge("a"), knowledge("b"))) == ("fresh", ["warm"])
