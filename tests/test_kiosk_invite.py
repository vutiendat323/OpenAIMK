"""The invite line for people who face the kiosk from 1.2-2.0 m (spec 2026-11-18)."""

from trendcoffee.invite import InvitePolicy


def ev(t, *tracks, body=None):
    """A Visual presence event at time *t*: tracks are (track_id, face_distance_m)."""
    return {
        "event": "person_near",
        "captured_at": t,
        "tracks": [{"track_id": i, "distance_m": d, "body_m": body} for i, d in tracks],
    }


def run(policy, steps, *, busy=False):
    """Feeds (t, tracks...) steps; returns [(t, result)] for the results that are not None."""
    out = []
    for t, *tracks in steps:
        result = policy.observe(ev(t, *tracks), t, t, busy=busy)
        if result is not None:
            out.append((t, result))
    return out


def test_a_face_in_the_band_for_0_3_seconds_is_invited_once():
    steps = [(0.0, (7, 1.5)), (0.2, (7, 1.5)), (0.3, (7, 1.5)), (1.0, (7, 1.5))]
    steps += [(float(t), (7, 1.5)) for t in range(2, 121)]
    assert run(InvitePolicy(), steps) == [(0.3, (7, 1.5))]


def test_band_edges_are_inclusive():
    for distance in (1.2, 2.0):
        assert run(InvitePolicy(), [(0.0, (7, distance)), (0.3, (7, distance))]) == [
            (0.3, (7, distance))
        ]
    for distance in (1.19, 2.01):
        steps = [(float(t), (7, distance)) for t in range(0, 30)]
        assert run(InvitePolicy(), steps) == []


def test_leaving_the_band_restarts_the_wait():
    steps = [(0.0, (7, 1.5)), (0.1, (7, 0.9)), (0.2, (7, 1.5)), (0.4, (7, 1.5))]
    assert run(InvitePolicy(), steps) == []
    assert run(InvitePolicy(), steps + [(0.5, (7, 1.5))]) == [(0.5, (7, 1.5))]


def test_the_kiosk_waits_ten_seconds_between_invites():
    # Re-arming is switched off here (rearm_seconds=0) so that only the cooldown is measured.
    steps = [(0.0, (7, 1.5)), (0.3, (7, 1.5))]  # invited at 0.3
    steps += [(3.0,), (4.0,)] + [(float(t), (8, 1.5)) for t in range(5, 21)]
    assert run(InvitePolicy(rearm_seconds=0), steps) == [(0.3, (7, 1.5)), (11.0, (8, 1.5))]


def test_a_person_who_stays_in_the_band_is_not_invited_again_under_a_new_track_id():
    # Visual gives a new id after a head turn: one person, an id every 20 s, 5 minutes.
    steps = [(float(t), (1 + t // 20, 1.6)) for t in range(0, 300)]
    assert run(InvitePolicy(), steps) == [(1.0, (1, 1.6))]


def test_the_band_must_stay_empty_for_ten_seconds_before_the_next_invite():
    away = [(float(t),) for t in range(3, 3 + 15)]  # empty 15 s, then someone new
    short = [(float(t),) for t in range(3, 3 + 5)]  # empty 4 s only
    later = [(float(t), (9, 1.5)) for t in range(62, 140)]
    first = [(0.0, (7, 1.5)), (1.5, (7, 1.5))]
    assert run(InvitePolicy(), first + away + later)[1] == (63.0, (9, 1.5))
    assert run(InvitePolicy(), first + short + [(13.0, (8, 1.5))] + later) == [(1.5, (7, 1.5))]


def test_busy_never_invites_and_does_not_mark():
    policy = InvitePolicy()
    assert run(policy, [(float(t), (7, 1.5)) for t in range(0, 5)], busy=True) == []
    assert run(policy, [(5.0, (7, 1.5))]) == [(5.0, (7, 1.5))]


def test_hold_marks_the_guest_and_starts_the_quiet_period():
    policy = InvitePolicy()
    policy.hold(10.0, track=7)
    steps = [(float(t), (7, 1.5), (8, 1.5)) for t in range(10, 40)]
    assert run(policy, steps) == [(20.0, (8, 1.5))]


def test_body_only_and_stale_events_never_invite():
    policy = InvitePolicy()
    body_only = [(float(t), (7, None)) for t in range(0, 10)]
    steps = [(t, *tracks) for t, *tracks in body_only]
    out = [policy.observe(ev(t, *tracks, body=1.5), t, t, busy=False) for t, *tracks in steps]
    assert out == [None] * 10
    late = ev(5.0, (7, 1.5))  # captured 2 s before it is read
    assert policy.observe(late, 7.0, 7.0, busy=False) is None
    assert policy.observe(ev(5.0, (7, 1.5)), 8.0, 8.0, busy=False) is None  # stale: no dwell
    assert policy.observe(ev(9.0, (7, 1.5)), 9.0, 9.0, busy=False) is None  # first sighting
    assert policy.observe(ev(9.5, (7, 1.5)), 9.5, 9.5, busy=False) == (7, 1.5)


def test_people_who_leave_the_event_forget_their_dwell():
    policy = InvitePolicy()
    assert run(policy, [(0.0, (7, 1.5)), (0.2, (7, 1.5)), (0.3,), (0.4, (7, 1.5))]) == []
    assert run(policy, [(0.7, (7, 1.5))]) == [(0.7, (7, 1.5))]


def scene(seq, ts, faces=(), body=-1.0):
    """A Visual presence event: (track, metres) faces, and the nearest body (-1.0: none)."""
    tracks = [{"track_id": t, "distance_m": d, "body_m": None} for t, d in faces]
    event = {"ts": ts, "captured_at": ts, "frame_seq": seq, "body_m": body, "tracks": tracks}
    measured = [(d, t) for t, d in faces if d]
    if not measured:
        return {**event, "event": "no_person", "facing": False}
    distance, track = min(measured)
    return {
        **event,
        "event": "person_near",
        "facing": True,
        "nearest_m": distance,
        "track_id": track,
    }


# The kiosk speaks it (Task 3) ------------------------------------------------------------------


def invite_host(svc):
    import asyncio  # noqa: F401  (the tests run their coroutines with asyncio.run)

    from test_speaker import speaker_host

    host, speakers = speaker_host(svc)
    now = [1000.0]
    host.clock = host.wall = lambda: now[0]

    class Feed:
        seq = 0

        async def run(self, seconds, faces, body=-1.0):
            """One Visual scene every 0.2 s."""
            for _ in range(round(seconds / 0.2)):
                now[0] += 0.2
                self.seq += 1
                await host.observe(scene(self.seq, now[0], faces, body))

    return host, speakers, Feed()


async def attach_with_speaker(svc, host):
    events = []

    async def send(event):
        events.append(event)

    await host.attach(svc.new_session(), send)
    assert await host.command({"type": "speaker_offer", "sdp": "offer"}) == {"sdp": "answer:offer"}
    return events


def invite_pcm(host):
    from trendcoffee.kiosk import boundary_speech, speech_pcm

    return speech_pcm(boundary_speech("invite", host.voice)["audio"])


def test_the_kiosk_speaks_the_invite_once_to_a_face_in_the_band(svc, caplog):
    import asyncio

    async def run():
        host, speakers, feed = invite_host(svc)
        events = await attach_with_speaker(svc, host)
        await feed.run(3.0, [(7, 1.5)])
        assert speakers[0].pushed == [invite_pcm(host)] and any(speakers[0].pushed[0])
        assert not host.active and not any(e["type"] == "announcement" for e in events)
        assert host.audio_metrics["invites"] == 1
        await feed.run(60.0, [(7, 1.5)])
        assert len(speakers[0].pushed) == 1, "once per track"
        await host.close()

    with caplog.at_level("WARNING"):
        asyncio.run(run())
    assert [r.getMessage()[:25] for r in caplog.records if "invited" in r.getMessage()] == [
        "Kiosk invited track 7 at "
    ]


def test_no_invite_without_a_speaker_and_nobody_is_marked(svc):
    import asyncio

    async def run():
        host, speakers, feed = invite_host(svc)
        await host.attach(svc.new_session(), lambda event: asyncio.sleep(0))
        await feed.run(3.0, [(7, 1.5)])
        assert speakers == [] and "invites" not in host.audio_metrics
        assert await host.command({"type": "speaker_offer", "sdp": "offer"})
        await feed.run(0.4, [(7, 1.5)])
        assert speakers[0].pushed == [invite_pcm(host)]
        await host.close()

    asyncio.run(run())


def test_no_invite_while_someone_waits_to_open_a_session(svc):
    import asyncio

    async def run():
        host, speakers, feed = invite_host(svc)
        await attach_with_speaker(svc, host)
        await feed.run(1.6, [(1, 0.5), (7, 1.5)], body=0.55)  # track 1 is in the 2 s wait
        assert speakers[0].pushed == [] and host.policy.candidate == 1
        await host.close()

    asyncio.run(run())


def test_a_guest_who_leaves_is_not_invited_and_the_kiosk_is_quiet_for_ten_seconds(svc, caplog):
    import asyncio

    async def run():
        host, speakers, feed = invite_host(svc)
        await attach_with_speaker(svc, host)
        await feed.run(2.4, [(7, 0.4)], body=0.45)
        await host.start_task
        assert host.active and host.policy.track_id == 7
        await host.end("customer_left")
        spoken = len(speakers[0].pushed)  # the goodbye
        await feed.run(5.0, [(7, 1.5), (9, 1.5)])
        assert len(speakers[0].pushed) == spoken, "quiet for ten seconds after a session"
        await feed.run(6.0, [(7, 1.5), (9, 1.5)])
        assert len(speakers[0].pushed) == spoken + 1
        await host.close()

    with caplog.at_level("WARNING"):
        asyncio.run(run())
    invited = [r.getMessage() for r in caplog.records if "invited" in r.getMessage()]
    assert len(invited) == 1 and "track 9" in invited[0], invited


def test_a_voice_without_an_invite_clip_does_not_break_the_camera_loop(svc, caplog):
    import asyncio

    async def run():
        host, speakers, feed = invite_host(svc)
        await attach_with_speaker(svc, host)
        host.voice = "no-such-voice"
        await feed.run(5.0, [(7, 1.5)])
        assert speakers[0].pushed == []
        await host.close()

    with caplog.at_level("WARNING"):
        asyncio.run(run())
    assert sum("invite clip" in r.getMessage() for r in caplog.records) == 1


def test_a_flicker_of_the_waiting_guest_does_not_let_the_invite_through(svc):
    import asyncio

    async def run():
        host, speakers, feed = invite_host(svc)
        await attach_with_speaker(svc, host)
        await feed.run(1.0, [(1, 0.5), (7, 1.5)], body=0.55)  # track 1 waits to open a session
        await feed.run(0.2, [(1, 0.62), (7, 1.5)], body=0.55)  # one frame just outside 0.6 m
        await feed.run(1.2, [(1, 0.5), (7, 1.5)], body=0.55)
        assert speakers[0].pushed == [], "the guest at the kiosk is not invited, then cut off"
        await host.close()

    asyncio.run(run())
