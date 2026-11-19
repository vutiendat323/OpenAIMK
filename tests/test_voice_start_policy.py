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
    assert "Never say that something was shown, added, ordered or paid unless Codex said so" in flat
    assert "relay its answer in your own words without adding facts" in flat
    assert "Reply in the guest's language, Vietnamese or English (Vietnamese when unsure)" in flat
    assert '"Dạ"' in flat
    assert len(flat.split()) < 150, "short: the 645-word voice prompt made the voice answer itself"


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
