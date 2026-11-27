"""An answer the voice never said is not asked for again (the Codex pattern).

From 2026-11-07 to 2026-11-21 the kiosk started a Codex turn with "The guest did not hear your
last reply" when Codex's answer was not spoken within 5 s (`relay_unheard`). 11-17 review of 55
relays: 20 real (Trend said an acknowledgement and then nothing), 16 false (said in other words),
19 unclear. User decision 2026-11-21 ("chế cháo thì bỏ"): removed; the voice relays Codex's
answers itself, and a guest who did not hear one asks again.
"""

import asyncio

from test_claim_guard import delegating_host

from trendcoffee import claim_guard
from trendcoffee.claim_guard import promises

LATTE_QUESTION = "Bạn muốn dùng tại quán hay mang đi cho ly Latte này ạ?"
LATTE_ACK = "Dạ, một latte nhé! Mình làm ngay cho bạn đây."


def test_promising_to_look_is_a_promise():
    """2026-11-07 09:11: "mình xem ngay nhé" with no delegation; the takeover never ran."""
    for text in (
        "Dạ, một kem tươi với hai trà vải đào, mình xem ngay nhé.",
        "Dạ, để mình xem cho bạn nha.",
        "Mình xem liền cho bạn đây.",
    ):
        assert promises(text), text
    assert not promises("Bạn xem thử menu trên màn hình nhé.")


def test_codex_answers_are_not_forwarded_to_the_kiosk():
    from trendcoffee.codex_voice import FORWARDED_EVENTS

    assert "item/completed" not in FORWARDED_EVENTS
    assert "turn/started" in FORWARDED_EVENTS, "the promise takeover still needs it"


def test_the_relay_helpers_are_gone():
    for name in ("relay_turn", "said", "heard"):
        assert not hasattr(claim_guard, name), name


def test_an_answer_trend_never_said_is_not_asked_for_again(svc):
    """The 2026-11-07 09:09:40 case: Codex asked "tại quán hay mang đi?", Trend said only the
    acknowledgement. The kiosk no longer starts a relay turn."""

    async def run():
        host, _, _, _, on_event = await delegating_host(svc)
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Một latte", "turnId": "u1"},
        )
        await on_event(
            "item/completed",
            {
                "threadId": "t",
                "turnId": "c1",
                "item": {"type": "agentMessage", "text": LATTE_QUESTION, "phase": "final_answer"},
            },
        )
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "assistant", "text": LATTE_ACK, "turnId": "a1"},
        )
        await asyncio.sleep(0.3)
        assert host.codex.turns == []
        assert "unspoken_answers" not in host.audio_metrics
        assert not hasattr(host, "relay_wait")
        await host.close()

    asyncio.run(run())
