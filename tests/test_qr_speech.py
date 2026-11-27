"""The QR sentence reaches the guest once, through Codex's answer (the Codex pattern).

From 2026-11-10 to 2026-11-21 the kiosk had the realtime voice say a pending QR's sentence itself
as soon as the payment tool returned (`thread/realtime/appendSpeech`, ~0.75 s instead of ~4 s),
and stopped the voice when Codex's identical answer started it again (7 of 10 stops right, 3 cut
an answer to a new guest question). User decision 2026-11-21: both removed; the guest hears the
QR sentence once, when the voice says Codex's answer, about 2-3 s later than before.
"""

import asyncio

from test_claim_guard import Delegating, voice_host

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


async def voice_says_qr(on_event, turn="a1"):
    """The realtime voice says the QR sentence (Codex's answer)."""
    await on_event("thread/realtime/assistantTurn/started", {"turnId": turn})
    await on_event(
        "thread/realtime/transcript/delta", {"role": "assistant", "delta": QR, "turnId": turn}
    )
    await on_event(
        "thread/realtime/transcript/done", {"role": "assistant", "text": QR, "turnId": turn}
    )


def test_the_kiosk_does_not_say_a_pending_qr_itself(svc):
    async def run():
        host, _, _, on_tool, _ = await qr_host(svc)
        result = await pay(on_tool)
        assert result["qr_reply"] == QR, "Codex still gets the exact sentence to answer with"
        assert "qr_reply_spoken" not in result
        await asyncio.sleep(0.3)
        assert host.codex.speeches == []
        assert "qr_said_by_kiosk" not in host.audio_metrics
        await host.close()

    asyncio.run(run())


def test_the_voice_saying_the_qr_sentence_again_is_not_stopped(svc):
    async def run():
        host, speaker, _, on_tool, on_event = await qr_host(svc)
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Cho mình thanh toán luôn", "turnId": "u1"},
        )
        await pay(on_tool)
        await asyncio.sleep(0.05)
        await voice_says_qr(on_event, "a1")
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a2"})
        speaker.calls.clear()
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "Dạ, bạn quét QR trên màn", "turnId": "a2"},
        )
        assert "interrupt" not in speaker.calls
        assert "qr_repeats_stopped" not in host.audio_metrics
        await host.close()

    asyncio.run(run())


def test_codex_is_not_told_the_kiosk_said_the_qr():
    assert "qr_reply_spoken" not in INSTRUCTIONS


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
