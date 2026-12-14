from trendcoffee.voice_gate import (
    HOLD_MAX_PACKETS,
    HOLD_WAIT_MAX_PACKETS,
    LOOKAHEAD_PACKETS,
    PACKET_BYTES,
    PHRASE_GAP_PACKETS,
    TSE_HOP_PACKETS,
    TSE_MAX_WAIT_PACKETS,
    Signals,
    Thresholds,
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
    assert [o.reason for o in outs] == ["kept_asd"] * 4 + ["kept_confirmed"]
    assert all(o.accepted for o in outs)


def test_one_confirmed_packet_releases_the_phrase_when_it_ends():
    # Replaces "one confirmed packet is not enough" (2026-11-16): a phrase that ends undecided
    # leaves when one of its packets had high guest ASD and none a veto.
    gate = VoiceGate()
    gate.reset(7)
    outs = run(gate, [sig(0, guest_asd=0.5), sig(1, guest_asd=0.8), sig(2, speech=False)])
    assert [(o.accepted, o.reason) for o in outs][:2] == [(True, "kept_phrase_end")] * 2
    other = VoiceGate()
    other.reset(7)
    outs = run(other, [sig(0, guest_asd=0.5), sig(1, guest_asd=0.6), sig(2, speech=False)])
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
    # the packet after the limit ends the wait: no lips moved, so the onset is dropped
    assert [o.reason for o in outs] == ["silenced_unconfirmed"] * (HOLD_MAX_PACKETS + 1)


def test_silence_after_a_release_is_dropped_until_the_delay_is_paid_back():
    gate = VoiceGate()
    gate.reset(7)
    # confirmed at packet 3
    run(gate, [sig(i, guest_asd=a) for i, a in enumerate([0.5, 0.5, 0.8, 0.9])])
    quiet = run(gate, [sig(4 + i, speech=False) for i in range(4)])
    # packets 0-2 came late: 3 silent packets are not sent; since 2026-12-08 they still come back
    # for the decision log (a turn's silenced tail was invisible to the log and the replay)
    assert [(o.forward, o.accepted, o.late) for o in quiet] == [(False, False, False)] * 3 + [
        (True, False, False)
    ]
    assert gate.step(sig(8, speech=False))[0].forward  # the delay is paid back


def ready(gate, tse=False):
    gate.set_enrolment(voiceprint_ready=True, tse_ready=tse)


def test_range_blocks_solo_passthrough_and_never_enrolls_nearby_companions():
    gate = VoiceGate(solo_fast=True)
    gate.reset(7)
    ready(gate)
    group = sig(0, scope="group", guest_asd=0.95, guest_voice=0.01)
    assert not gate.may_enroll(group)
    assert gate.step(group)[0].reason == "kept_nearby"
    for i, scope in enumerate(("outside", "isolate"), 1):
        s = sig(i, scope=scope, guest_asd=0.99, guest_voice=0.9, playing=True)
        out = gate.step(s)[0]
        assert not out.accepted and not any(out.pcm)
    gate.reset(None)
    assert not gate.step(group)[0].accepted


def test_near_far_overlap_only_forwards_successfully_separated_audio():
    for audio in (None, b"short", pcm(42) * TSE_HOP_PACKETS):
        gate = VoiceGate(solo_fast=True)
        gate.reset(7)
        ready(gate, tse=True)
        assert not run(
            gate,
            [
                sig(i, scope="isolate", guest_asd=0.99, others_talking=True)
                for i in range(TSE_HOP_PACKETS)
            ],
        )
        (request,) = gate.take_tse_requests()
        outs = gate.separated(request.id, audio)
        assert len(outs) == TSE_HOP_PACKETS
        if audio and len(audio) > PACKET_BYTES:
            assert all(o.accepted and o.pcm == pcm(42) for o in outs)
        else:
            assert all(not o.accepted and not any(o.pcm) for o in outs)


def cam_packet(i, score=0.161, **kw):
    fields = dict(guest_asd=0.995, vad=0.97, guest_voice=score, voice_lips=0.62, voice_from=-0.96)
    return sig(i, **{**fields, **kw})


def cam_turn(*, fast=False, tse=False):
    from trendcoffee.av_worker import campp_thresholds

    gate = VoiceGate(thresholds=campp_thresholds(), solo_fast=fast)
    gate.reset(7)
    ready(gate, tse=tse)
    assert gate.step(cam_packet(0, 0.56, voice_from=-1.04))[0].accepted
    return gate


def test_cam_dip_waits_for_a_new_score_without_losing_the_middle_of_the_word():
    # gate-195228-41: ASD .995/.994/.990, CAM++ .161/.161/.369.
    for fast in (False, True):
        gate = cam_turn(fast=fast, tse=fast)
        assert not gate.step(cam_packet(1, others_near=not fast))
        assert not gate.step(cam_packet(2, others_near=not fast))
        out = gate.step(cam_packet(3, 0.369, voice_from=-0.80, others_near=not fast))
        assert [o.pcm for o in out] == [pcm(1), pcm(2), pcm(3)]
        assert all(o.accepted and o.forward for o in out)
        assert [o.late for o in out] == [True, True, False]
        assert not gate.may_enroll(cam_packet(1))


def test_silero_probability_cannot_change_cam_recovery_or_enrolment():
    for probability in (None, 0.0, 0.99):
        gate = cam_turn()
        assert gate.may_enroll(sig(0, guest_asd=0.9, vad=probability))
        assert not gate.step(cam_packet(1, vad=probability))
        recovered = gate.step(cam_packet(2, 0.52, voice_from=-0.80, vad=probability))
        assert [p.pcm for p in recovered if p.accepted] == [pcm(1), pcm(2)]


def test_cam_dip_preserves_order_behind_a_pending_lip_separation():
    gate = cam_turn()
    overlap = [
        cam_packet(i, 0.3, others_talking=True, lips=True) for i in range(1, TSE_HOP_PACKETS + 1)
    ]
    assert not run(gate, overlap)
    start = TSE_HOP_PACKETS + 1
    speech = [
        cam_packet(start, 0.41),
        cam_packet(start + 1),
        cam_packet(start + 2),
        cam_packet(start + 3, 0.369, voice_from=0.16),
    ]
    assert not run(gate, speech)
    for i in range(max(0, LOOKAHEAD_PACKETS - len(speech))):
        gate.step(cam_packet(start + 4 + i, 0.45))
    (request,) = gate.take_tse_requests()
    out = gate.separated(request.id, b"".join(request.packets), kind="av")
    assert [o.pcm for o in out[: len(overlap + speech)]] == [s.pcm for s in overlap + speech]


def test_cam_dip_never_releases_on_repeated_or_unreliable_evidence():
    for change in (
        dict(guest_asd=0.1),
        dict(guest_visible=False),
        dict(others_talking=True),
        dict(playing=True),
        dict(speech=False),
        dict(voice_from=-0.96),
        dict(voice_from=0.16),  # newer, but started after the first held packet
        dict(voice_fresh=False),
        dict(voice_short=True),
        dict(voice_played=True),
        dict(guest_voice=None),
        dict(guest_voice=0.12),
    ):
        gate = cam_turn()
        assert not gate.step(cam_packet(1))
        fields = dict(guest_voice=0.52, voice_from=-0.80)
        fields.update(change)
        out = gate.step(cam_packet(2, **fields))
        assert out[0].t == 0.08 and not out[0].accepted and not any(out[0].pcm), change
    gate = cam_turn()
    assert not run(gate, [cam_packet(1), cam_packet(2)])
    out = gate.step(cam_packet(3))
    assert len(out) == 3 and all(not o.accepted for o in out)
    gate = cam_turn()
    assert not gate.step(cam_packet(1))
    (discarded,) = gate.set_owner(8)
    assert not discarded.accepted and not any(discarded.pcm)


def test_cam_soft_gate_needs_an_open_turn_and_keeps_hard_rejects():
    gate = cam_turn()
    assert not gate.step(cam_packet(1, 0.08))[0].accepted
    assert not gate.step(cam_packet(2))[0].accepted
    gate = cam_turn()
    assert not gate.step(cam_packet(1, guest_asd=0.25))[0].accepted
    gate = cam_turn(fast=True)
    assert not gate.step(cam_packet(1))
    out = gate.step(cam_packet(2, 0.28, guest_asd=0.03, voice_from=-0.80))
    assert len(out) == 2 and not any(o.accepted for o in out)


def test_cam_reject_during_active_lips_continues_separation_without_exposing_mix():
    # gate-192330-29: no second talking face, ASD fell from .773 to .618 and .597.
    for success in (True, False):
        gate = cam_turn(tse=True)
        scores = [0.773, 0.618, 0.597, 0.56, 0.51, 0.50]
        packets = [cam_packet(i + 1, 0.086, guest_asd=a) for i, a in enumerate(scores)]
        assert not run(gate, packets)
        (req,) = gate.take_tse_requests()
        assert req.packets == tuple(s.pcm for s in packets)
        out = gate.separated(req.id, pcm(20) * len(packets) if success else None)
        assert len(out) == len(packets)
        assert all(o.pcm == (pcm(20) if success else bytes(PACKET_BYTES)) for o in out)
    gate = cam_turn(tse=True)
    assert not gate.step(cam_packet(1, guest_asd=0.49))[0].accepted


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


def test_an_utterance_open_when_the_voiceprint_becomes_ready_finishes_without_it():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.step(sig(0, guest_asd=0.8)) == []
    ready(gate)
    outs = gate.step(sig(1, guest_asd=0.8, guest_voice=0.1))  # a voice reject would drop this
    assert {o.reason for o in outs} == {"kept_asd"} and len(outs) == 2
    gate.step(sig(2, speech=False))
    assert gate.step(sig(3, guest_asd=0.8, guest_voice=0.1))[0].reason == "silenced_other_voice"


def test_an_uncertain_voice_without_enough_evidence_is_dropped_unconfirmed():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    held = run(gate, [sig(0, guest_asd=0.5, guest_voice=0.55), sig(1, guest_asd=None)])
    assert held == []  # the onset waits for decisive evidence
    pauses = [sig(2 + i, speech=False) for i in range(PHRASE_GAP_PACKETS)]
    assert run(gate, pauses) == []  # a short pause waits with it
    outs = gate.step(sig(2 + PHRASE_GAP_PACKETS, speech=False))  # ... which never came
    assert [o.reason for o in outs] == ["silenced_unconfirmed"] * 2 + ["silenced_no_voice"] * (
        PHRASE_GAP_PACKETS + 1
    )


def test_overlap_after_enrolment_goes_to_tse_and_later_speech_waits_in_order():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = [sig(i, guest_asd=0.9, others_talking=True, guest_voice=0.6) for i in range(3)]
    assert run(gate, over) == []
    # two pauses join the stretch, the third closes it: request out, order kept
    assert run(gate, [sig(3 + i, speech=False) for i in range(3)]) == []
    (request,) = gate.take_tse_requests()
    assert request.packets == tuple(pcm(i) for i in range(5))
    after = run(gate, [sig(6, guest_asd=0.9, guest_voice=0.8)])
    assert after == []  # waits behind the repair
    outs = gate.separated(request.id, b"\x05\x00" * (5 * PACKET_BYTES // 2))
    # the pauses leave late: logged, not forwarded (Issue 1)
    assert [o.reason for o in outs] == ["separated"] * 3 + ["silenced_no_voice"] * 3 + [
        "kept_voice"
    ]
    assert [o.forward for o in outs] == [True] * 3 + [False] * 3 + [True]
    assert outs[0].pcm == b"\x05\x00" * (PACKET_BYTES // 2) and outs[-1].pcm == pcm(6)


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
        [sig(i, guest_asd=0.9, others_talking=True) for i in range(2)]
        + [sig(2 + i, speech=False) for i in range(3)],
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
    pauses = [sig(2 + i, speech=False) for i in range(3)]
    run(gate, [uncertain, sig(1, guest_asd=0.9, others_talking=True), *pauses])
    (request,) = gate.take_tse_requests()
    assert len(request.packets) == 4  # two overlapped packets and two joined pauses
    outs = gate.separated(request.id, None)
    assert [o.reason for o in outs] == [
        "silenced_overlap",
        "kept_mix_tse_failed",
    ] + ["silenced_no_voice"] * 3  # the pauses, late: logged, not forwarded


def test_consecutive_requests_leave_in_microphone_order():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = dict(guest_asd=0.9, others_talking=True)
    solo = dict(guest_asd=0.9, guest_voice=0.8)
    run(gate, [sig(i, **over) for i in range(TSE_HOP_PACKETS + 2)])
    run(gate, [sig(TSE_HOP_PACKETS + 2, **solo)])  # joins the second, still open stretch
    (first,) = gate.take_tse_requests()
    outs = gate.separated(first.id, b"\x00\x00" * (TSE_HOP_PACKETS * PACKET_BYTES // 2))
    assert [round(o.t / 0.08) for o in outs] == list(range(TSE_HOP_PACKETS))
    n = TSE_HOP_PACKETS + 3
    run(gate, [sig(n, **solo), sig(n + 1, **solo)])  # the second non-overlap packet closes it
    (second,) = gate.take_tse_requests()
    assert len(second.packets) == 4
    outs = gate.separated(second.id, b"\x00\x00" * (2 * PACKET_BYTES))
    assert [round(o.t / 0.08) for o in outs] == list(range(TSE_HOP_PACKETS, n + 2))
    assert [o.reason for o in outs][-1] == "kept_confirmed"


def test_a_changed_owner_silences_a_pending_repair_and_ignores_its_late_result():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(2)])
    run(gate, [sig(2 + i, guest_asd=0.9, guest_voice=0.8) for i in range(3)])
    (request,) = gate.take_tse_requests()
    outs = gate.set_owner(9)
    assert [(round(o.t / 0.08), o.reason) for o in outs] == [
        (i, "silenced_owner_changed") for i in range(5)
    ]
    assert not any(any(o.pcm) for o in outs) and not any(o.forward for o in outs)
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
    # The guest's face is silent (ASD 0.2: vetoes drop the onsets) or unclear (ASD 0.5: the hold
    # limit drops them).
    for asd, reason in ((0.2, "silenced_guest_silent"), (0.5, "silenced_unconfirmed")):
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
            + span(30, guest_asd=asd)
            + span(6, speech=False)
        )
        outs = drive(gate, script, native)
        assert native.lost == 0
        assert native.pending <= 1  # no net backlog once the companion's utterance is over
        reasons = [o.reason for o in outs]
        # The evidence stays countable for the decision log. Since the ASD lag (2026-11-30) a
        # silent face drops an onset after four vetoes, so a phrase's last packets settle as
        # unconfirmed: silence either way.
        assert sum(r in (reason, "silenced_unconfirmed") for r in reasons) == 30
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


# FilteredTrack.MAX_PENDING 32 minus a margin: a release is at most one stretch and what waits
# behind it, TSE_HOP_PACKETS + TSE_MAX_WAIT_PACKETS (12 + 18 since 2026-12-04; 12 + 14 before).
FITS_NATIVE = 30


def test_a_tse_result_that_never_comes_releases_bounded_bursts_while_the_guest_talks_on():
    # Issue 2: continuous overlap, BSRNN never answers. Every packet still leaves within a bounded
    # time, no single release overflows the native input, and nothing is lost there.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    native = NativeInput(started=True)
    over = dict(guest_asd=0.9, others_talking=True, guest_voice=0.6)
    returned_at, bursts = {}, []
    for i in range(120):
        outs = gate.step(sig(i, **over))
        gate.take_tse_requests()  # requested, never answered
        native.push(outs)
        native.tick()
        bursts.append(sum(o.forward for o in outs))
        for o in outs:
            returned_at[round(o.t / 0.08)] = i
    assert max(bursts) <= FITS_NATIVE
    assert native.lost == 0 and native.max_pending <= FITS_NATIVE
    waited = [returned_at[i] - i for i in range(120 - FITS_NATIVE)]
    assert max(waited) <= FITS_NATIVE  # bounded wait: nothing is stuck behind a lost request


def test_speech_queued_behind_a_slow_separation_never_overflows_the_native_input():
    # The reviewer's probe: 12 overlapped packets, then the guest talks on alone while BSRNN runs
    # into the driver's timeout. The core gives up after TSE_MAX_WAIT_PACKETS; the late result
    # is stale.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    native = NativeInput(started=True)
    drive(
        gate,
        [
            sig(i, guest_asd=0.9, others_talking=True, guest_voice=0.6)
            for i in range(TSE_HOP_PACKETS)
        ],
        native,
    )
    (request,) = gate.take_tse_requests()
    solo = [sig(TSE_HOP_PACKETS + i, guest_asd=0.9, guest_voice=0.8) for i in range(25)]
    outs = drive(gate, solo, native)
    assert native.lost == 0 and native.max_pending <= FITS_NATIVE
    assert [o.reason for o in outs][:TSE_HOP_PACKETS] == ["kept_mix_tse_failed"] * TSE_HOP_PACKETS
    assert [round(o.t / 0.08) for o in outs] == list(range(TSE_HOP_PACKETS + 25))  # microphone order
    assert gate.separated(request.id, None) == []  # the driver's late answer is stale


def test_a_stretch_closing_while_another_request_is_in_flight_waits_for_it():
    # Until 2026-12-04 such a stretch left as if its separation failed (the mix); since the
    # look-ahead it waits, and only the wait cap (TSE_MAX_WAIT_PACKETS) gives a request up.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = dict(guest_asd=0.9, others_talking=True)
    run(gate, [sig(i, **over) for i in range(2 * TSE_HOP_PACKETS)])
    (first,) = gate.take_tse_requests()
    assert gate.take_tse_requests() == []  # at most one request in flight
    answer = b"\x07\x00" * (TSE_HOP_PACKETS * PACKET_BYTES // 2)
    outs = gate.separated(first.id, answer)
    assert [o.reason for o in outs] == ["separated"] * TSE_HOP_PACKETS  # the second still waits
    (second,) = gate.take_tse_requests()
    assert second.packets == tuple(pcm(TSE_HOP_PACKETS + i) for i in range(TSE_HOP_PACKETS))
    outs = gate.separated(second.id, answer)
    assert [o.reason for o in outs] == ["separated"] * TSE_HOP_PACKETS
    assert [round(o.t / 0.08) for o in outs] == list(range(TSE_HOP_PACKETS, 2 * TSE_HOP_PACKETS))


def test_waiting_behind_an_unanswered_request_is_capped():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(3)])
    run(gate, [sig(3 + i, speech=False) for i in range(3)])  # the stretch closes: requested
    (request,) = gate.take_tse_requests()
    solo = dict(guest_asd=0.9, guest_voice=0.8)
    i, outs = 6, []
    while not outs and i < 40:
        outs = gate.step(sig(i, **solo))
        i += 1
    # the closing pause (packet 5) and the guest's packets 6.. wait behind the request
    assert 1 + (i - 6) == TSE_MAX_WAIT_PACKETS
    assert [o.reason for o in outs][:3] == ["kept_mix_tse_failed"] * 3
    assert gate.separated(request.id, b"\x00\x00" * (5 * PACKET_BYTES // 2)) == []


def test_a_short_gap_does_not_split_an_overlap_stretch():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = dict(guest_asd=0.9, others_talking=True, guest_voice=0.6)
    solo = dict(guest_asd=0.9, guest_voice=0.8)
    script = (
        [sig(0, **over)]
        + [sig(1, **solo)]  # the companion's mouth paused for one packet
        + [sig(2, **over)]
        + [sig(3, **solo), sig(4, **solo)]  # two-packet gap stays inside the stretch
        + [sig(5, **over)]  # the 6th packet closes the hop
    )
    run(gate, script)
    (request,) = gate.take_tse_requests()
    assert request.packets == tuple(pcm(i) for i in range(TSE_HOP_PACKETS))


def utterance(gate, asd, **kw):
    """Steps one utterance (then a pause); returns the Outs of its packets, in order."""
    voice = kw.pop("voice", None)
    signals = [
        sig(i, guest_asd=a, guest_voice=None if voice is None else voice[i], **kw)
        for i, a in enumerate(asd)
    ]
    pause = [sig(len(asd) + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = run(gate, [*signals, *pause])
    return [o for o in outs if round(o.t / 0.08) < len(asd)]


def test_with_a_voiceprint_the_measured_da_ramp_passes_from_its_first_packet():
    # Issue 3: the voice score is reset at every pause, so a word onset is judged on lagging ASD.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(gate, [0.40, 0.55, 0.72, 0.96, 0.9])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(5)]
    assert all(o.accepted for o in outs)


def test_with_a_voiceprint_a_stale_asd_onset_passes_from_its_first_packet():
    # Owner's pick 2026-12-05: ONSET_ASD_LAG_PACKETS (6) keeps packet 0 too (xfail until then).
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(gate, [0.06, 0.2, 0.29, 0.95, 0.96, 0.97])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(6)]


def test_a_hidden_guests_short_word_passes_once_its_voice_matches():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(
        gate, [None] * 5, guest_visible=False, voice=[None, None, None, 0.8, 0.8]
    )  # the first voice score exists ~0.3 s into the word
    assert [o.pcm for o in outs] == [pcm(i) for i in range(5)]
    assert {o.reason for o in outs} == {"kept_voice_hidden"}


def test_a_companions_utterance_with_a_rejected_voice_is_dropped():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(gate, [0.5] * 8, voice=[None, None, None, 0.2, 0.2, 0.2, 0.2, 0.2])
    assert len(outs) == 8 and not any(o.accepted for o in outs)
    assert {o.reason for o in outs} == {"silenced_other_voice"}


STALE_SILENT = {"voice_fresh": False, "voice_silent_face": True}


def test_a_voice_reject_scored_over_a_silent_guest_face_before_the_onset_does_not_drop_it():
    # 2026-12-05: 97 onset packets were dropped as another voice within the first 12 speech packets
    # of a phrase, where no fresh score can exist: the score was from the audio before the pause.
    # When that audio was heard over the guest's silent face it was somebody else: the guest's
    # own onset over moving lips is no longer dropped on it; a fresh reject still drops it.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    stale = utterance(gate, [0.9] * 4, voice=[0.2] * 4, **STALE_SILENT)
    assert [o.reason for o in stale] == ["kept_asd"] * 2 + ["kept_confirmed"] * 2
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    fresh = utterance(gate, [0.9] * 4, voice=[0.2] * 4)
    assert {o.reason for o in fresh} == {"silenced_other_voice"}


def test_a_stale_reject_scored_over_moving_lips_still_drops_the_onset():
    # Review of the fix (2026-12-05): a companion talking over the guest's moving lips, chopped
    # by the VAD into runs too short for a fresh score, must stay cut (gate-113718-32 pattern).
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(gate, [0.9] * 5, voice=[0.12] * 5, voice_fresh=False)
    assert len(outs) == 5 and not any(o.accepted for o in outs)
    assert {o.reason for o in outs} == {"silenced_other_voice"}


def test_chopped_companion_runs_over_moving_lips_stay_cut():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    signals, t = [], 0
    for _ in range(5):  # five 5-packet runs with 2-packet gaps, a stale reject over moving lips
        signals += [
            sig(t + i, guest_asd=0.9, guest_voice=0.12, voice_fresh=False) for i in range(5)
        ]
        signals += [sig(t + 5 + i, speech=False) for i in range(2)]
        t += 7
    outs = run(gate, signals)
    assert not any(o.accepted for o in outs)


def test_a_stale_silent_face_reject_still_leaves_a_silent_guest_face_to_the_vetoes():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(gate, [0.1] * 6, voice=[0.2] * 6, **STALE_SILENT)
    assert len(outs) == 6 and not any(o.accepted for o in outs)
    assert "silenced_other_voice" not in {o.reason for o in outs}


def test_the_hold_limit_releases_an_onset_over_a_stale_silent_face_reject():
    # `_lips_moved` (review I2): one packet of moving lips, the rest uncertain, settles at the
    # hold limit; a stale reject scored over a silent face does not block it, a fresh one does.
    asd = [0.75] + [0.5] * 8
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    stale = utterance(gate, asd, voice=[0.2] * 9, **STALE_SILENT)
    assert stale[0].accepted and stale[0].reason == "kept_hold_limit"
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    fresh = utterance(gate, asd, voice=[0.2] * 9)
    assert not any(o.accepted for o in fresh)


def test_a_stale_match_still_releases_the_onset():
    # Only rejects and contradictions look at freshness; a carried match keeps releasing an onset.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(gate, [0.5] * 3, voice=[0.8] * 3, voice_fresh=False)
    assert outs[0].accepted and outs[0].reason == "kept_voice"


def test_a_stale_match_does_not_count_against_the_voiceprint():
    # Review M2: the guest spoke, a companion follows within a short pause over the guest's
    # silent face; the guest's carried match is not evidence that the voiceprint is wrong.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    stale = sig(0, guest_asd=0.1, guest_voice=0.8, voice_fresh=False)
    fresh = sig(1, guest_asd=0.1, guest_voice=0.8)
    assert gate.contradicts_voiceprint(stale) is False
    assert gate.contradicts_voiceprint(fresh) is True
    # Review of D (2026-12-05): a carried match that was scored over the guest's silent face is
    # exactly a contradiction (the enrolled voice heard while the face was silent): it counts.
    silent = sig(2, guest_asd=0.1, guest_voice=0.8, voice_fresh=False, voice_silent_face=True)
    assert gate.contradicts_voiceprint(silent) is True


def test_a_silent_face_onset_is_dropped_at_the_hold_limit():
    # Two vetoes until 2026-11-30, four until 2026-12-05; with ONSET_ASD_LAG_PACKETS (6) the
    # hold limit (6 packets after the first with evidence) drops a silent face's onset first.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    first = run(gate, [sig(0, guest_asd=0.5)])
    waiting = run(gate, [sig(i, guest_asd=0.1) for i in range(1, 6)])
    dropped = run(gate, [sig(6, guest_asd=0.1)])
    assert first == [] and waiting == []
    assert [o.reason for o in dropped] == ["silenced_unconfirmed"] * 7


def test_an_overlap_during_a_held_onset_follows_rule_6_without_tse():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = run(gate, [sig(0, guest_asd=0.5), sig(1, guest_asd=0.9, others_talking=True)])
    assert [(o.accepted, o.reason) for o in outs] == [
        (False, "silenced_overlap"),
        (True, "kept_mix_overlap"),
    ]


def test_an_overlap_during_a_held_onset_goes_to_tse_with_the_held_audio():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = [sig(1 + i, guest_asd=0.9, others_talking=True) for i in range(TSE_HOP_PACKETS - 1)]
    assert run(gate, [sig(0, guest_asd=0.5), *over]) == []
    (request,) = gate.take_tse_requests()
    assert request.packets == tuple(pcm(i) for i in range(TSE_HOP_PACKETS))


def test_a_held_onset_never_exceeds_the_hold_limit():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = run(gate, [sig(i, guest_asd=0.5) for i in range(HOLD_MAX_PACKETS + 3)])
    assert [o.reason for o in outs] == ["silenced_unconfirmed"] * (HOLD_MAX_PACKETS + 1)
    assert [o.forward for o in outs] == [False] * HOLD_MAX_PACKETS + [True]  # late: log only


def test_before_the_voiceprint_a_companion_around_the_guests_word_is_silenced():
    # Issue 4, the reviewer's probe: in one VAD span the companion talks 1.5 s, the guest
    # answers "dạ", the companion goes on 2 s. Only the guest's word may pass.
    gate = VoiceGate()
    gate.reset(7)
    who, script = [], []

    def add(name, n, **kw):
        for _ in range(n):
            who.append(name)
            script.append(sig(len(script), **kw))

    add("companion", 19, guest_asd=0.1, others_talking=True)
    for a in (0.4, 0.55, 0.72, 0.96, 0.9):
        add("guest", 1, guest_asd=a)
    add("companion", 25, guest_asd=0.1, others_talking=True)
    outs = run(gate, [*script, sig(len(script), speech=False)])
    kept = [who[round(o.t / 0.08)] for o in outs if o.accepted]
    assert kept.count("guest") == 5
    assert kept.count("companion") <= 0.1 * 44


def test_after_a_rule_2_release_a_companion_with_a_silent_guest_face_is_silenced():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [sig(0, guest_asd=0.9), sig(1, guest_asd=0.9)])
    outs = run(gate, [sig(2 + i, guest_asd=0.1, others_talking=True) for i in range(3)])
    # (the first one's silence is not sent while the released onset is still queued natively;
    # since 2026-12-08 it still comes back, for the log only)
    assert [(o.accepted, o.reason) for o in outs] == [(False, "silenced_overlap")] * 3
    assert [o.forward for o in outs] == [False, True, True]


def test_four_silent_face_packets_end_a_release_and_hold_a_new_utterance():
    # Changed 2026-11-16: after the release a silent guest face is silence, alone or not.
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [sig(0, guest_asd=0.9), sig(1, guest_asd=0.9)])
    low = by_packet(run(gate, [sig(2 + i, guest_asd=0.1) for i in range(3)]))
    assert low and {o.reason for o in low.values()} == {"silenced_guest_silent"}
    assert not any(o.accepted for o in low.values())
    still = VoiceGate()  # three are a pause in the guest's turn
    still.reset(7)
    run(still, [sig(0, guest_asd=0.9), sig(1, guest_asd=0.9)])
    run(still, [sig(2 + i, guest_asd=0.1) for i in range(3)])
    assert still.step(sig(5, guest_asd=0.9))[0].reason == "kept_confirmed"
    (fourth,) = gate.step(sig(5, guest_asd=0.1))
    assert fourth.reason == "silenced_guest_silent"
    assert gate.step(sig(6, guest_asd=0.9)) == []  # the fourth ended it: a new onset is held


def lips(i, voice=None, asd=0.95, **kw):
    """The guest's mouth moves (high ASD) while somebody speaks."""
    return sig(i, guest_asd=asd, guest_voice=voice, **kw)


def test_a_held_onset_survives_a_short_pause_and_the_guests_words_leave_in_order():
    # With a voiceprint a pause of up to PHRASE_GAP_PACKETS inside a held onset waits with it.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    first = [lips(0), lips(1, asd=0.5)]  # one confirmation
    pause = [sig(2 + i, speech=False) for i in range(PHRASE_GAP_PACKETS - 1)]
    start = 2 + PHRASE_GAP_PACKETS - 1
    assert run(gate, [*first, *pause]) == []
    outs = gate.step(lips(start))  # the second confirmation, the sixth held packet
    assert [round(o.t / 0.08) for o in outs] == list(range(start + 1))
    kept = [o for o in outs if o.accepted]
    assert [o.pcm for o in kept] == [pcm(0), pcm(1), pcm(start)]
    assert {o.reason for o in kept} == {"kept_asd"}
    assert {o.reason for o in outs if not o.accepted} == {"silenced_no_voice"}


def test_a_short_phrase_with_one_confirmation_is_released_when_it_ends():
    # User decision 2026-11-11: short words ("dạ", "Kem") are accepted on ASD; since 2026-11-16
    # one packet of high ASD is enough when the phrase ends undecided (was `kept_asd_short`).
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    word = [lips(0), lips(1, asd=0.5)]
    pause = [sig(2 + i, speech=False) for i in range(PHRASE_GAP_PACKETS)]
    outs = run(gate, [*word, *pause])
    assert outs == []  # the phrase may still go on
    outs = gate.step(sig(2 + PHRASE_GAP_PACKETS, speech=False))
    kept = [o for o in outs if o.accepted]
    assert [o.pcm for o in kept] == [s.pcm for s in word]
    assert {o.reason for o in kept} == {"kept_phrase_end"}


def test_a_short_phrase_without_high_asd_is_dropped():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(gate, [0.5, 0.6, 0.5])
    assert [o.reason for o in outs] == ["silenced_unconfirmed"] * 3


def test_the_measured_guest_score_floor_is_not_another_voice():
    # Live logs 2026-11-11: the guest's own 1 s score has p5 0.42; other voices reach 0.32.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = run(gate, [lips(0, voice=0.40), lips(1, voice=0.40), lips(2, voice=0.40)])
    assert [o.reason for o in outs] == ["kept_asd"] * 2 + ["kept_confirmed"]


def test_a_voice_score_at_the_reject_threshold_is_another_voice():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert gate.step(lips(0, voice=0.25))[0].reason == "silenced_other_voice"


def test_the_enrolled_voice_over_a_silent_guest_face_contradicts_the_voiceprint():
    gate = VoiceGate()
    gate.reset(7)
    silent_face = sig(0, guest_asd=0.1, guest_voice=0.8)
    assert not gate.contradicts_voiceprint(silent_face)  # no voiceprint yet
    ready(gate)
    assert gate.contradicts_voiceprint(silent_face)
    assert not gate.contradicts_voiceprint(sig(0, guest_asd=0.9, guest_voice=0.8))
    assert not gate.contradicts_voiceprint(sig(0, guest_asd=0.1, guest_voice=0.5))
    assert not gate.contradicts_voiceprint(sig(0, guest_asd=0.1, guest_voice=0.8, playing=True))
    assert not gate.contradicts_voiceprint(sig(0, guest_asd=None, guest_voice=0.8))
    assert not gate.contradicts_voiceprint(
        sig(0, guest_asd=0.1, guest_voice=0.8, guest_visible=False)
    )


def test_a_pause_inside_a_held_phrase_leaves_in_microphone_order():
    # The driver matches Outs to packets by time: an Out may never overtake an earlier packet.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    word = [lips(0), lips(1, asd=0.5)]
    pause = [sig(2 + i, speech=False, guest_asd=0.95) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = run(gate, [*word, *pause])
    # (the pause that ends the phrase is on-time silence, not sent to pay back the late word;
    # since 2026-12-08 it still comes back, for the log only)
    assert [round(o.t / 0.08) for o in outs] == list(range(3 + PHRASE_GAP_PACKETS))
    assert [o.reason for o in outs] == (
        ["kept_phrase_end"] * 2 + ["silenced_no_voice"] * (PHRASE_GAP_PACKETS + 1)
    )
    assert not any(o.forward for o in outs[2:])  # late or debt silence is for the log only


# Rule 1 with a voiceprint, changed 2026-11-11 (live lip test while Trend spoke, session
# 16:56:57): Light-ASD is high when the guest's lips move over Trend's voice or another voice,
# so a barge-in onset waits for a voice score, like every other onset.


# Lip sync (SyncNet) left the per-packet decisions (2026-11-16, voice gate reduction: no window
# <= 0.8 s kept 95 % of guest speech and rejected 85 % of moving-lip negatives); enrolment keeps
# the 1.52 s check.


def by_packet(outs):
    """Packet index -> Out (on-time silence may be dropped to pay back late audio)."""
    return {round(o.t / 0.08): o for o in outs}


def over(i, **kw):
    return sig(i, guest_asd=0.95, others_talking=True, **kw)


def pause(i, n=3):
    return [sig(i + k, speech=False) for k in range(n)]


def stretch_outs(gate, packets, answer=b"\x05\x00" * (PACKET_BYTES // 2)):
    """Runs overlapped packets and a closing pause, then answers the TSE request."""
    run(gate, packets)
    run(gate, pause(len(packets)))
    (request,) = (
        gate.take_tse_requests()
    )  # the pauses join the stretch: it is longer than `packets`
    return gate.separated(request.id, answer * len(request.packets))


def test_the_joined_packet_that_was_accepted_on_its_own_evidence_still_leaves():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    # an uncertain voice over an unclear guest face goes to separation
    run(gate, [sig(i, guest_asd=0.5, others_talking=True) for i in range(2)])
    run(gate, [sig(2, guest_asd=0.9, guest_voice=0.8)])  # the guest alone: joins the stretch
    run(gate, pause(3, 2))
    (request,) = gate.take_tse_requests()
    outs = gate.separated(request.id, None)  # the separation failed
    by = {round(o.t / 0.08): o for o in outs}
    assert [by[i].reason for i in (0, 1)] == ["silenced_overlap"] * 2
    assert by[2].accepted and by[2].pcm == pcm(2)


# 2026-11-12 (user go-ahead): the voice score rejected the guest's own short answers (11:08: the
# answer "mang đi" was cut twice at voice 0.27-0.33). `voice_reject` goes to 0.25.


def test_a_voice_score_of_0_28_is_not_another_voice():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = run(gate, [lips(0, voice=0.28), lips(1, voice=0.28)])
    assert [o.reason for o in outs] == ["kept_asd"] * 2


# Voice gate reduction (2026-11-16, design approach C): an onset is held at most
# `HOLD_MAX_PACKETS` (0.48 s) and released on the first decisive evidence: a voice match, or
# `confirm_packets` packets of high guest ASD with nobody else talking. At the hold limit, or when
# the phrase ends undecided, it is released if one held packet had high ASD and none a silent-face
# veto, a voice reject or another face talking; otherwise dropped. After the release every packet
# is checked on its own. Lip sync no longer takes part in these decisions.


def test_two_confirmed_packets_release_the_onset_from_its_first_word():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.step(sig(0, guest_asd=0.9)) == []
    outs = gate.step(sig(1, guest_asd=0.9))
    assert [(o.pcm, o.accepted, o.reason) for o in outs] == [
        (pcm(0), True, "kept_asd"),
        (pcm(1), True, "kept_asd"),
    ]


def test_an_onset_without_decision_is_released_at_the_hold_limit_when_its_lips_moved():
    # One packet of high ASD (one confirmation); ASD unknown on the others.
    gate = VoiceGate()
    gate.reset(7)
    asd = [0.9] + [None] * HOLD_MAX_PACKETS
    returned = {}
    for i, a in enumerate(asd):
        for o in gate.step(sig(i, guest_asd=a)):
            returned[round(o.t / 0.08)] = (i, o)
    assert sorted(returned) == list(range(HOLD_MAX_PACKETS + 1))
    assert all(o.accepted and o.reason == "kept_hold_limit" for _, o in returned.values())
    assert max(i for i, _ in returned.values()) == HOLD_MAX_PACKETS  # at the 7th packet
    assert HOLD_MAX_PACKETS == 6  # 0.48 s


def test_a_still_guest_face_never_releases_at_the_hold_limit():
    gate = VoiceGate()
    gate.reset(7)
    outs = run(gate, [sig(i, guest_asd=0.1) for i in range(HOLD_MAX_PACKETS + 1)])
    assert outs and not any(o.accepted for o in outs)


def test_an_onset_with_another_face_talking_is_not_released_at_the_hold_limit():
    gate = VoiceGate()
    gate.reset(7)
    script = [sig(i, guest_asd=0.5, others_talking=True) for i in range(HOLD_MAX_PACKETS + 1)]
    outs = run(gate, [*script, sig(HOLD_MAX_PACKETS + 1, speech=False)])
    speech = [o for o in outs if round(o.t / 0.08) <= HOLD_MAX_PACKETS]
    assert len(speech) == HOLD_MAX_PACKETS + 1 and not any(o.accepted for o in speech)
    assert {o.reason for o in speech} <= {"silenced_overlap", "silenced_unconfirmed"}


def test_a_short_phrase_without_any_high_asd_is_dropped():
    gate = VoiceGate()
    gate.reset(7)
    word = [sig(i, guest_asd=0.5) for i in range(3)]
    after = [sig(3 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = [o for o in run(gate, [*word, *after]) if round(o.t / 0.08) < 3]
    assert [o.reason for o in outs] == ["silenced_unconfirmed"] * 3


def test_with_a_voiceprint_asd_releases_before_any_voice_score():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert gate.step(sig(0, guest_asd=0.9)) == []
    outs = gate.step(sig(1, guest_asd=0.9))
    assert [o.reason for o in outs] == ["kept_asd"] * 2


def test_lips_over_a_hidden_companion_pass_until_the_voice_score_rejects():
    # Accepted leak (design 2026-11-16): ASD is high when the guest's lips move over another
    # voice; the voiceprint stops it once the phrase has a score (~1 s).
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    script = [sig(i, guest_asd=0.9, guest_voice=None if i < 12 else 0.1) for i in range(14)]
    outs = by_packet(run(gate, script))
    assert all(outs[i].accepted for i in range(12))
    # (on-time silence may be dropped while the native input still plays the late onset)
    assert all(outs[i].reason == "silenced_other_voice" for i in (12, 13) if i in outs)
    assert 13 in outs and not any(outs[i].accepted for i in (12, 13) if i in outs)
    assert gate.step(sig(14, guest_asd=0.9)) == []  # a new onset, held


# Controller ruling 2026-11-16: the 0.48 s limit counts from the first held packet with evidence
# (a guest ASD value; for a barge-in with a voiceprint, its voice score). Without evidence the onset
# waits as the old core did, at most `HOLD_WAIT_MAX_PACKETS`, the oldest leaving as hold limit.


def test_a_phrase_start_without_asd_waits_and_is_released_when_asd_arrives():
    gate = VoiceGate()
    gate.reset(7)
    script = [sig(i, guest_asd=None) for i in range(9)] + [
        sig(9 + i, guest_asd=0.9) for i in (0, 1)
    ]
    outs = by_packet(run(gate, script))
    assert sorted(outs) == list(range(11)) and all(o.accepted for o in outs.values())


def test_a_phrase_start_without_asd_keeps_the_newest_1_9_s():
    gate = VoiceGate()
    gate.reset(7)
    script = [sig(i, guest_asd=None) for i in range(30)] + [
        sig(30 + i, guest_asd=0.9) for i in (0, 1)
    ]
    outs = by_packet(run(gate, script))
    assert HOLD_WAIT_MAX_PACKETS == 24  # 1.9 s, as the old core held
    assert [outs[i].reason for i in range(6)] == ["silenced_hold_limit"] * 6
    assert all(outs[i].accepted for i in range(6, 32))


# The driver marks a potential word start explicitly, independently of legacy VAD scores.
def quiet(i, *, lead=False, **kw):
    return sig(i, speech=False, rms_dbfs=-43.0 if lead else -96.0, **kw)


def test_a_buffered_word_start_leaves_with_the_released_utterance():
    gate = VoiceGate()
    gate.reset(7)
    first = run(gate, [quiet(0), quiet(1, lead=True), quiet(2, lead=True)])
    assert [(o.t, o.accepted, o.reason) for o in first] == [(0.0, False, "silenced_no_voice")]
    outs = run(gate, [sig(3 + i, guest_asd=0.9) for i in range(3)])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(1, 6)]  # in microphone order
    assert [o.reason for o in outs[:2]] == ["kept_lead_in"] * 2
    assert all(o.accepted and o.forward for o in outs)
    assert outs[0].late and outs[1].late


def test_at_most_two_packets_before_the_onset_are_kept():
    gate = VoiceGate()
    gate.reset(7)
    held = run(gate, [quiet(0, lead=True), quiet(1, lead=True), quiet(2, lead=True)])
    assert [(o.t, o.accepted, o.late, o.forward) for o in held] == [(0.0, False, True, False)]
    outs = run(gate, [sig(3 + i, guest_asd=0.9) for i in range(3)])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(1, 6)]
    assert [o.reason for o in outs[:2]] == ["kept_lead_in"] * 2


def test_the_word_start_is_silence_when_the_utterance_is_not_released():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [quiet(0, lead=True), quiet(1, lead=True)])
    outs = run(gate, [sig(2, guest_asd=0.4), sig(3, guest_asd=0.4), quiet(4)])
    assert not any(o.accepted for o in outs)
    assert [o.t for o in outs if o.forward] == [0.32]  # only the on-time pause is sent on


def test_no_word_start_or_another_face_talking_keeps_on_time_silence():
    for kw in (dict(vad=0.99), dict(lead=True, others_talking=True)):
        gate = VoiceGate()
        gate.reset(7)
        (out,) = gate.step(quiet(0, **kw))
        assert (out.t, out.accepted, out.late, out.reason) == (
            0.0,
            False,
            False,
            "silenced_no_voice",
        )


def test_a_packet_without_a_vad_probability_is_on_time_silence_as_before():
    gate = VoiceGate()
    gate.reset(7)
    (out,) = gate.step(sig(0, speech=False))
    assert (out.late, out.reason) == (False, "silenced_no_voice")


def test_the_word_start_is_silence_before_an_overlap():
    other = VoiceGate()
    other.reset(7)
    ready(other, tse=True)
    run(other, [quiet(0, lead=True), quiet(1, lead=True)])
    outs = run(other, [sig(2, guest_asd=0.9, guest_voice=0.6, others_talking=True)])
    assert [(o.t, o.accepted) for o in outs] == [(0.0, False), (0.08, False)]


def test_a_changed_owner_silences_the_waiting_word_start():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [quiet(0, lead=True)])
    outs = gate.set_owner(9)
    assert [(o.t, o.accepted, o.forward) for o in outs] == [(0.0, False, False)]
    outs = run(gate, [sig(1 + i, guest_asd=0.9) for i in range(3)])
    assert "kept_lead_in" not in [o.reason for o in outs]


def test_a_word_start_over_a_lagging_silent_face_is_kept():
    # Voice gate reduction 2026-11-16 kept such a word start silent; the ASD lag (owner decision
    # 2026-11-30) keeps it when the next ASD_LAG_PACKETS packets show moving lips.
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [quiet(0, lead=True, guest_asd=0.25), quiet(1, lead=True, guest_asd=0.4)])
    outs = run(gate, [sig(2 + i, guest_asd=0.9) for i in range(2)])
    assert [(o.t, o.accepted, o.reason) for o in outs[:2]] == [
        (0.0, True, "kept_lead_in"),
        (0.08, True, "kept_lead_in"),
    ]
    assert [o.pcm for o in outs] == [pcm(i) for i in range(4)]


def test_with_a_voiceprint_the_word_start_follows_the_held_onset():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    run(gate, [quiet(0, lead=True)])
    outs = run(gate, [sig(1, guest_asd=0.9, guest_voice=0.8)])
    assert [(o.t, o.accepted, o.reason) for o in outs] == [
        (0.0, True, "kept_lead_in"),
        (0.08, True, "kept_voice"),
    ]
    rejected = VoiceGate()
    rejected.reset(7)
    ready(rejected)
    run(rejected, [quiet(0, lead=True)])
    outs = run(rejected, [sig(1, guest_asd=0.9, guest_voice=0.1)])
    assert not any(o.accepted for o in outs)


def test_an_overlap_in_another_voice_is_silenced_in_the_mix_without_tse():
    # Final review 2026-11-16, gate-113718-32.jsonl: a companion talks while the guest's lips
    # move (ASD 0.76-0.98) and the voice heard scores 0.04-0.21 against the guest's voiceprint.
    # Without TSE the mix would carry the companion's words: silence, as main's vetoes did.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=False)
    over = dict(guest_asd=0.9, others_talking=True)
    outs = run(
        gate,
        [
            sig(0, **over, guest_voice=0.1),
            sig(1, **over, guest_voice=0.25),
            sig(2, **over, guest_voice=None),
            sig(3, **over, guest_voice=0.4),
        ],
    )
    assert [(o.accepted, o.reason) for o in outs] == [
        (False, "silenced_other_voice"),
        (False, "silenced_other_voice"),
        (True, "kept_mix_overlap"),
        (True, "kept_mix_overlap"),
    ]
    assert not any(outs[0].pcm) and outs[3].pcm == pcm(3)


def test_a_failed_separation_silences_the_mix_in_another_voice():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = dict(guest_asd=0.9, others_talking=True)
    run(
        gate,
        [
            sig(0, **over, guest_voice=0.1),
            sig(1, **over, guest_voice=None),
            sig(2, **over, guest_voice=0.4),
        ]
        + [sig(3 + i, speech=False) for i in range(3)],
    )
    (request,) = gate.take_tse_requests()
    outs = gate.separated(request.id, None)
    assert [(o.accepted, o.reason) for o in outs][:3] == [
        (False, "silenced_other_voice"),
        (True, "kept_mix_tse_failed"),
        (True, "kept_mix_tse_failed"),
    ]
    assert not any(outs[0].pcm)


# ASD lags the guest's words (owner decision 2026-11-30, cách 1): kiosk logs 2026-11-30, 69
# utterances: at the first packet the guest ASD median was 0.41 and 46 % were <= asd_reject; at
# 160 ms 0.92. 22 utterances (31 %) lost 80-800 ms of their start ("Thanh toán" heard as
# "Toán"). A silent face that Trend did not play over counts only when the ASD of the next
# ASD_LAG_PACKETS packets is also silent.


def test_the_lagging_asd_of_a_word_start_does_not_cut_it():
    from trendcoffee.voice_gate import ASD_LAG_PACKETS

    assert ASD_LAG_PACKETS == 2
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [0.1, 0.2, 0.9, 0.95, 0.97])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(5)]
    assert all(o.accepted for o in outs)


def test_the_lagging_asd_rescues_a_word_start_after_the_voiceprint_too():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = utterance(gate, [0.25, 0.1, 0.92, 0.96, 0.97])
    assert all(o.accepted for o in outs)


def test_a_short_word_with_a_lagging_first_packet_passes_at_the_phrase_end():
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [0.2, 0.8])
    assert [(o.accepted, o.reason) for o in outs] == [(True, "kept_phrase_end")] * 2


def test_a_silent_face_still_drops_the_onset_once_the_lag_is_over():
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [0.1] * 12)
    assert len(outs) == 12 and not any(o.accepted for o in outs)


def test_a_guest_onset_whose_lips_move_at_the_sixth_packet_keeps_its_start():
    # 2026-12-05 live: the guest's ASD reached 0.5 within 4 packets in 90 % of phrases but up to
    # 9; ONSET_ASD_LAG_PACKETS (owner's pick, 6) keeps a start whose lips show at packet 5.
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [0.1] * 5 + [0.9] * 4)
    assert all(o.accepted for o in outs) and len(outs) == 9


def test_only_the_lag_before_moving_lips_is_kept():
    # A companion talks over the guest's silent face, then the guest starts with no pause: the
    # hold limit drops the first 7 packets; ONSET_ASD_LAG_PACKETS (6) bounds what may leave with
    # the guest's words (owner accepted up to 0.48 s, 2026-12-05; 0.16 s before).
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [0.1] * 7 + [0.9, 0.95, 0.97])
    assert [o.accepted for o in outs] == [False] * 7 + [True] * 3
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [0.1] * 6 + [0.9, 0.95, 0.97])  # the worst case: all six pass
    assert all(o.accepted for o in outs)


def test_unscored_packets_leave_with_the_guest_only_when_lips_move_soon_after():
    # Review of the onset allowance (2026-12-05): a visible guest without an ASD value is no veto
    # and no evidence, so an unscored prefix before a companion's words over the silent face used
    # to leave with the guest's words (17 of 17 here). Owner: bound it as the allowance is; an
    # unscored start whose next scores are the guest's moving lips still leaves (ruling 11-16).
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [None] * 8 + [0.1] * 6 + [0.9, 0.95, 0.97])
    assert [o.accepted for o in outs] == [False] * 8 + [True] * 9
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [None] * 10 + [0.9, 0.95])  # unscored, then the guest's lips
    assert all(o.accepted for o in outs) and len(outs) == 12


def test_unscored_packets_followed_by_moving_lips_or_matching_the_voice_still_pass():
    gate = VoiceGate()
    gate.reset(7)
    assert all(o.accepted for o in utterance(gate, [None, None, 0.9, 0.95]))
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert all(o.accepted for o in utterance(gate, [None] * 4, voice=[0.8] * 4))


def test_an_unscored_prefix_is_bounded_to_the_onset_allowance():
    # The allowance's window is ONSET_ASD_LAG_PACKETS (6): the packet 7 before the lips is cut as
    # unscored, the one 6 before them leaves with the guest's words (re-review, 2026-12-05).
    gate = VoiceGate()
    gate.reset(7)
    outs = utterance(gate, [None] * 4 + [0.1] * 3 + [0.9, 0.95])
    assert [o.accepted for o in outs] == [False] + [True] * 8
    assert outs[0].reason == "silenced_unscored"


def test_a_voice_match_release_keeps_the_guests_unscored_words():
    # Re-review of the unscored rule (2026-12-05, I-A): the onset is released on a voice match
    # over the phrase's newest second, then the guest's lips move. That match is evidence for the
    # phrase's unscored words: they leave (14 of 16 before the rule; the rule kept 3).
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    signals = [sig(i) for i in range(11)]
    signals += [sig(11, guest_asd=0.1), sig(12, guest_asd=0.1)]
    signals += [sig(13, guest_voice=0.8, voice_from=0.0)]  # the phrase's first second, heard
    signals += [sig(14 + i, guest_asd=0.9, guest_voice=0.8) for i in range(2)]
    signals += [sig(16 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = [o for o in run(gate, signals) if round(o.t / 0.08) < 16]
    assert [o.accepted for o in outs] == [True] * 11 + [False] * 2 + [True] * 3


def test_a_voice_match_vouches_only_for_the_unscored_packets_its_window_heard():
    # Second re-review M1 (owner's pick, 2026-12-05): unscored packets older than the second the
    # match was scored on are not vouched for; they leave only as the unscored rule allows.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    signals = [sig(i) for i in range(8)] + [sig(8 + i, guest_asd=0.1) for i in range(5)]
    signals += [sig(13, guest_asd=0.5, guest_voice=0.8, voice_from=4 * 0.08)]
    signals += [sig(14, guest_asd=0.9, guest_voice=0.8, voice_from=4 * 0.08)]
    signals += [sig(15 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = sorted((o for o in run(gate, signals) if round(o.t / 0.08) < 15), key=lambda o: o.t)
    assert [o.accepted for o in outs] == [False] * 4 + [True] * 11
    assert [o.reason for o in outs[:4]] == ["silenced_unscored"] * 4


def test_a_voice_match_without_its_window_vouches_for_no_unscored_packet():
    # A score that does not say what it heard (a log from before 2026-12-05) vouches for nothing.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    signals = [sig(i) for i in range(4)] + [sig(4, guest_asd=0.1), sig(5, guest_asd=0.1)]
    signals += [sig(6, guest_voice=0.8)] + [sig(7 + i, guest_asd=0.1) for i in range(6)]
    signals += [sig(13 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = sorted((o for o in run(gate, signals) if round(o.t / 0.08) < 4), key=lambda o: o.t)
    assert [o.reason for o in outs] == ["silenced_unscored"] * 4


def test_a_match_carried_from_the_previous_phrase_is_no_evidence_for_unscored_words():
    # A stale match (scored mostly before this speech run) releases the onset but says nothing
    # about this phrase's unscored words: a companion right after the guest's phrase is cut.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    signals = [sig(i) for i in range(4)] + [sig(4, guest_asd=0.1), sig(5, guest_asd=0.1)]
    signals += [sig(6, guest_voice=0.8, voice_fresh=False, voice_from=0.0)]
    signals += [sig(7 + i, guest_asd=0.1) for i in range(6)]
    signals += [sig(13 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = sorted((o for o in run(gate, signals) if round(o.t / 0.08) < 4), key=lambda o: o.t)
    assert [o.reason for o in outs] == ["silenced_unscored"] * 4


def test_an_undecided_voice_score_is_no_evidence_for_unscored_words():
    # A score between voice_reject and voice_match is no match: the unscored prefix is still cut.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    voice = [None] * 13 + [0.35] + [None] * 3
    outs = utterance(gate, [None] * 8 + [0.1] * 6 + [0.9, 0.95, 0.97], voice=voice)
    assert [o.accepted for o in outs] == [False] * 8 + [True] * 9


def test_a_scored_pause_does_not_cut_the_unscored_words_before_the_guests_lips():
    # Owner's pick (2026-12-05): only speech packets say whether the face that follows unscored
    # words is silent; the low ASD of a short pause before the guest's lips does not cut them.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    signals = [sig(i) for i in range(8)]
    signals += [sig(8 + i, speech=False, guest_asd=0.1, vad=0.1) for i in range(2)]
    signals += [sig(10, guest_asd=0.9), sig(11, guest_asd=0.95)]
    signals += [sig(12 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = [o for o in run(gate, signals) if round(o.t / 0.08) < 12]
    assert [o.accepted for o in outs] == [True] * 8 + [False] * 2 + [True] * 2


def test_the_unscored_rule_is_only_for_a_visible_guest():
    # A hidden guest's packet has no face to be silent: the rule does not cut it.
    gate = VoiceGate()
    gate.reset(7)
    signals = [sig(i, guest_visible=False) for i in range(3)]
    signals += [sig(3, guest_asd=0.1), sig(4, guest_asd=0.1), sig(5), sig(6)]
    signals += [sig(7, guest_asd=0.9), sig(8, guest_asd=0.95)]
    signals += [sig(9 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = [o for o in run(gate, signals) if round(o.t / 0.08) < 9]
    assert all(o.accepted for o in outs) and len(outs) == 9


# AV-MossFormer2 (2026-12-04): the guest's lips pick their words out of overlapped speech. A
# stretch also opens before the enrolment when the guest's lips are usable (`Signals.lips`); its
# request waits for LOOKAHEAD_PACKETS after the stretch, which the lip-conditioned separator reads.

AV_ANSWER = b"\x05\x00" * (PACKET_BYTES // 2)  # one packet of separated audio


def av(i, **kw):
    """An overlapped packet over the guest's moving lips, with usable lip crops."""
    return sig(i, **{"guest_asd": 0.9, "others_talking": True, "lips": True, **kw})


def request_after(gate, i):
    """Steps pauses from packet `i` until the TSE request leaves: an open stretch closes (at the
    third pause, which is its first look-ahead packet) and its look-ahead arrives."""
    for k in range(LOOKAHEAD_PACKETS + 3):
        gate.step(sig(i + k, speech=False))
        if requests := gate.take_tse_requests():
            (request,) = requests
            return request
    raise AssertionError("no TSE request after the look-ahead")


def test_overlap_without_enrolment_opens_a_stretch_when_lips_are_usable():
    gate = VoiceGate()
    gate.reset(7)
    assert run(gate, [av(i) for i in range(3)]) == []  # they wait in a stretch: no rule 6 mix
    request = request_after(gate, 3)
    assert request.packets[:3] == tuple(pcm(i) for i in range(3))


def test_overlap_without_enrolment_or_lips_keeps_rule_6():
    gate = VoiceGate()
    gate.reset(7)
    outs = run(gate, [av(0, lips=False), av(1, lips=False, guest_asd=0.5)])
    assert [o.reason for o in outs] == ["kept_mix_overlap", "silenced_overlap"]
    assert gate.take_tse_requests() == []


def test_a_request_waits_for_lookahead_packets():
    assert LOOKAHEAD_PACKETS == 3  # 0.24 s
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [av(i) for i in range(TSE_HOP_PACKETS)])  # the 6th packet closes the stretch
    for i in range(LOOKAHEAD_PACKETS):
        assert gate.take_tse_requests() == []
        gate.step(av(TSE_HOP_PACKETS + i))
    (request,) = gate.take_tse_requests()  # after packet 6 + 3
    assert request.lookahead == LOOKAHEAD_PACKETS
    assert request.packets == tuple(pcm(i) for i in range(TSE_HOP_PACKETS))
    # A stretch closed by the packet after it (here the third pause) counts that packet.
    other = VoiceGate()
    other.reset(7)
    run(other, [av(i) for i in range(3)] + pause(3))  # the stretch is packets 0-4; pkt 5 closes it
    run(other, pause(6, LOOKAHEAD_PACKETS - 2))  # packet 6 after it
    assert other.take_tse_requests() == []
    other.step(sig(5 + LOOKAHEAD_PACKETS - 1, speech=False))  # the 3rd packet after it (pkt 7)
    (request,) = other.take_tse_requests()
    assert len(request.packets) == 5 and request.lookahead == LOOKAHEAD_PACKETS


def test_a_stretch_without_usable_lips_is_requested_at_once():
    # Only the lip-conditioned separator reads the look-ahead: the voiceprint separator
    # (MossFormer2) serves a stretch without usable lips as it did before, without waiting.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(TSE_HOP_PACKETS)])
    (request,) = gate.take_tse_requests()
    assert request.lookahead == 0 and len(request.packets) == TSE_HOP_PACKETS


def test_a_closed_stretch_waits_for_the_previous_answer_instead_of_failing():
    gate = VoiceGate()
    gate.reset(7)
    # stretch 1 = packets 0-4 (closed by packet 5), stretch 2 = packets 6-10 (closed by 11)
    run(gate, [av(i) for i in range(3)] + pause(3) + [av(6 + i) for i in range(3)] + pause(9))
    (first,) = gate.take_tse_requests()
    run(gate, pause(12, 5))  # packets 11-16: stretch 2's look-ahead is complete
    assert gate.take_tse_requests() == []  # one at a time: it waits for the first answer
    outs = gate.separated(first.id, AV_ANSWER * len(first.packets), "av")
    assert [round(o.t / 0.08) for o in outs] == list(range(6))
    assert [o.reason for o in outs] == ["separated"] * 3 + ["silenced_no_voice"] * 3
    (second,) = gate.take_tse_requests()
    assert second.packets == tuple(pcm(6 + i) for i in range(5))
    outs = gate.separated(second.id, AV_ANSWER * len(second.packets), "av")
    assert [round(o.t / 0.08) for o in outs] == list(range(6, 17))
    assert [o.reason for o in outs][:3] == ["separated"] * 3


def test_wait_limit_is_18():
    # Look-ahead (6) plus the call (≈ 7 packets) with margin; one stretch and what waits behind it
    # leave at once and must fit native_peer.FilteredTrack.MAX_PENDING (32).
    assert TSE_MAX_WAIT_PACKETS == 18
    assert TSE_HOP_PACKETS + TSE_MAX_WAIT_PACKETS <= 30


def test_continuous_overlap_never_releases_more_than_30_packets_at_once():
    gate = VoiceGate()
    gate.reset(7)
    n = round(5.0 / 0.08)  # 5 s of overlap with usable lips
    due, releases, reasons = {}, [], {}
    for i in range(n + 2 * TSE_HOP_PACKETS):
        outs = gate.step(av(i) if i < n else sig(i, speech=False))
        releases.append(sum(o.forward for o in outs))
        reasons.update((round(o.t / 0.08), o.reason) for o in outs)
        for request in gate.take_tse_requests():
            due[i + LOOKAHEAD_PACKETS] = request  # each answer comes 6 packets after its request
        assert len(due) <= 1  # requests do not pile up
        if (request := due.pop(i, None)) is not None:
            outs = gate.separated(request.id, AV_ANSWER * len(request.packets), "av")
            releases.append(sum(o.forward for o in outs))
            reasons.update((round(o.t / 0.08), o.reason) for o in outs)
    assert max(releases) <= 30
    assert [reasons[i] for i in range(n)] == ["separated"] * n  # never given up


def test_av_output_before_enrolment_silences_packets_of_a_silent_face():
    # Controller ruling R10: packet k's ASD re-read from a window that ends after it (`asd`). It
    # leaves as silence when its score and the next ASD_LAG_PACKETS scores of the stretch (fewer at
    # its end) are all None or at most `asd_reject`.
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [av(i) for i in range(TSE_HOP_PACKETS)])
    request = request_after(gate, TSE_HOP_PACKETS)
    asd = [0.1, 0.1, 0.1, 0.9, 0.2, 0.1]
    outs = gate.separated(request.id, AV_ANSWER * TSE_HOP_PACKETS, "av", asd)
    s, p = "silenced_overlap", "separated"
    assert [o.reason for o in outs][:TSE_HOP_PACKETS] == [s, p, p, p, s, s]
    silenced = [o for o in outs[:TSE_HOP_PACKETS] if o.reason == s]
    assert not any(o.accepted or any(o.pcm) for o in silenced)


def test_supplied_asd_scores_override_the_packets_own_guest_asd():
    gate = VoiceGate()
    gate.reset(7)
    # Packet 0's own ASD is high, the others' unknown (None); the re-read scores say otherwise.
    run(gate, [av(0)] + [av(i, guest_asd=None) for i in range(1, TSE_HOP_PACKETS)])
    request = request_after(gate, TSE_HOP_PACKETS)
    asd = [0.1, 0.1, 0.1] + [0.9] * (TSE_HOP_PACKETS - 3)
    outs = gate.separated(request.id, AV_ANSWER * TSE_HOP_PACKETS, "av", asd)
    reasons = [o.reason for o in outs][:TSE_HOP_PACKETS]
    assert reasons == ["silenced_overlap"] + ["separated"] * (TSE_HOP_PACKETS - 1)


def test_without_supplied_asd_scores_the_packets_own_guest_asd_decides():
    for asd in (None, [0.9] * 5):  # a list of the wrong length counts as not given
        gate = VoiceGate()
        gate.reset(7)
        run(gate, [av(0)] + [av(i, guest_asd=None) for i in range(1, TSE_HOP_PACKETS)])
        request = request_after(gate, TSE_HOP_PACKETS)
        outs = gate.separated(request.id, AV_ANSWER * TSE_HOP_PACKETS, "av", asd)
        reasons = [o.reason for o in outs][:TSE_HOP_PACKETS]
        assert reasons == ["separated"] + ["silenced_overlap"] * (TSE_HOP_PACKETS - 1), asd


def test_av_output_before_enrolment_silences_another_voice():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [av(0, guest_voice=0.1), av(1, guest_voice=0.6), av(2, guest_voice=0.2)])
    request = request_after(gate, 3)
    outs = gate.separated(request.id, AV_ANSWER * len(request.packets), "av")
    assert [o.reason for o in outs][:3] == [
        "silenced_other_voice",
        "separated",
        "silenced_other_voice",
    ]
    assert not any(outs[0].pcm) and outs[1].pcm == AV_ANSWER


def test_av_output_without_its_voice_check_is_silenced_on_the_mix_voice_score():
    # AV audio the separator did not voice-check (no enrolment passed, e.g. before the TSE
    # enrolment but with a voiceprint) leaves as silence where the mix scores as another voice.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [av(i, guest_voice=0.1) for i in range(3)])
    request = request_after(gate, 3)
    n = len(request.packets)
    outs = gate.separated(request.id, AV_ANSWER * n, "av", [0.9] * n)
    assert [o.reason for o in outs][:3] == ["silenced_other_voice"] * 3
    assert not any(o.accepted or any(o.pcm) for o in outs[:3])


def test_voice_checked_av_output_skips_the_mix_voice_score_but_not_the_still_face_rule():
    # Owner's pick ③ = acceptance.md section 6 check 5: the separator's 2 s voice check AND the
    # per-packet ASD rule. The mix's own voice score is low exactly while a companion talks over
    # the guest, so it does not judge audio the separator already voice-checked.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [av(i, guest_voice=0.1) for i in range(3)])
    request = request_after(gate, 3)
    n = len(request.packets)
    outs = gate.separated(request.id, AV_ANSWER * n, "av", [0.9] * n, voice_checked=True)
    assert [o.reason for o in outs][:3] == ["separated"] * 3
    assert all(o.pcm == AV_ANSWER for o in outs[:3])
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [av(i, guest_voice=0.1) for i in range(3)])
    request = request_after(gate, 3)
    outs = gate.separated(request.id, AV_ANSWER * n, "av", [0.1] * n, voice_checked=True)
    assert [o.reason for o in outs][:3] == ["silenced_overlap"] * 3


def test_an_enrolled_stretch_with_lips_waits_for_the_lookahead_too():
    # Opt-in pick ③ (av_after_enrol=True): AV-MossFormer2 serves after the TSE enrolment as well,
    # so a stretch with usable lips waits for its look-ahead whatever the enrolment.
    gate = VoiceGate(av_after_enrol=True)
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [av(i) for i in range(TSE_HOP_PACKETS)])
    assert gate.take_tse_requests() == []  # closed, waiting for its look-ahead
    request = request_after(gate, TSE_HOP_PACKETS)
    assert request.lookahead == LOOKAHEAD_PACKETS
    assert request.packets == tuple(pcm(i) for i in range(TSE_HOP_PACKETS))
    outs = gate.separated(request.id, AV_ANSWER * TSE_HOP_PACKETS, "av", [0.9] * TSE_HOP_PACKETS)
    assert [(o.reason, o.tse_kind) for o in outs][:TSE_HOP_PACKETS] == [
        ("separated", "av")
    ] * TSE_HOP_PACKETS


def test_an_enrolled_stretch_without_lips_is_still_requested_at_its_close():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [av(i, lips=False) for i in range(TSE_HOP_PACKETS)])
    (request,) = gate.take_tse_requests()
    assert request.lookahead == 0


def test_an_enrolment_completing_during_the_lookahead_still_sends_the_lookahead():
    # The stretch closed before the enrolment, so its request waits for the look-ahead; the driver
    # then sees the enrolment and hands it to AV-MossFormer2 with the look-ahead (pick ③).
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [av(i) for i in range(TSE_HOP_PACKETS)])
    ready(gate, tse=True)
    request = request_after(gate, TSE_HOP_PACKETS)
    assert request.lookahead == LOOKAHEAD_PACKETS
    outs = gate.separated(request.id, AV_ANSWER * TSE_HOP_PACKETS, "av", [0.9] * TSE_HOP_PACKETS)
    assert [o.reason for o in outs][:TSE_HOP_PACKETS] == ["separated"] * TSE_HOP_PACKETS


def test_the_av_check_applies_to_any_kind_but_voiceprint():
    # Final review M4: a misspelt kind cannot skip the check of unchecked separator audio.
    for kind in ("AV", "lips", ""):
        gate = VoiceGate()
        gate.reset(7)
        run(gate, [av(i) for i in range(TSE_HOP_PACKETS)])
        request = request_after(gate, TSE_HOP_PACKETS)
        outs = gate.separated(
            request.id, AV_ANSWER * TSE_HOP_PACKETS, kind, [0.1] * TSE_HOP_PACKETS
        )
        assert [o.reason for o in outs][:TSE_HOP_PACKETS] == [
            "silenced_overlap"
        ] * TSE_HOP_PACKETS, kind


def test_owner_change_drops_a_request_waiting_for_lookahead():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [av(i) for i in range(TSE_HOP_PACKETS)] + pause(TSE_HOP_PACKETS, 2))
    assert gate.take_tse_requests() == []  # closed, waiting for its look-ahead
    outs = gate.set_owner(9)
    assert [round(o.t / 0.08) for o in outs] == list(range(TSE_HOP_PACKETS + 2))
    assert [o.reason for o in outs][:TSE_HOP_PACKETS] == [
        "silenced_owner_changed"
    ] * TSE_HOP_PACKETS
    assert not any(o.accepted or any(o.pcm) for o in outs)
    run(gate, pause(TSE_HOP_PACKETS + 2, LOOKAHEAD_PACKETS))
    assert gate.take_tse_requests() == []


def test_separated_outs_carry_the_tse_kind():
    for kind in ("voiceprint", "av", None):  # None: the driver's default
        gate = VoiceGate()
        gate.reset(7)
        ready(gate, tse=True)
        run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(2)] + pause(2))
        (request,) = gate.take_tse_requests()
        answer = AV_ANSWER * len(request.packets)
        if kind is None:
            outs = gate.separated(request.id, answer)
        else:
            outs = gate.separated(request.id, answer, kind)
        # the joined pauses keep their own decision, without a kind
        assert [o.tse_kind for o in outs] == [kind or "voiceprint"] * 2 + [None] * 3
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(2)] + pause(2))
    (request,) = gate.take_tse_requests()
    outs = gate.separated(request.id, None, "av")  # failed: nothing was separated
    assert [o.reason for o in outs][:2] == ["kept_mix_tse_failed"] * 2
    assert all(o.tse_kind is None for o in outs)


def test_av_output_is_checked_whatever_the_enrolment():
    # Neither an enrolment that existed at the request nor one at the answer lets AV audio through
    # unchecked: the separator's voice check does not replace the core's per-packet check (pick ③).
    for before, after in ((False, True), (True, False), (True, True)):
        gate = VoiceGate()
        gate.reset(7)
        gate.set_enrolment(voiceprint_ready=before, tse_ready=before)
        run(gate, [av(i) for i in range(TSE_HOP_PACKETS)])
        request = request_after(gate, TSE_HOP_PACKETS)
        gate.set_enrolment(voiceprint_ready=after, tse_ready=after)  # while it runs
        outs = gate.separated(request.id, AV_ANSWER * TSE_HOP_PACKETS, "av", [0.1] * TSE_HOP_PACKETS)
        assert [o.reason for o in outs][:TSE_HOP_PACKETS] == [
            "silenced_overlap"
        ] * TSE_HOP_PACKETS, (before, after)


def test_a_held_onset_behind_an_unanswered_request_never_overflows_the_native_input():
    # Task 6 review I1: held onset packets wait behind the request too. Counted only once their
    # onset settled (7 at once), they pushed the give-up past the cap.
    gate = VoiceGate()
    gate.reset(7)
    native = NativeInput(started=True)
    h = TSE_HOP_PACKETS
    script = (
        [av(i) for i in range(h)]
        + [sig(h + i, guest_asd=0.9) for i in range(11)]  # the guest talks on alone
        + [sig(h + 11 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
        + [sig(h + 16 + i, guest_asd=0.5) for i in range(6)]  # an onset held at the hold limit
        + [sig(h + 22, guest_asd=0.9)]
    )
    releases, every = [], []
    for s in script:
        outs = gate.step(s)
        gate.take_tse_requests()  # sent, never answered
        native.push(outs)
        native.tick()
        releases.append(sum(o.forward for o in outs))
        every.extend(outs)
    assert max(releases) <= FITS_NATIVE
    assert native.lost == 0 and native.max_pending <= FITS_NATIVE
    assert [round(o.t / 0.08) for o in every] == list(range(len(script)))  # microphone order


# 2026-12-07 (gate-100757-2 10:08:54 and 10:11:53): a voice score's 1 s window heard mostly the
# sound before the guest's lips moved (`voice_lips`, its share over moving lips, under one half).
# Its reject cut the guest's first 0.3-0.4 s although ASD was 0.86-0.999. Such a reject now waits
# for the next score instead of dropping the onset (and does not release it on ASD alone); a
# reject heard over moving lips still drops it (a companion over the guest's lips, 2026-12-05).
OFF_LIPS = {"guest_voice": 0.2, "voice_lips": 0.15}


def test_a_reject_heard_before_the_lips_moved_waits_for_the_next_score():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    held = run(gate, [sig(i, guest_asd=0.95, **OFF_LIPS) for i in range(4)])
    assert held == []  # neither dropped nor released on ASD alone
    outs = run(gate, [sig(4, guest_asd=0.95, guest_voice=0.42, voice_lips=0.4)])
    assert [(round(o.t / 0.08), o.accepted) for o in outs] == [(i, True) for i in range(5)]


def test_a_reject_heard_over_moving_lips_still_drops_the_onset():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = run(gate, [sig(i, guest_asd=0.95, guest_voice=0.2, voice_lips=0.8) for i in range(2)])
    assert outs and {o.reason for o in outs} == {"silenced_other_voice"}


def test_at_the_hold_limit_a_reject_heard_before_the_lips_moved_waits_for_the_next_score():
    # 10:11:53: the hold limit came two packets before the guest's next score (0.42).
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    waiting = run(gate, [sig(i, guest_asd=0.95, **OFF_LIPS) for i in range(HOLD_MAX_PACKETS + 3)])
    assert waiting == []
    n = HOLD_MAX_PACKETS + 3
    outs = run(gate, [sig(n, guest_asd=0.95, guest_voice=0.42, voice_lips=0.4)])
    assert [(round(o.t / 0.08), o.accepted) for o in outs] == [(i, True) for i in range(n + 1)]


def test_a_reject_heard_before_the_lips_moved_drops_the_onset_when_no_other_score_comes():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = run(gate, [sig(i, guest_asd=0.95, **OFF_LIPS) for i in range(HOLD_MAX_PACKETS + 7)])
    assert outs and not any(o.accepted for o in outs)


def test_a_companion_talking_on_as_the_guests_lips_start_to_move_does_not_leak():
    # A companion talks over the guest's still face, then the guest's lips move (laughing, not
    # speaking) while the companion goes on: every score rejects; its share over moving lips grows
    # by one per packet, a score every 4 packets, usable one packet later.
    asd = [0.1] * 6 + [0.95] * 15
    share = {k + 1: sum(a > 0.3 for a in asd[max(0, k - 12) : k + 1]) / 13 for k in range(3, 21, 4)}
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs, lips = [], None
    for i, a in enumerate(asd):
        lips = share.get(i, lips)
        outs += gate.step(sig(i, guest_asd=a, guest_voice=0.1, voice_lips=lips))
    outs += gate.step(sig(len(asd), speech=False))
    assert not any(o.accepted for o in outs)


def test_after_the_release_a_reject_heard_before_the_lips_moved_does_not_cut():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    run(gate, [sig(i, guest_asd=0.95, guest_voice=0.8) for i in range(2)])  # released on a match
    outs = gate.step(sig(2, guest_asd=0.95, **OFF_LIPS))
    assert [(o.accepted, o.reason) for o in outs] == [(True, "kept_confirmed")]


def test_a_reject_heard_before_the_lips_moved_still_cuts_over_a_still_face():
    still = VoiceGate()
    still.reset(7)
    ready(still)
    outs = run(still, [sig(0, guest_asd=0.1, **OFF_LIPS)])
    assert [o.reason for o in outs] == ["silenced_other_voice"]


# 2026-12-08: four approved improvements (solo hidden/missing-ASD rescue, released short-dip bridge,
# off-camera overlap through TSE once enrolled, and shorter 6-packet hop / 3-packet look-ahead).


def test_a_fresh_solo_voice_score_rescues_a_hidden_or_unscored_guest_turn():
    # 15:28:11 "1, 2, 3": guest_asd=None (visible then hidden), guest_voice=0.588, voice_fresh=True.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    unscored = [sig(i, guest_asd=None, guest_visible=i < 4) for i in range(8)]
    match = sig(
        8,
        guest_asd=None,
        guest_visible=False,
        guest_voice=0.588,
        voice_fresh=True,
        voice_from=0.0,
    )
    outs = run(gate, [*unscored, match])
    assert [(round(o.t / 0.08), o.accepted) for o in outs] == [(i, True) for i in range(9)]
    assert outs[-1].reason == "kept_voice_hidden"
    # Stale score, lower score (0.55), overlap score (0.60), and contradicts_voiceprint stay strict.
    stale = VoiceGate()
    stale.reset(7)
    ready(stale)
    assert (
        stale.step(
            sig(0, guest_asd=None, guest_visible=False, guest_voice=0.588, voice_fresh=False)
        )
        == []
    )
    assert not gate.contradicts_voiceprint(
        sig(9, guest_asd=0.1, guest_voice=0.588, voice_fresh=True)
    )


def test_fresh_solo_voice_match_accepts_visible_moving_lips_without_waiting_for_high_asd():
    # Live 16:27:36.59: visible guest solo speech with moving lips (asd=0.426 > 0.30) and fresh
    # CAM++ score 0.442 (>= voice_solo_match=0.38, < voice_match=0.48) should release immediately.
    th = Thresholds(voice_match=0.48, voice_solo_match=0.38, voice_reject=0.20)
    gate = VoiceGate(thresholds=th)
    gate.reset(7)
    ready(gate)
    outs = gate.step(
        sig(0, guest_asd=0.426, guest_visible=True, guest_voice=0.442, voice_fresh=True)
    )
    assert [(o.accepted, o.reason) for o in outs] == [(True, "kept_voice")]

    # Stale score or overlap at the same 0.442 stays strict (needs voice_match=0.48).
    stale = VoiceGate(thresholds=th)
    stale.reset(7)
    ready(stale)
    assert (
        stale.step(
            sig(0, guest_asd=0.426, guest_visible=True, guest_voice=0.442, voice_fresh=False)
        )
        == []
    )
    overlap = VoiceGate(thresholds=th)
    overlap.reset(7)
    ready(overlap)
    outs_ov = overlap.step(
        sig(
            0,
            guest_asd=0.426,
            guest_visible=True,
            others_talking=True,
            guest_voice=0.442,
            voice_fresh=True,
        )
    )
    assert not any(o.accepted for o in outs_ov)


def test_strong_fresh_solo_voice_match_overrides_soft_oblique_asd_band_only():
    # Live 16:27:36.59..37.07: oblique head angle dipped ASD into 0.15..0.27 (<= 0.30, > 0.12)
    # while fresh CAM++ scored 0.485..0.497 (>= voice_match=0.48). Keep the turn open and do not
    # contradict the voiceprint; hard closed mouth (<= 0.12), overlap, and playing stay strict.
    th = Thresholds(voice_match=0.48, voice_solo_match=0.38, voice_reject=0.20)
    gate = VoiceGate(thresholds=th)
    gate.reset(7)
    ready(gate)
    seq = [
        sig(0, guest_asd=0.426, guest_voice=0.442, voice_fresh=True, voice_from=0.0),
        sig(1, guest_asd=0.356, guest_voice=0.453, voice_fresh=True, voice_from=0.0),
        sig(2, guest_asd=0.250, guest_voice=0.485, voice_fresh=True, voice_from=0.0),
        sig(3, guest_asd=0.217, guest_voice=0.485, voice_fresh=True, voice_from=0.0),
        sig(4, guest_asd=0.152, guest_voice=0.497, voice_fresh=True, voice_from=0.0),
        sig(5, guest_asd=0.273, guest_voice=0.497, voice_fresh=True, voice_from=0.0),
    ]
    outs = run(gate, seq)
    assert [o.accepted for o in outs] == [True] * 6
    assert outs[0].reason == "kept_voice"
    assert all(o.reason == "kept_confirmed" for o in outs[1:])
    assert not gate.contradicts_voiceprint(
        sig(6, guest_asd=0.20, guest_voice=0.50, voice_fresh=True)
    )

    # Hard closed mouth (<= asd_hard_reject=0.12) still vetoes onset and contradicts voiceprint.
    closed = VoiceGate(thresholds=th)
    closed.reset(7)
    ready(closed)
    hard_sig = sig(0, guest_asd=0.10, guest_voice=0.55, voice_fresh=True)
    assert closed.step(hard_sig) == []
    assert closed.contradicts_voiceprint(hard_sig) is True

    # Soft ASD band never overrides when others_talking=True.
    ov_gate = VoiceGate(thresholds=th)
    ov_gate.reset(7)
    ready(ov_gate)
    assert not any(
        o.accepted
        for o in ov_gate.step(
            sig(0, guest_asd=0.25, guest_voice=0.55, voice_fresh=True, others_talking=True)
        )
    )


def test_a_released_turn_stays_open_across_a_short_pause_and_keeps_lead_in():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [sig(0, guest_asd=0.9), sig(1, guest_asd=0.9)])  # released (debt=1)
    assert gate.turn_open is True
    # Short pause (<= PHRASE_GAP_PACKETS): first silence pays debt=1, second leaves as silence,
    # third buffers as a lead-in syllable, then speech resumes immediately without re-holding.
    paid = gate.step(sig(2, speech=False, vad=0.01))  # not sent; for the log only (2026-12-08)
    assert [(o.reason, o.forward) for o in paid] == [("silenced_no_voice", False)]
    outs = gate.step(sig(3, speech=False, vad=0.01))
    assert [o.reason for o in outs] == ["silenced_no_voice"]
    assert gate.step(quiet(4, lead=True, guest_asd=0.8)) == []  # buffered as lead-in
    assert gate.turn_open is True
    outs = gate.step(sig(5, guest_asd=0.85))
    assert [(round(o.t / 0.08), o.accepted, o.reason) for o in outs] == [
        (4, True, "kept_lead_in"),
        (5, True, "kept_confirmed"),
    ]
    # A pause longer than PHRASE_GAP_PACKETS closes the turn normally.
    run(gate, [sig(6 + i, speech=False, vad=0.01) for i in range(PHRASE_GAP_PACKETS + 1)])
    assert gate.turn_open is False


def test_a_short_pause_followed_by_a_lagged_silent_face_falls_back_to_onset_protection():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [sig(0, guest_asd=0.9), sig(1, guest_asd=0.9)])
    run(gate, [sig(2, speech=False, vad=0.01), sig(3, speech=False, vad=0.01)])
    # After the short pause, ASD lags low for 2 packets then rises: falling back to onset keeps them.
    held = run(gate, [sig(4, guest_asd=0.1), sig(5, guest_asd=0.2)])
    assert held == []
    outs = run(gate, [sig(6, guest_asd=0.85), sig(7, guest_asd=0.85)])
    assert [(round(o.t / 0.08), o.accepted) for o in outs] == [(4, True), (5, True), (6, True), (7, True)]


def test_an_off_camera_voice_reject_over_high_guest_asd_uses_tse_once_enrolled():
    # Onset: enrolled + high guest ASD + voice reject (off-camera interferer) -> TSE instead of drop.
    onset = VoiceGate()
    onset.reset(7)
    ready(onset, tse=True)
    def overlap_sig(i):
        return sig(
            i,
            guest_asd=0.9,
            others_talking=False,
            guest_voice=0.18,
            voice_lips=0.9,
            lips=True,
        )
    outs = run(onset, [overlap_sig(i) for i in range(TSE_HOP_PACKETS)])
    assert outs == []  # queued in a TSE stretch, not dropped as silenced_other_voice
    (request,) = onset.take_tse_requests()
    assert len(request.packets) == TSE_HOP_PACKETS and request.lookahead == 0

    # Released: same off-camera overlap also enters TSE instead of cutting as silenced_other_voice.
    rel = VoiceGate()
    rel.reset(7)
    ready(rel, tse=True)
    run(rel, [sig(0, guest_asd=0.9, guest_voice=0.8), sig(1, guest_asd=0.9, guest_voice=0.8)])
    outs = run(rel, [overlap_sig(2 + i) for i in range(TSE_HOP_PACKETS)])
    assert outs == []
    (request,) = rel.take_tse_requests()
    assert len(request.packets) == TSE_HOP_PACKETS and request.lookahead == 0

    # Without TSE enrolment, off-camera reject still cuts as silenced_other_voice.
    no_tse = VoiceGate()
    no_tse.reset(7)
    ready(no_tse, tse=False)
    outs = run(no_tse, [overlap_sig(0)])
    assert [o.reason for o in outs] == ["silenced_other_voice"]


# Tail of a released turn (2026-12-08, owner's go-ahead): the guest's mouth closes or stays still
# on a word's last, held vowel while the word is still loud, and Light-ASD drops under asd_reject.
# Live 13:29:31 "Dạ nho xanh trà lê": ASD 0.97 -> 0.52 -> 0.57, then 0.16 / 0.045 / 0.06 under
# VAD 1.00 at -21..-32 dBFS; "lê" was silenced and the guest had to say it again.
def released_turn(gate):
    asd = [0.95, 0.97, 0.99, 0.52, 0.57]
    return run(gate, [sig(i, guest_asd=a, vad=1.0) for i, a in enumerate(asd)])


def test_a_released_turn_keeps_its_last_syllable_while_the_mouth_closes():
    for voiceprint in (False, True):
        gate = VoiceGate()
        gate.reset(7)
        if voiceprint:
            ready(gate)
        released_turn(gate)
        voice = 0.47 if voiceprint else None
        tail = [
            sig(5, guest_asd=0.2, rms_dbfs=-24.0, guest_voice=voice),
            sig(6, guest_asd=0.16, rms_dbfs=-24.0, guest_voice=voice),
            sig(7, guest_asd=0.045, rms_dbfs=-24.0, guest_voice=voice),
            sig(8, guest_asd=0.06, rms_dbfs=-31.0, guest_voice=voice),
        ]
        outs = by_packet(run(gate, tail))
        assert all(outs[i].accepted and outs[i].reason == "kept_tail" for i in range(5, 9))
        assert [outs[i].pcm for i in range(5, 9)] == [pcm(i) for i in range(5, 9)]
        assert not gate.turn_open  # four silent-face packets still end the turn
        assert gate.step(sig(9, guest_asd=0.05, rms_dbfs=-24.0)) == []  # the next sound is a new onset


def test_the_tail_ends_at_the_pause_and_does_not_come_back():
    gate = VoiceGate()
    gate.reset(7)
    released_turn(gate)
    outs = by_packet(
        run(
            gate,
            [
                sig(5, guest_asd=0.1, rms_dbfs=-24.0),
                sig(6, guest_asd=0.1, rms_dbfs=-59.0),  # the pause after the word
                sig(7, guest_asd=0.1, rms_dbfs=-24.0),  # somebody else, the guest's face still
            ],
        )
    )
    assert outs[5].accepted and outs[5].reason == "kept_tail"
    assert not any(outs[i].accepted for i in (6, 7) if i in outs)
    assert {outs[i].reason for i in (6, 7) if i in outs} <= {"silenced_guest_silent"}


def test_no_tail_for_another_voice_another_face_or_an_unknown_level():
    reject = VoiceGate()
    reject.reset(7)
    ready(reject)
    released_turn(reject)
    out = by_packet(reject.step(sig(5, guest_asd=0.1, rms_dbfs=-24.0, guest_voice=0.2)))
    assert 5 not in out or not out[5].accepted
    other = VoiceGate()
    other.reset(7)
    released_turn(other)
    out = by_packet(other.step(sig(5, guest_asd=0.1, rms_dbfs=-24.0, others_talking=True)))
    assert 5 not in out or (not out[5].accepted and out[5].reason == "silenced_overlap")
    unknown = VoiceGate()  # no level measurement
    unknown.reset(7)
    released_turn(unknown)
    out = by_packet(unknown.step(sig(5, guest_asd=0.1)))
    assert 5 not in out or out[5].reason == "silenced_guest_silent"


def test_a_tail_starts_only_right_after_kept_audio():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    released_turn(gate)
    hidden = by_packet(gate.step(sig(5, guest_visible=False, guest_asd=None, rms_dbfs=-24.0)))
    assert 5 not in hidden or not hidden[5].accepted  # an unknown voice while the face is gone
    out = by_packet(gate.step(sig(6, guest_asd=0.1, rms_dbfs=-24.0)))
    assert 6 not in out or not out[6].accepted


def test_may_enroll_rejects_pauses_and_voice_rejects_independently_of_vad():
    gate = VoiceGate()
    gate.reset(7)
    assert not gate.may_enroll(sig(0, guest_asd=0.95, vad=1.0, speech=False))
    assert gate.may_enroll(sig(1, guest_asd=0.95, vad=0.0))
    ready(gate, tse=False)
    assert gate.may_enroll(sig(3, guest_asd=0.95, vad=0.95, guest_voice=0.12)) is False
    assert gate.may_enroll(sig(4, guest_asd=0.95, vad=0.95, guest_voice=0.45)) is True


def test_solo_released_turn_ignores_stale_reject_without_tse():
    # Live 2026-12-09 gate-091017-17: 09:12:17.97 (oth=0, asd=0.99, vf=0, v=0.248) stalled solo
    # speech in TSE for ~1 s.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [sig(0, guest_asd=0.95, guest_voice=0.45), sig(1, guest_asd=0.98, guest_voice=0.45)])
    stale = gate.step(sig(2, guest_asd=0.99, guest_voice=0.24, voice_fresh=False))
    assert [(o.accepted, o.reason) for o in stale] == [(True, "kept_confirmed")]
    assert gate.take_tse_requests() == []


def test_stale_reject_does_not_open_off_camera_solo_tse_at_onset():
    # A stale carried reject at onset with no lip-sync confirmation still drops as before instead
    # of stalling solo speech in TSE.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    outs = run(
        gate,
        [sig(i, guest_asd=0.9, guest_voice=0.12, voice_fresh=False, lips=True) for i in range(3)],
    )
    assert [o.reason for o in outs] == ["silenced_other_voice"] * 3
    assert gate.take_tse_requests() == []


def test_enrolled_overlap_sends_immediately_without_lookahead_by_default():
    # Step 4 (2026-12-09): once TSE enrolment exists, route directly to MossFormer2 (lookahead=0,
    # ~250 ms) instead of waiting LOOKAHEAD_PACKETS (240 ms) + ~390 ms for AV-MossFormer2.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [av(i) for i in range(TSE_HOP_PACKETS)])
    [request] = gate.take_tse_requests()  # leaves immediately at stretch close, no look-ahead wait
    assert request.lookahead == 0
    assert request.packets == tuple(pcm(i) for i in range(TSE_HOP_PACKETS))
    # Before enrolment, usable lips still wait for LOOKAHEAD_PACKETS so AV-MossFormer2 can serve.
    pre = VoiceGate()
    pre.reset(7)
    run(pre, [av(i) for i in range(TSE_HOP_PACKETS)])
    assert pre.take_tse_requests() == []
    pre_req = request_after(pre, TSE_HOP_PACKETS)
    assert pre_req.lookahead == LOOKAHEAD_PACKETS


def test_short_or_playback_contaminated_voice_reject_does_not_cut_or_tse_solo_moving_lips():
    th = Thresholds(voice_match=0.48, voice_solo_match=0.38, voice_reject=0.20)

    # 1. Live gate-171800-149 @158-163: short (< 1 s) CAM++ window scoring 0.188 on solo moving
    # lips (O=0, asd=0.99) must neither trigger TSE nor cut off the turn.
    gate = VoiceGate(th)
    gate.reset(7)
    ready(gate, tse=True)
    run(gate, [sig(0, guest_asd=0.95), sig(1, guest_asd=0.99)])
    short_out = gate.step(
        sig(2, guest_asd=0.99, guest_voice=0.188, voice_fresh=True, voice_short=True)
    )
    assert [(o.accepted, o.reason) for o in short_out] == [(True, "kept_confirmed")]
    assert gate.take_tse_requests() == []

    # 2. Live gate-171800-149 @228-231: playback-contaminated window (voice_played=True) scoring
    # 0.196 on solo continuation after barge-in must neither trigger TSE nor cut off.
    played_out_1 = gate.step(
        sig(3, guest_asd=0.822, guest_voice=0.196, voice_fresh=True, voice_played=True)
    )
    played_out_2 = gate.step(
        sig(4, guest_asd=0.667, guest_voice=0.196, voice_fresh=True, voice_played=True)
    )
    assert [(o.accepted, o.reason) for o in played_out_1] == [(True, "kept_confirmed")]
    assert [(o.accepted, o.reason) for o in played_out_2] == [(True, "kept_confirmed")]
    assert gate.take_tse_requests() == []

    # 3. Safety: full clean window (voice_short=False, voice_played=False) still separates high-ASD
    # off-camera overlap via TSE and cuts sub-high-ASD moving lips as silenced_other_voice.
    clean_tse = VoiceGate(th)
    clean_tse.reset(7)
    ready(clean_tse, tse=True)
    run(clean_tse, [sig(0, guest_asd=0.95), sig(1, guest_asd=0.99)])
    assert clean_tse.step(sig(2, guest_asd=0.95, guest_voice=0.15, voice_fresh=True)) == []
    run(clean_tse, [sig(3 + i, speech=False) for i in range(3)])
    assert len(clean_tse.take_tse_requests()) == 1

    clean_cut = VoiceGate(th)
    clean_cut.reset(7)
    ready(clean_cut, tse=True)
    run(clean_cut, [sig(0, guest_asd=0.95), sig(1, guest_asd=0.99)])
    cut_out = clean_cut.step(sig(2, guest_asd=0.60, guest_voice=0.15, voice_fresh=True))
    assert [(o.accepted, o.reason) for o in cut_out] == [(False, "silenced_other_voice")]

    # 5. Safety: short/played reject over a silent guest face or 2-person overlap still protects.
    silent_onset = VoiceGate(th)
    silent_onset.reset(7)
    ready(silent_onset, tse=True)
    silent_out = silent_onset.step(
        sig(0, guest_asd=0.15, guest_voice=0.15, voice_fresh=True, voice_short=True)
    )
    assert [(o.accepted, o.reason) for o in silent_out] == [(False, "silenced_other_voice")]

    overlap = VoiceGate(th)
    overlap.reset(7)
    ready(overlap, tse=True)
    run(overlap, [sig(0, guest_asd=0.95), sig(1, guest_asd=0.99)])
    assert (
        overlap.step(
            sig(
                2,
                guest_asd=0.95,
                others_talking=True,
                guest_voice=0.15,
                voice_fresh=True,
                voice_short=True,
            )
        )
        == []
    )
    run(overlap, [sig(3 + i, speech=False) for i in range(3)])
    assert len(overlap.take_tse_requests()) == 1


def test_buffered_onset_ignores_historical_vad_probability():
    # Live gate-174849-165 @193 ("đơn mới"): unvoiced/fricative Vietnamese word start at
    # -19.5..-24.1 dBFS scored vad=0.002 (< lead_vad=0.03) before Silero opened.
    gate = VoiceGate()
    gate.reset(7)
    assert run(gate, [quiet(0, lead=True, vad=0.002), quiet(1, lead=True, vad=0.002)]) == []
    outs = run(gate, [sig(2, guest_asd=0.9), sig(3, guest_asd=0.9)])
    assert [(o.accepted, o.reason) for o in outs[:2]] == [(True, "kept_lead_in")] * 2
    assert [o.pcm for o in outs] == [pcm(0), pcm(1), pcm(2), pcm(3)]

    # No buffering during overlap or release without confirmation.
    g = VoiceGate()
    g.reset(7)
    (out,) = g.step(quiet(0, lead=True, vad=0.002, others_talking=True))
    assert (out.accepted, out.late, out.reason) == (False, False, "silenced_no_voice")

    unconf = VoiceGate()
    unconf.reset(7)
    run(unconf, [quiet(0, lead=True, vad=0.002), quiet(1, lead=True, vad=0.002)])
    outs_u = run(unconf, [sig(2, guest_asd=0.4), sig(3, guest_asd=0.4), quiet(4)])
    assert not any(o.accepted for o in outs_u)
    assert [o.reason for o in outs_u[:2]] == ["silenced_no_voice"] * 2


def test_sustained_solo_moving_lips_releases_oblique_turn_at_hold_limit():
    # Live gate-175733-166 @302..311: oblique-angle solo turn held for 7 packets with ASD in
    # 0.335..0.651 (>= 3 packets >= 0.50, peak 0.651 >= 0.60, zero vetoes/rejects) must release
    # at _hold_limit instead of dropping the whole turn as silenced_unconfirmed.
    th = Thresholds(voice_match=0.48, voice_solo_match=0.38, voice_reject=0.20)
    gate = VoiceGate(th)
    gate.reset(7)
    ready(gate)
    held_asds = [0.335, 0.475, 0.371, 0.544, 0.651, 0.500, 0.545]
    seq = [
        sig(
            i,
            guest_asd=a,
            vad=0.98,
            guest_voice=0.256 if i == 6 else None,
            voice_fresh=i == 6,
            voice_short=i == 6,
        )
        for i, a in enumerate(held_asds)
    ]
    cont = [sig(7 + i, guest_asd=a, vad=0.80) for i, a in enumerate([0.635, 0.588, 0.589])]
    outs = run(gate, seq + cont)
    assert [(o.accepted, o.reason) for o in outs[:7]] == [(True, "kept_hold_limit")] * 7
    assert [(o.accepted, o.reason) for o in outs[7:]] == [(True, "kept_confirmed")] * 3

    # Guard 1: one click followed by a pause cannot establish sustained moving lips.
    click = VoiceGate(th)
    click.reset(7)
    ready(click)
    click_seq = [
        sig(0, guest_asd=0.655, vad=0.57),
        sig(1, guest_asd=0.521, speech=False),
        sig(2, guest_asd=0.331, speech=False),
        sig(3, guest_asd=0.509, speech=False),
        *[sig(4 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)],
    ]
    click_outs = [o for o in run(click, click_seq) if round(o.t / 0.08) < 4]
    assert [o.reason for o in click_outs] == ["silenced_unconfirmed"] + ["silenced_no_voice"] * 3

    # Guard 2: others_talking or clean voice reject still blocks sustained-lips release.
    ov_gate = VoiceGate(th)
    ov_gate.reset(7)
    ready(ov_gate)
    ov_seq = [
        sig(i, guest_asd=a, vad=0.98, others_talking=(i == 6)) for i, a in enumerate(held_asds)
    ]
    ov_outs = run(ov_gate, ov_seq)
    assert not any(o.accepted for o in ov_outs)

    rej_gate = VoiceGate(th)
    rej_gate.reset(7)
    ready(rej_gate)
    rej_seq = [
        sig(
            i,
            guest_asd=a,
            vad=0.98,
            guest_voice=0.15 if i == 6 else None,
            voice_fresh=i == 6,
            voice_short=False,
        )
        for i, a in enumerate(held_asds)
    ]
    rej_outs = run(rej_gate, rej_seq)
    assert len(rej_outs) == 7 and not any(o.accepted for o in rej_outs)


def test_short_window_soft_voice_extends_hold_until_voice_match_confirms_or_drops():
    # Live gate-175733-166 @228..238: oblique face (asd 0.14..0.25) gets short-window CAM++ 0.455
    # (>= voice_solo_match=0.38, < voice_match=0.48) right at HOLD_MAX_PACKETS+1 (packet 6), then
    # reaches 0.498 (>= 0.48) at packet 9. Hold one embed stride instead of dropping packets 0..6.
    th = Thresholds(voice_match=0.48, voice_solo_match=0.38, voice_reject=0.20)
    gate = VoiceGate(th)
    gate.reset(7)
    ready(gate)
    prefix = [
        sig(0, guest_asd=0.159),
        sig(1, guest_asd=0.137),
        sig(2, guest_asd=0.076),
        sig(3, guest_asd=0.239),
        sig(4, guest_asd=0.252),
        sig(5, guest_asd=0.175),
        sig(6, guest_asd=0.180, guest_voice=0.455, voice_fresh=True, voice_short=True, voice_from=0.0),
        sig(7, guest_asd=0.214, guest_voice=0.455, voice_fresh=True, voice_short=True, voice_from=0.0),
        sig(8, guest_asd=0.113, guest_voice=0.498, voice_fresh=True, voice_short=True, voice_from=0.0),
    ]
    assert run(gate, prefix) == []
    outs = gate.step(
        sig(9, guest_asd=0.170, guest_voice=0.498, voice_fresh=True, voice_short=True, voice_from=0.0)
    )
    assert len(outs) == 10
    for idx in (0, 1, 3, 4, 5, 6, 7, 9):
        assert (outs[idx].accepted, outs[idx].reason) == (True, "kept_voice")
    for idx in (2, 8):
        assert (outs[idx].accepted, outs[idx].reason) == (False, "silenced_guest_silent")

    # Safety: if the score never reaches voice_match (0.48) within SOFT_VOICE_WAIT_PACKETS, drop all.
    never = VoiceGate(th)
    never.reset(7)
    ready(never)
    seq_fail = [
        *[sig(i, guest_asd=0.20) for i in range(6)],
        *[
            sig(
                6 + j,
                guest_asd=0.20,
                guest_voice=0.455,
                voice_fresh=True,
                voice_short=True,
                voice_from=0.0,
            )
            for j in range(5)
        ],
    ]
    assert run(never, seq_fail[:10]) == []
    dropped = never.step(seq_fail[10])
    assert len(dropped) == 11
    assert not any(o.accepted for o in dropped)
    assert [o.reason for o in dropped] == ["silenced_unconfirmed"] * 11


def test_rising_asd_at_hold_limit_waits_up_to_two_packets_for_high_asd():
    # Live gate-083305-6 @626..634: onset started at P=0 then Trend began playing at packet 4;
    # at HOLD_MAX_PACKETS+1 (packet 6) ASD was already 0.68 -> 0.64, just 80 ms before 0.97 -> 1.00.
    th = Thresholds(voice_match=0.48, voice_solo_match=0.38, voice_reject=0.20)
    gate = VoiceGate(th)
    gate.reset(7)
    ready(gate)
    seq = [
        sig(0, guest_asd=0.42, vad=0.97, playing=False),
        sig(1, guest_asd=0.28, vad=0.99, playing=False),
        sig(2, guest_asd=0.26, vad=0.99, playing=False),
        sig(3, guest_asd=0.31, vad=1.00, playing=False),
        sig(4, guest_asd=0.38, vad=0.99, playing=True),
        sig(5, guest_asd=0.68, vad=0.98, playing=True),
        sig(
            6,
            guest_asd=0.64,
            vad=0.98,
            playing=True,
            guest_voice=0.24,
            voice_fresh=True,
            voice_short=True,
            voice_played=True,
        ),
        sig(7, guest_asd=0.97, vad=0.96, playing=True),
    ]
    assert run(gate, seq[:7]) == []
    outs_7 = gate.step(seq[7])
    assert len(outs_7) == 8
    assert [(o.accepted, o.reason) for o in outs_7] == [(True, "kept_barge_in")] * 8
    outs_8 = gate.step(sig(8, guest_asd=1.00, vad=0.99, playing=True))
    assert [(o.accepted, o.reason) for o in outs_8] == [(True, "kept_barge_in")]

    # Safety: if ASD drops back below 0.50 past RISING_ASD_WAIT_PACKETS without reaching 0.70, drop all.
    stuck = VoiceGate(th)
    stuck.reset(7)
    ready(stuck)
    stuck_seq = [
        *seq[:7],
        sig(7, guest_asd=0.45, vad=0.98, playing=True),
        sig(8, guest_asd=0.45, vad=0.98, playing=True),
    ]
    assert run(stuck, stuck_seq[:8]) == []
    dropped = stuck.step(stuck_seq[8])
    assert len(dropped) == 9
    assert not any(o.accepted for o in dropped)


def test_sustained_solo_moving_lips_rescues_two_strong_packets_over_moving_base():
    # Live gate-101715-55 @67..73: 4 active solo packets (0.444, 0.446, 0.628, 0.695) + 3 paused
    # tail packets -> 2 strong packets >= 0.60 over all-moving base (> 0.30) must release.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = run(
        gate,
        [
            sig(0, guest_asd=0.444, vad=0.78),
            sig(1, guest_asd=0.446, vad=0.88),
            sig(2, guest_asd=0.628, vad=0.78),
            sig(3, guest_asd=0.695, vad=0.51),
            sig(4, guest_asd=0.639, vad=0.13),
            sig(5, guest_asd=0.500, vad=0.01),
            sig(6, guest_asd=0.415, vad=0.01, guest_voice=0.133, voice_fresh=True, voice_short=True),
        ],
    )
    assert [(round(o.t / 0.08), o.accepted, o.reason) for o in outs] == [
        (i, True, "kept_hold_limit") for i in range(7)
    ]

    # Safety: vetoed base (0.20) or flat 0.50 plateau still drops as silenced_unconfirmed.
    vetoed = VoiceGate()
    vetoed.reset(7)
    ready(vetoed)
    v_outs = run(
        vetoed,
        [
            sig(0, guest_asd=0.20, vad=0.90),
            sig(1, guest_asd=0.20, vad=0.90),
            sig(2, guest_asd=0.63, vad=0.90),
            sig(3, guest_asd=0.69, vad=0.90),
            sig(4, speech=False, vad=0.01),
            *[sig(5 + i, speech=False, vad=0.01) for i in range(PHRASE_GAP_PACKETS)],
        ],
    )
    v_speech = [o for o in v_outs if round(o.t / 0.08) < 4]
    assert v_speech and not any(o.accepted for o in v_speech)


def test_solo_rising_asd_wait_holds_across_brief_dip_into_high_asd():
    # Live gate-101220-50 @83..90: solo onset climbed to 0.578 then dipped briefly to 0.431 at
    # packet 6 (HOLD_MAX_PACKETS + 1), right before packet 7 hit 0.769 (P=1) -> must wait & rescue.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    seq = [
        sig(0, guest_asd=0.135, vad=0.98),
        sig(1, guest_asd=0.097, vad=1.00),
        sig(2, guest_asd=0.166, vad=1.00),
        sig(3, guest_asd=0.375, vad=1.00),
        sig(4, guest_asd=0.527, vad=1.00),
        sig(5, guest_asd=0.578, vad=1.00),
        sig(6, guest_asd=0.431, vad=1.00),
        sig(7, guest_asd=0.769, vad=1.00, playing=True),
    ]
    assert run(gate, seq[:7]) == []
    outs = gate.step(seq[7])
    assert [(round(o.t / 0.08), o.accepted, o.reason) for o in outs] == [
        (i, True, "kept_barge_in") for i in range(8)
    ]

    # Safety: if packets 7..8 stay at 0.43 without reaching 0.70, onset still drops after wait.
    stuck = VoiceGate()
    stuck.reset(7)
    ready(stuck)
    stuck_seq = [*seq[:7], sig(7, guest_asd=0.43, vad=1.00), sig(8, guest_asd=0.43, vad=1.00)]
    assert run(stuck, stuck_seq[:7]) == []
    dropped = stuck.step(stuck_seq[7])
    assert len(dropped) == 8 and not any(o.accepted for o in dropped)


def test_solo_fast_passes_ambient_and_speech_with_zero_hold_and_no_zeros():
    gate = VoiceGate(solo_fast=True)
    gate.reset(7)
    (amb,) = gate.step(quiet(0, guest_asd=0.05))
    assert amb.pcm == pcm(0)  # raw ambient PCM preserved, never zeroed
    assert (amb.accepted, amb.reason, amb.late, amb.forward) == (
        False,
        "silenced_no_voice",
        False,
        True,
    )
    for idx, asd in ((1, 0.04), (2, 0.25), (3, 0.85)):
        (out,) = gate.step(sig(idx, guest_asd=asd, vad=0.95))
        assert out.pcm == pcm(idx)
        assert (out.accepted, out.reason, out.late, out.forward) == (
            True,
            "kept_solo_fast",
            False,
            True,
        )


def test_solo_fast_mutes_off_camera_bystander_via_prolonged_silent_face_or_voice_reject():
    # 1. Prolonged hard-silent guest face (6 consecutive packets <= 0.12) mutes off-camera speech.
    gate = VoiceGate(solo_fast=True)
    gate.reset(7)
    outs = [gate.step(sig(i, guest_asd=0.03, vad=0.95))[0] for i in range(7)]
    assert [o.reason for o in outs[:5]] == ["kept_solo_fast"] * 5
    assert [(o.accepted, o.reason) for o in outs[5:]] == [
        (False, "silenced_guest_silent"),
        (False, "silenced_guest_silent"),
    ]
    # Once the guest's lips actually move (> 0.30), solo speech resumes immediately.
    (resumed,) = gate.step(sig(7, guest_asd=0.80, vad=0.95))
    assert (resumed.accepted, resumed.reason) == (True, "kept_solo_fast")

    # 2. Fresh CAM++ voice_reject mutes off-camera bystander immediately.
    vp = VoiceGate(solo_fast=True)
    vp.reset(7)
    ready(vp)
    (rej,) = vp.step(sig(0, guest_asd=0.20, vad=0.95, guest_voice=0.10, voice_fresh=True))
    assert (rej.accepted, rej.reason) == (False, "silenced_other_voice")


def test_solo_fast_switches_to_strict_gate_and_tse_on_nearby_or_talking_second_face():
    from trendcoffee.voice_gate import MULTI_FACE_HOLD_PACKETS

    # 1. Nearby second face (`others_near=True`) holds onset fail-closed and stays strict for
    # `MULTI_FACE_HOLD_PACKETS` after leaving.
    gate = VoiceGate(solo_fast=True)
    gate.reset(7)
    assert gate.step(sig(0, guest_asd=0.50, vad=0.95, others_near=True)) == []  # strict hold!
    # End that utterance cleanly and verify cooldown keeps strict gating active.
    run(gate, [quiet(1, guest_asd=0.05)])
    assert gate.step(sig(2, guest_asd=0.50, vad=0.95)) == []  # still in multi-face cooldown!
    # Drain remaining cooldown packets silently, then verify solo pass-through resumes.
    run(gate, [quiet(3 + i, guest_asd=0.05) for i in range(MULTI_FACE_HOLD_PACKETS)])
    (back,) = gate.step(sig(3 + MULTI_FACE_HOLD_PACKETS, guest_asd=0.50, vad=0.95))
    assert (back.accepted, back.reason, back.late) == (True, "kept_solo_fast", False)

    # 2. Mid-sentence overlap (`others_talking=True`) routes straight into TSE separation.
    ov = VoiceGate(solo_fast=True)
    ov.reset(7)
    ready(ov, tse=True)
    (solo0,) = ov.step(sig(0, guest_asd=0.90, vad=0.95))
    assert (solo0.accepted, solo0.reason) == (True, "kept_solo_fast")
    run(
        ov,
        [
            sig(1 + i, guest_asd=0.90, vad=0.95, others_talking=True)
            for i in range(TSE_HOP_PACKETS)
        ],
    )
    assert len(ov.take_tse_requests()) == 1


def test_playback_solo_never_emits_silenced_echo_and_keeps_local_barge_in():
    gate = VoiceGate(solo_fast=True)
    gate.reset(7)
    outs = [gate.step(sig(i, guest_asd=0.03, vad=0.90, playing=True))[0] for i in range(6)]
    assert [(o.accepted, o.reason, o.late) for o in outs] == [
        (True, "kept_solo_barge", False)
    ] * 6
    (barge,) = gate.step(sig(6, guest_asd=0.90, vad=0.95, playing=True))
    assert (barge.accepted, barge.reason, barge.late) == (True, "kept_barge_in", False)


def test_playback_multi_face_never_emits_silenced_echo_keeps_lagged_barge_in_and_tse():
    # (a) 2-person (`others_near=True`) during playback: 5-packet lagged guest barge-in
    # releases 100% intact as `kept_barge_in` with zero `silenced_echo`.
    gate = VoiceGate(solo_fast=True)
    gate.reset(7)
    outs = run(
        gate,
        [
            sig(i, guest_asd=a, vad=0.95, playing=True, others_near=True)
            for i, a in enumerate((0.09, 0.08, 0.12, 0.41, 0.98, 0.98))
        ],
    )
    assert [(round(o.t / 0.08), o.accepted, o.reason) for o in outs] == [
        (i, True, "kept_barge_in") for i in range(6)
    ]

    # (b) 2-person (`others_near=True`) during playback with voiceprint: oblique-face guest
    # confirms via CAM++ voiceprint and upgrades to `kept_barge_in` (never `silenced_echo`).
    vp = VoiceGate(solo_fast=True)
    vp.reset(7)
    ready(vp)
    outs_vp = run(
        vp,
        [
            sig(0, guest_asd=0.45, vad=0.95, playing=True, others_near=True),
            sig(
                1,
                guest_asd=0.45,
                vad=0.95,
                playing=True,
                others_near=True,
                guest_voice=0.60,
                voice_fresh=True,
            ),
        ],
    )
    assert [(round(o.t / 0.08), o.accepted, o.reason) for o in outs_vp] == [
        (0, True, "kept_barge_in"),
        (1, True, "kept_barge_in"),
    ]

    # (c) 2-person (`others_talking=True`) during playback: silent guest + talking bystander
    # is still silenced cleanly, never leaking and never labeled `silenced_echo`.
    other = VoiceGate(solo_fast=True)
    other.reset(7)
    outs_other = run(
        other,
        [
            *(
                sig(i, guest_asd=0.05, vad=0.95, playing=True, others_talking=True)
                for i in range(6)
            ),
            quiet(6, guest_asd=0.05, playing=True),
        ],
    )
    assert outs_other and not any(o.accepted for o in outs_other)
    assert all(o.reason != "silenced_echo" for o in outs_other)

    # (d) 2-person overlap (`others_talking=True`) during playback with TSE ready routes cleanly
    # into TSE separation with zero `silenced_echo`.
    ov = VoiceGate(solo_fast=True)
    ov.reset(7)
    ready(ov, tse=True)
    outs_ov = run(
        ov,
        [
            sig(i, guest_asd=0.90, vad=0.95, playing=True, others_talking=True)
            for i in range(TSE_HOP_PACKETS)
        ],
    )
    assert len(ov.take_tse_requests()) == 1
    assert all(o.reason != "silenced_echo" for o in outs_ov)


def test_overlap_with_active_lips_and_tse_ready_routes_raw_mix_reject_to_tse():
    # (a) Live gate-150238-236 15:03:58: released turn with TSE ready, active lips (0.51..0.61 >=
    # asd_lips 0.50), and raw-mix CAM++ reject (0.12 <= 0.20) routes to MossFormer2 TSE instead of
    # cutting mid-utterance as `silenced_other_voice`.
    gate = VoiceGate(solo_fast=True)
    gate.reset(7)
    ready(gate, tse=True)
    # Open a confirmed guest turn first.
    run(gate, [sig(0, guest_asd=0.90), sig(1, guest_asd=0.90)])
    asds = [0.607, 0.524, 0.575, 0.519, 0.514]
    while len(asds) < TSE_HOP_PACKETS:
        asds.append(0.55)
    ov_outs = run(
        gate,
        [
            sig(
                2 + i,
                guest_asd=a,
                guest_voice=0.12,
                voice_fresh=True,
                others_talking=True,
            )
            for i, a in enumerate(asds)
        ],
    )
    assert all(o.reason != "silenced_other_voice" for o in ov_outs)
    reqs = gate.take_tse_requests()
    assert len(reqs) == 1
    sep_outs = gate.separated(reqs[0].id, b"".join(reqs[0].packets), kind="voiceprint")
    assert len(sep_outs) == TSE_HOP_PACKETS
    assert all(o.accepted and o.reason == "separated" for o in sep_outs)

    # (b) Onset with TSE ready + active lips (0.55 >= 0.50) + raw-mix reject routes to TSE.
    onset = VoiceGate(solo_fast=True)
    onset.reset(7)
    ready(onset, tse=True)
    onset_outs = run(
        onset,
        [
            sig(i, guest_asd=0.55, guest_voice=0.15, voice_fresh=True, others_talking=True)
            for i in range(TSE_HOP_PACKETS)
        ],
    )
    assert all(o.reason != "silenced_other_voice" for o in onset_outs)
    assert len(onset.take_tse_requests()) == 1

    # (c) Safety 1: lips below `asd_lips` (0.45 < 0.50) with raw-mix reject still cuts.
    below = VoiceGate(solo_fast=True)
    below.reset(7)
    ready(below, tse=True)
    run(below, [sig(0, guest_asd=0.90), sig(1, guest_asd=0.90)])
    (cut_low,) = below.step(
        sig(2, guest_asd=0.45, guest_voice=0.15, voice_fresh=True, others_talking=True)
    )
    assert (cut_low.accepted, cut_low.reason) == (False, "silenced_other_voice")

    # (d) Safety 2: without TSE enrolment (`tse_ready=False`), raw-mix reject still cuts.
    no_tse = VoiceGate(solo_fast=True)
    no_tse.reset(7)
    ready(no_tse, tse=False)
    run(no_tse, [sig(0, guest_asd=0.90), sig(1, guest_asd=0.90)])
    (cut_no_tse,) = no_tse.step(
        sig(2, guest_asd=0.55, guest_voice=0.15, voice_fresh=True, others_talking=True)
    )
    assert (cut_no_tse.accepted, cut_no_tse.reason) == (False, "silenced_other_voice")


def test_packet_ms_40_scales_hold_and_phrase_gap_durations():
    def sig40(i, **kw):
        p = (i + 1).to_bytes(2, "little") * 640
        base = dict(
            t=i * 0.04,
            pcm=p,
            speech=True,
            guest_asd=None,
            guest_visible=True,
            others_talking=False,
            playing=False,
        )
        return Signals(**{**base, **kw})

    gate = VoiceGate(packet_ms=40)
    gate.reset(7)
    # 80 ms HOLD_MAX_PACKETS doubles at 40 ms so physical hold time stays 0.48 s.
    outs = run(gate, [sig40(i, guest_asd=0.5) for i in range(HOLD_MAX_PACKETS * 2)])
    assert outs == []  # still held at 2 * HOLD_MAX_PACKETS
    outs = gate.step(sig40(HOLD_MAX_PACKETS * 2, guest_asd=0.5))
    assert len(outs) == HOLD_MAX_PACKETS * 2 + 1

    # Confirmed turn stays open across PHRASE_GAP_PACKETS * 2 quiet 40 ms packets (<= 0.32 s) and
    # closes on the next quiet packet.
    gap_gate = VoiceGate(packet_ms=40)
    gap_gate.reset(7)
    run(gap_gate, [sig40(i, guest_asd=0.9) for i in range(4)])
    assert gap_gate.turn_open
    for j in range(PHRASE_GAP_PACKETS * 2):
        gap_gate.step(sig40(4 + j, speech=False))
        assert gap_gate.turn_open
    gap_gate.step(sig40(4 + PHRASE_GAP_PACKETS * 2, speech=False))
    assert not gap_gate.turn_open


def test_enrolled_causal_stream_uses_one_packet_hop_and_lookahead():
    def sig40(i, **kw):
        p = (i + 1).to_bytes(2, "little") * 640
        base = dict(
            t=i * 0.04,
            pcm=p,
            speech=True,
            guest_asd=0.85,
            guest_visible=True,
            others_talking=True,
            playing=False,
        )
        return Signals(**{**base, **kw})

    gate = VoiceGate(packet_ms=40, enrolled_hop_packets=1, enrolled_lookahead_packets=1)
    gate.reset(7)
    ready(gate, tse=True)

    # First overlap packet closes stretch immediately (hop=1) and waits for 1 look-ahead packet.
    assert gate.step(sig40(0, guest_voice=0.10, voice_fresh=True)) == []
    assert gate.take_tse_requests() == []
    assert gate.step(sig40(1, guest_voice=0.10, voice_fresh=True)) == []
    (req0,) = gate.take_tse_requests()
    assert len(req0.packets) == 1 and req0.lookahead == 1

    # Voice-checked VoxLock audio passes moving lips even with raw-mix CAM++ reject...
    sep_pcm = b"\x09\x00" * 640
    outs0 = gate.separated(req0.id, sep_pcm, kind="voxlock", asd=[0.85], voice_checked=True)
    assert [(o.accepted, o.reason, o.tse_kind, o.pcm) for o in outs0] == [
        (True, "separated", "voxlock", sep_pcm)
    ]

    # ...while silencing a still face (guest_asd <= asd_reject) to block bystander leak.
    assert gate.step(sig40(2, guest_asd=0.10)) == []
    (req1,) = gate.take_tse_requests()
    outs1 = gate.separated(req1.id, sep_pcm, kind="voxlock", asd=[0.10], voice_checked=True)
    assert (outs1[0].accepted, outs1[0].reason) == (False, "silenced_overlap")
    assert not any(outs1[0].pcm)


def test_group_scope_preserves_active_owner_onset_and_confirmed_turn():
    # Live 2026-12-14 gate-095310-29: flickering group <-> owner scope while the owner speaks must
    # neither drop held moving-lip onset packets as silenced_unconfirmed nor drop _confirmed.
    gate = VoiceGate(solo_fast=True, packet_ms=40)
    gate.reset(7)

    def sig40(i, **kw):
        base = dict(
            t=i * 0.04,
            pcm=(i + 1).to_bytes(2, "little") * 640,
            speech=True,
            guest_asd=0.55,
            guest_visible=True,
            others_talking=False,
            others_near=True,
            playing=False,
            scope="owner",
        )
        return Signals(**{**base, **kw})

    # 1. Owner starts talking (held onset with rising ASD), then scope switches to group:
    assert gate.step(sig40(0, guest_asd=0.15)) == []
    assert gate.step(sig40(1, guest_asd=0.45)) == []
    outs = gate.step(sig40(2, guest_asd=0.85, others_talking=True, scope="group"))
    assert [(o.accepted, o.reason) for o in outs] == [(True, "kept_nearby")] * 3
    assert gate.turn_open is True

    # 2. Scope returns to owner while owner is still moving lips -> stays kept_confirmed!
    (next_out,) = gate.step(sig40(3, guest_asd=0.55, others_talking=False, scope="owner"))
    assert (next_out.accepted, next_out.reason) == (True, "kept_confirmed")

    # 3. Companion-only group speech (silent owner face) does NOT leave turn_open for owner.
    comp = VoiceGate(solo_fast=True, packet_ms=40)
    comp.reset(7)
    (c_out,) = comp.step(sig40(0, guest_asd=0.05, others_talking=True, scope="group"))
    assert (c_out.accepted, c_out.reason) == (True, "kept_nearby")
    assert comp.turn_open is False
