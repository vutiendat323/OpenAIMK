# Voice Gate Reduction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce the kiosk voice gate to lips (ASD) + voice (TitaNet) with a 0.48 s onset hold, drop SyncNet from per-packet decisions, and separate real overlap with MossFormer2 instead of BSRNN.

**Architecture:** The pure per-packet core `trendcoffee/voice_gate.py` (`VoiceGate`) is rewritten in place behind its current driver interface; `trendcoffee/gate_session.py` keeps driving it and loses the decision-side lip-sync window logic. A new `MossFormer2Separator` meets the existing `Separator` port (`separate(mix, enroll) -> guest audio`) and picks the guest's stream with the gate's TitaNet embedder. An offline counterfactual replays logged `Signals` through the old and new cores.

**Tech Stack:** Python 3.12, numpy, PyTorch 2.14 (`Visual/.venv`, where `av_worker` runs), MossFormer2_SS_16K (ClearVoice model code, Apache-2.0, vendored), TitaNet (NeMo), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-11-16-voice-gate-reduction-design.md` (approved 2026-11-16, commit 78cd1be).

## Global Constraints

- Driver interface of `VoiceGate` unchanged: `reset(owner)`, `set_owner(owner) -> list[Out]`, `set_enrolment(voiceprint_ready, tse_ready)`, `step(s: Signals) -> list[Out]`, `separated(request_id, pcm) -> list[Out]`, `take_tse_requests() -> list[TseRequest]`, `may_enroll(s, *, lip_sync_running=False) -> bool`, `contradicts_voiceprint(s) -> bool`; `Signals`, `Out`, `TseRequest`, `Thresholds` keep their fields.
- `HOLD_MAX_PACKETS = 6` (0.48 s); `confirm_packets = 2`; `_VETO_PACKETS = 2`; `PHRASE_GAP_PACKETS = 4`; `TSE_HOP_PACKETS = 12`; thresholds `asd_accept 0.7`, `asd_reject 0.3`, `voice_match 0.65`, `voice_reject 0.25`, `trend_match 0.70`, `sync_accept 2.5` unchanged.
- Removed from the core: `ASD_DISTRUST_PACKETS`, `RECHECK_ACCEPT`, `SYNC_CARRY_PACKETS`, `SCORE_WAIT_PACKETS`, `_PREROLL_PACKETS`, the `kept_asd_short`/`silenced_lip_sync`/`silenced_preroll_limit` reasons, and every use of `guest_sync` except `may_enroll`.
- Lead-in kept unchanged (user decision 2026-11-16, commit 5ace7a8): `LEAD_IN_PACKETS` 2, `Thresholds.lead_vad` 0.03, `Signals.vad`, reason `kept_lead_in`, and its 8 tests in `tests/test_voice_gate.py` (`test_a_word_start_the_vad_scored_low_leaves_with_the_released_utterance` … `test_with_a_voiceprint_the_word_start_follows_the_held_onset`) must keep passing; the word start leaves just before the released onset whatever release rule fired (`kept_asd`, `kept_voice`, `kept_hold_limit`, `kept_phrase_end`).
- Unchanged behaviour: rule 1 echo (barge-in: high ASD, not Trend's voice, with a voiceprint not a voice reject, and with a voiceprint a barge-in onset waits until its voice score is not a reject); `kept_voice_hidden` (hidden guest passes only on a voice match); `may_enroll` with the 1.52 s lip-sync check; overlap stretch/queue/timeout machinery; owner change silences held and queued audio.
- Separation: MossFormer2 fp16 on the newest 2 s (1.04 s context + 0.96 s stretch), only for overlap stretches; `TSE_TIMEOUT_S` 1.2 s unchanged; BSRNN stays selectable with `TREND_TSE=bsrnn`.
- No conversation-layer handling of overlap anywhere (memory `overlap-no-dialogue-fallback`).
- Shared working tree: another session has uncommitted edits in `trendcoffee/kiosk.py`, `trendcoffee/codex_voice.py`, `trendcoffee/claim_guard.py`, `frontend/`, `docs/PROGRESS.md`, `docs/workflows/kiosk-project-rules.md`. Work in a worktree (`superpowers:using-git-worktrees`, branch `feat/voice-gate-reduction`); for the two shared docs stage only this plan's hunks.
- Style: Ruff format/lint at 100 columns; tests `tests/test_*.py`; gate/session tests run in `Visual/.venv` through subprocesses as today.

## Review Focus

1. A guest's one-word answer ("dạ", 2-4 packets) right after Trend stops speaking: must be released (phrase-end rule), not dropped as echo or undecided → Task 2 test `test_a_one_word_answer_after_trend_stops_is_released`.
2. The guest's lips move while a companion off-camera speaks (no `others_talking`): released on ASD, then cut once the voice score rejects → Task 2 test `test_lips_over_a_hidden_companion_pass_until_the_voice_score_rejects`.
3. A companion speaks while the guest's face is visible and still: never released, whatever the hold limit → Task 2 test `test_a_still_guest_face_never_releases_at_the_hold_limit`.
4. An overlap stretch at the very start of a session (less than 2 s of history): MossFormer2 gets a short mix; output length must equal the input length → Task 4 test `test_a_mix_shorter_than_the_window_returns_the_same_length`.
5. Enrolment restarts after `_reset_enrolment` (voiceprint discarded): the separator must not keep picking with the old guest's enrolment embedding → Task 4 test `test_a_changed_enrolment_is_embedded_again`.

---

### Task 1: Offline counterfactual over the decision logs

**Files:**
- Create: `scripts/voice_gate_counterfactual.py`
- Test: `tests/test_voice_gate_counterfactual.py`

**Interfaces:**
- Produces: `signals_from_log(line: dict) -> Signals` (pcm = `bytes(2560)`; the log has no audio); `replay(lines: list[dict], gate_factory: Callable[[], VoiceGate]) -> list[dict]` (one `{"t", "accepted", "reason"}` per logged packet, in time order; `set_owner`/`set_enrolment` from the logged `owner`, `voiceprint_ready`, `tse_ready`; every TSE request answered `None`); `compare(old: list[dict], new: list[dict], lines: list[dict]) -> dict` with keys `newly_accepted` (Counter of old reasons), `newly_cut` (Counter of new reasons), `unsafe_accepts` (packets newly accepted with `guest_asd <= 0.3` while `guest_visible`, or `guest_voice <= 0.25`), `by_phase` (same counts split by `voiceprint_ready`).
- CLI: `python3 -I scripts/voice_gate_counterfactual.py --old-ref <git-ref> [LOG ...]` loads the old core from `git show <ref>:trendcoffee/voice_gate.py` into a temporary module, the new core from the working tree; default logs `.runtime/voice-gate/gate-*.jsonl`; prints one JSON summary.

- [ ] **Step 1: Write the failing tests** — `test_signals_from_log_maps_every_logged_field` (a logged line with `vad 0.9, guest_asd 0.8, guest_visible true, others_talking false, playing false, guest_voice null, trend_voice null, guest_sync 3.1` → `Signals.speech is True` (vad ≥ 0.5), fields equal, `len(pcm) == 2560`); `test_replay_returns_one_decision_per_logged_packet` (6 lines, `VoiceGate` → 6 decisions with the lines' `t`); `test_compare_counts_a_packet_cut_before_and_kept_now` (old `silenced_unconfirmed`, new `kept_asd` → `newly_accepted == {"silenced_unconfirmed": 1}`); `test_compare_flags_a_new_accept_over_a_still_visible_face` (`guest_asd 0.1`, visible → `unsafe_accepts == 1`).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_voice_gate_counterfactual.py -q` — expected FAIL (module missing).
- [ ] **Step 3: Implement** the three functions and the CLI in `scripts/voice_gate_counterfactual.py` (late outputs from `separated`/queue flushes count for the packet whose `t` they carry).
- [ ] **Step 4: Run** the tests — expected PASS. Then baseline: `python3 -I scripts/voice_gate_counterfactual.py --old-ref HEAD` (old = new = today's core) must report all counts 0.
- [ ] **Step 5: Commit** `feat: offline counterfactual of voice gate decisions on logged signals`.

### Task 2: Reduced decision core

**Files:**
- Modify: `trendcoffee/voice_gate.py` (whole decision part: constants block, `step`, `_decide*`, `_release*`, `_hold`, `_drop`, `_end_utterance`, lip helpers; keep `_emit/_send/_overlap/_close_stretch/_flush/_give_up_waiting/_separated_outs/set_owner` behaviour)
- Modify: `tests/test_voice_gate.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: the unchanged driver interface (Global Constraints) with these decision reasons: `kept_voice`, `kept_voice_hidden`, `kept_asd`, `kept_phrase_end`, `kept_hold_limit`, `kept_barge_in`, `kept_mix_overlap`, `kept_separated`, `kept_confirmed` (packets after a release), `kept_lead_in`, `silenced_no_guest`, `silenced_no_voice`, `silenced_echo`, `silenced_guest_silent`, `silenced_other_voice`, `silenced_overlap`, `silenced_hidden_unknown`, `silenced_unconfirmed`, `silenced_owner_changed`. Existing separated/failed-separation reasons keep their names.

Decision rules (spec "Design", one core for both phases; before the voiceprint the voice conditions are absent):
- Onset held (`_hold`) until: voice match and not vetoed and not Trend → release `kept_voice` (`kept_voice_hidden` when not visible); `confirm_packets` held packets with high ASD, not vetoed, nobody else talking (while playing: not Trend's voice) → release `kept_asd` — while Trend plays and a voiceprint exists, this release also waits for a voice score that is not a reject (`kept_barge_in`); voice reject → drop `silenced_other_voice` (`silenced_echo` while playing); `_VETO_PACKETS` consecutive silent-face vetoes → drop `silenced_guest_silent`; overlap (`others_talking` with high ASD or no decisive voice, guest visible, not playing) → held packets and this one go to `_overlap` as today.
- Hold limit: the 7th held packet ends the wait: release `kept_hold_limit` if any held speech packet had high ASD, none had a veto, a voice reject or `others_talking`; otherwise drop `silenced_unconfirmed`.
- Phrase end (more than `PHRASE_GAP_PACKETS` non-speech packets) with the onset undecided: same test as the hold limit, release reason `kept_phrase_end`.
- After a release, per packet: silent-face veto → `silenced_guest_silent` (4 in a row end the utterance); voice reject → `silenced_other_voice` and the utterance ends; `others_talking` with ASD ≤ `asd_reject` → `silenced_overlap`; `others_talking` otherwise → `_overlap`; hidden guest → voice match only; else `kept_confirmed`.

- [ ] **Step 1: Delete the tests of removed rules** — the lip-sync, distrust, preroll and score-wait tests listed by `grep -n -E 'lip_sync|distrust|preroll|score' tests/test_voice_gate.py` (plus `test_an_uncertain_short_word_is_accepted_on_asd_when_nobody_else_talks`); never the lead-in tests (Global Constraints); tests whose behaviour still holds are rewritten to the new reasons, not deleted; keep `test_enrolment_needs_good_lip_sync_once_lip_sync_is_running` and `test_the_lip_sync_threshold_is_2_5`.
- [ ] **Step 2: Write the failing tests** (helpers `sig`, `run`, `ready` as today):
  - `test_two_confirmed_packets_release_the_onset_from_its_first_word` — 2 packets ASD 0.9 → both accepted `kept_asd`, in order.
  - `test_an_onset_without_decision_is_released_at_the_hold_limit_when_its_lips_moved` — 7 speech packets, ASD alternating 0.9/None so only 1 confirmation → by packet 7 all 7 accepted, reason `kept_hold_limit`, none later than packet 7.
  - `test_a_still_guest_face_never_releases_at_the_hold_limit` — 7 packets ASD 0.1 → all silenced, none accepted.
  - `test_an_onset_with_another_face_talking_is_not_released_at_the_hold_limit` — before voiceprint, `others_talking` and ASD 0.5 → silenced (`silenced_overlap` or `silenced_unconfirmed`), never `kept_*`.
  - `test_a_one_word_answer_after_trend_stops_is_released` — packets 0-1 `playing`, packets 2-4 speech ASD 0.9 then 0.5, 0.5, then 5 non-speech → packets 2-4 accepted `kept_asd`/`kept_phrase_end`.
  - `test_a_short_phrase_without_any_high_asd_is_dropped` — 3 speech packets ASD 0.5, then 5 non-speech → silenced `silenced_unconfirmed`.
  - `test_with_a_voiceprint_asd_releases_before_any_voice_score` — `ready(gate)`, 2 packets ASD 0.9, `guest_voice None` → accepted at packet 2 (no wait for a score).
  - `test_lips_over_a_hidden_companion_pass_until_the_voice_score_rejects` — `ready(gate)`, 14 packets ASD 0.9; packets 0-11 `guest_voice None`, 12-13 `guest_voice 0.1` → 0-11 accepted, 12-13 `silenced_other_voice`, packet 14 (ASD 0.9, voice None) is a new held onset.
  - `test_a_barge_in_onset_still_waits_for_a_voice_score_with_a_voiceprint` — `ready(gate)`, playing, ASD 0.9, `trend_voice 0.3`, voice None for 3 packets → none accepted yet; packet 4 `guest_voice 0.4` → all 4 accepted `kept_barge_in`.
  - `test_no_decision_reads_the_lip_sync_score` — two identical runs differing only in `guest_sync` (None vs 0.5) give identical outputs.
- [ ] **Step 3: Run** `Visual/.venv/bin/python -m pytest tests/test_voice_gate.py -q` — expected: new tests FAIL, kept tests PASS.
- [ ] **Step 4: Implement** the rules above in `trendcoffee/voice_gate.py`; remove the constants and helpers listed in Global Constraints; `may_enroll` keeps its lip-sync condition.
- [ ] **Step 5: Run** `Visual/.venv/bin/python -m pytest tests/test_voice_gate.py -q` and `.venv/bin/ruff check trendcoffee tests` — expected PASS.
- [ ] **Step 6: Counterfactual** `python3 -I scripts/voice_gate_counterfactual.py --old-ref main` — record the JSON; `unsafe_accepts` must be 0; `newly_accepted["silenced_unconfirmed"]` and the hold-delay p90 go into the progress entry (Task 5).
- [ ] **Step 7: Commit** `feat: the voice gate releases on lips or voice within 0.48 s and drops its lip-sync patch rules`.

### Task 3: GateSession without decision-side lip sync

**Files:**
- Modify: `trendcoffee/gate_session.py` (`_lip_sync`, `_track_phrase`, `__init__` fields `_phrase_start/_play_end/_was_playing/_non_speech_run`, `_step` where `Signals.guest_sync` is built)
- Modify: `tests/test_gate_session.py` (lip-sync window tests)

**Interfaces:**
- Consumes: Task 2's core (`guest_sync` read only by `may_enroll`).
- Produces: `GateSession._lip_sync(owner, span) -> tuple[float | None, float | None]` = (enrolment score, Vision's newest confidence for the log); `Signals.guest_sync` carries the enrolment score.

- [ ] **Step 1: Write the failing test** `test_a_lip_sync_window_reaching_into_trends_playback_still_scores_enrolment_only` — a fresh 1.52 s window with ≥ 70 % speech gives the enrolment score whatever the phrase onset / playback end; a window ending outside `SYNC_FRESH_S` or with < 70 % speech gives None. Remove the tests of the mixed-window rule (`grep -n mixed tests/test_gate_session.py`).
- [ ] **Step 2: Run** `Visual/.venv/bin/python -m pytest tests/test_gate_session.py -q` — expected FAIL on the new test.
- [ ] **Step 3: Implement**: `_lip_sync` keeps the fresh/speech-share checks and drops the phrase-onset/playback-end rule and the `playing` branch; delete `_track_phrase` and its fields; keep the decision-log field `sync_raw`.
- [ ] **Step 4: Run** the gate-session tests and the root suite (`.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`) — expected PASS apart from the 13 known collection errors.
- [ ] **Step 5: Commit** `refactor: the gate session scores lip sync for enrolment only`.

### Task 4: MossFormer2 separator behind the Separator port

**Files:**
- Create: `Audio/src/audio/infrastructure/tse/mossformer2/` — vendored from ClearVoice `models/mossformer2_ss/` (`mossformer2.py`, `mossformer2_block.py`, `conv_module.py`, `fsmn.py`, `layer_norm.py`, `__init__.py`; drop the `torchinfo` import; keep the Apache-2.0 header and a `SOURCE.md` naming ClearVoice-Studio and the version)
- Create: `Audio/src/audio/infrastructure/tse/mossformer2_separator.py`
- Modify: `trendcoffee/av_worker.py` (`Worker.load`), `trendcoffee/gate_session.py` (`_request_tse` context length)
- Test: `Audio/tests/infrastructure/test_mossformer2_separator.py`

**Interfaces:**
- Consumes: `SpeakerEmbedder.embed(pcm: np.ndarray[int16]) -> np.ndarray` (TitaNet, `av_worker.embedder`).
- Produces: `MossFormer2Separator(checkpoint: str, embedder: SpeakerEmbedder, *, device: str = "cuda", model: Callable | None = None)` with `window_samples = 32000`, `enroll_samples = 48000`, `context_s = 1.04`, `separate(mix: np.ndarray, enroll: np.ndarray) -> np.ndarray` (float32, `len(mix)`; zeros before the window; the stream whose embedding has the highest cosine with `embed(enroll)`, scaled by least squares onto the mix window). `model` injects a fake for tests. `gate_session._request_tse` uses `getattr(self.separator, "context_s", TSE_CONTEXT_S)`.
- Environment: `TREND_TSE=mossformer2` (default) or `bsrnn`; `TREND_TSE_MODEL` overrides the checkpoint path; default checkpoint `.runtime/models/mossformer2_ss_16k/last_best_checkpoint.pt`.

- [ ] **Step 1: Move the checkpoint** out of the repository root (it was downloaded there by the evaluation, untracked, 670 MB): `mkdir -p .runtime/models/mossformer2_ss_16k && mv checkpoints/MossFormer2_SS_16K/* .runtime/models/mossformer2_ss_16k/ && rmdir -p checkpoints/MossFormer2_SS_16K`; write `.runtime/models/mossformer2_ss_16k/last_best_checkpoint.pt.json` with its sha256 (as `syncnet_v2.model.json`). Install the one missing dependency without touching torch: `uv pip install --python Visual/.venv/bin/python --no-deps rotary-embedding-torch`.
- [ ] **Step 2: Write the failing tests** (fake model returning two known streams, fake embedder mapping a stream to a fixed vector):
  - `test_the_stream_closest_to_the_enrolment_is_returned` — fake streams A (guest), B; enrol embeds like A → output equals A scaled onto the mix (correlation > 0.99).
  - `test_the_output_is_aligned_to_the_end_of_the_mix` — mix 3 s → output 3 s, first 1 s zeros, last 2 s the picked stream.
  - `test_a_mix_shorter_than_the_window_returns_the_same_length` — mix 0.5 s → output 0.5 s.
  - `test_a_changed_enrolment_is_embedded_again` — two calls with different `enroll` arrays → `embed` called on each enrolment once (cache keyed by enrolment bytes).
  - `test_real_weights_keep_a_lone_speaker` (skipped when the checkpoint is missing) — a 2 s TTS/sample clip alone → output correlation with the input > 0.9.
- [ ] **Step 3: Run** `Visual/.venv/bin/python -m pytest Audio/tests/infrastructure/test_mossformer2_separator.py -q` — expected FAIL (module missing).
- [ ] **Step 4: Implement** `MossFormer2Separator` (fp16 autocast, `torch.inference_mode`, loads `MossFormer2_SS_16K` with ClearVoice's config values: `encoder_embedding_dim 512`, `mossformer_sequence_dim 512`, `num_mossformer_layer 24`, `encoder_kernel_size 16`, `num_spks 2`; state dict key `model`; one warm-up call in `__init__`) and the `av_worker.load` switch; `tse_executor` warms whichever separator is loaded.
- [ ] **Step 5: Run** the separator tests, `tests/test_av_worker_ready.py`, `tests/test_gate_session.py` — expected PASS. Then time it: `Visual/.venv/bin/python -c` one `separate` on 2.5 s × 50 calls with the kiosk running — median ≤ 260 ms.
- [ ] **Step 6: Commit** `feat: MossFormer2 separates overlapped guest speech, the stream picked by the guest's voiceprint` (the checkpoint stays untracked under `.runtime/`).

### Task 5: Docs, restart, live check

**Files:**
- Modify: `docs/workflows/kiosk-project-rules.md` (voice-gate section: replace the rule-3 and SyncNet bullets with the 2026-11-16 user decisions: approach C, hold 0.48 s, SyncNet for enrolment only, MossFormer2 for overlap), `docs/PROGRESS.md` (new entry with the counterfactual numbers, tests run, timing, restart PID), `docs/workflows/kiosk-voice.md` (where it names removed rules), `CLAUDE.md` (voice-gate line: BSRNN → MossFormer2)

- [ ] **Step 1: Update the four docs**; stage only this plan's hunks of `docs/PROGRESS.md` and `docs/workflows/kiosk-project-rules.md` (`git hash-object -w` + `git update-index --cacheinfo`, as the 2026-11-14 handoff describes).
- [ ] **Step 2: Verify** root suite, ruff check, ruff format check, `Visual/.venv/bin/python -m pytest tests/test_voice_gate.py tests/test_gate_session.py Audio/tests/infrastructure/test_mossformer2_separator.py -q` — record the counts.
- [ ] **Step 3: Commit** `docs: voice gate reduction (approach C) recorded`.
- [ ] **Step 4: Apply**: merge the branch, `.venv/bin/python scripts/kiosk.py stop --service api && .venv/bin/python scripts/kiosk.py start --service api` (restart without a guest check: memory `kiosk-restarts-no-guest-check`); `curl -s http://127.0.0.1:8080/api/kiosk/status` shows the gate mode; `av-worker.log` shows the MossFormer2 warm-up line.
- [ ] **Step 5: Live check with staff** (one guest only): after a session, `python3 -I scripts/voice_gate_trace.py .runtime/voice-gate/gate-<newest>.jsonl` and the counterfactual's per-session summary; compare `silenced_unconfirmed` share, `late` share and p90 delay with the 2026-11-14 logs (14 %, 28 %, 0.5 s); add the result to the progress entry.
