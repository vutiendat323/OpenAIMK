"""Face-ID in the kiosk (2026-11-25): recognise the guest at session open from Visual's
embedding of the owner track, greet a known guest by name with a Codex turn, never delay the
session, never on the device camera; consent, enrolment and forget after an order."""

import asyncio
import json
import math

import pytest
from test_claim_guard import Codex, Delegating
from test_kiosk_runtime import FakeCodex
from test_speaker import speaker_host

from trendcoffee.face_id import FaceProfiles
from trendcoffee.kiosk import InteractionHost
from trendcoffee.session_notices import known_guest_turn


def _unit(*v):
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v]


MINH = _unit(1, 0, 0)


@pytest.fixture
def profiles(svc, tmp_path):
    return FaceProfiles(svc.store, tmp_path / "face-id.key", threshold=0.6, margin=0.05)


async def face_host(svc, profiles, embedding=MINH, *, track=5, camera="local", delay=0.0):
    """A voice session opened like voice_host, with Face-ID on and Visual answering."""
    events = []

    async def send(event):
        events.append(event)

    host, _ = speaker_host(svc)
    host.codex = Delegating(Codex(host.codex).base)
    host.face_profiles = profiles
    asked = []

    async def face_embedding(track_id, timeout=0.3):
        asked.append(track_id)
        await asyncio.sleep(delay)
        return embedding

    host._face_embedding = face_embedding
    await host.attach(svc.new_session(), send, camera_source=camera)
    host.policy.track_id = track
    await host.command({"type": "speaker_offer", "sdp": "offer"})
    await host.begin(manual=True)
    await asyncio.sleep(0.05)
    return host, events, asked


def test_a_known_guest_gets_one_named_turn_after_the_greeting(svc, profiles):
    pid = profiles.enroll("Minh", MINH, None)

    async def run():
        host, events, asked = await face_host(svc, profiles)
        ((thread, text),) = host.codex.turns
        assert thread == host.thread_id and "Minh" in text
        assert asked == [5]
        assert {"type": "face_id_known", "name": "Minh"}.items() <= next(
            e for e in events if e.get("type") == "face_id_known"
        ).items()
        assert host.face_guest["profile_id"] == pid
        await host.close()

    asyncio.run(run())


def test_the_turn_names_the_usual_items():
    text = known_guest_turn("Minh", ["Latte", "Trà đào"])
    assert "Minh" in text and "Latte" in text and "Trà đào" in text
    assert "not a guest message" in text
    assert "Latte" not in known_guest_turn("Minh", [])


def test_an_unknown_face_starts_no_turn(svc, profiles):
    profiles.enroll("Minh", MINH, None)

    async def run():
        host, events, _ = await face_host(svc, profiles, embedding=_unit(0, 1, 0))
        assert host.codex.turns == []
        assert host.face_guest is None and host.face_open_embedding == _unit(0, 1, 0)
        assert not any(e.get("type") == "face_id_known" for e in events)
        await host.close()

    asyncio.run(run())


def test_no_visual_answer_opens_the_session_without_a_name(svc, profiles):
    profiles.enroll("Minh", MINH, None)

    async def run():
        host, _, _ = await face_host(svc, profiles, embedding=None)
        assert host.active and host.greeted
        assert host.codex.turns == [] and host.face_guest is None
        await host.close()

    asyncio.run(run())


def test_a_late_match_never_names_the_guest(svc, profiles):
    profiles.enroll("Minh", MINH, None)

    async def run():
        host, _, _ = await face_host(svc, profiles, delay=0.5)
        await asyncio.sleep(0.6)
        assert host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_device_camera_never_asks_for_an_embedding(svc, profiles):
    profiles.enroll("Minh", MINH, None)

    async def run():
        host, _, asked = await face_host(svc, profiles, camera="device")
        assert asked == [] and host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_without_profiles_nothing_is_asked(svc):
    async def run():
        host, _, asked = await face_host(svc, None)
        assert asked == [] and host.codex.turns == []
        await host.close()

    asyncio.run(run())


def test_face_embedding_replies_resolve_requests_and_never_reach_presence(svc):
    import websockets

    sent = []

    async def run():
        async def visual(socket):
            async for raw in socket:
                command = json.loads(raw)
                sent.append(command["cmd"])
                if command["cmd"] == "face_embedding":
                    await socket.send(
                        json.dumps(
                            {
                                "event": "face_embedding",
                                "request_id": command["request_id"],
                                "track_id": command["track_id"],
                                "embedding": [0.6, 0.8, 0.0],
                                "frames": 4,
                            }
                        )
                    )

        async with websockets.serve(visual, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            host = InteractionHost(svc, codex=FakeCodex(), visual_url=f"ws://127.0.0.1:{port}")
            observed = []
            original = host.observe

            async def observe(event):
                observed.append(event)
                await original(event)

            host.observe = observe

            async def send(event):
                pass

            controller = await host.attach(svc.new_session(), send)
            host.start_background()
            for _ in range(100):
                if host.vision is not None:
                    break
                await asyncio.sleep(0.02)
            assert await host._face_embedding(3) == [0.6, 0.8, 0.0]
            assert not any(e.get("event") == "face_embedding" for e in observed)
            await host.begin(manual=True)
            await host.end("customer_left")
            for _ in range(50):
                if "face_forget" in sent:
                    break
                await asyncio.sleep(0.02)
            await host.detach(controller)
            await host.close()

    asyncio.run(run())
    assert "face_forget" in sent


async def order_host(svc, profiles, *, now=MINH, opened=MINH, guest=None):
    """A session with one track and an embedding at open, ready to place an order."""
    events = []
    host = InteractionHost(svc, codex=FakeCodex())
    host.token = svc.new_session()
    host.active, host.generation = True, 1
    host.face_profiles = profiles
    host.face_open_embedding = opened
    host.face_guest = guest
    host.policy.track_id = 5

    async def send(event):
        events.append(event)

    async def face_embedding(track_id, timeout=0.3):
        return now

    host.send = send
    host._face_embedding = face_embedding
    return host, events


async def place_order(host):
    await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee"})
    await host._tool("kiosk_fulfillment", {"fulfillment": "takeaway"})
    return await host._tool("kiosk_checkout", {})


def test_checkout_offers_face_id_to_an_unknown_guest(svc, profiles):
    async def run():
        host, events = await order_host(svc, profiles)
        result = await place_order(host)
        assert result["face_id_offer"] is True
        assert any(e["type"] == "face_id_offer" for e in events)

    asyncio.run(run())


def test_checkout_does_not_offer_to_a_recognised_guest(svc, profiles):
    async def run():
        guest = {"profile_id": "p", "name": "Minh", "items": []}
        host, events = await order_host(svc, profiles, guest=guest)
        result = await place_order(host)
        assert "face_id_offer" not in result
        assert not any(e["type"] == "face_id_offer" for e in events)

    asyncio.run(run())


def test_offer_is_made_at_most_once_per_session(svc, profiles):
    async def run():
        host, events = await order_host(svc, profiles)
        await place_order(host)
        second = await place_order(host)
        assert "face_id_offer" not in second
        assert sum(e["type"] == "face_id_offer" for e in events) == 1

    asyncio.run(run())


def test_consent_enrols_the_owner_and_links_the_order(svc, profiles):
    async def run():
        host, events = await order_host(svc, profiles)
        result = await place_order(host)
        saved = await host.command({"type": "face_id_consent", "name": " Minh ", "generation": 1})
        assert saved == {"saved": True}
        match = profiles.match(MINH)
        assert match.name == "Minh"
        assert profiles.usual_items(match.profile_id) != []
        assert host.face_guest["name"] == "Minh"
        assert {"type": "face_id_saved", "name": "Minh"}.items() <= events[-1].items()
        assert result["id"]

    asyncio.run(run())


def test_consent_refuses_when_the_owner_is_not_the_face_seen_at_session_open(svc, profiles):
    from trendcoffee.kiosk import KioskError

    async def run():
        host, _ = await order_host(svc, profiles, now=_unit(0, 1, 0))
        await place_order(host)
        with pytest.raises(KioskError) as error:
            await host.command({"type": "face_id_consent", "name": "Minh", "generation": 1})
        assert error.value.code == "face_id_unsure" and profiles.count() == 0

    asyncio.run(run())


def test_consent_from_an_old_generation_is_rejected(svc, profiles):
    from trendcoffee.kiosk import KioskError

    async def run():
        host, _ = await order_host(svc, profiles)
        await place_order(host)
        with pytest.raises(KioskError):
            await host.command({"type": "face_id_consent", "name": "Minh", "generation": 0})
        assert profiles.count() == 0

    asyncio.run(run())


def test_invalid_names_are_rejected_at_consent(svc, profiles):
    from trendcoffee.kiosk import KioskError

    async def run():
        host, _ = await order_host(svc, profiles)
        await place_order(host)
        with pytest.raises(KioskError) as error:
            await host.command({"type": "face_id_consent", "name": "   ", "generation": 1})
        assert error.value.code == "invalid_face_id_name" and profiles.count() == 0

    asyncio.run(run())


def test_propose_name_fills_the_card(svc, profiles):
    async def run():
        host, events = await order_host(svc, profiles)
        result = await host._tool("kiosk_face_id", {"action": "propose_name", "name": "Minh"})
        assert result == {"shown": True}
        assert {"type": "face_id_name", "name": "Minh"}.items() <= events[-1].items()

    asyncio.run(run())


def test_forget_without_a_recognised_guest_deletes_nothing(svc, profiles):
    async def run():
        profiles.enroll("Lan", _unit(0, 1, 0), None)
        host, _ = await order_host(svc, profiles)
        assert await host._tool("kiosk_face_id", {"action": "forget"}) == {"forgotten": False}
        assert profiles.count() == 1

    asyncio.run(run())


def test_forget_by_voice_and_by_touch_deletes_the_profile(svc, profiles):
    async def run():
        for how in ("voice", "touch"):
            pid = profiles.enroll("Minh", MINH, None)
            guest = {"profile_id": pid, "name": "Minh", "items": []}
            host, events = await order_host(svc, profiles, guest=guest)
            if how == "voice":
                result = await host._tool("kiosk_face_id", {"action": "forget"})
            else:
                result = await host.command({"type": "face_id_forget", "generation": 1})
            assert result == {"forgotten": True} and profiles.count() == 0
            assert host.face_guest is None
            assert any(e["type"] == "face_id_forgotten" for e in events)

    asyncio.run(run())


def test_the_face_id_tool_is_offered_to_codex():
    from trendcoffee.kiosk import TOOLS

    tool = next(t for t in TOOLS if t["name"] == "kiosk_face_id")
    assert tool["inputSchema"]["properties"]["action"]["enum"] == ["propose_name", "forget"]


def test_expire_runs_at_start_and_daily(svc):
    calls = []

    class Profiles:
        def expire(self):
            calls.append(1)
            return 0

    async def run():
        host = InteractionHost(svc, codex=FakeCodex())
        host.face_profiles = Profiles()
        await host._expire_faces(100.0)
        await host._expire_faces(100.0 + 3600)
        assert len(calls) == 1
        await host._expire_faces(100.0 + 86400)
        assert len(calls) == 2

    asyncio.run(run())


def test_counters_hold_no_names(svc, profiles):
    profiles.enroll("Minh", MINH, None)

    async def run():
        host, _, _ = await face_host(svc, profiles)
        face = {k: v for k, v in host.audio_metrics.items() if k.startswith("face_")}
        assert face == {"face_matches": 1}
        assert "Minh" not in json.dumps(host.audio_metrics, default=str)
        await host.close()

    asyncio.run(run())


# Final review 2026-11-25 (Important 1, 2): orders after consent feed the usual items; nothing of
# a guest's face stays in the kiosk after their session.
def test_a_recognised_guests_later_orders_are_linked(svc, profiles):
    pid = profiles.enroll("Minh", MINH, None)

    async def run():
        guest = {"profile_id": pid, "name": "Minh", "items": []}
        host, _ = await order_host(svc, profiles, guest=guest)
        await place_order(host)
        assert profiles.usual_items(pid) != []

    asyncio.run(run())


def test_session_end_drops_the_guests_face(svc, profiles):
    async def run():
        host, _, _ = await face_host(svc, profiles, embedding=_unit(0, 1, 0))
        assert host.face_open_embedding is not None
        await host.end("customer_left")
        assert host.face_open_embedding is None and host.face_guest is None
        assert host.face_task is None
        await host.close()

    asyncio.run(run())


def test_a_late_match_is_counted(svc, profiles):
    profiles.enroll("Minh", MINH, None)

    async def run():
        host, _, _ = await face_host(svc, profiles, delay=0.5)
        await asyncio.sleep(0.6)
        assert host.audio_metrics.get("face_late") == 1
        await host.close()

    asyncio.run(run())
