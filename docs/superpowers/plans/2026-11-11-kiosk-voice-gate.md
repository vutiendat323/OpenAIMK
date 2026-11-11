# Kiosk Voice Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new voice gate in the Fusion worker that passes only the khách hiện tại's speech to Trend, selectable against today's Fusion by one setting.

**Architecture:** A pure decision core (`trendcoffee/voice_gate.py`, standard library only) takes one `Signals` record per 80 ms microphone packet and returns the packets to forward. A driver (`trendcoffee/gate_session.py`, runs in `av_worker`) builds `Signals` from the existing adapters (Silero VAD, Light-ASD via `VisionAudioBridge`, Visual MAR, TitaNet, Trend's voiceprint) and runs BSRNN for overlaps. `av_worker` chooses the driver or today's `SpeakerStream` from `TREND_VOICE_GATE`; the host and its `pcm` events are unchanged except a new `owner` message.

**Tech Stack:** Python 3.12, asyncio, onnxruntime (Silero VAD), the `Audio/` adapters unchanged (`VisionAudioBridge`, `FaceTrackBuffer`, `TitaNetEmbedder`, `TseSeparator`, `BotVoiceprint`), pytest, Ruff.

**Spec:** `docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md` (approved 2026-11-11). Read it first; rule numbers below are the spec's.

## Global Constraints

- Python ≥3.12; Ruff format/lint with 100-column lines; test-first (a red test before code).
- No change inside `Audio/` or to Visual's models; import `Audio/` adapters as they are.
- Setting `TREND_VOICE_GATE`: `fusion` (default) or `gate`. Any other value = `fusion` with one warning.
- Initial thresholds: ASD accept 0.7, ASD reject 0.3, voice match 0.65, voice reject 0.45, Trend-voice match 0.70; rule 2 confirms on 2 packets.
- Packets are 80 ms: 2560 bytes of 16 kHz mono int16 (`PACKET_BYTES = 2560`).
- TSE: hop 1.0 s, context 1.5 s (measured: SI-SDR 9.4/13.4/8.8 dB, +≈1.2 s); enrolment 3 s; guest voiceprint usable at 1.5 s.
- Logs carry numbers and labels only, never PCM, transcripts or embeddings; keep the last 30 phiên phục vụ.
  Capture mode (Task 7) is the only PCM on disk: staff-only, `.runtime/`, deleted after use.
- Tests use fixtures: no real merchant orders, payments or printer jobs. Do not switch the live kiosk to `gate`
  before Task 8 passes and the user approves.
- Root tests run in `.venv` (no numpy): the core must import only the standard library. Driver/VAD tests run
  in `Visual/.venv/bin/python` through a subprocess, skipped when it is missing (pattern:
  `tests/test_fusion_bot_voice.py::test_worker_builds_trends_voiceprint_from_this_sessions_bot_audio`).
- The working tree is shared with another session: stage only the files a task names.

## Review Focus

1. Visual stops or the faces go stale mid-phiên: the guest counts as hidden (`guest_visible=False`,
   `guest_asd=None`); with a voiceprint, voice-only acceptance continues; without one, silence. Test in Task 2.
2. The guest's track id changes while an utterance is held: held packets become silence, the voiceprint and
   TSE enrolment are kept. Test in Task 1.
3. A long utterance that never confirms: at most `HOLD_MAX_PACKETS` (24 = 1.92 s) are held, so a release
   never overflows the native input queue (`FilteredTrack.MAX_PENDING` 32). Test in Task 1.
4. BSRNN raises or returns nothing: the stretch is forwarded as the mix when the guest ASD was high,
   otherwise silence; packets queued behind it are released in order. Test in Task 3.
5. Trend's voiceprint is not built yet while Trend plays: rule 1 decides on guest ASD (and the guest
   voiceprint when ready) only. Test in Task 2.

---

### Task 1: Gate core — signals, owner, rule 2 hold and release, latency debt

**Files:**
- Create: `trendcoffee/voice_gate.py`
- Test: `tests/test_voice_gate.py`

**Interfaces:**
- Produces:
  - `PACKET_BYTES = 2560`, `PACKET_S = 0.08`, `HOLD_MAX_PACKETS = 24`
  - `@dataclass(frozen=True) class Thresholds: asd_accept=0.7, asd_reject=0.3, voice_match=0.65, voice_reject=0.45, trend_match=0.70, confirm_packets=2`
  - `@dataclass(frozen=True) class Signals: t: float; pcm: bytes; speech: bool; guest_asd: float | None; guest_visible: bool; others_talking: bool; playing: bool; guest_voice: float | None = None; trend_voice: float | None = None`
  - `@dataclass(frozen=True) class Out: t: float; pcm: bytes; accepted: bool; reason: str` (`pcm` is silence when not accepted)
  - `class VoiceGate(thresholds: Thresholds = Thresholds())` with `owner: int | None`, `voiceprint_ready: bool`, `tse_ready: bool`,
    `reset(owner: int | None) -> None` (new guest: clears everything), `set_owner(owner: int | None) -> list[Out]`,
    `set_enrolment(voiceprint_ready: bool, tse_ready: bool) -> None`, `step(s: Signals) -> list[Out]`.
- Reasons used here: `silenced_no_guest`, `silenced_no_voice`, `kept_confirmed` (held packets released and the
  rest of that utterance), `kept_mix_overlap` (same release when another face talked during it — rules 2 + 6),
  `silenced_unconfirmed`, `silenced_owner_changed`, `silenced_hold_limit`.

- [ ] **Step 1: Write the failing tests**

```python
from trendcoffee.voice_gate import HOLD_MAX_PACKETS, PACKET_BYTES, Signals, VoiceGate

def pcm(i):  # distinct audio per packet, to check order
    return (i + 1).to_bytes(2, "little") * (PACKET_BYTES // 2)

def sig(i, **kw):
    base = dict(t=i * 0.08, pcm=pcm(i), speech=True, guest_asd=None, guest_visible=True,
                others_talking=False, playing=False)
    return Signals(**{**base, **kw})

def run(gate, signals):
    return [out for s in signals for out in gate.step(s)]

def test_without_a_guest_everything_is_silence():
    gate = VoiceGate(); gate.reset(None)
    outs = run(gate, [sig(0, guest_asd=0.95), sig(1, guest_asd=0.95)])
    assert [o.reason for o in outs] == ["silenced_no_guest"] * 2
    assert not any(any(o.pcm) for o in outs)

def test_an_utterance_is_held_then_released_from_its_first_word_on_two_confirmed_packets():
    gate = VoiceGate(); gate.reset(7)
    asd = [0.40, 0.55, 0.72, 0.96, 0.9]  # the measured "dạ" ramp
    outs = run(gate, [sig(i, guest_asd=a) for i, a in enumerate(asd)])
    assert [o.pcm for o in outs] == [pcm(i) for i in range(5)]  # nothing cut, in order
    assert {o.reason for o in outs} == {"kept_confirmed"}
    assert all(o.accepted for o in outs)

def test_one_confirmed_packet_is_not_enough_and_the_utterance_ends_silent():
    gate = VoiceGate(); gate.reset(7)
    outs = run(gate, [sig(0, guest_asd=0.5), sig(1, guest_asd=0.8), sig(2, speech=False)])
    assert [o.reason for o in outs][:2] == ["silenced_unconfirmed"] * 2
    assert not any(o.accepted for o in outs)

def test_another_face_talking_still_releases_the_mix_before_a_voiceprint_rule_6():
    gate = VoiceGate(); gate.reset(7)
    outs = run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(3)])
    assert {o.reason for o in outs} == {"kept_mix_overlap"} and all(o.accepted for o in outs)

def test_a_changed_owner_silences_held_packets():
    gate = VoiceGate(); gate.reset(7)
    gate.step(sig(0, guest_asd=0.5))
    outs = gate.set_owner(9)
    assert [o.reason for o in outs] == ["silenced_owner_changed"] and gate.owner == 9

def test_holding_never_exceeds_the_limit():
    gate = VoiceGate(); gate.reset(7)
    outs = run(gate, [sig(i, guest_asd=0.5) for i in range(HOLD_MAX_PACKETS + 5)])
    assert [o.reason for o in outs] == ["silenced_hold_limit"] * 5

def test_silence_after_a_release_is_dropped_until_the_delay_is_paid_back():
    gate = VoiceGate(); gate.reset(7)
    run(gate, [sig(i, guest_asd=a) for i, a in enumerate([0.5, 0.5, 0.8, 0.9])])  # confirmed at packet 3
    quiet = run(gate, [sig(4 + i, speech=False) for i in range(4)])
    assert len(quiet) == 1  # packets 0-2 came late: 3 silent packets are not sent
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/bin/pytest -q tests/test_voice_gate.py`
Expected: FAIL, `ModuleNotFoundError: No module named 'trendcoffee.voice_gate'`.

- [ ] **Step 3: Implement the module**

Standard library only. The gate keeps the open utterance's held packets (`speech=True` starts or continues it;
`speech=False` ends it). While not confirmed, `step` returns nothing for a held packet; when the count of held
packets with `guest_asd >= asd_accept` reaches `confirm_packets`, it returns all held packets in order, then
forwards the rest of that utterance live. Debt: each *accepted* packet returned later than its own `step` call
adds one to `self._debt`; a silent `Out` while `_debt > 0` is not returned and lowers the debt by one; late
silent `Out`s (unconfirmed, hold limit) never add debt. Rules 1 and 3–5 are
Task 2/3: until then route every case with `voiceprint_ready=False` and `playing=False` here.

- [ ] **Step 4: Run to verify they pass**

Run: `.venv/bin/pytest -q tests/test_voice_gate.py && .venv/bin/ruff check trendcoffee/voice_gate.py tests/test_voice_gate.py && .venv/bin/ruff format --check trendcoffee/voice_gate.py tests/test_voice_gate.py`
Expected: all pass, Ruff clean.

- [ ] **Step 5: Commit**

```bash
git add trendcoffee/voice_gate.py tests/test_voice_gate.py
git commit -m "feat: voice gate core holds an utterance until the guest's face confirms it"
```

### Task 2: Gate core — Trend playing (rule 1), voiceprint ready (rules 3, 4), enrolment

**Files:**
- Modify: `trendcoffee/voice_gate.py`
- Test: `tests/test_voice_gate.py`

**Interfaces:**
- Consumes: Task 1's `VoiceGate`, `Signals`, `Out`, `Thresholds`.
- Produces: `VoiceGate.may_enroll(s: Signals) -> bool` and the reasons `kept_voice`, `kept_asd`,
  `kept_voice_hidden`, `kept_barge_in`, `silenced_guest_silent`, `silenced_other_voice`, `silenced_echo`,
  `silenced_hidden_unknown`.

- [ ] **Step 1: Write the failing tests**

```python
def ready(gate, tse=False):
    gate.set_enrolment(voiceprint_ready=True, tse_ready=tse)

def test_voice_match_is_accepted_and_an_explicitly_silent_face_vetoes_it():
    gate = VoiceGate(); gate.reset(7); ready(gate)
    assert gate.step(sig(0, guest_asd=0.8, guest_voice=0.8))[0].reason == "kept_voice"
    assert gate.step(sig(1, guest_asd=0.1, guest_voice=0.9))[0].reason == "silenced_guest_silent"

def test_another_voice_is_silenced():
    gate = VoiceGate(); gate.reset(7); ready(gate)
    assert gate.step(sig(0, guest_asd=0.5, guest_voice=0.2))[0].reason == "silenced_other_voice"

def test_an_uncertain_short_word_is_accepted_on_asd_when_nobody_else_talks():
    gate = VoiceGate(); gate.reset(7); ready(gate)
    assert gate.step(sig(0, guest_asd=0.9, guest_voice=0.55))[0].reason == "kept_asd"
    assert gate.step(sig(1, guest_asd=0.9, guest_voice=None))[0].reason == "kept_asd"

def test_a_hidden_guest_or_stale_camera_is_judged_on_voice_alone():
    gate = VoiceGate(); gate.reset(7); ready(gate)
    hidden = dict(guest_visible=False, guest_asd=None)
    assert gate.step(sig(0, guest_voice=0.8, **hidden))[0].reason == "kept_voice_hidden"
    assert gate.step(sig(1, guest_voice=0.55, **hidden))[0].reason == "silenced_hidden_unknown"

def test_without_a_voiceprint_a_hidden_guest_is_silence():
    gate = VoiceGate(); gate.reset(7)
    outs = run(gate, [sig(i, guest_visible=False, guest_asd=None) for i in range(3)] + [sig(3, speech=False)])
    assert not any(o.accepted for o in outs)

def test_while_trend_plays_only_the_guests_barge_in_passes():
    gate = VoiceGate(); gate.reset(7); ready(gate)
    play = dict(playing=True)
    assert gate.step(sig(0, guest_asd=0.9, guest_voice=0.8, trend_voice=0.2, **play))[0].reason == "kept_barge_in"
    assert gate.step(sig(1, guest_asd=0.9, guest_voice=0.8, trend_voice=0.9, **play))[0].reason == "silenced_echo"
    assert gate.step(sig(2, guest_asd=0.2, guest_voice=None, trend_voice=None, **play))[0].reason == "silenced_echo"

def test_while_trend_plays_without_trends_voiceprint_asd_decides():
    gate = VoiceGate(); gate.reset(7)
    assert gate.step(sig(0, guest_asd=0.9, playing=True))[0].reason == "kept_barge_in"

def test_only_clear_solo_guest_speech_enrolls():
    gate = VoiceGate(); gate.reset(7)
    assert gate.may_enroll(sig(0, guest_asd=0.8))
    for kw in (dict(guest_asd=0.6), dict(guest_asd=0.8, others_talking=True), dict(guest_asd=0.8, playing=True),
               dict(guest_asd=0.8, guest_visible=False), dict(guest_asd=0.8, speech=False)):
        assert not gate.may_enroll(sig(1, **kw))
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/bin/pytest -q tests/test_voice_gate.py`
Expected: the new tests FAIL (unknown reasons / missing `may_enroll`); Task 1 tests still pass.

- [ ] **Step 3: Implement the rules in `VoiceGate.step`**

Order per speech packet with a guest: rule 1 when `playing` (accept only if `guest_asd >= asd_accept`, and
`trend_voice` is None or `< trend_match`, and — when `voiceprint_ready` — `guest_voice >= voice_match`);
otherwise rule 2 (Task 1) when not `voiceprint_ready`; otherwise rules 3/4: visible → veto when
`guest_asd is not None and guest_asd <= asd_reject`; `guest_voice >= voice_match` keep; `guest_voice <= voice_reject`
silence; uncertain or None → keep on `guest_asd >= asd_accept` when `not others_talking`, else Task 3's overlap
path (until Task 3 exists: silence `silenced_other_voice`); hidden → keep only on `guest_voice >= voice_match`.
`may_enroll`: `speech and guest_visible and not others_talking and not playing and guest_asd >= asd_accept`.

- [ ] **Step 4: Run to verify they pass**

Run: `.venv/bin/pytest -q tests/test_voice_gate.py && .venv/bin/ruff check trendcoffee/voice_gate.py tests/test_voice_gate.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add trendcoffee/voice_gate.py tests/test_voice_gate.py
git commit -m "feat: voice gate rules for Trend playing, a known guest voice and a hidden guest"
```

### Task 3: Gate core — overlap repair with TSE (rule 5), mix before enrolment (rule 6), order

**Files:**
- Modify: `trendcoffee/voice_gate.py`
- Test: `tests/test_voice_gate.py`

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces: `TSE_HOP_PACKETS = 12` (≈1.0 s), `@dataclass(frozen=True) class TseRequest: id: int; packets: tuple[bytes, ...]`,
  `VoiceGate.take_tse_requests() -> list[TseRequest]`, `VoiceGate.separated(request_id: int, pcm: bytes | None) -> list[Out]`,
  reasons `separated`, `kept_mix_overlap`, `kept_mix_tse_failed`, `silenced_overlap`.

- [ ] **Step 1: Write the failing tests**

```python
def test_overlap_after_enrolment_goes_to_tse_and_later_speech_waits_in_order():
    gate = VoiceGate(); gate.reset(7); ready(gate, tse=True)
    over = [sig(i, guest_asd=0.9, others_talking=True, guest_voice=0.6) for i in range(3)]
    assert run(gate, over) == []
    assert run(gate, [sig(3, speech=False)]) == []        # the overlap ended: request out, order kept
    (request,) = gate.take_tse_requests()
    assert request.packets == tuple(pcm(i) for i in range(3))
    after = run(gate, [sig(4, guest_asd=0.9, guest_voice=0.8)])
    assert after == []                                     # waits behind the repair
    outs = gate.separated(request.id, b"\x05\x00" * (3 * PACKET_BYTES // 2))
    # the silent packet 3 is dropped to pay back the 3-packet delay (Task 1 debt)
    assert [o.reason for o in outs] == ["separated"] * 3 + ["kept_voice"]
    assert outs[0].pcm == b"\x05\x00" * (PACKET_BYTES // 2) and outs[-1].pcm == pcm(4)

def test_a_long_overlap_is_cut_into_hops():
    gate = VoiceGate(); gate.reset(7); ready(gate, tse=True)
    run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(TSE_HOP_PACKETS + 1)])
    assert [len(r.packets) for r in gate.take_tse_requests()] == [TSE_HOP_PACKETS]

def test_overlap_with_a_voiceprint_but_no_tse_enrolment_forwards_the_mix():
    gate = VoiceGate(); gate.reset(7); ready(gate, tse=False)
    assert gate.step(sig(0, guest_asd=0.9, others_talking=True))[0].reason == "kept_mix_overlap"
    assert gate.step(sig(1, guest_asd=0.2, others_talking=True))[0].reason == "silenced_overlap"

def test_a_failed_separation_forwards_the_mix_in_order():
    gate = VoiceGate(); gate.reset(7); ready(gate, tse=True)
    run(gate, [sig(i, guest_asd=0.9, others_talking=True) for i in range(2)] + [sig(2, speech=False)])
    (request,) = gate.take_tse_requests()
    outs = gate.separated(request.id, None)
    assert [o.reason for o in outs][:2] == ["kept_mix_tse_failed"] * 2
    assert [o.pcm for o in outs][:2] == [pcm(0), pcm(1)]
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/bin/pytest -q tests/test_voice_gate.py`
Expected: new tests FAIL (`TSE_HOP_PACKETS`/`take_tse_requests` missing).

- [ ] **Step 3: Implement overlap routing**

Overlap = `others_talking and guest_asd >= asd_accept` while `voiceprint_ready` (plus the uncertain-voice case of
Task 2 when `others_talking`). With `tse_ready`: collect packets into the open stretch; close it when overlap ends
or at `TSE_HOP_PACKETS`, queue a `TseRequest`; from the first open stretch on, every later `Out` waits in a FIFO
until `separated` delivers that request (split its PCM back into packets; `None` = mix when the stretch had high
guest ASD, which overlap packets always have). Without `tse_ready`: rule 6, mix or `silenced_overlap`. Released
late packets count toward the Task 1 debt.

- [ ] **Step 4: Run to verify they pass**

Run: `.venv/bin/pytest -q tests/test_voice_gate.py && .venv/bin/ruff check trendcoffee/voice_gate.py tests/test_voice_gate.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add trendcoffee/voice_gate.py tests/test_voice_gate.py
git commit -m "feat: voice gate repairs overlapped speech with TSE and keeps packet order"
```

### Task 4: Silero VAD adapter

**Files:**
- Create: `trendcoffee/vad.py`
- Create (not committed, git-ignored): `.runtime/models/silero_vad.onnx`
- Test: `tests/test_vad.py`

**Interfaces:**
- Produces: `class SileroVad(path: str | Path, threshold: float = 0.5, hangover_packets: int = 3)` with
  `packet(pcm: bytes) -> bool` (speech in this 80 ms packet, with 240 ms hangover) and `reset() -> None`;
  `last_probability: float` for logs. CPU only (`onnxruntime` `CPUExecutionProvider`).

- [ ] **Step 1: Fetch the model**

Run: `curl -L -o .runtime/models/silero_vad.onnx https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx && ls -l .runtime/models/silero_vad.onnx`
Expected: a file of about 2 MB (Silero VAD v5, MIT licence). Record its sha256 in the task's PROGRESS note.

- [ ] **Step 2: Write the failing test** (subprocess in `Visual/.venv/bin/python`, skipped without it or without the model)

Assertions inside the subprocess: Trend's `trendcoffee/static/voice/maple/greeting.wav` resampled to 16 kHz and
cut into 2560-byte packets gives `packet(...) is True` for at least 60 % of packets; 25 packets of zeros give
`False` for every packet after the 3-packet hangover; after `reset()`, a zero packet gives `False`.

- [ ] **Step 3: Run to verify it fails** — Run: `.venv/bin/pytest -q tests/test_vad.py`; Expected: FAIL (`trendcoffee.vad` missing).

- [ ] **Step 4: Implement `SileroVad`**

Follow Silero's own v5 `OnnxWrapper`: 512-sample frames at 16 kHz with a 64-sample context prepended, inputs
`input` (float32, PCM/32768), `state` (float32 zeros `(2, 1, 128)` carried between calls) and `sr` (int64 16000).
Keep a remainder buffer across packets; a packet is speech when any finished frame's probability ≥ `threshold`.

- [ ] **Step 5: Run to verify it passes** — Run: `.venv/bin/pytest -q tests/test_vad.py && .venv/bin/ruff check trendcoffee/vad.py tests/test_vad.py`; Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add trendcoffee/vad.py tests/test_vad.py
git commit -m "feat: Silero VAD adapter for the voice gate"
```

### Task 5: Gate session driver in the worker

**Files:**
- Create: `trendcoffee/gate_session.py`
- Test: `tests/test_gate_session.py` (subprocess in `Visual/.venv/bin/python` with fakes; no models, no GPU)

**Interfaces:**
- Consumes: `VoiceGate`, `Signals`, `Out`, `TseRequest` (Tasks 1–3); `SileroVad` (Task 4); from `Audio/`:
  `VisionAudioBridge.offer/pin/wait_for_evidence/start/close/ready/stream_id`, `FaceTrackBuffer.present/mouth/
  tracks_at/active_speaker/fresh/anchor`, `VISION_WINDOW_SECS`, `TitaNetEmbedder.embed(int16 ndarray)`,
  `TseSeparator.separate(float32 mix, float32 enroll)`, `BotVoiceprint.embedding`.
- Produces: `class GateSession(*, owner: int | None, bridge, faces, vad, embedder, separator, trend_voiceprint: Callable[[], ndarray | None], on_pcm: Callable[[bytes, bool, str], Awaitable[None]], on_decision: Callable[[dict], None], log_dir: Path | None)` with
  `async start()`, `push_audio(pcm: bytes) -> None` (non-blocking), `playback(playing: bool) -> None`,
  `set_owner(track_id: int | None) -> None`, `media_missing(now: float) -> list[str]`, `async close()`.
  Constants: `PLAYBACK_TAIL_S = 0.3`, `ASD_WAIT_S = 0.12`, `EMBED_WINDOW_S = 1.0`, `EMBED_EVERY_PACKETS = 4`,
  `TSE_CONTEXT_S = 1.5`, `VOICEPRINT_S = 1.5`, `ENROL_S = 3.0`, `MOUTH_ACTIVE = 0.5`, `LOG_KEEP = 30`.

- [ ] **Step 1: Write the failing tests** (fake bridge, faces, VAD, embedder, separator; run in `Visual/.venv`)

- `test_asd_is_pinned_to_the_owner_and_follows_a_new_owner`: after `start()`, fake `bridge.pin` was called with 7;
  after `set_owner(9)`, with 9.
- `test_signals_come_from_the_adapters`: one speech packet with fake faces (owner 7 present, ASD 0.9; track 3 mouth
  0.8) produces a decision record with `guest_asd == 0.9`, `guest_visible is True`, `others_talking is True`.
- `test_asd_wait_is_skipped_when_packets_queue_up`: with 3 packets queued before processing, fake
  `wait_for_evidence` is awaited at most once.
- `test_enrolment_sets_voiceprint_then_tse_ready`: 19 enrollable packets (1.52 s) → gate `voiceprint_ready` True,
  `tse_ready` False; 38 packets (3.04 s) → both True; a playing or overlapped packet is never enrolled.
- `test_tse_runs_off_the_event_loop_and_its_result_is_forwarded`: an overlap stretch reaches the fake separator in
  an executor thread with `TSE_CONTEXT_S` of earlier raw audio prepended; `on_pcm` then receives `separated` packets.
- `test_decision_log_has_numbers_only_and_keeps_30_files`: each line is JSON with keys `t, reason, accepted, vad,
  guest_asd, guest_visible, others_talking, playing, guest_voice, trend_voice, delay_ms`; no value is bytes or a
  string longer than 40 characters; after 32 sessions only 30 files remain.

- [ ] **Step 2: Run to verify they fail** — Run: `.venv/bin/pytest -q tests/test_gate_session.py`; Expected: FAIL (`trendcoffee.gate_session` missing).

- [ ] **Step 3: Implement `GateSession`**

`push_audio`: `span = bridge.offer(pcm, 16000, 1)` at once (the bridge's sample clock), then enqueue
`(pcm, span)`; a single `_run` task builds `Signals` per packet: VAD; when speech and the queue is short,
`wait_for_evidence(faces, span.start, span.end, timeout=ASD_WAIT_S, track_id=owner)`; `guest_asd =
faces.active_speaker(owner, span.start, span.end, stream_id=bridge.stream_id, now=time.time())`; `guest_visible =
faces.fresh(now) and faces.present(owner, t-VISION_WINDOW_SECS, t+VISION_WINDOW_SECS)`; `others_talking` = any
other track with `faces.mouth(...) >= MOUTH_ACTIVE`; `playing` from `playback` plus `PLAYBACK_TAIL_S`; voice
scores = cosine of the newest embedding of the last `EMBED_WINDOW_S` of speech (computed every
`EMBED_EVERY_PACKETS` in the existing embedding executor) against the guest voiceprint / Trend's voiceprint.
Enrol packets for which `gate.may_enroll` is true; the guest voiceprint is the normalised mean of TitaNet
embeddings of the enrolled audio. Each `Out` goes to `on_pcm`; each decided speech packet goes to `on_decision`
(the host's "fusion" event) and to the log file `.runtime/voice-gate/gate-<HHMMSS>-<owner>.jsonl`.

- [ ] **Step 4: Run to verify they pass** — Run: `.venv/bin/pytest -q tests/test_gate_session.py && .venv/bin/ruff check trendcoffee/gate_session.py tests/test_gate_session.py`; Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add trendcoffee/gate_session.py tests/test_gate_session.py
git commit -m "feat: gate session builds voice gate signals from the existing perception adapters"
```

### Task 6: Worker and host wiring, `TREND_VOICE_GATE`, `owner` message

**Files:**
- Modify: `trendcoffee/av_worker.py` (`Worker.load`, `begin`, `command`, `media_missing`, `end`)
- Modify: `trendcoffee/av_transport.py` (`FusionProcess.owner`)
- Modify: `trendcoffee/kiosk.py` (`observe`, `_connect_voice` where `fusion.begin` is called)
- Test: `tests/test_av_worker_ready.py`, `tests/test_fusion_bot_voice.py` (pattern), `tests/test_kiosk_runtime.py`

**Interfaces:**
- Consumes: `GateSession` (Task 5), `SileroVad` (Task 4).
- Produces: `voice_gate_mode() -> str` in `av_worker` (`"fusion"`/`"gate"` from `TREND_VOICE_GATE`);
  IPC `{"type": "owner", "generation": g, "track_id": int | None}`; `FusionProcess.owner(track_id: int | None) -> None` (async);
  `InteractionHost.fusion_owner: int | None`.

- [ ] **Step 1: Write the failing tests**

- `test_voice_gate_mode_defaults_to_fusion_and_rejects_unknown_values` (`fusion` for unset and `"abc"`, `gate` for `"gate"`).
- `test_gate_mode_begins_a_gate_session_instead_of_the_speaker_stream` (fake modules as in
  `test_a_session_publishes_its_fusion_state_to_the_visual_console`): `worker.session` is a `GateSession`,
  `worker.stream is None`; `audio`, `playback`, `owner` commands reach the session; `media_missing` asks the session.
- `test_gate_mode_does_not_load_the_diarizer` (fake `load` modules: `SortformerDiarizer` never constructed).
- `test_fusion_process_sends_owner_only_during_a_session` (pattern: `test_fusion_process_sends_bot_audio_in_bounded_frames_and_never_blocks`).
- `test_kiosk_tells_fusion_when_presence_finds_the_guest_after_a_touch_start` (fake fusion with `owner`; a manual
  session begun with `policy.track_id None`, then a camera event that makes presence enter with track 7 →
  `fusion.owner(7)` once; same track again → no second call).

- [ ] **Step 2: Run to verify they fail** — Run: `.venv/bin/pytest -q tests/test_av_worker_ready.py tests/test_kiosk_runtime.py -k "gate or owner"`; Expected: FAIL.

- [ ] **Step 3: Implement**

`Worker.load` skips `SortformerDiarizer` in gate mode and loads `SileroVad(ROOT/".runtime/models/silero_vad.onnx")`;
`begin` builds `FaceTrackBuffer`, `VisionAudioBridge`, `GateSession` (with `self.bot_voiceprint` from 2026-11-11
and `on_pcm` → `offer_pcm({"type": "pcm", ...})` exactly as today) instead of `SpeakerStream`; the `fusion` path
is untouched. Host: remember `fusion_owner` at `fusion.begin`; in `observe`, when active and
`policy.track_id != fusion_owner`, `await fusion.owner(policy.track_id)` (suppress errors like `playback`).

- [ ] **Step 4: Run to verify they pass**

Run: `.venv/bin/pytest -q -p no:cacheprovider --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`
Expected: everything passes except the 13 known collection errors (no `numpy`/`cv2` in `.venv`).

- [ ] **Step 5: Commit**

```bash
git add trendcoffee/av_worker.py trendcoffee/av_transport.py trendcoffee/kiosk.py tests/test_av_worker_ready.py tests/test_kiosk_runtime.py
git commit -m "feat: TREND_VOICE_GATE selects the voice gate in the Fusion worker; owner follows presence"
```

### Task 7: Staff capture and offline replay

**Files:**
- Modify: `trendcoffee/gate_session.py` (capture when `TREND_VOICE_GATE_CAPTURE=1`)
- Create: `scripts/voice_gate_replay.py`
- Test: `tests/test_gate_session.py`, `tests/test_voice_gate_replay.py`

**Interfaces:**
- Consumes: `GateSession`, `VoiceGate`, `Thresholds`, `SileroVad`.
- Produces: capture file `.runtime/voice-gate/capture-<HHMMSS>.jsonl`, one line per packet:
  `{"t", "pcm" (base64), "guest_asd", "guest_visible", "others_talking", "playing"}`;
  `python scripts/voice_gate_replay.py CAPTURE [--asd-accept F] [--voice-match F] [--out approved.wav]` prints
  counts per reason and writes the approved audio for listening.

- [ ] **Step 1: Write the failing tests**: capture off by default (no file); on, lines have exactly those keys;
  replay of a 3-line synthetic capture with a fake VAD prints a JSON summary whose reason counts sum to 3.
- [ ] **Step 2: Run to verify they fail** — Run: `.venv/bin/pytest -q tests/test_voice_gate_replay.py tests/test_gate_session.py -k capture`; Expected: FAIL.
- [ ] **Step 3: Implement** — replay recomputes VAD and voice scores (TitaNet, TSE optional with `--tse`) offline and feeds the
  same `VoiceGate`; it never contacts the kiosk. Write a warning line to stderr when capture is on.
- [ ] **Step 4: Run to verify they pass** — same command; Expected: PASS, Ruff clean.
- [ ] **Step 5: Commit**

```bash
git add trendcoffee/gate_session.py scripts/voice_gate_replay.py tests/test_gate_session.py tests/test_voice_gate_replay.py
git commit -m "feat: staff capture and offline replay for tuning the voice gate"
```

### Task 8: Live A/B with staff (manual, with the user)

**Files:**
- Create: `docs/evals/kiosk-voice-gate.md`
- Modify: `docs/PROGRESS.md`

- [ ] **Step 0:** With the user's go-ahead, bring `feat/voice-gate` into the main tree (merge or cherry-pick),
  mindful of the other session's uncommitted files there; the default `TREND_VOICE_GATE` stays unset.
- [ ] **Step 1:** With the user present and no guest (`curl -s http://127.0.0.1:8080/api/kiosk/status` →
  `session_active: false`), keep `TREND_VOICE_GATE` unset (fusion) and run the spec's scenarios (a)–(f), about 30 s
  each, with staff. Record per scenario: companion speech passed, Trend echo passed, guest words lost, whether (d)
  needed a repeat, and the delay (`delay_ms` p50/p90 from the gate log in gate mode; for fusion, the 0.7 s hold).
- [ ] **Step 2:** Set `TREND_VOICE_GATE=gate` in `.runtime/kiosk.env`, restart only the API
  (`scripts/kiosk.py stop --service api`, `start --service api`), repeat (a)–(f) with capture on
  (`TREND_VOICE_GATE_CAPTURE=1`). Capture is on **only for these staff runs**: it records raw microphone audio
  (owner-only files, at most 12 sessions per worker, the newest 12 files kept).
- [ ] **Step 3:** Unset `TREND_VOICE_GATE_CAPTURE` in `.runtime/kiosk.env`, restart only the API, then tune
  thresholds with `scripts/voice_gate_replay.py` on the captures only; delete `.runtime/voice-gate/capture-*.jsonl`.
- [ ] **Step 4:** Check that `TREND_VOICE_GATE_CAPTURE` is unset in `.runtime/kiosk.env` (restart only the API if
  it was not) and that no `.runtime/voice-gate/capture-*.jsonl` is left (delete them). Write
  `docs/evals/kiosk-voice-gate.md` (numbers per scenario, both gates, the spec's pass criteria, what passed and
  what did not; report `delay_ms` separately for `late` records — released onsets and repaired stretches — and
  live ones) and a dated `docs/PROGRESS.md` entry. Set `TREND_VOICE_GATE` back to unset unless the user approves
  `gate` after reading the results.
- [ ] **Step 5: Commit**

```bash
git add docs/evals/kiosk-voice-gate.md docs/PROGRESS.md
git commit -m "docs: live A/B of the voice gate against Fusion"
```
