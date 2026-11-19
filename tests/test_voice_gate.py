import pytest

from trendcoffee.voice_gate import (
    HOLD_MAX_PACKETS,
    HOLD_WAIT_MAX_PACKETS,
    PACKET_BYTES,
    PHRASE_GAP_PACKETS,
    TSE_HOP_PACKETS,
    TSE_MAX_WAIT_PACKETS,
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


def test_a_playing_packet_first_ends_a_held_utterance_in_order():
    gate = VoiceGate()
    gate.reset(7)
    assert run(gate, [sig(0, guest_asd=0.5), sig(1, guest_asd=0.5)]) == []  # held
    outs = gate.step(sig(2, guest_asd=0.9, playing=True))
    assert [(o.t, o.reason) for o in outs] == [
        (0.0, "silenced_unconfirmed"),
        (0.08, "silenced_unconfirmed"),
        (0.16, "kept_barge_in"),
    ]
    assert not any(outs[0].pcm) and not any(outs[1].pcm) and outs[2].pcm == pcm(2)
    # an onset whose lips moved leaves as an undecided phrase end, before Trend's packet
    other = VoiceGate()
    other.reset(7)
    assert run(other, [sig(0, guest_asd=0.8), sig(1, guest_asd=0.5)]) == []
    outs = other.step(sig(2, guest_asd=0.9, playing=True))
    assert [(o.t, o.accepted, o.reason) for o in outs] == [
        (0.0, True, "kept_phrase_end"),
        (0.08, True, "kept_phrase_end"),
        (0.16, True, "kept_barge_in"),
    ]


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
        assert reasons.count(reason) == 30  # the evidence stays countable for the decision log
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


FITS_NATIVE = 26  # FilteredTrack.MAX_PENDING 32 minus a margin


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
        [sig(i, guest_asd=0.9, others_talking=True, guest_voice=0.6) for i in range(12)],
        native,
    )
    (request,) = gate.take_tse_requests()
    solo = [sig(12 + i, guest_asd=0.9, guest_voice=0.8) for i in range(25)]
    outs = drive(gate, solo, native)
    assert native.lost == 0 and native.max_pending <= FITS_NATIVE
    assert [o.reason for o in outs][:12] == ["kept_mix_tse_failed"] * 12
    assert [round(o.t / 0.08) for o in outs] == list(range(37))  # microphone order
    assert gate.separated(request.id, None) == []  # the driver's late answer is stale


def test_a_stretch_closing_while_another_request_is_in_flight_goes_out_as_the_mix():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    over = dict(guest_asd=0.9, others_talking=True)
    run(gate, [sig(i, **over) for i in range(2 * TSE_HOP_PACKETS)])
    (first,) = gate.take_tse_requests()
    assert gate.take_tse_requests() == []  # at most one request in flight
    outs = gate.separated(first.id, b"\x07\x00" * (TSE_HOP_PACKETS * PACKET_BYTES // 2))
    assert [o.reason for o in outs] == ["separated"] * TSE_HOP_PACKETS + [
        "kept_mix_tse_failed"
    ] * TSE_HOP_PACKETS
    assert [round(o.t / 0.08) for o in outs] == list(range(2 * TSE_HOP_PACKETS))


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
        [sig(i, **over) for i in range(3)]
        + [sig(3, **solo)]  # the companion's mouth paused for one packet
        + [sig(4 + i, **over) for i in range(3)]
        + [sig(7, **solo), sig(8, **solo)]
        + [sig(9 + i, **over) for i in range(2)]
        + [sig(11 + i, speech=False) for i in range(3)]  # the third pause closes it
    )
    run(gate, script)
    (request,) = gate.take_tse_requests()
    assert request.packets == tuple(pcm(i) for i in range(12))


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


@pytest.mark.xfail(
    strict=True,
    reason="NEEDS_CONTEXT: the ruling's '2 consecutive explicit vetoes drop the held onset' "
    "drops packets 0-1 (ASD 0.06, 0.2 <= asd_reject) before ASD reaches 0.95; packets 2-5 pass",
)
def test_with_a_voiceprint_a_stale_asd_onset_passes_from_its_first_packet():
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


def test_two_explicit_vetoes_drop_a_held_onset():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    first = run(gate, [sig(0, guest_asd=0.5)])
    vetoed = run(gate, [sig(1, guest_asd=0.1), sig(2, guest_asd=0.1)])
    assert first == []
    assert [o.reason for o in vetoed] == ["silenced_guest_silent"] * 3


def test_with_a_voiceprint_a_barge_in_onset_passes_once_its_voice_is_not_another():
    # Changed 2026-11-11 (live lip test while Trend spoke): the onset waits for a voice score.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    onset = [sig(i, guest_asd=0.9, playing=True) for i in range(2)]
    assert run(gate, onset) == []
    outs = gate.step(sig(2, guest_asd=0.9, guest_voice=0.5, trend_voice=0.2, playing=True))
    assert [o.reason for o in outs] == ["kept_barge_in"] * 3
    assert [o.pcm for o in outs] == [pcm(0), pcm(1), pcm(2)]


def test_trends_echo_held_at_an_onset_is_not_released():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    echo = [sig(i, guest_asd=0.5, trend_voice=0.9, playing=True) for i in range(3)]
    barge = [
        sig(3, guest_asd=0.9, playing=True),
        sig(4, guest_asd=0.9, guest_voice=0.5, trend_voice=0.2, playing=True),
    ]
    outs = run(gate, echo + barge)
    assert [(o.accepted, o.reason) for o in outs] == [(False, "silenced_echo")] * 3 + [
        (True, "kept_barge_in")
    ] * 2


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
    # (the first one's silence is not sent while the released onset is still queued natively)
    assert [(o.accepted, o.reason) for o in outs] == [(False, "silenced_overlap")] * 2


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
    # (the pause that ends the phrase is on-time silence, dropped to pay back the late word)
    assert [round(o.t / 0.08) for o in outs] == list(range(2 + PHRASE_GAP_PACKETS))
    assert [o.reason for o in outs] == (
        ["kept_phrase_end"] * 2 + ["silenced_no_voice"] * PHRASE_GAP_PACKETS
    )
    assert not any(o.forward for o in outs[2:])  # late silence is for the log only


def test_a_short_word_just_before_trend_speaks_is_still_released():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    word = [lips(0), lips(1, asd=0.5)]
    pause = [sig(2 + i, speech=False, playing=True) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = run(gate, [*word, *pause])
    assert [o.reason for o in outs if o.accepted] == ["kept_phrase_end"] * 2


# Rule 1 with a voiceprint, changed 2026-11-11 (live lip test while Trend spoke, session
# 16:56:57): Light-ASD is high when the guest's lips move over Trend's voice or another voice,
# so a barge-in onset waits for a voice score, like every other onset.


def test_while_trend_plays_lip_movement_alone_does_not_release_a_barge_in():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert run(gate, [lips(i, playing=True) for i in range(6)]) == []


def test_while_trend_plays_lip_movement_over_another_voice_is_dropped():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    outs = run(gate, [*(lips(i, playing=True) for i in range(12)), lips(12, 0.05, playing=True)])
    # the barge-in onset waits for its voice score (no 0.48 s limit without evidence)
    assert [round(o.t / 0.08) for o in outs] == list(range(13))
    assert [o.reason for o in outs] == ["silenced_echo"] * 13


def test_after_a_barge_in_the_guests_uncertain_voice_still_passes_while_trend_plays():
    # Live 16:54:22: the guest's own barge-in scored 0.52-0.61 and was silenced (needed 0.65).
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    run(gate, [lips(0, 0.7, playing=True)])
    assert gate.step(lips(1, 0.5, playing=True))[0].reason == "kept_barge_in"
    assert gate.step(lips(2, 0.2, playing=True))[0].reason == "silenced_echo"


def test_an_onset_that_starts_while_trend_plays_is_released_by_the_words_after_it():
    # Live 16:57:59: the onset began in Trend's playback tail and was released on ASD alone.
    # Since 2026-11-16 the guest's words after Trend stopped release it on ASD like any onset;
    # each packet Trend played over passes only rule 1 (high ASD, not Trend's voice and, with a
    # voiceprint, an onset voice score above the reject).
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    onset = [lips(0, playing=True, trend_voice=0.3), lips(1, playing=True, trend_voice=0.9)]
    assert run(gate, onset) == []
    assert gate.step(lips(2)) == []  # one confirmation: the tail does not count
    outs = gate.step(lips(3))
    assert [(o.accepted, o.reason) for o in outs] == [
        (False, "silenced_echo"),  # no voice score yet
        (False, "silenced_echo"),  # Trend's voice
        (True, "kept_asd"),
        (True, "kept_asd"),
    ]
    onset = [lips(0, playing=True, trend_voice=0.3), lips(1, playing=True, trend_voice=0.3)]
    scored = VoiceGate()  # with a voice score that is not a reject the tail passes rule 1
    scored.reset(7)
    ready(scored)
    run(scored, onset)
    outs = scored.step(lips(2, voice=0.4))
    assert [(o.accepted, o.reason) for o in outs] == [(True, "kept_asd")] * 3
    rejected = VoiceGate()  # a reject drops it all
    rejected.reset(7)
    ready(rejected)
    run(rejected, onset)
    outs = rejected.step(lips(2, voice=0.2))
    assert not any(o.accepted for o in outs) and len(outs) == 3


def test_an_unscored_playback_tail_without_high_asd_stays_echo():
    # Review probe 2026-11-16: 1.6 s of Trend's playback left with the guest's words after it.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    tail = [sig(i, guest_asd=0.5, playing=True) for i in range(20)]
    words = [sig(20 + i, guest_asd=0.9) for i in range(2)]
    outs = by_packet(run(gate, [*tail, *words]))
    assert [outs[i].reason for i in range(20)] == ["silenced_echo"] * 20
    assert outs[20].accepted and outs[21].accepted


def test_a_playback_tail_without_asd_or_with_a_low_trend_score_stays_echo():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    tail = [sig(i, guest_asd=a, trend_voice=0.6, playing=True) for i, a in enumerate((None, 0.4))]
    words = [sig(2 + i, guest_asd=0.9, guest_voice=0.5) for i in range(2)]
    outs = by_packet(run(gate, [*tail, *words]))
    assert [outs[i].reason for i in (0, 1)] == ["silenced_echo"] * 2
    assert outs[2].accepted and outs[3].accepted


def test_a_scored_playback_tail_with_high_asd_is_released():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    tail = [sig(i, guest_asd=0.95, trend_voice=0.3, playing=True) for i in range(2)]
    words = [sig(2, guest_asd=0.9, guest_voice=0.4), sig(3, guest_asd=0.9)]
    outs = by_packet(run(gate, [*tail, *words]))
    assert all(outs[i].accepted for i in range(4))


def test_without_a_voiceprint_a_barge_in_still_passes_on_asd():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.step(lips(0, playing=True))[0].reason == "kept_barge_in"


# Lip sync (SyncNet) left the per-packet decisions (2026-11-16, voice gate reduction: no window
# <= 0.8 s kept 95 % of guest speech and rejected 85 % of moving-lip negatives); enrolment keeps
# the 1.52 s check.


def by_packet(outs):
    """Packet index -> Out (on-time silence may be dropped to pay back late audio)."""
    return {round(o.t / 0.08): o for o in outs}


def test_enrolment_needs_good_lip_sync_once_lip_sync_is_running():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.may_enroll(lips(0)) is True  # lip sync not running (or not yet scored)
    assert gate.may_enroll(lips(0), lip_sync_running=True) is False
    assert gate.may_enroll(lips(0, guest_sync=2.4), lip_sync_running=True) is False
    assert gate.may_enroll(lips(0, guest_sync=2.5), lip_sync_running=True) is True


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


def test_an_overlap_stretch_is_separated_whatever_its_lip_sync():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate, tse=True)
    outs = stretch_outs(gate, [over(i, guest_sync=s) for i, s in enumerate((None, 0.6, 0.7))])
    assert [o.reason for o in outs if o.accepted] == ["separated"] * 3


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


def test_the_lip_sync_threshold_is_2_5():
    # User decision 2026-11-12: 3.0 cut parts of the guest's own long talk (lip sync 2-3); at 2.5
    # the live lip tests of that morning were still all stopped (replay) and the staff capture kept
    # 99 % of guest speech and rejected 90 % of silent mouthing. Since 2026-11-16 only enrolment
    # reads it.
    gate = VoiceGate()
    gate.reset(7)
    assert gate.thresholds.sync_accept == 2.5
    assert gate.may_enroll(lips(0, guest_sync=2.6), lip_sync_running=True)
    assert not gate.may_enroll(lips(0, guest_sync=2.4), lip_sync_running=True)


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


def test_a_one_word_answer_after_trend_stops_is_released():
    gate = VoiceGate()
    gate.reset(7)
    trend = [sig(i, speech=False, playing=True) for i in range(2)]
    word = [sig(2, guest_asd=0.9), sig(3, guest_asd=0.5), sig(4, guest_asd=0.5)]
    after = [sig(5 + i, speech=False) for i in range(PHRASE_GAP_PACKETS + 1)]
    outs = by_packet(run(gate, [*trend, *word, *after]))
    assert all(outs[i].accepted for i in (2, 3, 4))
    assert {outs[i].reason for i in (2, 3, 4)} <= {"kept_asd", "kept_phrase_end"}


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


def test_a_barge_in_onset_still_waits_for_a_voice_score_with_a_voiceprint():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    play = dict(guest_asd=0.9, trend_voice=0.3, playing=True)
    assert run(gate, [sig(i, **play) for i in range(3)]) == []
    outs = gate.step(sig(3, guest_voice=0.4, **play))
    assert [(o.pcm, o.reason) for o in outs] == [(pcm(i), "kept_barge_in") for i in range(4)]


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


def test_a_barge_in_onset_with_a_voiceprint_waits_for_its_score_beyond_0_48_s():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    play = dict(guest_asd=0.9, trend_voice=0.3, playing=True)
    assert run(gate, [sig(i, **play) for i in range(10)]) == []
    outs = gate.step(sig(10, guest_voice=0.4, **play))
    assert [(o.pcm, o.reason) for o in outs] == [(pcm(i), "kept_barge_in") for i in range(11)]


def test_no_decision_reads_the_lip_sync_score():
    asd = [0.9, 0.5, None, 0.1, 0.1, 0.95, 0.95, 0.5, 0.2, 0.9]

    def script(sync):
        packets = []
        for i, a in enumerate(asd * 4):
            phase = i // len(asd)
            packets.append(
                sig(
                    i,
                    guest_asd=a,
                    speech=i % 7 != 6,
                    others_talking=phase == 1 and i % 3 == 0,
                    playing=phase == 2 and i % 2 == 0,
                    guest_voice=0.5 if phase == 3 else None,
                    guest_sync=sync,
                )
            )
        return packets

    def outs(sync, *, voiceprint, tse):
        gate = VoiceGate()
        gate.reset(7)
        if voiceprint:
            ready(gate, tse=tse)
        return [(o.t, o.accepted, o.reason, o.late) for o in run(gate, script(sync))]

    for voiceprint, tse in ((False, False), (True, False), (True, True)):
        assert outs(None, voiceprint=voiceprint, tse=tse) == outs(
            0.5, voiceprint=voiceprint, tse=tse
        )


# Word start before the VAD onset (user decision 2026-11-16). Silero can score a word's first
# syllable under 0.5; that audio left as silence ("Thanh toán" heard as "Toán", 09:55:54 and
# 13:01:55 on 2026-11-14). Up to two non-speech packets with VAD >= `lead_vad`, Trend silent and
# nobody else talking, wait; they leave with the utterance when its first packet is accepted.
def quiet(i, vad, **kw):
    return sig(i, speech=False, vad=vad, **kw)


def test_a_word_start_the_vad_scored_low_leaves_with_the_released_utterance():
    gate = VoiceGate()
    gate.reset(7)
    first = run(gate, [quiet(0, 0.01), quiet(1, 0.2), quiet(2, 0.1)])
    assert [(o.t, o.accepted, o.reason) for o in first] == [(0.0, False, "silenced_no_voice")]
    outs = run(gate, [sig(3 + i, guest_asd=0.9) for i in range(3)])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(1, 6)]  # in microphone order
    assert [o.reason for o in outs[:2]] == ["kept_lead_in"] * 2
    assert all(o.accepted and o.forward for o in outs)
    assert outs[0].late and outs[1].late


def test_at_most_two_packets_before_the_onset_are_kept():
    gate = VoiceGate()
    gate.reset(7)
    held = run(gate, [quiet(0, 0.2), quiet(1, 0.2), quiet(2, 0.2)])
    assert [(o.t, o.accepted, o.late, o.forward) for o in held] == [(0.0, False, True, False)]
    outs = run(gate, [sig(3 + i, guest_asd=0.9) for i in range(3)])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(1, 6)]
    assert [o.reason for o in outs[:2]] == ["kept_lead_in"] * 2


def test_the_word_start_is_silence_when_the_utterance_is_not_released():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [quiet(0, 0.2), quiet(1, 0.2)])
    outs = run(gate, [sig(2, guest_asd=0.4), sig(3, guest_asd=0.4), quiet(4, 0.0)])
    assert not any(o.accepted for o in outs)
    assert [o.t for o in outs if o.forward] == [0.32]  # only the on-time pause is sent on


def test_low_vad_trend_playing_or_another_face_talking_keeps_on_time_silence():
    for kw in (dict(vad=0.02), dict(vad=0.2, playing=True), dict(vad=0.2, others_talking=True)):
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


def test_the_word_start_is_silence_before_trends_barge_in_or_an_overlap():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [quiet(0, 0.2), quiet(1, 0.2)])
    outs = run(gate, [sig(2, guest_asd=0.9, playing=True)])
    assert [(o.t, o.accepted) for o in outs[:2]] == [(0.0, False), (0.08, False)]
    other = VoiceGate()
    other.reset(7)
    ready(other, tse=True)
    run(other, [quiet(0, 0.2), quiet(1, 0.2)])
    outs = run(other, [sig(2, guest_asd=0.9, guest_voice=0.6, others_talking=True)])
    assert [(o.t, o.accepted) for o in outs] == [(0.0, False), (0.08, False)]


def test_a_changed_owner_silences_the_waiting_word_start():
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [quiet(0, 0.2)])
    outs = gate.set_owner(9)
    assert [(o.t, o.accepted, o.forward) for o in outs] == [(0.0, False, False)]
    outs = run(gate, [sig(1 + i, guest_asd=0.9) for i in range(3)])
    assert "kept_lead_in" not in [o.reason for o in outs]


def test_a_word_start_over_a_silent_guest_face_stays_silence():
    # Voice gate reduction 2026-11-16: a released packet passes the per-packet checks, the word
    # start too (counterfactual on the 2026-11-14 logs: word starts at ASD 0.27 newly kept).
    gate = VoiceGate()
    gate.reset(7)
    run(gate, [quiet(0, 0.2, guest_asd=0.25), quiet(1, 0.2, guest_asd=0.4)])
    outs = run(gate, [sig(2 + i, guest_asd=0.9) for i in range(2)])
    assert [(o.t, o.accepted, o.reason) for o in outs[:2]] == [
        (0.0, False, "silenced_guest_silent"),
        (0.08, True, "kept_lead_in"),
    ]
    assert [o.pcm for o in outs[1:]] == [pcm(1), pcm(2), pcm(3)]


def test_with_a_voiceprint_the_word_start_follows_the_held_onset():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    run(gate, [quiet(0, 0.1)])
    outs = run(gate, [sig(1, guest_asd=0.9, guest_voice=0.8)])
    assert [(o.t, o.accepted, o.reason) for o in outs] == [
        (0.0, True, "kept_lead_in"),
        (0.08, True, "kept_voice"),
    ]
    rejected = VoiceGate()
    rejected.reset(7)
    ready(rejected)
    run(rejected, [quiet(0, 0.1)])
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


def test_held_playback_never_reaches_the_overlap_mix_unchecked():
    # Final review probe: Trend's own voice (trend_voice 0.9) over the guest's moving lips is
    # held; a companion then talks. The held packets Trend played over leave as rule 1 says.
    for tse in (False, True):
        gate = VoiceGate()
        gate.reset(7)
        ready(gate, tse=tse)
        held = [sig(i, guest_asd=0.9, playing=True, trend_voice=0.9) for i in range(5)]
        outs = run(gate, [*held, sig(5, guest_asd=0.9, others_talking=True)])
        for request in gate.take_tse_requests():
            outs += gate.separated(request.id, None)
        outs += run(gate, [sig(6 + i, speech=False) for i in range(3)])
        for request in gate.take_tse_requests():
            outs += gate.separated(request.id, None)
        by_t = {round(o.t, 2): o for o in outs}
        assert [by_t[round(i * 0.08, 2)].reason for i in range(5)] == ["silenced_echo"] * 5
        assert not any(by_t[round(i * 0.08, 2)].accepted for i in range(5))
        assert by_t[0.4].accepted, tse


# Live 2026-11-19 16:17:45 (gate-161353-196.jsonl): the guest said ~0.8 s while Trend spoke. The
# held barge-in waited for its voice score (12 speech packets); the guest's still face in the
# pause after the words vetoed it twice and dropped it, one packet before the score came (0.539,
# Trend 0.145). User decision 2026-11-19 (direction 2): a still face in a pause is no veto while a
# barge-in waits for its score, and once the voice is the guest's, a packet Trend played over needs
# heard words, moving lips (ASD >= 0.5) and a voice more like the guest's than Trend's, not high
# ASD on every packet.
LIVE_ASD = (0.734, 0.909, 0.713, 0.712, 0.627, 0.576, 0.597, 0.614, 0.616, 0.887, 0.504)
LIVE_VAD = (0.97, 0.973, 0.912, 0.942, 0.997, 0.988, 0.973, 0.972, 0.983, 0.827, 0.114)


def live_barge_in():
    words = [
        sig(i, guest_asd=a, vad=v, playing=True)
        for i, (a, v) in enumerate(zip(LIVE_ASD, LIVE_VAD, strict=True))
    ]
    pause = [
        sig(11, guest_asd=0.069, vad=0.004),
        sig(12, guest_asd=0.055, vad=0.002, guest_voice=0.539, trend_voice=0.145),
    ]
    return words, pause


def test_a_short_barge_in_is_kept_when_its_voice_score_comes_after_the_words():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    words, pause = live_barge_in()
    outs = by_packet(run(gate, [*words, *pause]))
    assert [outs[i].accepted for i in range(10)] == [True] * 10  # the words
    assert [outs[i].pcm for i in range(10)] == [pcm(i) for i in range(10)]
    assert not outs[10].accepted  # the breath after them (VAD 0.114)


def test_a_still_face_while_the_voice_is_heard_still_drops_a_barge_in():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    words, _ = live_barge_in()
    still = [sig(11 + i, guest_asd=0.05, vad=0.95, playing=True) for i in range(2)]
    outs = run(gate, [*words, *still])
    assert outs and not any(o.accepted for o in outs)


def test_a_scored_barge_in_passes_on_lips_that_are_not_still_unless_it_sounds_like_trend():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    assert gate.step(lips(0, 0.7, playing=True))[0].reason == "kept_barge_in"
    assert gate.step(lips(1, 0.6, asd=0.5, playing=True))[0].reason == "kept_barge_in"
    assert gate.step(lips(2, 0.6, asd=0.4, playing=True))[0].reason == "silenced_echo"
    assert gate.step(lips(3, 0.6, asd=0.6, vad=0.3, playing=True))[0].reason == "silenced_echo"
    trend = lips(4, 0.5, asd=0.6, trend_voice=0.55, playing=True)
    assert gate.step(trend)[0].reason == "silenced_echo"
    # Trend's echo scored up to 0.435 against the guest's voiceprint: not enough here.
    assert gate.step(lips(5, 0.43, asd=0.6, playing=True))[0].reason == "silenced_echo"


def test_a_barge_in_that_never_gets_a_voice_score_is_still_dropped():
    # Echo safety: words shorter than the 12 speech packets a score needs leave no score.
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    words, _ = live_barge_in()
    quiet = [sig(11 + i, guest_asd=0.05, vad=0.01, speech=False) for i in range(30)]
    outs = run(gate, [*words[:8], *quiet])
    assert not any(o.accepted for o in outs)
