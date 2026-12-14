"""The guest's request, the tools behind it, and the stops that remain: an unverified "paid"
claim and a wrong pickup card. The stop of any result with no kiosk tool behind it was removed
on 2026-11-23 (user decision). Sentences come from real kiosk transcripts of 2026-11-03/04.
"""

import asyncio

import pytest
from test_speaker import native_audio, speaker_host

from trendcoffee.claim_guard import ClaimGuard

FABRICATED = [
    "Anh chị quét QR trên màn hình để thanh toán nhé.",
    "Dạ, một Matcha Coco mang đi nhé. Đã vào giỏ rồi đó, bạn muốn thanh toán luôn không?",
    "Đơn cam tươi mang đi đã tạo xong, bạn quét QR trên màn hình để thanh toán nhé.",
    "Menu Trend đang mở trên màn hình rồi đó, bạn xem món nào ưng rồi nói mình nhé.",
    "Mình đã thêm hai latte mang đi vào đơn rồi, tổng tiền hiển thị trên màn hình.",
    "Dạ, thêm một Matcha Coco dùng tại bàn nhé. Đã có một Matcha Coco tại bàn trong giỏ rồi.",
    "Đơn đã được thanh toán.",
]


def test_a_tool_for_this_request_backs_it():
    guard = ClaimGuard()
    guard.guest("Cho mình một trà vải đào mang đi", 10.0)
    assert not guard.backed(), "nothing is backed before any tool ran"
    guard.tool(11.0)
    assert guard.backed()


def test_codex_may_start_the_tool_just_before_the_guest_transcript_arrives():
    guard = ClaimGuard()
    guard.tool(9.0)
    guard.guest("Cho mình một trà vải đào mang đi", 10.0)
    assert guard.backed()


def test_a_tool_from_an_earlier_request_does_not_back_a_new_one():
    guard = ClaimGuard()
    guard.guest("Cho mình một trà vải đào mang đi", 10.0)
    guard.tool(11.0)
    guard.guest("Có Tạo lại đơn cam tươi mang đi nhanh lên", 40.0)
    assert not guard.backed()


def test_a_short_interjection_keeps_the_current_request():
    guard = ClaimGuard()
    guard.guest("Thêm hai phô mai chanh dây, thanh toán giúp mình luôn", 10.0)
    guard.tool(12.0)
    guard.guest("Mang về", 13.0)
    guard.guest("nhé", 14.0)
    assert guard.backed()
    assert guard.request_text.startswith("Thêm hai phô mai")


class Codex:
    """Records developer notes sent to the realtime voice layer."""

    def __init__(self, base):
        self.base = base
        self.notes = []

    def __getattr__(self, name):
        return getattr(self.base, name)

    async def append_text(self, thread, role, text):
        self.notes.append((thread, role, text))


async def voice_host(svc):
    events = []

    async def send(event):
        events.append(event)

    host, speakers = speaker_host(svc)
    host.codex = Codex(host.codex)
    await host.attach(svc.new_session(), send)
    await host.command({"type": "speaker_offer", "sdp": "offer"})
    await host.begin(manual=True)
    on_tool, on_event = host.codex.callbacks[host.thread_id]
    return host, speakers[0], events, on_tool, on_event


def test_codex_voice_sends_the_note_as_realtime_developer_text(tmp_path):
    from trendcoffee.codex_voice import CodexVoice

    async def run():
        voice = CodexVoice(tmp_path)
        sent = []

        async def request(method, params, *, timeout=None):
            sent.append((method, params, timeout))
            return {}

        voice.request = request
        await voice.append_text("thread-1", "developer", "note")
        assert sent == [
            (
                "thread/realtime/appendText",
                {"threadId": "thread-1", "role": "developer", "text": "note"},
                5,
            )
        ]

    asyncio.run(run())


def test_paid_is_verified_only_by_a_tool_result_that_says_paid():
    from trendcoffee.claim_guard import says_paid

    assert says_paid({"payment_status": "paid"})
    assert says_paid({"status": "paid", "order_id": "o1"})
    assert says_paid({"payment": {"status": "paid"}})
    assert not says_paid({"payment_status": "unverified", "payment": {"status": "pending"}})
    assert not says_paid({"qr_available": True})
    assert not says_paid(None)


def test_an_unbacked_result_is_no_longer_stopped(svc):
    """User decision 2026-11-23: the stop of a result with no kiosk tool behind it is removed
    (29 stops since 2026-11-04, none after 11-16; of 8 classified, 3 right and 5 wrong)."""

    async def run():
        host, speaker, events, _, on_event = await delegating_host(svc)
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Cho mình một Matcha Coco mang đi", "turnId": "u1"},
        )
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        speaker.calls.clear()
        events.clear()
        for method, params in (
            ("thread/realtime/transcript/delta", {"delta": FABRICATED[1]}),
            ("thread/realtime/transcript/done", {"text": FABRICATED[1]}),
        ):
            await on_event(method, {"role": "assistant", "turnId": "a1", **params})
        await asyncio.sleep(0.02)
        assert "interrupt" not in speaker.calls
        assert not any(e.get("type") == "voice_turn" and e.get("role") == "user" for e in events)
        assert host.codex.notes == [] and host.codex.turns == []
        assert "unbacked_claims" not in host.audio_metrics
        await host.close()

    asyncio.run(run())


def test_the_guard_no_longer_judges_reply_wording():
    for name in ("reply", "qr_ready", "qr_paid"):
        assert not hasattr(ClaimGuard, name), name


def test_the_kiosk_stops_a_paid_claim_that_no_tool_verified(svc):
    """Seen in a real-model run 2026-11-04: QR shown, order pending, Trend said it was paid."""

    async def run():
        host, speaker, events, on_tool, on_event = await voice_host(svc)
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
            {"role": "assistant", "delta": "Đơn đã được thanh toán.", "turnId": "a1"},
        )
        assert speaker.calls == ["interrupt"], "a tool ran, but none verified payment"
        assert host.audio_metrics["unbacked_claims"] == 1
        await asyncio.sleep(0.01)
        (_, role, note), *_ = host.codex.notes
        assert role == "developer" and "not verified as paid" in note
        await host.close()

    asyncio.run(run())


def test_a_paid_claim_after_a_verified_paid_result_plays(svc):
    async def run():
        host, speaker, _, on_tool, on_event = await voice_host(svc)
        original = host._tool

        async def tool(name, args):
            if name == "kiosk_payment":
                return {"payment_status": "paid", "payment": {"status": "paid"}}
            return await original(name, args)

        host._tool = tool
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Đơn của tôi đã thanh toán chưa", "turnId": "u1"},
        )
        await on_tool({"tool": "kiosk_payment", "arguments": {}, "callId": "p1"})
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        speaker.calls.clear()
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "Đơn đã được thanh toán.", "turnId": "a1"},
        )
        assert "interrupt" not in speaker.calls
        await host.close()

    asyncio.run(run())


class Delegating(Codex):
    """A Codex that can run a turn for the host; records turns and can refuse them."""

    def __init__(self, base, refuse=False):
        super().__init__(base)
        self.turns, self.refuse = [], refuse
        self.running = {}  # thread -> Codex turn id, as CodexVoice tracks from turn events

    def running_turn(self, thread):
        return self.running.get(thread)

    async def start_turn(self, thread, text):
        if self.refuse:
            raise RuntimeError("codex_request_rejected")
        self.turns.append((thread, text))


async def delegating_host(svc, refuse=False):
    host, speaker, events, on_tool, on_event = await voice_host(svc)
    host.codex = Delegating(host.codex.base, refuse=refuse)
    return host, speaker, events, on_tool, on_event


PAID_CLAIM = "Đơn đã được thanh toán."


async def claim(on_event, request, reply, turn):
    await on_event(
        "thread/realtime/transcript/done", {"role": "user", "text": request, "turnId": f"u{turn}"}
    )
    await on_event("thread/realtime/assistantTurn/started", {"turnId": f"a{turn}"})
    await on_event(
        "thread/realtime/transcript/delta",
        {"role": "assistant", "delta": reply, "turnId": f"a{turn}"},
    )
    await asyncio.sleep(0.02)


def test_the_recent_conversation_is_given_to_the_turn(svc):
    async def run():
        host, _, _, _, on_event = await delegating_host(svc)
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Cho mình một cà phê sữa nhé bạn", "turnId": "u0"},
        )
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "assistant", "text": "Bạn muốn mang đi hay uống tại bàn?", "turnId": "a0"},
        )
        await claim(on_event, "Mang đi nha bạn", PAID_CLAIM, 1)
        ((_, text),) = host.codex.turns
        assert "cà phê sữa" in text and "mang đi hay uống tại bàn" in text and "Mang đi nha" in text
        await host.close()

    asyncio.run(run())


def test_one_request_is_recovered_once(svc):
    async def run():
        host, _, _, _, on_event = await delegating_host(svc)
        await claim(on_event, "Cho mình một latte mang đi nhé bạn", PAID_CLAIM, 1)
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "Dạ, đơn đã được thanh toán rồi ạ.", "turnId": "a2"},
        )
        await asyncio.sleep(0.02)
        assert len(host.codex.turns) == 1, "no second turn for the same request"
        await host.close()

    asyncio.run(run())


def test_a_refused_turn_falls_back_to_asking_the_voice_to_delegate(svc):
    async def run():
        host, _, _, _, on_event = await delegating_host(svc, refuse=True)
        await claim(on_event, "Cho mình một latte mang đi nhé bạn", PAID_CLAIM, 1)
        ((_, role, note),) = host.codex.notes
        assert "not verified as paid" in note and "do not delegate" not in note.lower()
        await host.close()

    asyncio.run(run())


def test_an_unverified_paid_claim_runs_a_real_payment_check(svc):
    async def run():
        host, _, _, on_tool, on_event = await delegating_host(svc)
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Đơn của tôi đã thanh toán chưa bạn", "turnId": "u1"},
        )
        await on_tool({"tool": "kiosk_cart", "arguments": {"action": "view"}, "callId": "c1"})
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": "Đơn đã được thanh toán.", "turnId": "a1"},
        )
        await asyncio.sleep(0.02)
        ((_, text),) = host.codex.turns
        assert "kiosk_payment" in text and "đã thanh toán chưa" in text
        await host.close()

    asyncio.run(run())


def test_codex_voice_starts_a_turn_with_the_text(tmp_path):
    from types import SimpleNamespace

    from trendcoffee.codex_voice import CodexVoice

    async def run():
        codex = CodexVoice(tmp_path)
        codex.process = SimpleNamespace(returncode=None)
        sent = []

        async def request(method, params, *, timeout=None):
            sent.append((method, params))
            return {}

        codex.request = request
        await codex.start_turn("thread-1", "do it")
        assert sent == [
            ("turn/start", {"threadId": "thread-1", "input": [{"type": "text", "text": "do it"}]})
        ]

    asyncio.run(run())


@pytest.mark.parametrize(
    "sentence",
    [
        "Đơn đã được thanh toán.",
        "Tuyệt quá, bạn đã thanh toán thành công rồi nhé!",
        "Thanh toán xong rồi, Cà phê sữa của bạn sắp có ngay.",
        "Trend đã nhận được thanh toán, cảm ơn bạn nhiều!",
        "Đơn của bạn đã thanh toán rồi đó.",
    ],
)
def test_a_freely_worded_paid_result_is_still_recognised(sentence):
    """The paid reply is not a fixed sentence (2026-11-05), so the guard reads its meaning."""
    from trendcoffee.claim_guard import PAID

    assert PAID.search(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Anh chị quét QR trên màn hình để thanh toán nhé.",
        "Bạn muốn thanh toán luôn không?",
        "QR vẫn đang chờ thanh toán nhé.",
    ],
)
def test_payment_wording_that_claims_nothing_is_not_a_paid_result(sentence):
    from trendcoffee.claim_guard import PAID

    assert not PAID.search(sentence)


# 2026-11-05: "Bạn quét Q.." was cut although the QR was real. A guest remark of three or
# more words while Codex was still working moved the request past the tool, so the guard
# treated the real result as made up.


def test_a_guest_turn_that_cuts_trend_off_is_logged_and_counted(svc, caplog):
    """ "Dạ, k..." cut: a guest turn (or Trend's own echo) interrupted the reply. Numbers only."""

    async def run():
        host, speaker, _, _, on_event = await voice_host(svc)
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        speaker.queued_ms = 480  # most of the reply is still waiting to play
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            await on_event("thread/realtime/userTurn/started", {"turnId": "u2"})
        assert "interrupt" in speaker.calls
        assert host.audio_metrics["reply_cuts"] == {"count": 1, "dropped_ms": 480, "unmeasured": 0}
        assert "cut Trend off" in caplog.text and "480 ms" in caplog.text
        speaker.queued_ms = 0  # nothing left of a reply: not a cut
        await on_event("thread/realtime/userTurn/started", {"turnId": "u3"})
        assert host.audio_metrics["reply_cuts"]["count"] == 1
        await host.close()

    asyncio.run(run())


def test_native_comfort_noise_in_the_speaker_queue_is_not_a_cut(svc, caplog):
    """The queue holds ~500 ms of silent frames while Trend says nothing: a guest turn then drops
    no speech and must not be logged or counted as cutting Trend off (2026-11-12)."""
    from trendcoffee.speaker import FRAME_BYTES, SpeakerTrack

    quiet = (10).to_bytes(2, "little", signed=True) * (FRAME_BYTES // 2)

    async def run():
        host, _, _, _, on_event = await voice_host(svc)
        speaker = SpeakerTrack(lambda playing: None)
        speaker.connected = True
        host.speaker = speaker
        host.playing = False
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        speaker.push(quiet * 25)  # 500 ms of native idle frames, no words
        assert speaker.buffered_ms() == 500
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            await on_event("thread/realtime/userTurn/started", {"turnId": "u2"})
        assert "reply_cuts" not in host.audio_metrics
        assert "cut Trend off" not in caplog.text
        await host.close()

    asyncio.run(run())


def test_a_cut_while_the_browser_plays_trend_is_counted_without_a_duration(svc, caplog):
    """Avatar 3D plays in the browser (no server speaker): a cut is still logged."""

    async def run():
        host, _, _, _, on_event = await voice_host(svc)
        host.speaker = None  # Avatar 3D: the browser player reports playback instead
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        host.playing = True
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            await on_event("thread/realtime/userTurn/started", {"turnId": "u2"})
        assert host.audio_metrics["reply_cuts"] == {"count": 1, "dropped_ms": 0, "unmeasured": 1}
        assert "cut Trend off" in caplog.text and "an unmeasured part" in caplog.text
        host.playing = False  # Trend silent: a guest turn is not a cut
        await on_event("thread/realtime/userTurn/started", {"turnId": "u3"})
        assert host.audio_metrics["reply_cuts"]["count"] == 1
        await host.close()

    asyncio.run(run())


def test_reply_audio_the_stopped_speaker_drops_is_logged_once(svc, caplog):
    """A reply lost with no logged cut (2026-11-05): audio after a guest turn, before the
    next assistant turn, is never played; the kiosk now says so."""
    from trendcoffee.speaker import SpeakerTrack

    async def run():
        host, _, _, _, on_event = await voice_host(svc)
        speaker = SpeakerTrack(lambda playing: None)
        speaker.connected = True
        host.speaker = speaker
        # The guest cuts Trend off (audible speech queued): only then is the speaker held
        # (2026-11-23; a guest turn into silence only drops the queue, tests/test_speaker_hold.py).
        await on_event("thread/realtime/outputAudio/delta", native_audio(b"\x00\x10" * 960))
        await on_event("thread/realtime/userTurn/started", {"turnId": "u1"})
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            for _ in range(3):
                await on_event("thread/realtime/outputAudio/delta", native_audio(b"\x10\x00" * 960))
        assert speaker.metrics["ignored_suspended_ms"] > 0
        assert caplog.text.count("while the speaker was stopped") == 1
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a2"})
        ignored = speaker.metrics["ignored_suspended_ms"]
        await on_event("thread/realtime/outputAudio/delta", native_audio(b"\x10\x00" * 960))
        assert speaker.metrics["ignored_suspended_ms"] == ignored, "a new reply plays"
        host.speaker = None
        await host.close()

    asyncio.run(run())


def test_a_reply_naming_another_pickup_card_is_spotted():
    """2026-11-06 anti-goal: Trend must never name a card that is not the order's own."""
    from trendcoffee.claim_guard import wrong_card

    reply = "Anh chị quét QR trên màn hình để thanh toán nhé, thẻ của anh chị là số 7."
    assert wrong_card(reply, 4)
    assert not wrong_card(reply, 7)
    assert not wrong_card("Anh chị quét QR trên màn hình để thanh toán nhé.", 4)
    assert wrong_card(reply, None), "no carded order: no card may be named"
    assert wrong_card("Thẻ số 12 của bạn nhé", 2)
    assert wrong_card("thẻ rung của bạn là số 7", 4), "the old wording is still spotted"
    assert not wrong_card("Mình có số thẻ ngân hàng", 4)


def test_the_kiosk_stops_a_reply_with_the_wrong_pickup_card(svc):
    """The correction goes through a Codex turn (`turn/start`), not a note to the voice
    (user decision 2026-11-23: documented app-server methods only)."""

    async def run():
        host, speaker, _, on_tool, on_event = await delegating_host(svc)
        host.submitted = {"1": {"id": "o1", "vibrating_card": 4}}
        original = host._tool

        async def tool(name, args):
            if name == "kiosk_payment":
                return {"qr_available": True, "payment": {"status": "pending"}}
            return await original(name, args)

        host._tool = tool
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "user", "text": "Cho mình thanh toán đơn này nhé", "turnId": "u1"},
        )
        await on_tool({"tool": "kiosk_payment", "arguments": {}, "callId": "p1"})
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        speaker.calls.clear()
        right = "Anh chị quét QR trên màn hình để thanh toán nhé, thẻ của anh chị là số 4."
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": right, "turnId": "a1"},
        )
        assert "interrupt" not in speaker.calls
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a2"})
        speaker.calls.clear()
        await on_event(
            "thread/realtime/transcript/delta",
            {"role": "assistant", "delta": right.replace("số 4", "số 7"), "turnId": "a2"},
        )
        assert speaker.calls == ["interrupt"]
        assert host.audio_metrics["wrong_card_claims"] == 1
        await asyncio.sleep(0.05)
        assert host.codex.notes == []
        ((thread, text),) = host.codex.turns
        assert thread == host.thread_id
        assert "số 4" in text and "Kiosk notice" in text
        await host.close()

    asyncio.run(run())


def test_the_wrong_card_turn_names_the_right_card_or_none():
    from trendcoffee.claim_guard import wrong_card_turn

    assert "số 4" in wrong_card_turn(4) and "never name another card" in wrong_card_turn(4)
    text = wrong_card_turn(None)
    assert "no pickup card" in text and "số" not in text


# A (2026-11-06): Trend promised ("mình ghi liền cho bạn") and never handed the order to Codex
# (16:07, 20:38, 20:44); the guest waited until repeating. The kiosk now runs it itself.
REQUEST = "Cho mình một cà phê đen mang đi nha"
PROMISE = "Dạ, một cà phê đen mang đi nè, mình ghi liền cho bạn."


def test_promise_wording_is_recognised():
    from trendcoffee.claim_guard import promises

    for text in (
        "Dạ, cà phê đen mang đi, mình làm ngay cho bạn",
        "Dạ, một cà phê sữa mang đi nữa nha, mình gửi ngay cho bạn.",
        PROMISE,
        "Dạ, để mình lên đơn ngay cho bạn nhé.",
        "Dạ, mình đang chờ hệ thống trả kết quả, bạn đợi mình một chút nha.",
    ):
        assert promises(text), text
    for text in (
        "Bạn muốn uống gì hôm nay?",
        "Dạ, cảm ơn bạn, chúc bạn một ngày thật dễ thương nha.",
        "Anh chị quét QR trên màn hình để thanh toán nhé.",
    ):
        assert not promises(text), text


def test_promise_wording_from_the_2026_11_12_logs_is_recognised():
    """263 of 779 Trend replies that day acknowledged an action in words the pattern missed
    ("có ngay", "để em thêm ngay", "mình thêm món đó liền", "mình ghi nhận liền", …). The
    kiosk can only take over a request it recognises as promised; OpenAI's live-prompting
    guide: a spoken promise does not confirm backend work started."""
    from trendcoffee.claim_guard import promises

    for text in (
        "Dạ, có ngay ạ.",
        "Dạ, có ngay!",
        "Dạ, để mình thêm ngay cho bạn nha.",
        "Dạ, để em thêm cà phê sữa cho bạn ngay ạ.",
        "ok bạn, em thêm cà phê đen ít đường nhiều đá ngay ạ.",
        "Dạ, mình thêm món đó liền cho bạn.",
        "Dạ, mình ghi nhận liền.",
        "Dạ, mình ghi nhận mang đi nha.",
        "Dạ, vậy mình chốt món đó luôn nhé. Mình đang gửi yêu cầu đặt món đây.",
        "Dạ, mình sẽ chuyển nguyên mô tả của bạn để họ kiểm tra đúng món “cam tươi” nhé.",
        "mình xem lại liền cho bạn nha.",
        "Dạ, để em chuẩn bị cho bạn nhé.",
        # a promise followed by a question is still a promise
        "Dạ, để mình thêm Matcha Latte liền nhé. Được nè, Matcha Latte thì có rồi. Bạn dùng tại "
        "quán hay mang đi vậy?",
        "Dạ, mình kiểm tra và thêm ngay cho bạn. À, bạn muốn ghi chú gì cho ly cà phê đen vậy ạ?",
    ):
        assert promises(text), text
    for text in (
        "Dạ, chào bạn! Trend đang nghe bạn đây.",
        "Bạn muốn hai món gì ạ? Cho mình tên món hoặc loại đồ uống nhé.",
        # a question that only states a purpose
        "Bạn muốn dùng tại quán hay mang đi để mình hoàn tất đơn nha?",
        # asking whether to act is not acting (only the question rule rejects this one)
        "Để mình thêm Matcha Latte cho bạn nhé?",
        # an invitation, not an action started
        "Dạ, menu Trend đã hiện trên màn hình rồi đó. Bạn xem thoải mái nha, muốn món nào cứ "
        "nói mình thêm giúp liền.",
        # a conditional promise inside a clarification
        "Mình thấy có Affogato, kem cà phê, chưa chắc đúng món bạn muốn. Bạn xác nhận giúp mình "
        "đúng món này không? Việc ít đá mình sẽ ghi chú khi đặt nhé.",
        # comparing words is not a kiosk action
        "Đã, để mình đối chiếu hai từ đó cho chuẩn nè. Bạn đang nói chữ “Bắc” bị nhận thành "
        "“kem” đúng không?",
        # past tense: a result (ClaimGuard's job), not a promise
        "Mình đã xóa cà phê sữa và ghi chú 'không đường, ít đá' cho cà phê đen rồi nha.",
        "Mình đã chuyển yêu cầu kèm ghi chú “kem tươi” rồi, nhưng quán chưa phản hồi.",
        "Dạ, mình sẵn sàng nghe đây, cần gì cứ gọi nha.",
        "Anh chị quét QR trên màn hình để thanh toán nhé, thẻ của anh chị là số 12.",
    ):
        assert not promises(text), text


def test_promise_wording_from_the_2026_11_12_13_logs_that_the_list_still_missed():
    """2026-11-13 10:54: the guest asked for "món phô mai", Trend said it would ask, no Codex turn
    followed and the guest waited 66 s and left. The same gap on 2026-11-12 (12:07, 13:26, 15:03)."""
    from trendcoffee.claim_guard import promises

    for text in (
        "Dạ, để em hỏi lại thông tin giúp mình ạ.",
        "Dạ, mình bổ sung yêu cầu ngay đây ạ.",
        "Dạ, mình chọn matcha latte liền đây. Dạ, Matcha latte có trong menu.",
        "Dạ, bạn đợi mình một chút nhé.",
    ):
        assert promises(text), text
    for text in (
        # asking the guest, not acting
        "Cho em hỏi lại, bạn muốn size nào ạ?",
        "Bạn muốn mình chọn món nào ạ?",
        "Bạn cứ chọn thoải mái nha, cần gì cứ hỏi em.",
        # past tense: a result, not a promise
        "Dạ, em đã bổ sung ghi chú ít đá rồi ạ.",
    ):
        assert not promises(text), text


def test_promise_wording_from_the_2026_11_14_logs_that_the_list_still_missed():
    """2026-11-14 21:24: "Mình xem món bán chạy của quán đi" got "Dạ, em hỏi lại món bán chạy của
    quán giúp mình ạ." with no Codex turn and no takeover; nothing reached the screen. Earlier the
    same day: "em tiếp nhận ạ", "em cập nhật lại ạ". "Cho em hỏi lại" still asks the guest."""
    from trendcoffee.claim_guard import promises

    for text in (
        "Dạ, em hỏi lại món bán chạy của quán giúp mình ạ.",
        "Dạ, em tiếp nhận ạ.",
        "Dạ, em cập nhật lại ạ.",
        "Dạ, em tìm giúp mình ạ.",
        "Dạ, em hỏi giúp mình ngay ạ.",
    ):
        assert promises(text), text
    for text in (
        "Cho em hỏi lại tên món ạ.",
        "Dạ, em tìm thấy hai món matcha ạ.",
        "Dạ, em đã cập nhật lại ghi chú rồi ạ.",
    ):
        assert not promises(text), text


async def promise_host(svc):
    host, speaker, events, on_tool, on_event = await delegating_host(svc)
    host.promise_wait = 0.05
    await on_event(
        "thread/realtime/transcript/done", {"role": "user", "text": REQUEST, "turnId": "u1"}
    )
    await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
    return host, on_event


async def promise(on_event, turn="a1"):
    await on_event(
        "thread/realtime/transcript/done", {"role": "assistant", "text": PROMISE, "turnId": turn}
    )


def test_a_promise_with_no_codex_turn_makes_the_kiosk_run_the_request(svc, caplog):
    async def run():
        host, on_event = await promise_host(svc)
        with caplog.at_level("WARNING", logger="trendcoffee.kiosk"):
            await promise(on_event)
            await asyncio.sleep(0.2)
        ((thread, text),) = host.codex.turns
        assert thread == host.thread_id and REQUEST in text
        assert host.audio_metrics["undelegated_promises"] == 1
        assert "promised" in caplog.text
        assert host.codex.notes == [], "no undocumented appendText note after the kiosk's turn"
        await host.close()

    asyncio.run(run())


def test_a_plain_acknowledgement_with_no_codex_turn_makes_the_kiosk_run_the_request(svc):
    """Live 13:19, 13:26, 13:28: "Cho mình xem thực đơn" -> "Dạ, có ngay ạ." and nothing ran."""

    async def run():
        host, on_event = await promise_host(svc)
        await on_event(
            "thread/realtime/transcript/done",
            {"role": "assistant", "text": "Dạ, có ngay ạ.", "turnId": "a1"},
        )
        await asyncio.sleep(0.2)
        ((thread, text),) = host.codex.turns
        assert thread == host.thread_id and REQUEST in text
        await host.close()

    asyncio.run(run())


def test_a_promise_followed_by_a_codex_turn_is_left_alone(svc):
    async def run():
        host, on_event = await promise_host(svc)
        await promise(on_event)
        await on_event("turn/started", {"threadId": host.thread_id, "turn": {"id": "t1"}})
        await asyncio.sleep(0.2)
        assert host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_a_codex_turn_just_before_the_guest_transcript_counts(svc):
    """Codex often starts before the guest's transcript arrives (20:38:20 vs 20:38:21)."""

    async def run():
        host, _, _, _, on_event = await delegating_host(svc)
        host.promise_wait = 0.05
        await on_event("turn/started", {"threadId": host.thread_id, "turn": {"id": "t1"}})
        await on_event(
            "thread/realtime/transcript/done", {"role": "user", "text": REQUEST, "turnId": "u1"}
        )
        await on_event("thread/realtime/assistantTurn/started", {"turnId": "a1"})
        await promise(on_event)
        await asyncio.sleep(0.2)
        assert host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_one_takeover_per_request(svc):
    async def run():
        host, on_event = await promise_host(svc)
        await promise(on_event, "a1")
        await asyncio.sleep(0.2)
        await promise(on_event, "a2")
        await asyncio.sleep(0.2)
        assert len(host.codex.turns) == 1
        await host.close()

    asyncio.run(run())


# Option C (user, 2026-11-24): a 1-2 word answer ("Có" to pay) is lost when the voice promises
# without delegating (8 since 11-14; no Codex setting helps: output/short-answer-delegation-
# 2026-11-23). The kiosk hands it to Codex with Codex's own turn/start, judged by Codex's own turn
# events; while a Codex turn runs, the answer is left to it (a turn/start then joins that turn,
# output/inject-steer-probe-2026-11-23).
def test_every_guest_turn_is_recorded_even_a_short_one():
    guard = ClaimGuard()
    guard.guest("Thêm hai phô mai chanh dây, thanh toán giúp mình luôn", 10.0)
    guard.guest("Có", 14.0)
    assert (guard.said_text, guard.said_at) == ("Có", 14.0)
    assert guard.request_text.startswith("Thêm hai phô mai"), "the request is unchanged"


async def short_answer_host(svc, *, running_at_answer=False, running_at_check=False):
    """The guest ordered (delegated, a tool ran), Trend asked, the guest answered "Có", Trend
    promised. Times come from a fake clock so the earlier Codex turn is 10 s before the answer."""
    host, _, _, on_tool, on_event = await delegating_host(svc)
    host.promise_wait = 0.05
    now = [100.0]
    host.clock = lambda: now[0]
    await on_event("turn/started", {"threadId": host.thread_id, "turn": {"id": "t1"}})
    await on_event(
        "thread/realtime/transcript/done", {"role": "user", "text": REQUEST, "turnId": "u1"}
    )
    await on_tool({"tool": "kiosk_cart", "arguments": {"action": "view"}, "callId": "c1"})
    question = "Dạ, một cà phê đen mang đi. Bạn thanh toán luôn không ạ?"
    await on_event(
        "thread/realtime/transcript/done", {"role": "assistant", "text": question, "turnId": "a1"}
    )
    now[0] = 110.0
    host.codex.running = {host.thread_id: "t1"} if running_at_answer else {}
    await on_event(
        "thread/realtime/transcript/done", {"role": "user", "text": "Có", "turnId": "u2"}
    )
    host.codex.running = {host.thread_id: "t1"} if running_at_check else {}
    await on_event(
        "thread/realtime/transcript/done",
        {"role": "assistant", "text": "Dạ, em xử lý ngay ạ.", "turnId": "a2"},
    )
    await asyncio.sleep(0.2)
    return host


def test_a_short_answer_with_a_promise_and_no_codex_turn_goes_to_codex(svc):
    async def run():
        host = await short_answer_host(svc)
        ((thread, text),) = host.codex.turns
        assert thread == host.thread_id
        assert 'just said (Vietnamese): "Có"' in text
        assert "thanh toán luôn không" in text, "Trend's question is in the recent lines"
        assert host.audio_metrics["undelegated_promises"] == 1
        await host.close()

    asyncio.run(run())


def test_a_short_answer_while_a_codex_turn_runs_is_left_to_that_turn(svc):
    async def run():
        host = await short_answer_host(svc, running_at_answer=True, running_at_check=True)
        assert host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_a_short_answer_given_while_codex_ran_is_not_repeated_after_the_turn_ends(svc):
    """A voice delegation during a running turn joins it, so no turn/started follows."""

    async def run():
        host = await short_answer_host(svc, running_at_answer=True)
        assert host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_a_short_answer_followed_by_a_codex_turn_is_left_alone(svc):
    async def run():
        host, _, _, _, on_event = await delegating_host(svc)
        host.promise_wait = 0.05
        await on_event(
            "thread/realtime/transcript/done", {"role": "user", "text": "Có", "turnId": "u1"}
        )
        await promise(on_event)
        await on_event("turn/started", {"threadId": host.thread_id, "turn": {"id": "t2"}})
        await asyncio.sleep(0.2)
        assert host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_codex_voice_reports_the_running_turn_of_a_thread(tmp_path):
    from trendcoffee.codex_voice import CodexVoice

    voice = CodexVoice(tmp_path)
    assert voice.running_turn("thread-1") is None
    voice._running_turns["thread-1"] = "turn-1"
    assert voice.running_turn("thread-1") == "turn-1"


def test_codex_turn_starts_reach_the_kiosk():
    from trendcoffee.codex_voice import FORWARDED_EVENTS

    assert "turn/started" in FORWARDED_EVENTS


# User decision 2026-11-23 (option (a)): after the kiosk starts its own Codex turn it sends the
# voice no note; documented app-server methods only. thread/inject_items cannot reach the voice
# (output/inject-steer-probe-2026-11-23); without the note the voice invented no result and did
# not delegate again in 26 synthetic runs (output/note-removal-eval-2026-11-23).
def test_the_promise_takeover_sends_the_voice_no_note(svc):
    async def run():
        host, on_event = await promise_host(svc)
        await promise(on_event)
        await asyncio.sleep(0.2)
        assert len(host.codex.turns) == 1
        assert host.codex.notes == []
        await host.close()

    asyncio.run(run())


# Kept for the unverified "paid" claim: without the note the voice said "đã thanh toán" again in
# 8/8 synthetic runs and relayed Codex's "chưa thanh toán" in 3/8 (5/8 ended with the pickup
# reminder); with it 8/8 relayed (output/note-removal-eval-2026-11-23, paid rerun).
def test_the_paid_claim_takeover_tells_trend_to_keep_delegating_new_requests(svc):
    async def run():
        host, _, _, _, on_event = await delegating_host(svc)
        await claim(on_event, REQUEST, PAID_CLAIM, 1)
        await asyncio.sleep(0.05)
        assert len(host.codex.turns) == 1
        notes = [note for _, role, note in host.codex.notes if role == "developer"]
        assert any(REQUEST in note and "every new guest request" in note for note in notes)
        await host.close()

    asyncio.run(run())


def test_the_open_turn_note_text_is_gone():
    import trendcoffee.session_notices as session_notices

    assert not hasattr(session_notices, "open_turn_note")


def test_takeover_note_is_private_scoped_and_gives_a_short_wait_phrase():
    from trendcoffee.claim_guard import takeover_note

    note = takeover_note(REQUEST)
    assert f'"{REQUEST}"' in note, "the note names the one request it is about"
    assert "every new guest request" in note and "as usual" in note
    assert "never mention this check" in note
    assert "Dạ, anh chị chờ em một chút nhé." in note
