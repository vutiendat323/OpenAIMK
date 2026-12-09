# AV-MossFormer2 in the voice gate — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Overlapped guest speech is separated by AV-MossFormer2 from the guest's lips (Visual's
30 fps face crops), with 0.48 s look-ahead, from the first word of a session; MossFormer2 with the
voiceprint pick stays as the fallback.

**Architecture:** Visual tracks faces at 30 fps and pushes the selected track's Light-ASD crops as
binary messages to the ASD owner socket. `VisionAudioBridge` feeds them into a `LipCrops` buffer.
The voice gate opens overlap stretches when lips are usable or the enrolment is ready, waits 6
packets of look-ahead, and `GateSession` sends each stretch to `AvMossFormer2Separator` (or the
MossFormer2 fallback) on the shared TSE thread.

**Tech Stack:** Python 3.12, numpy, PyTorch (fp32), websockets, the perception venv
(`Visual/.venv`, which runs `trendcoffee.av_worker`), `Audio/.venv` for `Audio/` tests.

**Spec:** `docs/superpowers/specs/2026-12-04-av-mossformer2-gate-design.md` (approved 2026-12-04).

## Global Constraints

- Look-ahead 0.48 s = `LOOKAHEAD_PACKETS = 6` (80 ms packets).
- AV window 3.0 s = 1.56 s earlier audio + 0.96 s stretch (12 packets) + 0.48 s look-ahead;
  48,000 samples; 75 crops at 25 Hz.
- Crop: Visual's `prepare_face_crop` (face box widened by 0.4, grey 224, centre 112×112 uint8);
  model input `(x / 255 − 0.4161) / 0.1688`; audio peak-normalised; fp32 (no autocast).
- Output: the stretch part only, scaled by least squares onto the mix's stretch part.
- `Visual/config.py` `track_max_fps` = 30.0 (if a face in view cannot hold 30, the highest rate
  holding ≥ 25, with the reason recorded). Light-ASD reads the same crops.
- Crop lookup: nearest crop within 40 ms per 40 ms bin; usable at ≥ 90 % of bins.
- Clock check: running median of (`span.end` − packet arrival) over 25 packets; |median| > 0.08 s
  turns AV off for the rest of the session.
- With the enrolment (`tse_ready`): AV output must have TitaNet cosine > 0.25 to the enrolment,
  else silence. Without it: per packet, guest ASD < `asd_reject` (0.3) — or `None` — with the
  `ASD_LAG_PACKETS` (2) allowance, or `_other_voice`, leaves as silence.
- `TSE_MAX_WAIT_PACKETS` = 18; a release stays ≤ 30 packets under
  `native_peer.FilteredTrack.MAX_PENDING` = 32 (unchanged unless measured call times force it).
- `TREND_TSE` = `av_mossformer2` (default) | `mossformer2` | `bsrnn`; checkpoint
  `.runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt` with `<checkpoint>.json`
  `{"sha256": …}`; override `TREND_AV_TSE_MODEL`.
- Face crops: memory only, 3 s, cleared at owner change and session end; never logged, written,
  captured or sent to Codex.
- Owner change and session end keep today's privacy boundary (queued audio silenced or dropped).
- **No commits**: the owner decides commits. Shared working tree: exact-string edits only, never
  reformat or revert other sessions' hunks. `Visual/` is also its own Git repository: check
  `git status` in both.
- No restart without the owner's word, after the `find … -newermt` check in `CLAUDE.md`.

## Review Focus

1. The guest turns their head inside a stretch (crops cover < 90 % of the 3 s window): the request
   falls back (MossFormer2 if enrolled, else today's failure path); no crash, no stale crops.
   → Task 7 `test_head_turn_mid_stretch_falls_back`.
2. Visual restarts or the crop stream stops: old crops never cover a new span; `lips` goes false
   within 1 s. → Task 3 `test_stale_crops_do_not_cover_a_new_span`.
3. The bridge re-anchors on a burst (clock jump ≥ 171 ms): AV turns off for the session, one log
   line, MossFormer2 serves. → Task 7 `test_a_clock_offset_over_80_ms_turns_av_off_for_the_session`.
4. Continuous overlap for several seconds: requests do not pile up, the give-up limit holds, and no
   release exceeds 30 packets. → Task 6
   `test_continuous_overlap_never_releases_more_than_30_packets_at_once`.
5. The owner changes while a request waits for look-ahead: the request is discarded, its audio is
   `silenced_owner_changed`, crops are cleared. → Task 6
   `test_owner_change_drops_a_request_waiting_for_lookahead`, Task 7
   `test_owner_change_sets_the_crop_track`.

---

### Task 1: `AvMossFormer2Separator` and the vendored model

**Files:**
- Create: `Audio/src/audio/infrastructure/tse/av_mossformer2/` — from ClearVoice 0.1.2
  `clearvoice/models/av_mossformer2_tse/`: `av_mossformer2.py`, `visual_frontend.py`,
  `mossformer/__init__.py`, `mossformer/utils/{__init__,conv_module,fsmn,normalization,one_path_flash_fsmn,Transformer}.py`,
  `__init__.py`, `SOURCE.md` (same form as `tse/mossformer2/SOURCE.md`: source, Apache-2.0, files,
  upstream sha256, changes). Not `faceDetector/`. Changes: header per file, absolute imports
  (`audio.infrastructure.tse.av_mossformer2.*`), the unused `import torchaudio` dropped.
  The wheel is at `output/blind-sep-2026-11-16/cv/.venv/lib/python3.12/site-packages/clearvoice/`.
- Create: `Audio/src/audio/infrastructure/tse/av_mossformer2_separator.py`
- Modify: `Audio/pyproject.toml` (ruff exclude for the vendored directory, as for `mossformer2`)
- Test: `Audio/tests/infrastructure/test_av_mossformer2_separator.py`

**Interfaces:**
- Produces:
  - `AvModel = Callable[[np.ndarray, np.ndarray], np.ndarray]` — (samples,) float32
    peak-normalised audio, (frames, 112, 112) float32 normalised lips → (samples,) float32.
  - `class AvMossFormer2Separator` with class attributes `window_samples = 48000`,
    `context_s = 1.56`, `lookahead_packets = 6`, `fps = 25`, `enroll_samples = 48000`;
    `__init__(self, checkpoint: str, embedder: Embedder | None, *, device: str = "cuda", model: AvModel | None = None, min_cosine: float = 0.25)`;
    `separate(self, mix: np.ndarray, lips: np.ndarray, enroll: np.ndarray | None, skip: int, n: int) -> np.ndarray`
    returning (n,) float32. `Embedder` is the protocol of `mossformer2_separator.py`.
- Model config: the dict of ClearVoice's `config/inference/AV_MossFormer2_TSE_16K.yaml`
  (`network_reference`: cue lip, backbone resnet18, emb_size 256; `network_audio`: backbone
  mossformer2, encoder_kernel_size 16, encoder_out_nchannels 512, encoder_in_nchannels 1,
  masknet_numspks 1, masknet_chunksize 250, masknet_numlayers 1, masknet_norm "ln",
  masknet_useextralinearlayer False, masknet_extraskipconnection True, intra_numlayers 24,
  intra_nhead 8, intra_dffn 1024, intra_dropout 0, intra_use_positional True,
  intra_norm_before True). Weights: checkpoint key `model`, `module.` prefix stripped, a missing
  or mis-shaped weight raises `RuntimeError` (as `mossformer2_separator._load`).

- [ ] **Step 1: Write the failing tests** (fake `model`, no GPU)

```python
def test_the_stretch_part_is_scaled_onto_the_mix():  # model = lambda a, v: 0.5 * a
    out = sep.separate(mix, lips75, None, skip=24960, n=15360)
    np.testing.assert_allclose(out, mix[24960:40320], atol=1e-5)

def test_lips_are_normalised_as_clearvoice():
    # model records v: v.shape == (75, 112, 112) and v == (crops / 255 - 0.4161) / 0.1688

def test_a_short_mix_is_padded_at_the_front():  # len(mix) 30000 -> model sees 48000, zeros first

def test_with_an_enrolment_a_foreign_voice_is_silenced():  # ToneEmbedder (as the MossFormer2 tests)
    assert not sep.separate(mix, lips75, other_tone, skip, n).any()

def test_a_non_finite_output_raises():  # model returns NaN -> ValueError
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd Audio && .venv/bin/python -m pytest tests/infrastructure/test_av_mossformer2_separator.py -q`
Expected: FAIL (module not found)

- [ ] **Step 3: Vendor the model code and implement the class**; warm-up in `__init__` with zeros
  (as MossFormer2); the real `_load` runs fp32 under `torch.inference_mode()`.

- [ ] **Step 4: Add the real-weights test, skipped without the checkpoint**

```python
@pytest.mark.skipif(not CHECKPOINT.exists(), reason="no AV-MossFormer2 checkpoint")
def test_real_weights_load_and_run_a_window_in_under_a_second():
    # zeros in -> finite out; one 3 s window on CUDA < 1.0 s after warm-up
```

- [ ] **Step 5: Run the Audio suite and the architecture test**

Run: `cd Audio && .venv/bin/python -m pytest -q` and `.venv/bin/ruff check src tests`
Expected: all pass (the real-weights test skips until Task 8 installs the checkpoint).

- [ ] **Step 6: Checkpoint** — list changed files in the task report; no commit.

### Task 2: Offline acceptance with the real separator

**Files:**
- Create: `output/av-tse-2026-12-04/equivalence.py`, `kiosk_crops.py`, `leak.py` (git-ignored)

**Interfaces:**
- Consumes: Task 1 `AvMossFormer2Separator`; the gate npz windows in
  `output/blind-sep-2026-11-16/gate/`; ViCocktail shards and `out/` wavs; `sisdr.py`;
  `.runtime/asd-capture/raw-*.npz` (`pcm`, `audio_t0s`, `crops`, `crop_ts`, `crop_tracks`).
- Run in the av_worker's environment (`Visual/.venv`, the import path `av_transport.py` gives it).

- [ ] **Step 1: `equivalence.py`** — the 164 cases through `separate()` in the gate's request
  shape (1.56 s context, 12-packet stretch, 6 look-ahead packets, `skip`, `n`), writing
  `<case>__avsep.wav` and `<case>__avsep_frozen.wav` (first frame repeated).
  Run `sisdr.py avs480_ls avsep avsep_frozen`.
  Expected: `avsep` medians within ±0.3 dB of `avs480_ls` (10.1 / 8.0); `avsep_frozen` ≤ 0 dB.
- [ ] **Step 2: `kiosk_crops.py`** — targets: speech runs from the staff captures (1.5–8 s, lips
  moving, as `output/falcon-eval-2026-11-13/prepare2.py` selects them), crops mapped to 25 Hz bins
  by nearest timestamp as `AVBuffer.next_window` does; interferer: ViCocktail clean utterances at
  0 / −5 dB. Arms: mix, AV, MossFormer2 with a 3 s enrolment from another run of the same capture.
  Expected: AV median SI-SDR > mix, and ≥ MossFormer2 − 0.5 dB, at both levels. Report the table.
- [ ] **Step 3: `leak.py`** — the interferer alone under (a) the target's frozen lips, (b) the
  target's lips speaking another utterance; output level relative to input (dB) for AV, and with
  the per-packet rule using Light-ASD scores computed offline on the same audio and crops
  (`.runtime/models/light_asd.onnx` through Visual's Light-ASD adapter). Report median and p90;
  propose the pass level to the owner before Task 9's restart.
- [ ] **Step 4: Append the three tables to the PROGRESS entry of Task 9** (or hold them for it).

### Task 3: `LipCrops`

**Files:**
- Create: `Audio/src/audio/domain/lips.py`
- Test: `Audio/tests/domain/test_lips.py`

**Interfaces:**
- Produces: `CROP_SIDE = 112`;
  `class LipCrops`: `__init__(self, history_s: float = 3.0)`,
  `set_track(self, track_id: int | None) -> None` (a different id clears),
  `add(self, track_id: int, ts: float, crop: np.ndarray) -> None` (other tracks dropped; a backward
  timestamp clears, as `AVBuffer.push_crop`; history pruned),
  `clear(self) -> None`,
  `coverage(self, t0: float, t1: float, *, fps: int = 25, tolerance_s: float = 0.04) -> float`,
  `window(self, t0: float, t1: float, *, fps: int = 25, tolerance_s: float = 0.04, min_coverage: float = 0.9) -> np.ndarray | None`
  → (round((t1 − t0) · fps), 112, 112) uint8 or `None`. Bin k is centred at `t0 + (k + 0.5) / fps`;
  a bin without a crop within tolerance takes its nearest crop once coverage passes. Thread-safe.

- [ ] **Step 1: Write the failing tests**: `test_other_tracks_are_dropped`,
  `test_a_new_track_clears`, `test_crops_older_than_history_are_pruned`,
  `test_window_needs_ninety_percent_of_bins` (89 % → None, 90 % → array),
  `test_window_picks_the_nearest_crop_per_bin`, `test_stale_crops_do_not_cover_a_new_span`
  (crops up to t=10, span 12–15 → coverage 0.0), `test_backward_clock_clears`.
- [ ] **Step 2: Run to see them fail** — `cd Audio && .venv/bin/python -m pytest tests/domain/test_lips.py -q`
- [ ] **Step 3: Implement** `audio/domain/lips.py` (numpy only; domain layer imports nothing from
  infrastructure — `tests/test_architecture.py`).
- [ ] **Step 4: Run to see them pass**, plus `.venv/bin/ruff check src tests`.
- [ ] **Step 5: Checkpoint** — no commit.

### Task 4: Visual at 30 fps and the crop push

**Files:**
- Modify: `Visual/config.py:185` (`track_max_fps: float = 30.0`)
- Modify: `Visual/domain/active_speaker.py` (`AVBuffer.set_crop_listener`, call in `push_crop`)
- Modify: `Visual/presentation/ws_server.py` (`asd_crops` command, crop queue and push loop)
- Test: `Visual/tests/domain/test_active_speaker.py`, `Visual/tests/presentation/test_ws_server.py`,
  and the config test file that covers `track_max_fps` validation

**Interfaces:**
- Produces:
  - `AVBuffer.set_crop_listener(self, listener: Callable[[int, float, np.ndarray], None] | None) -> None`;
    `push_crop` calls it after storing a crop of the selected track, outside the lock; a raising
    listener is logged, never propagated.
  - Wire format (Visual side constants, mirrored in Task 5): `LIP_CROP_MAGIC = b"LIP1"`,
    `LIP_CROP_HEADER = struct.Struct("<4sid")` (magic, track id int32, camera ts float64), then
    12,544 bytes (112×112 uint8, row-major).
  - Command from the v2 ASD owner: `{"cmd": "asd_crops", "stream_id": S, "on": true|false}` →
    reply `{"event": "asd_crops_status", "stream_id": S, "status": "ok"|"not_owner"}`.
    Crops go only to that owner, only for its stream, only while on; off again on `_release_asd`
    and on a new `asd_audio_start`. Queue: `collections.deque(maxlen=8)` + an `asyncio.Event`
    (the `_asd_published` pattern); a slow socket drops the oldest crops, never blocks the track loop.
  - The monitor event gains `asd_crops_sent_per_s` (crops sent to the owner over the last second).

- [ ] **Step 1: Write the failing tests**:
  `test_track_rate_default_is_30`;
  `test_push_crop_tells_the_listener_for_the_selected_track_only`;
  `test_asd_crops_only_for_the_owning_stream` (other socket → `not_owner`, gets nothing);
  `test_asd_crops_are_sent_as_binary_with_the_header` (unpack header, track id, ts, 12,544 bytes);
  `test_asd_crops_stop_when_the_owner_leaves`;
  `test_a_slow_owner_keeps_only_the_newest_eight_crops`;
  `test_the_monitor_event_reports_the_crop_send_rate`.
- [ ] **Step 2: Run to see them fail** — `cd Visual && .venv/bin/python -m pytest tests/domain/test_active_speaker.py tests/presentation/test_ws_server.py -q`
- [ ] **Step 3: Implement** the three changes.
- [ ] **Step 4: Run them, then the Visual suite** — `.venv/bin/python -m pytest -q -k "not venv"`
  Expected: pass except the known `test_ports.py` (3.13) and `test_mission_control.py` failures.
- [ ] **Step 5: Checkpoint** — `git status` in the root and in `Visual/`; no commit.

### Task 5: The bridge subscribes and feeds `LipCrops`

**Files:**
- Modify: `Audio/src/audio/infrastructure/vision/asd_bridge.py`
- Test: `Audio/tests/infrastructure/test_speaker_vision.py`

**Interfaces:**
- Consumes: Task 3 `LipCrops`; Task 4 wire format and `asd_crops` command.
- Produces: `VisionAudioBridge(url, session_id, faces, *, crops: LipCrops | None = None)`;
  counters `crops_received: int`, `crops_bad: int`. After a v2 `asd_audio_start` succeeds and
  `crops` is set, it sends `asd_crops` on; a binary message with the right magic and size goes to
  `crops.add(track_id, ts, array)`, any other binary message counts in `crops_bad`; `pin(track_id)`
  also calls `crops.set_track(track_id)`. Text messages are handled as today.

- [ ] **Step 1: Write the failing tests** (the fake Visual server the file already uses):
  `test_the_bridge_subscribes_to_crops_after_the_stream_starts`,
  `test_binary_crops_reach_the_buffer`, `test_a_malformed_crop_is_counted_and_dropped`,
  `test_without_a_buffer_nothing_changes` (no `asd_crops` sent; v1/v2 behaviour as today),
  `test_pin_sets_the_crop_track`.
- [ ] **Step 2: Run to see them fail** — `cd Audio && .venv/bin/python -m pytest tests/infrastructure/test_speaker_vision.py -q`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them and the Audio suite**; ruff.
- [ ] **Step 5: Checkpoint** — no commit.

### Task 6: The gate core

**Files:**
- Modify: `trendcoffee/voice_gate.py`
- Test: `tests/test_voice_gate.py`

**Interfaces:**
- Produces:
  - `LOOKAHEAD_PACKETS = 6`; `TSE_MAX_WAIT_PACKETS = 18`.
  - `Signals.lips: bool = False` — usable crops of the owner now (set by the session).
  - `TseRequest.lookahead: int = 0` — packets after the stretch the separator may read.
  - `Out.tse_kind: str | None = None` — `"av"` or `"voiceprint"` on separated packets.
  - `VoiceGate.separated(self, request_id: int, pcm: bytes | None, kind: str = "voiceprint") -> list[Out]`.
- Rules:
  - `_overlap`: a stretch opens or grows when `self.tse_ready or s.lips`; otherwise rule 6 as today.
  - `_close_stretch` gives the stretch its request id and parks it with a countdown of
    `LOOKAHEAD_PACKETS`; `step` counts down; a parked request moves to `take_tse_requests()` when
    its countdown is 0 and no earlier request is unanswered (one at a time). A closed stretch no
    longer fails because another request is in flight; only `_give_up_waiting` fails it.
  - `_separated_outs` for `kind == "av"` without the enrolment (`not self.tse_ready`): per packet,
    `_other_voice(s)` → `silenced_other_voice`; `s.guest_asd is None`, or `< asd_reject` with the
    next `ASD_LAG_PACKETS` packets of the stretch also `< asd_reject` → `silenced_overlap`; else
    `Out(..., "separated", tse_kind="av")`. With the enrolment, or `kind == "voiceprint"`: as today,
    with `tse_kind` set.
  - `set_owner` also discards parked requests.

- [ ] **Step 1: Write the failing tests**:
  `test_overlap_without_enrolment_opens_a_stretch_when_lips_are_usable`;
  `test_overlap_without_enrolment_or_lips_keeps_rule_6`;
  `test_a_request_waits_for_six_lookahead_packets` (request appears at step 12 + 6,
  `lookahead == 6`);
  `test_a_closed_stretch_waits_for_the_previous_answer_instead_of_failing`;
  `test_wait_limit_is_18`;
  `test_continuous_overlap_never_releases_more_than_30_packets_at_once` (5 s of overlap with lips,
  each answer delivered 6 packets after its request; every `step()` and `separated()` returns
  ≤ 30 forwarded `Out`s);
  `test_av_output_before_enrolment_silences_packets_of_a_silent_face` (three packets at ASD 0.1 →
  `silenced_overlap`; one packet at 0.1 followed within two packets by 0.9 → `separated`);
  `test_av_output_before_enrolment_silences_another_voice`;
  `test_av_output_with_enrolment_is_used_for_every_packet`;
  `test_owner_change_drops_a_request_waiting_for_lookahead`;
  `test_separated_outs_carry_the_tse_kind`.
- [ ] **Step 2: Run to see them fail** — `.venv/bin/python -m pytest tests/test_voice_gate.py -q`
- [ ] **Step 3: Implement.** Existing tests that assert the old fail-on-in-flight rule or
  `TSE_MAX_WAIT_PACKETS == 14` are updated to the new rule in the same change (say which in the
  task report).
- [ ] **Step 4: Run** `tests/test_voice_gate.py tests/test_voice_gate_replay.py tests/test_voice_gate_counterfactual.py tests/test_voice_gate_trace.py`; ruff check/format on the touched file.
- [ ] **Step 5: Checkpoint** — no commit.

### Task 7: `GateSession`

**Files:**
- Modify: `trendcoffee/gate_session.py`
- Test: `tests/test_gate_session.py` (the subprocess pattern of that file)

**Interfaces:**
- Consumes: Task 1 `separate(mix, lips, enroll, skip, n)`, `context_s`, `lookahead_packets`;
  Task 3 `LipCrops`; Task 6 `Signals.lips`, `TseRequest.lookahead`, `separated(..., kind)`,
  `Out.tse_kind`.
- Produces: `GateSession(..., av_separator: Any = None, crops: LipCrops | None = None)`;
  `CLOCK_LIMIT_S = 0.08`, `CLOCK_PACKETS = 25`, `LIPS_RECENT_S = 1.0`;
  attribute `av_off: str | None` (`"not_loaded"`, `"no_crops"`, `"clock"`, or `None`).
- Behaviour:
  - Per packet: append `span.end − arrival`; a running median beyond `CLOCK_LIMIT_S` sets
    `av_off = "clock"` for the session (one av-worker.log line). `lips = av_off is None and
    crops.coverage(span.end − LIPS_RECENT_S, span.end) >= 0.9`.
  - Keep each history packet's `span.start` beside `_history` (same maxlen).
  - `_request_tse`: with `av_off is None`, mix = 1.56 s before the stretch + stretch +
    `request.lookahead` packets; `lips = crops.window(t0, t0 + len(mix) / 16000)` with t0 the
    window's first sample time; kind `"av"` when `lips` is not None, calling
    `av_separator.separate(mix, lips, enrolment if gate.tse_ready else None, skip, n)`. Otherwise
    `"voiceprint"` through `self.separator` exactly as today when `gate.tse_ready`; otherwise
    `separated(id, None)`.
  - `set_owner` also calls `crops.set_track(owner)`; `close()` clears the crops.
  - Decision record: `"tse_kind"`, `"lips"`, `"av_off"`. `_report_tse` adds AV calls and kinds,
    crops received per second (bridge counter), and the largest clock offset.

- [ ] **Step 1: Write the failing tests**: `test_lips_signal_needs_recent_crops`;
  `test_a_clock_offset_over_80_ms_turns_av_off_for_the_session`;
  `test_av_request_uses_context_stretch_and_lookahead_with_matching_crops` (fake AV separator sees
  `len(mix) == 48000`, `lips.shape == (75, 112, 112)`, `skip == 24960`, `n == 15360`);
  `test_head_turn_mid_stretch_falls_back` (crops stop halfway: enrolled → MossFormer2, not
  enrolled → failure path);
  `test_decision_log_names_the_tse_kind_and_why_av_was_off`;
  `test_close_clears_the_crops`; `test_owner_change_sets_the_crop_track`.
- [ ] **Step 2: Run to see them fail** — `.venv/bin/python -m pytest tests/test_gate_session.py -q`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_gate_session.py tests/test_av_worker_ready.py tests/test_av_worker_queue.py`; ruff.
- [ ] **Step 5: Checkpoint** — no commit.

### Task 8: `av_worker` wiring and the checkpoint

**Files:**
- Modify: `trendcoffee/av_worker.py`, `trendcoffee/gate_session.py` (`tse_executor`)
- Test: `tests/test_av_worker_tse.py` (new; subprocess pattern where torch or Audio is imported)
- Install (not in Git): `.runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt` (copy of
  `output/av-tse-2026-12-04/models/AV_MossFormer2_TSE_16K/last_best_checkpoint.pt`) and its
  `.json` manifest with the file's sha256.

**Interfaces:**
- Consumes: Tasks 1, 3, 5, 7.
- Produces: `AV_MOSSFORMER2_MODEL = ".runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt"`;
  `tse_choice() -> str` accepting `"av_mossformer2"` (default), `"mossformer2"`, `"bsrnn"`;
  `Worker.load_av_mossformer2(self, device: str) -> AvMossFormer2Separator | None` (manifest check,
  `TREND_AV_TSE_MODEL` override, ERROR line and `None` on any failure, as `load_mossformer2`);
  `Worker.av_separator`; `tse_executor(*separators)` warming each on the one thread.
  `begin_gate` builds one `LipCrops` per session, passes it to `VisionAudioBridge(..., crops=…)`
  and `GateSession(..., av_separator=self.av_separator, crops=…)` only when `av_separator` is set;
  `end()` drops it.

- [ ] **Step 1: Write the failing tests**: `test_tse_choice_defaults_to_av_mossformer2`;
  `test_tse_choice_accepts_the_three_names`; `test_an_av_load_failure_keeps_mossformer2`;
  `test_without_av_the_bridge_gets_no_crop_buffer`.
- [ ] **Step 2: Run to see them fail.**
- [ ] **Step 3: Implement; install the checkpoint and manifest.**
- [ ] **Step 4: Run** the root suite (command in `CLAUDE.md`; expected: the baseline's known
  failures only), `cd Audio && .venv/bin/python -m pytest -q` (the real-weights test now runs),
  the Visual suite, and ruff (`.venv/bin/ruff check trendcoffee tests`, format check on touched
  files only).
- [ ] **Step 5: Checkpoint** — no commit.

### Task 9: Documents, then live checks on the owner's word

**Files:**
- Modify: `docs/PROGRESS.md` (new dated entry at the end), `CLAUDE.md` (the voice gate line:
  overlap separated by AV-MossFormer2 from the guest's lips, MossFormer2 + voiceprint fallback,
  `TREND_TSE` values), `docs/ONBOARDING.md` and `docs/workflows/kiosk-project-rules.md` lines that
  name MossFormer2 as the current separator (find them with `rg -n MossFormer2 docs CLAUDE.md`).

- [ ] **Step 1: Write the documents** (exact-string edits), with Task 2's tables.
- [ ] **Step 2: Ask the owner for the restart.** Before it: `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>'` lists only this work's files. Restart API and Visual with `scripts/kiosk.py` (Visual's track rate needs its restart).
- [ ] **Step 3: Check startup** — av-worker.log: AV-MossFormer2 loaded with sha256 verified and
  the TSE thread warmed; GPU memory (`nvidia-smi`); Visual monitor feed: fps ≈ 30, and
  `timing_ms.track` p90 with a face in view (record it; lower `track_max_fps` per the constraint if
  30 does not hold).
- [ ] **Step 4: One-person staff check (Light-ASD at 30 fps), with the owner** — speaking and
  silent phases and word starts; compare ASD scores and the share of `kept_*` /
  `silenced_guest_silent` with the same kind of 15 fps logs from before; report any threshold
  change to the owner before it ships.
- [ ] **Step 5: Read real guest sessions** over the next days: `tse_kind=av` on overlapped packets
  before the enrolment, AV call and failure counts, separated-packet delay, and the conversations
  (`scripts/kiosk_sessions.py`). Add the findings to PROGRESS.
