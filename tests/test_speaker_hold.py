"""Trend's audio is held after a guest turn only when the guest cut Trend off (2026-11-23).

Live 16:28: every guest turn stopped the speaker and muted the browser until Trend's next
assistant turn; four short replies, said after the guest spoke into silence, were never heard.
Measured (output/barge-in-speaker-2026-11-23): when the guest does cut Trend off, Codex keeps
sending the cut sentence for 1-3 s in 3 of 5 trials, so that case keeps the hold.
"""

import asyncio

from test_speaker import speaker_host


async def guest_host(svc):
    events = []

    async def send(event):
        events.append(event)

    host, speakers = speaker_host(svc)
    await host.attach(svc.new_session(), send)
    await host.command({"type": "speaker_offer", "sdp": "offer"})
    await host.begin(manual=True)
    on_event = host.codex.callbacks[host.thread_id][1]
    speaker = speakers[0]
    speaker.calls.clear()
    events.clear()
    return host, speaker, events, on_event


def user_turns(events):
    return [e for e in events if e["type"] == "voice_turn" and e["role"] == "user"]


def test_a_guest_turn_into_silence_only_drops_the_queue(svc):
    async def run():
        host, speaker, events, on_event = await guest_host(svc)
        await on_event("thread/realtime/userTurn/started", {"turnId": "u1"})
        assert speaker.calls == ["flush"]
        assert [e["hold"] for e in user_turns(events)] == [False]
        await host.close()

    asyncio.run(run())


def test_a_guest_cutting_audible_speech_holds_trend(svc):
    async def run():
        host, speaker, events, on_event = await guest_host(svc)
        speaker.queued_ms = 480
        await on_event("thread/realtime/userTurn/started", {"turnId": "u1"})
        assert speaker.calls == ["interrupt"]
        assert [e["hold"] for e in user_turns(events)] == [True]
        await host.close()

    asyncio.run(run())


def test_a_guest_cutting_a_reply_still_streaming_holds_trend(svc):
    async def run():
        host, speaker, events, on_event = await guest_host(svc)
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "Dạ, quán mình có", "turnId": "a1"},
        )
        speaker.calls.clear()
        events.clear()
        await on_event("thread/realtime/userTurn/started", {"turnId": "u1"})
        assert speaker.calls == ["interrupt"]
        assert [e["hold"] for e in user_turns(events)] == [True]
        await host.close()

    asyncio.run(run())


def test_a_guest_turn_while_trend_plays_holds_trend(svc):
    async def run():
        host, speaker, events, on_event = await guest_host(svc)
        host.playing = True
        await on_event("thread/realtime/userTurn/started", {"turnId": "u1"})
        assert speaker.calls == ["interrupt"]
        assert [e["hold"] for e in user_turns(events)] == [True]
        await host.close()

    asyncio.run(run())
