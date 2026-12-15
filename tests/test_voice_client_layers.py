"""CLI-style voice (TREND_VOICE_HANDOFF=client) turns off five kiosk-made voice patches that
Codex CLI /voice does not have (owner 2026-12-14; spec
docs/superpowers/specs/2026-12-14-kiosk-voice-like-cli.md rows 9-13). Kiosk-started Codex turns
stay. Fixtures and hosts come from the tests of each patch."""

import asyncio

from test_claim_guard import PAID_CLAIM, delegating_host, promise, promise_host, voice_host
from test_open_turn import guest_turn, open_turn_host
from test_paid_notice import merchant_pays, place
from test_spoken_items import says, views
from test_spoken_items import voice as spoken_voice
from test_spoken_warnings import session, step

from trendcoffee.codex_voice import CodexVoice


def cli(host):
    host.codex.client_handoffs = True
    return host


def test_guest_transcript_supersedes_speech_once_even_for_a_short_ok(svc, tmp_path):
    async def run():
        host, on_event = await open_turn_host(svc)
        cli(host)
        voice = CodexVoice(tmp_path)
        voice.client_handoffs = True
        thread = host.thread_id
        voice._live_calls.add(thread)
        host.codex.guest_input = voice.guest_input

        await on_event(
            "thread/realtime/transcript/done", {"role": "user", "text": "Ép cam", "turnId": "u1"}
        )
        inputs = voice._voice_inputs[thread]
        inputs.delegate("order", "order-1", "Ép cam")
        await guest_turn(on_event, words="Dạ", turn="u2")
        assert inputs.delegation is None
        inputs.delegate("order", "order-2", "Dạ. Ok")
        reply = inputs.delegation
        await on_event(
            "thread/realtime/transcript/delta", {"role": "user", "delta": ". Ok", "turnId": "u2"}
        )
        await on_event(
            "thread/realtime/transcript/done", {"role": "user", "text": "Dạ. Ok", "turnId": "u2"}
        )
        assert inputs.delegation is reply
        assert inputs.input_generation == 2
        await on_event(
            "thread/realtime/transcript/done", {"role": "user", "text": "Ừm", "turnId": "u3"}
        )
        assert inputs.delegation is None
        await host.close()

    asyncio.run(run())


def test_client_mode_has_no_open_turn_handover(svc):
    async def run():
        host, on_event = await open_turn_host(svc)
        cli(host)
        await guest_turn(on_event)
        await asyncio.sleep(0.5)
        assert host.codex.turns == []
        assert "open_turn_handoffs" not in host.audio_metrics
        await host.close()

    asyncio.run(run())


def test_client_mode_does_not_stop_paid_claim(svc):
    async def run():
        host, speaker, _, on_tool, on_event = await voice_host(svc)
        cli(host)
        await on_event(
            "thread/realtime/transcript/done",
            {
                "role": "user",
                "text": "Chọn một Latte cho tôi, thanh toán ngân hàng",
                "turnId": "u1",
            },
        )
        await on_tool({"tool": "kiosk_cart", "arguments": {"action": "view"}, "callId": "c1"})
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        speaker.calls.clear()
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": PAID_CLAIM, "turnId": "a1"},
        )
        await asyncio.sleep(0.05)
        assert "interrupt" not in speaker.calls
        assert "unbacked_claims" not in host.audio_metrics
        assert host.codex.notes == []
        await host.close()

    asyncio.run(run())


def test_client_mode_does_not_stop_wrong_card(svc):
    async def run():
        host, speaker, _, on_tool, on_event = await delegating_host(svc)
        cli(host)
        host.submitted = {"1": {"id": "o1", "vibrating_card": 4}}
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Cho mình thanh toán đơn này nhé", "turnId": "u1"},
        )
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        speaker.calls.clear()
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "Thẻ của bạn là số 7 nhé.", "turnId": "a1"},
        )
        await asyncio.sleep(0.05)
        assert "interrupt" not in speaker.calls
        assert "wrong_card_claims" not in host.audio_metrics
        assert host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_client_mode_does_not_show_spoken_items(svc):
    async def run():
        host, events, _, on_event, items = await spoken_voice(svc)
        cli(host)
        events.clear()
        await says(on_event, "user", "Tìm cho tôi những món gợi ý nhé", "u1")
        await says(
            on_event, "assistant", f"Mình gợi ý {items[0]['name']} và {items[1]['name']}.", "a1"
        )
        await asyncio.sleep(0.2)
        assert views(events) == []
        assert "shown_for_speech" not in host.audio_metrics
        await host.close()

    asyncio.run(run())


def test_client_mode_has_no_promise_takeover(svc):
    async def run():
        host, on_event = await promise_host(svc)
        cli(host)
        await promise(on_event)
        await asyncio.sleep(0.2)
        assert host.codex.turns == []
        assert "undelegated_promises" not in host.audio_metrics
        await host.close()

    asyncio.run(run())


def test_client_mode_keeps_kiosk_turns(svc):
    async def run():
        host, _, _, _, _ = await delegating_host(svc)
        cli(host)
        order = place(svc, host.token)
        await merchant_pays(svc, order)
        ((thread, text),) = host.codex.turns
        assert thread == host.thread_id and "Kiosk notice" in text
        await host.close()

    asyncio.run(run())


def test_client_mode_still_shows_warnings_on_the_screen(svc):
    """Review 2026-12-14: a kiosk turn is not spoken in client mode, so the time warning and the
    idle question reach the guest only through the screen."""

    async def run():
        host, events, start = await session(svc)
        cli(host)
        await step(host, start + 121)  # idle question
        await step(host, start + 541)  # time warning
        assert len(host.codex.turns) == 2, "Codex still gets both kiosk turns"
        warnings = [e for e in events if e["type"] == "warning"]
        assert len(warnings) == 2
        await host.close()

    asyncio.run(run())
