"""A guest turn the native voice leaves open is handed to Codex by the kiosk.

2026-11-12 12:37: a 0.3 s burst opened a guest turn that never closed; Trend was silent for 46 s.
Probe (output/voice-turn-end-2026-11-12): after some conversation 3 of 4 such bursts stayed open
until more speech came; turns that close on their own did so within 1.3-3.2 s; the words heard so
far arrive as transcript deltas while the turn is open. The kiosk cannot end the turn (the V3
session has no turn-detection setting and no commit event), so after a quiet spell it gives the
words heard so far to Codex, as it does for a promise nobody kept.
"""

import asyncio

from test_claim_guard import delegating_host

WORDS = "Cho mình hai"
WAIT = 0.2  # seconds without guest speech, Trend speech or words before the kiosk acts


async def open_turn_host(svc, refuse=False):
    host, _, _, _, on_event = await delegating_host(svc, refuse=refuse)
    host.open_turn_wait = WAIT
    host.open_turn_poll = 0.01
    return host, on_event


async def guest_turn(on_event, words=WORDS, turn="u1"):
    await on_event("thread/realtime/userTurn/started", {"turnId": turn})
    if words:
        await on_event(
            "thread/realtime/transcript/delta", {"role": "user", "delta": words, "turnId": turn}
        )


def developer_notes(host):
    return [text for _, role, text in host.codex.notes if role == "developer"]


def test_a_guest_turn_left_open_after_words_is_handed_to_codex(svc, caplog):
    async def run():
        host, on_event = await open_turn_host(svc)
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            await guest_turn(on_event)
            await asyncio.sleep(WAIT * 2.5)
        ((thread, text),) = host.codex.turns
        assert thread == host.thread_id and WORDS in text
        assert developer_notes(host) == [], "no undocumented appendText note (2026-11-23)"
        assert host.audio_metrics["open_turn_handoffs"] == 1
        assert "stayed open" in caplog.text and WORDS not in caplog.text, "numbers, not words"
        await host.close()

    asyncio.run(run())


def test_words_are_found_when_they_arrive_before_the_start_event(svc):
    """Probe 'history-no-bargein': the delta "Ừ" came 50 ms before userTurn/started."""

    async def run():
        host, on_event = await open_turn_host(svc)
        await on_event(
            "thread/realtime/transcript/delta", {"role": "user", "delta": "Ừ", "turnId": "user-2"}
        )
        await on_event("thread/realtime/userTurn/started", {"turnId": "u1"})
        await asyncio.sleep(WAIT * 2.5)
        ((_, text),) = host.codex.turns
        assert "Ừ" in text
        await host.close()

    asyncio.run(run())


def test_words_are_found_when_the_start_event_has_another_turn_id(svc):
    """NativePeer numbers a turn by role once a delta has arrived, so the id in userTurn/started
    can differ from the id of the transcript that follows."""

    async def run():
        host, on_event = await open_turn_host(svc)
        await on_event("thread/realtime/userTurn/started", {"turnId": "native-abc"})
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "user", "delta": WORDS, "turnId": "user-1"},
        )
        await asyncio.sleep(WAIT * 2.5)
        ((_, text),) = host.codex.turns
        assert WORDS in text
        await host.close()

    asyncio.run(run())


def test_a_guest_turn_that_closes_in_time_is_left_alone(svc, caplog):
    async def run():
        host, on_event = await open_turn_host(svc)
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            await guest_turn(on_event)
            await on_event(
                "thread/realtime/transcript/done", {"role": "user", "text": WORDS, "turnId": "u1"}
            )
            await asyncio.sleep(WAIT * 2.5)
        assert host.codex.turns == []
        assert "stayed open" not in caplog.text, "a normal turn leaves no 'stuck turn' evidence"
        await host.close()

    asyncio.run(run())


def test_a_guest_turn_the_voice_is_answering_is_left_alone(svc):
    async def run():
        host, on_event = await open_turn_host(svc)
        await guest_turn(on_event)
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        await asyncio.sleep(WAIT * 2.5)
        assert host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_the_kiosk_keeps_waiting_while_words_keep_arriving(svc):
    async def run():
        host, on_event = await open_turn_host(svc)
        await guest_turn(on_event, "Cho")
        for word in (" mình", " hai", " ly"):
            await asyncio.sleep(WAIT * 0.4)
            await on_event(
                "thread/realtime/transcript/delta",
                {"role": "user", "delta": word, "turnId": "u1"},
            )
            assert host.codex.turns == [], "a turn that is still being transcribed is not stuck"
        await asyncio.sleep(WAIT * 2.5)
        ((_, text),) = host.codex.turns
        assert "Cho mình hai ly" in text
        await host.close()

    asyncio.run(run())


def test_the_kiosk_does_not_act_while_trend_is_speaking(svc):
    async def run():
        host, on_event = await open_turn_host(svc)
        await guest_turn(on_event)
        # A guest turn interrupts existing playback. Simulate speech that
        # starts while the turn is still open, before the watchdog wakes.
        host.playing = True
        await asyncio.sleep(WAIT * 2.5)
        assert host.codex.turns == []
        host.playing = False
        await asyncio.sleep(WAIT * 2.5)
        assert len(host.codex.turns) == 1
        await host.close()

    asyncio.run(run())


def test_a_guest_turn_with_no_words_heard_is_logged_but_not_handed_over(svc, caplog):
    async def run():
        host, on_event = await open_turn_host(svc)
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            await guest_turn(on_event, words="")
            await asyncio.sleep(WAIT * 2.5)
        assert host.codex.turns == []
        assert "no words" in caplog.text
        await host.close()

    asyncio.run(run())


def test_one_guest_turn_is_handed_over_once(svc):
    async def run():
        host, on_event = await open_turn_host(svc)
        await guest_turn(on_event)
        await asyncio.sleep(WAIT * 5)
        assert len(host.codex.turns) == 1
        await host.close()

    asyncio.run(run())


def test_a_refused_codex_turn_leaves_no_note_and_no_crash(svc, caplog):
    async def run():
        host, on_event = await open_turn_host(svc, refuse=True)
        with caplog.at_level("ERROR", logger="trendcoffee.kiosk"):
            await guest_turn(on_event)
            await asyncio.sleep(WAIT * 2.5)
        assert host.codex.turns == [] and developer_notes(host) == []
        assert "open guest turn" in caplog.text
        await host.close()

    asyncio.run(run())
