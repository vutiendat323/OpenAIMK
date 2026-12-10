"""The server speaker plays a new reply from its first words, not from the late turn event.

Live 2026-11-19 15:32: a guest spoke while Trend was silent, which stops the speaker; Trend's
next reply began (its first words arrived) 1.1 s before the native voice announced the
assistant turn, which waits for the guest's transcript to finish, so the start of the reply
("Dạ, …") was not played. The rest of a reply the guest cut off can arrive under a new turn id
(15:35:28, the rest of "Dạ, em đã thêm Cà Phê Hạt Dẻ Cười vào giỏ ạ."), so it must stay
stopped.
"""

import asyncio
import base64

from test_claim_guard import voice_host
from test_speaker import native_audio

from trendcoffee.speaker import SpeakerTrack

SPEECH = b"\x10\x00" * 960
PCM_80MS = base64.b64encode(b"\x10\x00" * 1280).decode()


async def speaker_host(svc):
    host, _, events, _, on_event = await voice_host(svc)
    speaker = SpeakerTrack(lambda playing: None)
    speaker.connected = True
    host.speaker = speaker
    host.playing = False
    await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
    await on_event(
        "thread/realtime/transcript/delta", {"role": "assistant", "delta": "Dạ, em", "turnId": "a1"}
    )
    return host, speaker, events, on_event


async def plays(speaker, on_event):
    """Whether Trend's next audio reaches the speaker's queue."""
    queued = speaker.buffered_ms()
    await on_event("thread/realtime/outputAudio/delta", native_audio(SPEECH))
    return speaker.buffered_ms() > queued


def test_a_new_reply_after_a_quiet_guest_turn_plays_from_its_first_words(svc):
    async def run():
        host, speaker, _, on_event = await speaker_host(svc)
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "assistant", "text": "Dạ, em chào bạn ạ.", "turnId": "a1"},
        )
        await on_event("thread/realtime/userTurn/started", {"turnId": "u2"})
        # 2026-11-23: a guest turn into silence holds nothing; the new reply's audio comes
        # before its transcript (live 16:28: four short replies lost to the old hold).
        assert not speaker.suspended
        assert await plays(speaker, on_event), "audio before the first words is the new reply"
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "Dạ, em ghi", "turnId": "assistant-3"},
        )
        assert await plays(speaker, on_event), "the new reply plays before its turn event"
        host.speaker = None
        await host.close()

    asyncio.run(run())


def test_the_rest_of_a_cut_reply_stays_stopped_under_a_new_turn_id(svc):
    async def run():
        host, speaker, _, on_event = await speaker_host(svc)
        await on_event("thread/realtime/userTurn/started", {"turnId": "u2"})  # cuts a1
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "assistant", "text": "Dạ, em nghe", "turnId": "a1"},
        )
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "mình nói rồi ạ.", "turnId": "assistant-3"},
        )
        assert speaker.suspended, "the rest of the cut reply is not played"
        assert not await plays(speaker, on_event)
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a4"})
        assert await plays(speaker, on_event), "the next announced reply plays"
        host.speaker = None
        await host.close()

    asyncio.run(run())


def test_kept_barge_in_interrupts_speaker_immediately_before_user_turn(svc):
    async def run():
        host, speaker, events, on_event = await speaker_host(svc)
        host.playing = True
        assert await plays(speaker, on_event)
        events.clear()
        await host.fusion.callback(
            {"type": "pcm", "accepted": True, "reason": "kept_barge_in", "data": PCM_80MS}
        )
        assert speaker.suspended, "kept_barge_in interrupts the speaker immediately"
        assert speaker.buffered_ms() == 0
        assert any(
            e.get("type") == "voice_turn" and e.get("role") == "user" and e.get("hold") is True
            for e in events
        )
        assert host.audio_metrics["reply_cuts"]["count"] == 1

        # Late userTurn/started arrives after Trend's speaker already stopped.
        host.playing = False
        await on_event("thread/realtime/userTurn/started", {"turnId": "u2"})
        assert host.audio_metrics["reply_cuts"]["count"] == 1, "no double-counting reply_cuts"
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "assistant", "text": "Dạ, em nghe", "turnId": "a1"},
        )
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "phần dư cũ", "turnId": "assistant-3"},
        )
        assert speaker.suspended, "cut reply tail stays stopped under a new turn id"
        assert not await plays(speaker, on_event)

        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a4"})
        assert not speaker.suspended
        assert await plays(speaker, on_event), "next announced reply resumes cleanly"
        host.speaker = None
        await host.close()

    asyncio.run(run())


def test_kept_barge_in_into_silence_does_not_suspend_speaker(svc):
    async def run():
        host, speaker, _, on_event = await speaker_host(svc)
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "assistant", "text": "Dạ, em chào bạn ạ.", "turnId": "a1"},
        )
        host.playing = False
        assert speaker.audible_ms() == 0
        await host.fusion.callback(
            {"type": "pcm", "accepted": True, "reason": "kept_barge_in", "data": PCM_80MS}
        )
        assert not speaker.suspended
        host.speaker = None
        await host.close()

    asyncio.run(run())


def test_kept_barge_in_interrupt_drops_playback_state_immediately_without_stop_delay(svc):
    async def run():
        host, _, _, on_event = await speaker_host(svc)
        speaker = SpeakerTrack(host._speaker_playing)
        speaker.connected = True
        host.speaker = speaker
        playback_calls = []
        orig_playback = host.fusion.playback

        async def record_playback(playing):
            playback_calls.append(playing)
            await orig_playback(playing)

        host.fusion.playback = record_playback

        # Normal speaker stop still waits SPEAKER_STOP_DELAY (timer scheduled).
        host.playing = True
        host._speaker_playing(False)
        assert host._speaker_stop is not None
        assert host.playing is True

        # Barge-in interrupt cancels the pending stop timer and drops playback immediately.
        assert await plays(speaker, on_event)
        speaker.playing = True
        await host.fusion.callback(
            {"type": "pcm", "accepted": True, "reason": "kept_barge_in", "data": PCM_80MS}
        )
        assert host._speaker_stop is None
        await asyncio.sleep(0)
        assert host.playing is False
        assert False in playback_calls
        host.speaker = None
        await host.close()

    asyncio.run(run())
