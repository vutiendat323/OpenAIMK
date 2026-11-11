from trendcoffee.voice_gate import HOLD_MAX_PACKETS, PACKET_BYTES, Signals, VoiceGate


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
