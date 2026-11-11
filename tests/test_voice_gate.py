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


def test_a_playing_packet_leaves_an_open_held_utterance_untouched():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.step(sig(0, guest_asd=0.8)) == []  # held under rule 2
    assert gate.step(sig(1, guest_asd=0.9, playing=True))[0].reason == "kept_barge_in"
    outs = gate.step(sig(2, guest_asd=0.9))  # 2nd confirmation (the playing one did not count)
    assert [o.pcm for o in outs] == [pcm(0), pcm(2)]


def test_an_utterance_open_when_the_voiceprint_becomes_ready_finishes_under_rule_2():
    gate = VoiceGate()
    gate.reset(7)
    assert gate.step(sig(0, guest_asd=0.8)) == []
    ready(gate)
    outs = gate.step(sig(1, guest_asd=0.8, guest_voice=0.1))  # rule 3 would silence this
    assert {o.reason for o in outs} == {"kept_confirmed"} and len(outs) == 2
    gate.step(sig(2, speech=False))
    assert gate.step(sig(3, guest_asd=0.8, guest_voice=0.1))[0].reason == "silenced_other_voice"


def test_an_uncertain_voice_while_another_face_talks_is_silence_until_overlap_exists():
    gate = VoiceGate()
    gate.reset(7)
    ready(gate)
    out = gate.step(sig(0, guest_asd=0.9, guest_voice=0.55, others_talking=True))[0]
    assert out.reason == "silenced_other_voice" and not out.accepted
