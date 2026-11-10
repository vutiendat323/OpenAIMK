"""The kiosk has the realtime voice say a pending QR's sentence as soon as the tool returns.

2026-11-10 trace: after kiosk_checkout returned, Codex took 1.8 s (median) to write the QR sentence
and the voice another ~2-3 s to start saying it. `thread/realtime/appendSpeech` made the same
voice start the exact sentence 0.73-0.79 s after the request (probe, 3 of 3 exact), so the kiosk
sends it itself. Codex still answers with the same context; the voice must not say it twice.
"""

import asyncio

from test_claim_guard import Delegating, voice_host
from test_speaker import native_audio

from trendcoffee.codex_voice import INSTRUCTIONS, CodexVoice

QR = "Bạn quét QR trên màn hình để thanh toán nhé, thẻ của bạn là số 3."
PENDING = {
    "qr_available": True,
    "qr_reply": QR,
    "order_id": "o1",
    "payment": {"status": "pending", "order_id": "o1", "vibrating_card": 3},
}


class Speaking(Delegating):
    """Records what the kiosk asks the realtime voice to say."""

    def __init__(self, base):
        super().__init__(base)
        self.speeches = []

    async def append_speech(self, thread, text):
        self.speeches.append((thread, text))


async def qr_host(svc, result=PENDING):
    host, speaker, events, on_tool, on_event = await voice_host(svc)
    host.codex = Speaking(host.codex.base)

    async def fake_tool(name, args):
        return dict(result)

    host._tool = fake_tool
    # As kiosk_checkout does: the guest's order carries pickup card 3, so naming it is right.
    host.submitted["o1"] = {"id": "o1", "vibrating_card": 3}
    return host, speaker, events, on_tool, on_event


async def pay(on_tool):
    return await on_tool({"tool": "kiosk_payment", "arguments": {}})


def test_a_pending_qr_is_said_by_the_kiosk_as_soon_as_the_tool_returns(svc):
    async def run():
        host, _, _, on_tool, _ = await qr_host(svc)
        result = await pay(on_tool)
        assert result["qr_reply"] == QR
        assert result["qr_reply_spoken"] is True, "Codex knows the guest has heard it"
        await asyncio.sleep(0.05)
        assert host.codex.speeches == [(host.thread_id, QR)]
        assert host.audio_metrics["qr_said_by_kiosk"] == 1
        await host.close()

    asyncio.run(run())


def test_the_qr_waits_until_trend_has_finished_speaking(svc):
    """Probe case 4: speech sent mid-reply was blended into that reply ("…bạn cứ quét QR…")."""

    async def run():
        host, _, _, on_tool, _ = await qr_host(svc)
        host.playing = True  # Trend is still saying its acknowledgement
        await pay(on_tool)
        await asyncio.sleep(0.15)
        assert host.codex.speeches == []
        host.playing = False
        await asyncio.sleep(0.3)
        assert host.codex.speeches == [(host.thread_id, QR)]
        await host.close()

    asyncio.run(run())


def test_nothing_is_said_without_a_pending_qr(svc):
    async def run():
        paid = {"payment": {"status": "paid", "order_id": "o1"}, "qr_available": False}
        host, _, _, on_tool, _ = await qr_host(svc, paid)
        result = await pay(on_tool)
        assert "qr_reply_spoken" not in result
        await asyncio.sleep(0.05)
        assert host.codex.speeches == []
        await host.close()

    asyncio.run(run())


async def kiosk_speech_heard(on_event, turn="a1"):
    """The realtime voice says the sentence the kiosk sent."""
    await on_event("thread/realtime/assistantTurn/started", {"turnId": turn})
    await on_event(
        "thread/realtime/transcript/delta", {"role": "assistant", "delta": QR, "turnId": turn}
    )
    await on_event(
        "thread/realtime/transcript/done", {"role": "assistant", "text": QR, "turnId": turn}
    )


def test_the_voice_saying_the_qr_again_is_stopped(svc, caplog):
    async def run():
        host, speaker, events, on_tool, on_event = await qr_host(svc)
        await pay(on_tool)
        await asyncio.sleep(0.05)
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        speaker.calls.clear()
        await on_event(
            "thread/realtime/transcript/delta", {"role": "assistant", "delta": QR, "turnId": "a1"}
        )
        assert "interrupt" not in speaker.calls, "the kiosk's own QR sentence plays"
        await on_event(
            "thread/realtime/transcript/done", {"role": "assistant", "text": QR, "turnId": "a1"}
        )
        # Codex's final answer (the same sentence) reaches the voice a moment later.
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a2"})
        speaker.calls.clear()
        events.clear()
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            await on_event(
                "thread/realtime/transcript/delta",
                {"role": "assistant", "delta": "Dạ, bạn quét QR trên màn", "turnId": "a2"},
            )
        assert speaker.calls == ["interrupt"], "the repeat is not played"
        assert any({"type": "voice_turn", "role": "user"}.items() <= e.items() for e in events), (
            "the browser stops its playback too"
        )
        assert host.audio_metrics["qr_repeats_stopped"] == 1
        assert "QR sentence again" in caplog.text
        pushed = len(speaker.pushed)
        await on_event("thread/realtime/outputAudio/delta", native_audio(b"\x10\x00" * 960))
        assert len(speaker.pushed) == pushed, "later audio of the repeat is dropped"
        await host.close()

    asyncio.run(run())


def test_codex_answering_with_the_qr_is_not_asked_to_say_it_again(svc):
    """The kiosk already said it, so Codex's identical answer is not an unheard answer."""

    async def run():
        host, _, _, on_tool, on_event = await qr_host(svc)
        host.relay_wait = 0.05
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Cho mình thanh toán", "turnId": "u1"},
        )
        await pay(on_tool)
        await asyncio.sleep(0.05)
        await kiosk_speech_heard(on_event)
        await on_event(
            "item/completed",
            {
                "threadId": "t",
                "turnId": "c1",
                "item": {"type": "agentMessage", "text": QR, "phase": "final_answer"},
            },
        )
        await asyncio.sleep(0.3)
        assert host.codex.turns == [], "no relay turn: the guest heard the QR sentence"
        assert "unspoken_answers" not in host.audio_metrics
        await host.close()

    asyncio.run(run())


def test_append_speech_asks_the_realtime_voice_to_say_the_text():
    async def run():
        native = CodexVoice(".")
        sent = []

        async def request(method, params, **kwargs):
            sent.append((method, params))
            return {}

        native.request = request
        await native.append_speech("t1", QR)
        assert sent == [("thread/realtime/appendSpeech", {"threadId": "t1", "text": QR})]

    asyncio.run(run())


def test_codex_is_told_what_qr_reply_spoken_means():
    assert "qr_reply_spoken" in INSTRUCTIONS
