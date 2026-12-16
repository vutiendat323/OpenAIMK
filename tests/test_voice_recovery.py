"""Replay the missed handoffs from the 2026-12-16 08:49 kiosk session without a merchant."""

import asyncio
import logging

from test_open_turn import guest_turn, open_turn_host
from test_voice_client_handoff import FakeAppServer, answer, client_codex, delegated

from trendcoffee.codex_voice import INSTRUCTIONS, VOICE_CONTEXT
from trendcoffee.session_notices import idle_nudge_turn, known_guest_turn, time_warning_turn


def user_item(server, text, turn="notice"):
    for state in ("started", "completed"):
        server.feed(
            {
                "method": "item/" + state,
                "params": {
                    "threadId": "t",
                    "turnId": turn,
                    "item": {
                        "type": "userMessage",
                        "id": turn,
                        "content": [{"type": "text", "text": text}],
                    },
                },
            }
        )


def test_only_registered_notices_reach_the_speaker_once(tmp_path, caplog):
    async def run():
        voice = client_codex(tmp_path)
        server = FakeAppServer(voice)
        reader = asyncio.create_task(voice._read())
        notices = [
            "Kiosk notice, not a guest message: the merchant has just verified payment",
            known_guest_turn("PrivateName", []),
            idle_nudge_turn("nothing", "", 25),
            time_warning_turn(60),
        ]
        for i, text in enumerate(notices):
            await voice.start_turn("t", text)
            user_item(server, text, str(i))
            answer(server, f"reply {i}", turn=str(i))
            answer(server, f"reply {i}", turn=str(i))
            await asyncio.sleep(0.02)
        user_item(server, notices[0], "unregistered")
        answer(server, "orphan", turn="unregistered")
        await asyncio.sleep(0.02)
        server.reader.feed_eof()
        await reader
        assert [s["text"] for s in server.speeches()] == [f"reply {i}" for i in range(4)]
        assert "source=notice" in caplog.text and "elapsed_ms=" in caplog.text
        assert "reason=duplicate" in caplog.text and "PrivateName" not in caplog.text

    caplog.set_level(logging.WARNING)
    asyncio.run(run())


def test_notice_superseded_before_echo_is_silent(tmp_path):
    async def run():
        voice = client_codex(tmp_path)
        server = FakeAppServer(voice)
        reader = asyncio.create_task(voice._read())
        notice = time_warning_turn(60)
        await voice.start_turn("t", notice)
        voice.guest_input("t", "ack")
        user_item(server, notice)
        answer(server, "stale", turn="notice")
        await asyncio.sleep(0.03)
        server.reader.feed_eof()
        await reader
        assert not server.speeches()

    asyncio.run(run())


def test_real_guest_events_recover_only_missing_requests(svc, tmp_path):
    async def run():
        host, event = await open_turn_host(svc)
        voice = client_codex(tmp_path)
        host.codex = voice
        host.thread_id = "t"
        host.open_turn_wait = 0.04
        host.open_turn_poll = 0.01
        server = FakeAppServer(voice)
        reader = asyncio.create_task(voice._read())

        async def done(turn, words):
            await event(
                "thread/realtime/transcript/done", {"role": "user", "turnId": turn, "text": words}
            )

        def starts():
            return [
                m["params"]["input"][0]["text"]
                for m in server.sent
                if m.get("method") == "turn/start"
            ]

        await done("hello", "Alo xin chào")
        await asyncio.sleep(0.08)
        await done("order", "Cho mình cà phê đen")
        delegated(server, request="Cho mình cà phê đen")
        await asyncio.sleep(0.08)
        await done("ack", "Dạ, ok")
        answer(server, "Câu cũ")
        await asyncio.sleep(0.08)
        assert not starts() and not server.speeches()

        for i, words in enumerate(
            ("Không đường, ít đá", "Mình là thành viên", "Cà phê đen ít đường mang đi")
        ):
            turn = f"missed-{i}"
            await guest_turn(event, words=words, turn=turn)
            if i != 2:
                await done(turn, words)
            # A late final for older speech must not disarm the new timer.
            await done("ack", "Dạ, ok")
            await asyncio.sleep(0.11)
            assert len(starts()) == i + 1 and words in starts()[-1]
            user_item(server, starts()[-1], turn)
            answer(server, "Đã nhận", turn=turn)
            await asyncio.sleep(0.02)
            await done(turn, words)
            await asyncio.sleep(0.08)
            assert len(starts()) == i + 1
        assert len(server.speeches()) == 3
        delegated(server, turn="late", request="Cà phê đen ít đường mang đi")
        server.feed(
            {
                "id": 777,
                "method": "item/tool/call",
                "params": {
                    "threadId": "t",
                    "turnId": "late",
                    "tool": "kiosk_checkout",
                    "arguments": {},
                },
            }
        )
        answer(server, "Lặp", turn="late")
        await asyncio.sleep(0.04)
        assert server.tool_replies(777)[0]["result"]["success"] is False
        assert len(server.speeches()) == 3
        server.reader.feed_eof()
        await reader
        voice.process = None
        host.thread_id = None
        await host.close()

    asyncio.run(run())


def test_prompts_cover_payment_with_correction_and_membership():
    assert "Thanh toán giúp mình" in INSTRUCTIONS
    assert "Mình là thành viên" in INSTRUCTIONS and "Mình là thành viên" in VOICE_CONTEXT
    assert "Không đường, ít đá" in VOICE_CONTEXT


def test_partial_request_cannot_place_or_pay_and_new_input_cancels_edits(tmp_path):
    async def run():
        voice = client_codex(tmp_path)
        server = FakeAppServer(voice)
        reader = asyncio.create_task(voice._read())
        voice.guest_input("t", "open")
        assert await voice.recover_guest("t", "open", "Cà phê đen ít đường mang đi", complete=False)
        user_item(server, server.sent[0]["params"]["input"][0]["text"], "partial")

        async def call(ident, name, args):
            server.feed(
                {
                    "id": ident,
                    "method": "item/tool/call",
                    "params": {
                        "threadId": "t",
                        "turnId": "partial",
                        "tool": name,
                        "arguments": args,
                    },
                }
            )
            await asyncio.sleep(0.015)
            return server.tool_replies(ident)[0]["result"]["success"]

        assert not await call(81, "kiosk_checkout", {})
        assert not await call(82, "kiosk_checkout", {"hold": False})
        assert not await call(83, "kiosk_payment", {"method": "vietqr"})
        assert await call(84, "kiosk_checkout", {"hold": True})
        voice.guest_input("t", "next")
        assert not await call(85, "kiosk_checkout", {"hold": True})
        assert not await voice.recover_guest("t", "open", "Cà phê đen", complete=True)
        server.reader.feed_eof()
        await reader

    asyncio.run(run())


def test_recovery_waits_for_running_turn_and_ignores_ack_or_disconnect(tmp_path):
    async def run():
        voice = client_codex(tmp_path)
        voice.guest_input("t", "u")
        voice._running_turns["t"] = "in-flight"
        assert not await voice.recover_guest("t", "u", "Mình là thành viên", complete=True)
        voice._running_turns.clear()
        assert not await voice.recover_guest("t", "u", "Dạ, ok", complete=True)
        await voice.end_call("t")
        assert not await voice.recover_guest("t", "u", "Mình là thành viên", complete=True)

    asyncio.run(run())
