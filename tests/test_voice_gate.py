from trendcoffee.voice_gate import (
    HOLD_MAX_PACKETS,
    PACKET_BYTES,
    TSE_HOP_PACKETS,
    Signals,
    VoiceGate,
)


def pcm(i):  # distinct audio per packet, to check order
    return (i + 1).to_bytes(2, "little") * (PACKET_BYTES // 2)


def sig(i, **kw):
    base = dict(
        t=i * 0.08,
        pcm=pcm(i),
        speech=True,
        guest_asd=None,
        guest_visible=True,
        others_talking=False,
        playing=False,
    )
    return Signals(**{**base, **kw})


def run(gate, signals):
    return [out for s in signals for out in gate.step(s)]


def test_without_a_guest_everything_is_silence():
    gate = VoiceGate()
    gate.reset(None)
    outs = run(gate, [sig(0, guest_asd=0.95), sig(1, guest_asd=0.95)])
    assert [o.reason for o in outs] == ["silenced_no_guest"] * 2
    assert not any(any(o.pcm) for o in outs)


def test_an_utterance_is_held_then_released_from_its_first_word_on_two_confirmed_packets():
    gate = VoiceGate()
    gate.reset(7)
    asd = [0.40, 0.55, 0.72, 0.96, 0.9]  # the measured "dạ" ramp
    outs = run(gate, [sig(i, guest_asd=a) for i, a in enumerate(asd)])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(5)]  # nothing cut, in order
    assert {o.reason for o in outs} == {"kept_confirmed"}
    assert all(o.accepted for o in outs)


def test_one_confirmed_packet_is_not_enough_and_the_utterance_ends_silent():
    gate = VoiceGate()
    gate.reset(7)
    outs = run(gate, [sig(0, guest_asd=0.5), sig(1, guest_asd=0.8), sig(2, speech=False)])
    assert [o.reason for o in outs][:2] == ["silenced_unconfirmed"] * 2
    assert not any(o.accepted for o in outs)


def test_another_face_talking_still_releases_the_mix_before_a_voiceprint_rule_6():
    gate = VoiceGate()
    gate.reset(7)
    outs = run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(3)])
    assert {o.reason for o in outs} == {"kept_mix_overlap"} and all(o.accepted for o in outs)


def test_a_changed_owner_silences_held_packets():
    gate = VoiceGate()
    gate.reset(7)
    gate.step(sig(0, guest_asd=0.5))
    outs = gate.set_owner(9)
    assert [o.reason for o in outs] == ["silenced_owner_changed"] and gate.owner == 9


def test_holding_never_exceeds_the_limit():
    gate = VoiceGate()
    gate.reset(7)
    outs = run(gate, [sig(i, guest_asd=0.5) for i in range(HOLD_MAX_PACKETS + 5)])
    assert [o.reason for o in outs] == ["silenced_hold_limit"] * 5


def test_silence_after_a_release_is_dropped_until_the_delay_is_paid_back():
    gate = VoiceGate()
    gate.reset(7)
    # confirmed at packet 3
    run(gate, [sig(i, guest_asd=a) for i, a in enumerate([0.5, 0.5, 0.8, 0.9])])
    quiet = run(gate, [sig(4 + i, speech=False) for i in range(4)])
    assert len(quiet) == 1  # packets 0-2 came late: 3 silent packets are not sent


def ready(gate, tse=False):
    gate.set_enrolment(voiceprint_ready=True, tse_ready=tse)


def test_voice_match_is_accepted_and_an_explicitly_silent_face_vetoes_it():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert gate.step(sig(0, guest_asd=0.8, guest_voice=0.8))[0].reason == "kept_voice"
    assert gate.step(sig(1, guest_asd=0.1, guest_voice=0.9))[0].reason == "silenced_guest_silent"


def test_another_voice_is_silenced():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert gate.step(sig(0, guest_asd=0.5, guest_voice=0.2))[0].reason == "silenced_other_voice"


def test_an_uncertain_short_word_is_accepted_on_asd_when_nobody_else_talks():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert gate.step(sig(0, guest_asd=0.9, guest_voice=0.55))[0].reason == "kept_asd"
    assert gate.step(sig(1, guest_asd=0.9, guest_voice=None))[0].reason == "kept_asd"


def test_a_hidden_guest_or_stale_camera_is_judged_on_voice_alone():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    hidden = dict(guest_visible=False, guest_asd=None)
    assert gate.step(sig(0, guest_voice=0.8, **hidden))[0].reason == "kept_voice_hidden"
    assert gate.step(sig(1, guest_voice=0.55, **hidden))[0].reason == "silenced_hidden_unknown"


def test_without_a_voiceprint_a_hidden_guest_is_silence():
    gate = VoiceGate()
    gate.reset(7)
    hidden = [sig(i, guest_visible=False, guest_asd=None) for i in range(3)]
    outs = run(gate, hidden + [sig(3, speech=False)])
    assert not any(o.accepted for o in outs)


def test_while_trend_plays_only_the_guests_barge_in_passes():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    play = dict(playing=True)
    barge = sig(0, guest_asd=0.9, guest_voice=0.8, trend_voice=0.2, **play)
    echo = sig(1, guest_asd=0.9, guest_voice=0.8, trend_voice=0.9, **play)
    quiet = sig(2, guest_asd=0.2, guest_voice=None, trend_voice=None, **play)
    assert gate.step(barge)[0].reason == "kept_barge_in"
    assert gate.step(echo)[0].reason == "silenced_echo"
    assert gate.step(quiet)[0].reason == "silenced_echo"


def test_while_trend_plays_without_trends_voiceprint_asd_decides():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.step(sig(0, guest_asd=0.9, playing=True))[0].reason == "kept_barge_in"


def test_only_clear_solo_guest_speech_enrolls():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.may_enroll(sig(0, guest_asd=0.8))
    for kw in (
        dict(guest_asd=0.6),
        dict(guest_asd=0.8, others_talking=True),
        dict(guest_asd=0.8, playing=True),
        dict(guest_asd=0.8, guest_visible=False),
        dict(guest_asd=0.8, speech=False),
    ):
        assert not gate.may_enroll(sig(1, **kw))


def test_a_playing_packet_first_silences_a_held_utterance_in_order():
    gate = VoiceGate()
    gate.reset(7)
    assert run(gate, [sig(0, guest_asd=0.8), sig(1, guest_asd=0.5)]) == []  # held under rule 2
    outs = gate.step(sig(2, guest_asd=0.9, playing=True))
    assert [(o.t, o.reason) for o in outs] == [
        (0.0, "silenced_unconfirmed"),
        (0.08, "silenced_unconfirmed"),
        (0.16, "kept_barge_in"),
    ]
    assert not any(outs[0].pcm) and not any(outs[1].pcm) and outs[2].pcm == pcm(2)


def test_an_utterance_open_when_the_voiceprint_becomes_ready_finishes_under_rule_2():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.step(sig(0, guest_asd=0.8)) == []
    ready(gate)
    outs = gate.step(sig(1, guest_asd=0.8, guest_voice=0.1))  # rule 3 would silence this
    assert {o.reason for o in outs} == {"kept_confirmed"} and len(outs) == 2
    gate.step(sig(2, speech=False))
    assert gate.step(sig(3, guest_asd=0.8, guest_voice=0.1))[0].reason == "silenced_other_voice"


def test_an_uncertain_voice_without_enough_evidence_is_silenced_uncertain():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert gate.step(sig(0, guest_asd=0.5, guest_voice=0.55))[0].reason == "silenced_uncertain"
    assert gate.step(sig(1, guest_asd=None, guest_voice=None))[0].reason == "silenced_uncertain"


def test_overlap_after_enrolment_goes_to_tse_and_later_speech_waits_in_order():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = [sig(i, guest_asd=0.9, others_talking=True, guest_voice=0.6) for i in range(3)]
    assert run(gate, over) == []
    assert run(gate, [sig(3, speech=False)]) == []  # the overlap ended: request out, order kept
    (request,) = gate.take_tse_requests()
    assert request.packets == tuple(pcm(i) for i in range(3))
    after = run(gate, [sig(4, guest_asd=0.9, guest_voice=0.8)])
    assert after == []  # waits behind the repair
    outs = gate.separated(request.id, b"\x05\x00" * (3 * PACKET_BYTES // 2))
    # the pause (packet 3) leaves late: logged, not forwarded (Issue 1)
    assert [o.reason for o in outs] == ["separated"] * 3 + ["silenced_no_voice", "kept_voice"]
    assert [o.forward for o in outs] == [True, True, True, False, True]
    assert outs[0].pcm == b"\x05\x00" * (PACKET_BYTES // 2) and outs[-1].pcm == pcm(4)


def test_a_long_overlap_is_cut_into_hops():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(TSE_HOP_PACKETS + 1)])
    assert [len(r.packets) for r in gate.take_tse_requests()] == [TSE_HOP_PACKETS]


def test_overlap_with_a_voiceprint_but_no_tse_enrolment_forwards_the_mix():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=False)
    assert gate.step(sig(0, guest_asd=0.9, others_talking=True))[0].reason == "kept_mix_overlap"
    assert gate.step(sig(1, guest_asd=0.2, others_talking=True))[0].reason == "silenced_overlap"


def test_a_failed_separation_forwards_the_mix_in_order():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(
        gate,
        [sig(i, guest_asd=0.9, others_talking=True) for i in range(2)] + [sig(2, speech=False)],
    )
    (request,) = gate.take_tse_requests()
    outs = gate.separated(request.id, None)
    assert [o.reason for o in outs][:2] == ["kept_mix_tse_failed"] * 2
    assert [o.pcm for o in outs][:2] == [pcm(0), pcm(1)]


def test_an_uncertain_voice_in_an_overlap_goes_to_the_mix_or_silence_without_tse():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    high = gate.step(sig(0, guest_asd=0.9, guest_voice=0.55, others_talking=True))[0]
    assert high.reason == "kept_mix_overlap" and high.accepted
    mid = gate.step(sig(1, guest_asd=0.5, guest_voice=0.55, others_talking=True))[0]
    assert mid.reason == "silenced_overlap" and not mid.accepted


def test_a_failed_separation_silences_packets_without_high_guest_asd():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    uncertain = sig(0, guest_asd=0.5, guest_voice=0.55, others_talking=True)
    run(gate, [uncertain, sig(1, guest_asd=0.9, others_talking=True), sig(2, speech=False)])
    (request,) = gate.take_tse_requests()
    assert len(request.packets) == 2
    outs = gate.separated(request.id, None)
    assert [o.reason for o in outs] == [
        "silenced_overlap",
        "kept_mix_tse_failed",
        "silenced_no_voice",  # the pause, late: logged, not forwarded
    ]


def test_results_arriving_out_of_order_still_leave_in_microphone_order():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = dict(guest_asd=0.9, others_talking=True)
    run(gate, [sig(i, **over) for i in range(TSE_HOP_PACKETS + 2)])
    run(gate, [sig(TSE_HOP_PACKETS + 2, guest_asd=0.9, guest_voice=0.8)])
    first, second = gate.take_tse_requests()
    assert len(second.packets) == 2
    assert gate.separated(second.id, b"\x00\x00" * PACKET_BYTES) == []  # waits for the first
    outs = gate.separated(first.id, b"\x00\x00" * (TSE_HOP_PACKETS * PACKET_BYTES // 2))
    assert [o.t for o in outs] == [i * 0.08 for i in range(TSE_HOP_PACKETS + 3)]
    assert [o.reason for o in outs][-1] == "kept_voice"


def test_a_changed_owner_silences_a_pending_repair_and_ignores_its_late_result():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(2)])
    run(gate, [sig(2, guest_asd=0.9, guest_voice=0.8)])
    (request,) = gate.take_tse_requests()
    outs = gate.set_owner(9)
    assert [(o.t, o.reason) for o in outs] == [
        (0.0, "silenced_owner_changed"),
        (0.08, "silenced_owner_changed"),
        (0.16, "silenced_owner_changed"),
    ]
    assert not any(any(o.pcm) for o in outs)
    assert gate.separated(request.id, None) == []
    assert gate.take_tse_requests() == []


class NativeInput:
    """A model of `native_peer.FilteredTrack`: zeros are ignored until speech starts, then every
    pushed packet is queued (at most 32; more is lost) and one packet plays per 80 ms tick."""

    MAX_PENDING = 32

    def __init__(self, started=False):
        self.pending = 0
        self.started = started
        self.lost = 0
        self.max_pending = 0
        self.forwarded = 0
        self.ticks = 0

    def push(self, outs):
        for out in outs:
            if not getattr(out, "forward", True):  # the driver keeps it for the log only
                continue
            self.forwarded += 1
            if not self.started:
                if not any(out.pcm):
                    continue
                self.started = True
            if self.pending >= self.MAX_PENDING:
                self.lost += 1
                continue
            self.pending += 1
            self.max_pending = max(self.max_pending, self.pending)

    def tick(self):
        self.ticks += 1
        self.pending = max(0, self.pending - 1)


def drive(gate, signals, native):
    every = []
    for s in signals:
        outs = gate.step(s)
        native.push(outs)
        native.tick()
        every.extend(outs)
    return every


def test_a_long_unconfirmed_utterance_leaves_no_backlog_in_the_native_input():
    # Issue 1: the guest says "dạ", then a companion talks 2.4 s while the guest is silent
    # (scenario a). The companion's held audio leaves late as silence; forwarding it would leave
    # the native input ~2 s behind for the rest of the phiên phục vụ.
    gate = VoiceGate()
    gate.reset(7)
    native = NativeInput()
    i = 0

    def span(n, **kw):
        nonlocal i
        out = [sig(i + k, **kw) for k in range(n)]
        i += n
        return out

    script = (
        span(5, guest_asd=0.9)
        + span(6, speech=False)
        + span(30, guest_asd=0.2)
        + span(6, speech=False)
    )
    outs = drive(gate, script, native)
    assert native.lost == 0
    assert native.pending <= 1  # no net backlog once the companion's utterance is over
    reasons = [o.reason for o in outs]
    # the evidence stays countable for the decision log
    assert reasons.count("silenced_unconfirmed") + reasons.count("silenced_hold_limit") == 30
    late_silence = [o for o in outs if o.late and not o.accepted]
    assert late_silence and not any(o.forward for o in late_silence)
    assert all(o.forward for o in outs if o.accepted)


def test_late_packets_are_marked_and_on_time_packets_are_not():
    gate = VoiceGate()
    gate.reset(7)
    held = run(gate, [sig(0, guest_asd=0.5), sig(1, guest_asd=0.9)])
    released = run(gate, [sig(2, guest_asd=0.9), sig(3, guest_asd=0.9)])
    assert held == []
    assert [(o.t, o.accepted, o.late, o.forward) for o in released] == [
        (0.0, True, True, True),  # released late, still forwarded
        (0.08, True, True, True),
        (0.16, True, False, True),  # the confirming packet is on time
        (0.24, True, False, True),
    ]
    other = VoiceGate()
    other.reset(7)
    run(other, [sig(0, guest_asd=0.5), sig(1, guest_asd=0.5)])  # held, never confirmed
    dropped = other.step(sig(2, speech=False))
    assert [(o.t, o.late, o.forward) for o in dropped] == [
        (0.0, True, False),  # late silence: logged, not forwarded
        (0.08, True, False),
        (0.16, False, True),  # the pause itself is on time
    ]
