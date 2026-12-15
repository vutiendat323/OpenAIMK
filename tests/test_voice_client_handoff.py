"""CLI-style voice (TREND_VOICE_HANDOFF=client): Codex answers of voice-delegated turns are said
word for word through thread/realtime/appendSpeech, as Codex CLI /voice does
(codex-rs/tui/src/chatwidget/realtime.rs, rust-v0.177.4). Plan:
docs/superpowers/plans/2026-12-14-kiosk-client-managed-voice.md, Task 3."""

import asyncio
import json
import logging
from types import SimpleNamespace

from trendcoffee.codex_voice import CodexVoice

DELEGATION = "<realtime_delegation>\n  <input>Cho mình một trà lê</input>\n</realtime_delegation>"


class FakeStdin:
    def __init__(self, on_message):
        self.on_message = on_message

    def write(self, data):
        for line in data.decode().splitlines():
            self.on_message(json.loads(line))

    async def drain(self):
        pass


class FakeAppServer:
    """Feeds notifications to CodexVoice._read and answers its requests as told."""

    def __init__(self, codex, speech="ok"):
        self.codex, self.speech = codex, speech  # "ok", "error", "never" or a delay in seconds
        self.reader = asyncio.StreamReader()
        self.sent = []
        codex.process = SimpleNamespace(
            returncode=None, stdout=self.reader, stdin=FakeStdin(self.on_message)
        )

    def feed(self, message):
        self.reader.feed_data((json.dumps(message, ensure_ascii=False) + "\n").encode())

    def on_message(self, message):
        self.sent.append(message)
        if message.get("method") != "thread/realtime/appendSpeech":
            if "id" in message and "method" in message:
                self.feed({"id": message["id"], "result": {}})
            return
        ident = message["id"]
        if self.speech == "ok":
            self.feed({"id": ident, "result": {}})
        elif self.speech == "error":
            self.feed(
                {"id": ident, "error": {"code": -1, "message": "conversation is not running"}}
            )
        elif isinstance(self.speech, (int, float)):

            async def later():
                await asyncio.sleep(self.speech)
                self.feed({"id": ident, "result": {}})

            asyncio.get_running_loop().create_task(later())

    def speeches(self):
        return [m["params"] for m in self.sent if m.get("method") == "thread/realtime/appendSpeech"]

    def tool_replies(self, ident):
        return [m for m in self.sent if m.get("id") == ident and "result" in m]


def client_codex(tmp_path, *, client=True, live=True):
    codex = CodexVoice(tmp_path)
    codex.client_handoffs = client

    async def on_tool(params):
        return {"ok": True}

    async def on_event(method, params):
        pass

    codex.callbacks["t"] = (on_tool, on_event)
    if live:
        codex._live_calls.add("t")
    return codex


def delegated(server, turn="u", request="Cho mình một trà lê", method="item/started", ident=None):
    server.feed(
        {
            "method": method,
            "params": {
                "threadId": "t",
                "turnId": turn,
                "item": {
                    "type": "userMessage",
                    "id": ident or "in-" + turn,
                    "clientId": None,
                    "content": [
                        {"type": "text", "text": DELEGATION.replace("Cho mình một trà lê", request)}
                    ],
                },
            },
        }
    )


def answer(server, text, turn="u", phase="final_answer", ident="m1"):
    server.feed(
        {
            "method": "item/completed",
            "params": {
                "threadId": "t",
                "turnId": turn,
                "completedAtMs": 0,
                "item": {"type": "agentMessage", "id": ident, "text": text, "phase": phase},
            },
        }
    )


def tool_call(server, ident=99):
    server.feed(
        {
            "id": ident,
            "method": "item/tool/call",
            "params": {"threadId": "t", "tool": "kiosk_menu", "arguments": {}},
        }
    )


def menu_call(server, turn="u", args=None):
    server.feed(
        {
            "id": 99,
            "method": "item/tool/call",
            "params": {
                "threadId": "t",
                "turnId": turn,
                "tool": "kiosk_menu",
                "arguments": args or {},
            },
        }
    )


def menu_server(tmp_path, speech="ok"):
    codex = client_codex(tmp_path)

    async def menu(params):
        return {"items": [{"id": "a", "name": "Ép Cam", "category": "nước ép"}]}

    codex.callbacks["t"] = (menu, codex.callbacks["t"][1])
    return codex, FakeAppServer(codex, speech)


def test_menu_is_spoken_before_final_once_even_with_a_slow_ack(tmp_path):
    async def run():
        codex, server = menu_server(tmp_path, 0.08)
        delegated(server, request="Bạn vào thực đơn")
        menu_call(server)
        reader = asyncio.create_task(codex._read())
        await asyncio.sleep(0.03)
        assert server.tool_replies(99)[0]["result"]["success"]
        assert [s["text"] for s in server.speeches()] == ["Thực đơn đây ạ."]
        delegated(server, request="Bạn vào thực đơn", method="item/completed")
        answer(server, "Lặp lại.")
        await asyncio.sleep(0.12)
        server.reader.feed_eof()
        await reader
        assert len(server.speeches()) == 1
        assert codex.handoff_metrics["handoff_spoken"] == 1

    asyncio.run(run())


def test_rejected_early_speech_falls_back_to_codex(tmp_path):
    async def run():
        codex, server = menu_server(tmp_path, "error")
        delegated(server, request="Cho mình xem menu")
        menu_call(server)
        reader = asyncio.create_task(codex._read())
        await asyncio.sleep(0.04)
        server.speech = "ok"
        answer(server, "Câu của Codex.")
        await asyncio.sleep(0.04)
        server.reader.feed_eof()
        await reader
        assert [s["text"] for s in server.speeches()] == ["Thực đơn đây ạ.", "Câu của Codex."]
        assert codex.handoff_metrics["handoff_spoken"] == 1

    asyncio.run(run())


def test_correction_replaces_old_pending_and_queued_answers(tmp_path):
    async def run():
        codex, server = menu_server(tmp_path)
        lock = codex._speech_locks.setdefault("t", asyncio.Lock())
        async with lock:
            delegated(server, request="Mở menu")
            menu_call(server)
            reader = asyncio.create_task(codex._read())
            await asyncio.sleep(0.03)
            answer(server, "Câu đang chờ.")
            delegated(server, turn="v", request="À không, cho xem món mới.")
            delegated(server, method="item/completed", request="Mở menu")
            answer(server, "Câu cũ đến muộn.")
            answer(server, "Món mới đây ạ.", turn="v")
            await asyncio.sleep(0.03)
        await asyncio.sleep(0.05)
        server.reader.feed_eof()
        await reader
        assert server.tool_replies(99)
        assert [s["text"] for s in server.speeches()] == ["Món mới đây ạ."]

    asyncio.run(run())


def test_backchannel_keeps_the_pending_answer_and_new_input_can_steer_the_same_turn(tmp_path):
    async def run():
        codex, server = menu_server(tmp_path)
        delegated(server, request="Mở menu")
        menu_call(server)
        reader = asyncio.create_task(codex._read())
        await asyncio.sleep(0.04)
        delegated(server, ident="correction")
        await asyncio.sleep(0.03)
        codex.guest_started("t")
        codex.guest_words("t", " Ừm.")
        answer(server, "Anh chị dùng tại quán hay mang đi ạ?")
        await asyncio.sleep(0.04)
        server.reader.feed_eof()
        await reader
        assert [s["text"] for s in server.speeches()] == [
            "Thực đơn đây ạ.",
            "Anh chị dùng tại quán hay mang đi ạ?",
        ]

    asyncio.run(run())


def test_late_tool_result_still_returns_to_codex_without_speaking(tmp_path):
    async def run():
        codex, server = menu_server(tmp_path)
        started, complete = asyncio.Event(), asyncio.Event()

        async def slow_menu(params):
            started.set()
            await complete.wait()
            return {"items": [{"id": "a"}]}

        codex.callbacks["t"] = (slow_menu, codex.callbacks["t"][1])
        delegated(server, request="Mở menu")
        menu_call(server)
        reader = asyncio.create_task(codex._read())
        await asyncio.wait_for(started.wait(), 1)
        codex.guest_started("t")
        codex.guest_words("t", "Đổi ý rồi")
        complete.set()
        await asyncio.sleep(0.04)
        server.reader.feed_eof()
        await reader
        assert server.tool_replies(99)[0]["result"]["success"]
        assert not server.speeches()

    asyncio.run(run())


def test_correction_does_not_wait_for_a_missing_ack_of_old_speech(tmp_path):
    async def run():
        codex, server = menu_server(tmp_path, "never")
        delegated(server, request="Mở menu")
        menu_call(server)
        reader = asyncio.create_task(codex._read())
        async with asyncio.timeout(1):
            while not server.speeches():
                await asyncio.sleep(0.005)
            server.speech = "ok"
            delegated(server, turn="v")
            answer(server, "Đổi sang trà lê ạ.", turn="v")
            while len(server.speeches()) < 2 or codex.pending:
                await asyncio.sleep(0.005)
        server.reader.feed_eof()
        await reader
        assert server.speeches()[-1]["text"] == "Đổi sang trà lê ạ."
        assert codex.handoff_metrics["handoff_failed"] == 0

    asyncio.run(run())


def test_new_guest_words_supersede_pending_answer_before_next_delegation(tmp_path):
    async def run():
        codex, server = menu_server(tmp_path)
        delegated(server)
        reader = asyncio.create_task(codex._read())
        await asyncio.sleep(0.03)
        codex.guest_started("t")
        codex.guest_words("t", "À không")
        answer(server, "Câu cũ.")
        codex.guest_started("t")
        delegated(server, turn="v")
        await asyncio.sleep(0.03)
        codex.guest_words("t", "Cho mình một trà lê")  # already delegated
        answer(server, "Câu mới.", turn="v")
        await asyncio.sleep(0.04)
        server.reader.feed_eof()
        await reader
        assert [s["text"] for s in server.speeches()] == ["Câu mới."]

    asyncio.run(run())


async def drive(codex, server, seconds=0.15):
    reader = asyncio.create_task(codex._read())
    await asyncio.sleep(seconds)
    server.reader.feed_eof()
    await reader
    await asyncio.gather(*list(codex.tasks), return_exceptions=True)


def test_server_mode_start_params_unchanged(tmp_path):
    codex = CodexVoice(tmp_path)
    codex.client_handoffs = False
    assert "clientManagedHandoffs" not in codex._voice_start("t")


def test_client_mode_sets_client_managed_handoffs(tmp_path):
    server_mode, client_mode = CodexVoice(tmp_path), CodexVoice(tmp_path)
    server_mode.client_handoffs, client_mode.client_handoffs = False, True
    params = client_mode._voice_start("t")
    assert params.pop("clientManagedHandoffs") is True
    assert params == server_mode._voice_start("t"), "café context and the rest unchanged"
    assert params["initialItems"], "the café context stays"


def test_the_switch_comes_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("TREND_VOICE_HANDOFF", raising=False)
    assert CodexVoice(tmp_path).client_handoffs is False
    monkeypatch.setenv("TREND_VOICE_HANDOFF", "client")
    assert CodexVoice(tmp_path).client_handoffs is True
    monkeypatch.setenv("TREND_VOICE_HANDOFF", "server")
    assert CodexVoice(tmp_path).client_handoffs is False


def test_delegated_answer_is_appended_as_speech(tmp_path):
    async def run():
        codex = client_codex(tmp_path)
        server = FakeAppServer(codex)
        delegated(server)
        answer(server, "Dạ, đã thêm Trà Lê.")
        await drive(codex, server)
        assert server.speeches() == [{"threadId": "t", "text": "Dạ, đã thêm Trà Lê."}]
        assert codex.handoff_metrics["handoff_spoken"] == 1

    asyncio.run(run())


def test_kiosk_started_turn_is_not_spoken(tmp_path):
    async def run():
        codex = client_codex(tmp_path)
        server = FakeAppServer(codex)
        answer(server, "Dạ, đơn của bạn đã thanh toán.", turn="kiosk")
        await drive(codex, server)
        assert server.speeches() == []
        assert codex.handoff_metrics["handoff_skipped"] == 1

    asyncio.run(run())


def test_server_mode_never_appends(tmp_path):
    async def run():
        codex = client_codex(tmp_path, client=False)
        server = FakeAppServer(codex)
        delegated(server)
        answer(server, "Dạ, đã thêm Trà Lê.")
        await drive(codex, server)
        assert server.speeches() == []

    asyncio.run(run())


def test_no_live_call_never_appends(tmp_path):
    async def run():
        codex = client_codex(tmp_path, live=False)
        server = FakeAppServer(codex)
        delegated(server)
        answer(server, "Dạ, đã thêm Trà Lê.")
        await drive(codex, server)
        assert server.speeches() == []

    asyncio.run(run())


def test_commentary_is_not_appended(tmp_path):
    async def run():
        codex = client_codex(tmp_path)
        server = FakeAppServer(codex)
        delegated(server)
        answer(server, "Mình xem menu nhé", phase="commentary")
        await drive(codex, server)
        assert server.speeches() == []
        assert codex.handoff_metrics["handoff_skipped"] == 1

    asyncio.run(run())


def test_answers_are_spoken_in_order(tmp_path):
    async def run():
        codex = client_codex(tmp_path)
        server = FakeAppServer(codex, speech=0.2)
        delegated(server)
        answer(server, "Câu một.", ident="m1")
        answer(server, "Câu hai.", ident="m2")
        reader = asyncio.create_task(codex._read())
        await asyncio.sleep(0.1)
        assert [s["text"] for s in server.speeches()] == ["Câu một."], "second waits for the first"
        await asyncio.sleep(0.4)
        assert [s["text"] for s in server.speeches()] == ["Câu một.", "Câu hai."]
        server.reader.feed_eof()
        await reader
        await asyncio.gather(*list(codex.tasks), return_exceptions=True)
        assert codex.handoff_metrics["handoff_spoken"] == 2

    asyncio.run(run())


def test_answer_after_call_end_is_dropped_quietly(tmp_path, caplog):
    async def run():
        codex = client_codex(tmp_path)
        server = FakeAppServer(codex, speech="error")
        delegated(server)
        answer(server, "Dạ, đã thêm Trà Lê.")
        tool_call(server)
        with caplog.at_level(logging.WARNING):
            await drive(codex, server)
        assert server.tool_replies(99), "the reader still served the tool call"
        assert codex.handoff_metrics["handoff_failed"] == 1
        lines = [r.getMessage() for r in caplog.records if "not spoken" in r.getMessage()]
        assert len(lines) == 1 and "Trà Lê" not in lines[0]

    asyncio.run(run())


def test_reader_loop_is_not_blocked(tmp_path):
    async def run():
        codex = client_codex(tmp_path)
        codex.timeout = 0.3
        server = FakeAppServer(codex, speech="never")
        delegated(server)
        answer(server, "Dạ, đã thêm Trà Lê.")
        tool_call(server)
        reader = asyncio.create_task(codex._read())
        await asyncio.sleep(0.1)
        assert server.tool_replies(99), "a pending appendSpeech never holds the reader"
        server.reader.feed_eof()
        await reader
        await asyncio.gather(*list(codex.tasks), return_exceptions=True)

    asyncio.run(run())


def test_answer_of_a_turn_running_across_a_reconnect_is_spoken(tmp_path):
    """Review 2026-12-14: a dropped call (end_call) reconnects on the same thread while the Codex
    turn keeps running; its answer must still be said on the new call."""

    async def run():
        codex = client_codex(tmp_path)
        server = FakeAppServer(codex)
        reader = asyncio.create_task(codex._read())
        delegated(server)
        await asyncio.sleep(0.05)
        await codex.end_call("t")
        assert "t" not in codex._live_calls
        codex._live_calls.add("t")  # the new call on the same thread is up
        answer(server, "Dạ, đã thêm Trà Lê.")
        await asyncio.sleep(0.1)
        server.reader.feed_eof()
        await reader
        await asyncio.gather(*list(codex.tasks), return_exceptions=True)
        assert [s["text"] for s in server.speeches()] == ["Dạ, đã thêm Trà Lê."]

    asyncio.run(run())


def test_the_speech_order_lock_outlives_a_reconnect(tmp_path):
    async def run():
        codex = client_codex(tmp_path)
        codex.process = SimpleNamespace(returncode=1)  # no app-server: no requests sent
        lock = codex._speech_locks.setdefault("t", asyncio.Lock())
        await codex.end_call("t")
        assert codex._speech_locks.get("t") is lock, "an old answer and a new one never overlap"

    asyncio.run(run())


def test_stop_voice_forgets_the_thread(tmp_path):
    async def run():
        codex = client_codex(tmp_path)
        server = FakeAppServer(codex)
        delegated(server)
        await drive(codex, server, 0.03)
        assert "t" in codex._delegations and "t" in codex._seen_inputs
        codex._speech_locks["t"] = asyncio.Lock()
        codex.process = SimpleNamespace(returncode=1)
        await codex.stop_voice("t")
        assert "t" not in codex._live_calls
        assert "t" not in codex._delegations and "t" not in codex._speech_locks
        assert "t" not in codex._seen_inputs

    asyncio.run(run())


def test_status_reports_voice_handoff(tmp_path):
    from trendcoffee.api import voice_handoff_status

    codex = client_codex(tmp_path)
    codex.handoff_metrics["handoff_spoken"] = 2
    status = voice_handoff_status(SimpleNamespace(codex=codex))
    assert status == {
        "mode": "client",
        "handoff_spoken": 2,
        "handoff_failed": 0,
        "handoff_skipped": 0,
    }
    assert voice_handoff_status(None) == {}
