# Rust gate core (delivery step 1 of the Rust AV core) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The voice gate's decision rules live in one Rust crate, and `trendcoffee/voice_gate.py`
becomes a thin facade over its Python binding, with identical behaviour.

**Architecture:** A Cargo workspace `native/trend-av/` holds `gate-core` (pure Rust port of today's
`trendcoffee/voice_gate.py`, no I/O) and `gate-core-py` (PyO3 module `trend_gate_core`). The facade
keeps every public Python name, so `gate_session.py`, the scripts and the 95 tests of
`tests/test_voice_gate.py` run unchanged on the Rust rules. A differential check (kiosk decision
logs + seeded random sequences, Python core from git against Rust) gates the switch.

**Tech Stack:** Rust 1.98 (edition 2021), PyO3 0.23 (`abi3-py312`), maturin 1.16, Python 3.12,
pytest, uv.

**Spec:** `docs/superpowers/specs/2026-11-21-rust-av-core-design.md` (this plan covers its delivery
step 1 only; steps 2-5 — evidence + Visual clients, inference sidecars, the `trend-av` binary, live
acceptance — each get their own plan once the step before is done).

## Global Constraints

- No change to gate rules, thresholds or timing constants: the port target is
  `trendcoffee/voice_gate.py` as of commit `37d490c` (unchanged in the working tree). If that file
  changes before Task 6, re-read the diff and port it first.
- The decision-log schema and every reason string stay byte-identical (21 reasons, listed in Task 1).
- The binding must not depend on numpy (the root `.venv` has none); audio crosses as `bytes`.
- Shared working tree: other sessions have uncommitted hunks. Work on branch `feat/rust-gate-core`
  in a worktree under `.claude/worktrees/` (superpowers:using-git-worktrees); never commit, revert
  or reformat hunks that are not this plan's. Venvs (`.venv`, `Visual/.venv`) and `.runtime/` stay
  in the main checkout: use absolute paths to them (`MAIN=/home/metek/Projects/OpenAIMK`).
- Python: Ruff format/lint, 100 columns. Rust: `cargo fmt`, `cargo clippy -- -D warnings`.
- Commit subjects: conventional (`feat:`, `test:`, `docs:`), ending with the attribution line the
  session gives. Crates come from crates.io once; `Cargo.lock` is committed.
- Root tests: `$MAIN/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`; gate/session tests
  spawn `Visual/.venv/bin/python` themselves (`TREND_AV_PYTHON` overrides).

## Review Focus

1. **Non-finite and odd numbers from Python** (NaN/inf scores, a repeated or decreasing `t`): the
   Rust core must answer as the Python core does and never panic — a panic surfaces as
   `PanicException` in the packet loop. Pinned by the fuzz in Task 5 (NaN, inf, duplicate `t`).
2. **Audio of unexpected length** (empty or short `pcm` in `step`, wrong length in `separated`):
   same outputs as Python, no panic. Pinned in Task 3 (Rust) and Task 5 (fuzz).
3. **Missing or stale native module in one of the two venvs** (the facade newer than the installed
   `.so`, or not installed in `Visual/.venv`): import fails at once with a message naming the build
   command, never a silent fallback to other rules. Pinned in Task 6.
4. **Long service without restart** (hundreds of thousands of packets, request ids, debt): no
   overflow, queues empty after silence. Pinned in Task 3.
5. **Calls from another thread** (executor callbacks, the console): the Python `Gate` object must be
   usable from any thread holding the GIL (no `unsendable`). Pinned in Task 4.

---

### Task 1: Workspace, types, constants and the stateless rules

**Files:**
- Create: `native/trend-av/Cargo.toml` (workspace, members `gate-core`, `gate-core-py`),
  `native/trend-av/.gitignore` (`target/`), `native/trend-av/rustfmt.toml` (`max_width = 100`),
  `native/trend-av/gate-core/Cargo.toml`, `native/trend-av/gate-core/src/lib.rs`
- Test: `native/trend-av/gate-core/src/lib.rs` (`#[cfg(test)]`), later tasks add `tests/`

**Interfaces:**
- Produces (all `pub`, in `gate_core`):
  - constants `PACKET_BYTES: usize = 2560`, `PACKET_S: f64 = 0.08`, `HOLD_MAX_PACKETS: usize = 6`,
    `HOLD_WAIT_MAX_PACKETS: usize = 24`, `TSE_HOP_PACKETS: usize = 12`,
    `TSE_MAX_WAIT_PACKETS: usize = 14`, `PHRASE_GAP_PACKETS: usize = 4`, `LEAD_IN_PACKETS: usize = 2`
    (private: `TSE_JOIN_PACKETS = 2`, `VETO_PACKETS = 2`, `SILENT_FACE_END_PACKETS = 4`,
    `PAUSE_VAD = 0.5`); `CORE_VERSION: u32 = 1` (bumped on every rule change).
  - `#[derive(Clone, Copy, Debug, PartialEq)] struct Thresholds { asd_accept, asd_reject, asd_lips,
    voice_lips, voice_match, voice_reject, trend_match: f64, confirm_packets: usize, sync_accept,
    lead_vad: f64 }` with `Default` = 0.7, 0.3, 0.5, 0.45, 0.65, 0.25, 0.70, 2, 2.5, 0.03.
  - `#[derive(Clone, Debug, PartialEq)] struct Signals { t: f64, pcm: Arc<[u8]>, speech: bool,
    guest_asd: Option<f64>, guest_visible: bool, others_talking: bool, playing: bool,
    guest_voice: Option<f64>, trend_voice: Option<f64>, guest_sync: Option<f64>, vad: Option<f64> }`
  - `#[derive(Clone, Debug, PartialEq)] struct Out { t: f64, pcm: Arc<[u8]>, accepted: bool,
    reason: &'static str, late: bool, forward: bool }`
  - `struct TseRequest { id: u64, packets: Vec<Arc<[u8]>> }`
  - `const REASONS: [&str; 21]` = `kept_asd kept_barge_in kept_confirmed kept_hold_limit
    kept_lead_in kept_mix_overlap kept_mix_tse_failed kept_phrase_end kept_voice kept_voice_hidden
    separated silenced_echo silenced_guest_silent silenced_hidden_unknown silenced_hold_limit
    silenced_no_guest silenced_no_voice silenced_other_voice silenced_overlap
    silenced_owner_changed silenced_unconfirmed`
  - `struct VoiceGate` with `new(Thresholds) -> Self`, `thresholds(&self) -> &Thresholds`,
    `owner(&self) -> Option<i64>`, `voiceprint_ready(&self) -> bool`, `tse_ready(&self) -> bool`,
    `set_enrolment(&mut self, voiceprint_ready: bool, tse_ready: bool)`,
    `may_enroll(&self, s: &Signals, lip_sync_running: bool) -> bool`,
    `contradicts_voiceprint(&self, s: &Signals) -> bool`.

- [ ] **Step 1: Write the failing tests** (in `lib.rs`): `defaults_match_the_python_core`
  (every `Thresholds::default()` field and every constant above); `may_enroll_needs_clear_solo_speech`
  (true for speech, visible, `guest_asd` 0.7, nobody else, not playing; false when any one of those
  flips, when `guest_asd` is `None` or 0.69); `may_enroll_needs_lip_sync_2_5_once_it_runs`
  (`lip_sync_running` with `guest_sync` `None` or 2.49 false, 2.5 true);
  `contradicts_voiceprint_needs_a_ready_voiceprint_and_a_silent_face` (ready, speech, not playing,
  visible, `guest_asd` 0.3, `guest_voice` 0.65 true; not ready / `guest_asd` 0.31 / `guest_voice`
  0.64 / playing false).
- [ ] **Step 2:** Run `cargo test -p gate-core` in `native/trend-av/`. Expected: compile error (types missing).
- [ ] **Step 3:** Implement the items in Interfaces. `VoiceGate` holds all state fields of the
  Python `__init__` now (`held`, `confirmed`, `known`, `vetoes`, `gap`, `silent_face`, `debt`,
  `queue`, `open`, `requests`, `next_request_id = 1`, `step_t`, `lead_in`, `lead_in_onset`), unused
  ones allowed until Task 2.
- [ ] **Step 4:** `cargo test -p gate-core` passes; `cargo fmt --check`; `cargo clippy -p gate-core -- -D warnings`.
- [ ] **Step 5: Commit** `feat(gate-core): Rust types, constants and enrolment rules of the voice gate`.

### Task 2: `step` for solo speech (rules 1-4, lead-in, debt and lateness)

**Files:**
- Modify: `native/trend-av/gate-core/src/lib.rs` (split into `src/rules.rs` if it passes ~600 lines)
- Test: `native/trend-av/gate-core/tests/solo.rs`

**Interfaces:**
- Consumes: Task 1's types.
- Produces: `VoiceGate::reset(&mut self, owner: Option<i64>)`, `VoiceGate::step(&mut self,
  s: Signals) -> Vec<Out>`. In this task an overlapped packet (`others_talking` on a released or
  held utterance) with `tse_ready == false` follows rule 6 (`silenced_other_voice` /
  `kept_mix_overlap` / `silenced_overlap`); with `tse_ready == true` it may `todo!()` until Task 3.

Port, function by function and under the same names, everything `VoiceGate.step` reaches in
`trendcoffee/voice_gate.py` except the TSE queue: `_decide`, `_may_lead_in`, `_release_lead_in`,
`_decide_playing`, `_decide_onset`, `_decide_released`, `_overlap_held`, `_vetoed`, `_trend`,
`_other_voice`, `_high_asd`, `_matches`, `_rejects`, `_echo`, `_confirmations`, `_lips_moved`,
`_settle`, `_hold`, `_evidence`, `_hold_limit`, `_barge_in_passes`, `_guest_lips`, `_onset_score`,
`_awaiting_score`, `_paused`, `_release`, `_drop`, `_end_utterance`, `_end_state`, `_accept`,
`_silence`, `_emit`, `_send`. Semantics that are easy to lose:
- `_send`: an `Out` is on time only when `out.t == step_t` (exact `f64` equality); otherwise
  `late = true, forward = accepted`. On-time silence is dropped while `debt > 0`; a forwarded `Out`
  adds 1 to `debt`; `step` ends with `debt = debt.saturating_sub(1)`.
- `reset` clears what the Python `reset` clears and nothing else (`next_request_id` and `known`
  are not reset).
- Python `x is not None and x >= y` is `x.is_some_and(|x| x >= y)`: a NaN never passes.
- Silence is `bytes(len(pcm))`: zeros of the packet's own length, whatever that length is.

- [ ] **Step 1: Write the failing tests** in `tests/solo.rs`, helpers `pcm(i)` (the `u16` `i + 1`
  little-endian, repeated to 2560 bytes) and `sig(i)` (`t = i as f64 * 0.08`, speech, visible, the
  rest false/`None`) as in `tests/test_voice_gate.py`. One test per reason reachable without TSE,
  each asserting `(t, accepted, reason, late, forward)` of every `Out` and that accepted audio is the
  packet's own: `no_owner_is_silenced_no_guest`; `two_high_asd_packets_release_the_onset_as_kept_asd`
  (first packet held, second returns both, the first `late`); `a_voice_match_releases_as_kept_voice`
  and `kept_voice_hidden` (guest not visible); `a_hidden_guest_without_voiceprint_is_silenced_hidden_unknown`;
  `two_vetoes_drop_the_onset_as_silenced_guest_silent`; `the_hold_limit_keeps_or_silences`
  (`kept_hold_limit` after 6 packets past the first evidence with high ASD seen,
  `silenced_hold_limit` without evidence after 24); `a_phrase_end_settles_the_onset`
  (`kept_phrase_end` / `silenced_unconfirmed` after more than 4 non-speech packets);
  `released_speech_is_kept_confirmed`; `trend_voice_while_playing_is_silenced_echo`;
  `a_barge_in_with_high_asd_is_kept_barge_in`; `a_word_start_leaves_as_kept_lead_in` (two non-speech
  packets with `vad` 0.03 before the onset) and `silenced_no_voice` when no onset follows;
  `overlap_without_tse_follows_rule_6` (three reasons); `on_time_silence_is_dropped_while_audio_is_owed`.
  For exact packet counts, copy the scenario of the same-named behaviour in `tests/test_voice_gate.py`.
- [ ] **Step 2:** `cargo test -p gate-core --test solo` fails (no `step`).
- [ ] **Step 3:** Implement the port.
- [ ] **Step 4:** `cargo test -p gate-core`, fmt and clippy pass.
- [ ] **Step 5: Commit** `feat(gate-core): onset hold, release, barge-in and lead-in rules`.

### Task 3: Overlap stretches, separation results, owner change

**Files:**
- Modify: `native/trend-av/gate-core/src/` (as Task 2)
- Test: `native/trend-av/gate-core/tests/overlap.rs`, `native/trend-av/gate-core/tests/robust.rs`

**Interfaces:**
- Produces: `VoiceGate::set_owner(&mut self, owner: Option<i64>) -> Vec<Out>`,
  `VoiceGate::take_tse_requests(&mut self) -> Vec<TseRequest>`,
  `VoiceGate::separated(&mut self, request_id: u64, pcm: Option<&[u8]>) -> Vec<Out>`; `step` is
  complete (no `todo!()`).

Port `_overlap` (TSE branch), `_close_stretch`, `_give_up_waiting`, `_flush`, `_separated_outs`,
the stretch-joining half of `_emit`, `set_owner`, `take_tse_requests`, `separated`. The queue holds
`enum Entry { Out(Out), Stretch(Stretch) }`; the open stretch is referred to by position or id, not
by a second owner. Semantics to keep: one request in flight (a stretch closed meanwhile leaves as a
failed separation); request ids start at 1 and never repeat; `separated` and `set_owner` run
outside `step`, so everything they return is `late`; a result of the wrong total length is a failure.

- [ ] **Step 1: Write the failing tests.** `tests/overlap.rs`:
  `twelve_overlapped_packets_make_one_request` (ids from 1, 12 packets in order);
  `separated_audio_replaces_the_stretch` (12 `Out`s `separated`, accepted, late, audio = the
  matching 2560-byte slices); `a_failed_separation_keeps_the_mix_only_on_high_asd`
  (`kept_mix_tse_failed`, `silenced_overlap`, `silenced_other_voice` at `guest_voice` 0.25);
  `a_second_stretch_while_one_is_in_flight_leaves_as_failed`;
  `fourteen_packets_behind_an_unanswered_request_give_up` and the late answer returns nothing;
  `up_to_two_solo_packets_join_a_stretch_and_keep_their_own_decision`;
  `a_changed_owner_silences_everything_waiting` (`silenced_owner_changed`, the stale request id
  returns nothing); `an_unknown_request_id_returns_nothing`. `tests/robust.rs` (Review Focus 2, 4):
  `empty_and_short_packets_do_not_panic` (lengths 0, 1, 2559 through hold, release, overlap and
  `separated` with lengths 0 and total ± 1: silence has the packet's own length, wrong totals count
  as failures); `two_hundred_thousand_packets_leave_no_backlog` (a repeating pattern of speech,
  overlap with answered and unanswered requests, pauses and owner changes; at the end, after 30
  silent packets, a new solo onset behaves as on a fresh gate and request ids are still increasing);
  `every_reason_string_is_one_of_the_21` (collect reasons from all tests' scenarios via a shared
  helper and assert each is in `REASONS`).
- [ ] **Step 2:** tests fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `cargo test -p gate-core`, fmt, clippy pass.
- [ ] **Step 5: Commit** `feat(gate-core): overlap stretches, separation results and owner change`.

### Task 4: Python binding `trend_gate_core`

**Files:**
- Create: `native/trend-av/gate-core-py/Cargo.toml` (`crate-type = ["cdylib"]`, pyo3 0.23 with
  `extension-module`, `abi3-py312`), `native/trend-av/gate-core-py/pyproject.toml` (maturin
  backend, project `trend-gate-core`, `module-name = "trend_gate_core"`),
  `native/trend-av/gate-core-py/src/lib.rs`, `tests/test_trend_gate_core.py`
- Modify: `native/trend-av/Cargo.toml` (release profile: `lto = true`, `codegen-units = 1`)

**Interfaces:**
- Consumes: `gate_core::*` from Tasks 1-3.
- Produces (Python module `trend_gate_core`):
  - attributes `CORE_VERSION: int`, `PACKET_BYTES`, `PACKET_S`, `HOLD_MAX_PACKETS`,
    `HOLD_WAIT_MAX_PACKETS`, `TSE_HOP_PACKETS`, `TSE_MAX_WAIT_PACKETS`, `PHRASE_GAP_PACKETS`,
    `LEAD_IN_PACKETS`, `REASONS: tuple[str, ...]`, `DEFAULT_THRESHOLDS: dict[str, float | int]`
    (the ten field names of `Thresholds`).
  - `class Gate(thresholds: dict[str, float | int])` — a missing or unknown key raises `ValueError`.
    Methods: `reset(owner: int | None) -> None`; `set_owner(owner: int | None) -> list[OutTuple]`;
    `set_enrolment(voiceprint_ready: bool, tse_ready: bool) -> None`;
    `step(t, pcm, speech, guest_asd, guest_visible, others_talking, playing, guest_voice,
    trend_voice, guest_sync, vad) -> list[OutTuple]` (positional, `pcm: bytes`, floats or `None`);
    `take_tse_requests() -> list[tuple[int, list[bytes]]]`;
    `separated(request_id: int, pcm: bytes | None) -> list[OutTuple]`;
    `may_enroll(<the 11 signal arguments>, lip_sync_running: bool) -> bool`;
    `contradicts_voiceprint(<the 11 signal arguments>) -> bool`; read-only properties `owner`,
    `voiceprint_ready`, `tse_ready`.
  - `OutTuple = tuple[float, bytes, bool, str, bool, bool]` = `(t, pcm, accepted, reason, late, forward)`.
  - Build and install: `VIRTUAL_ENV=<venv> maturin develop --release` in
    `native/trend-av/gate-core-py/` for `$MAIN/.venv` and `$MAIN/Visual/.venv`.

- [ ] **Step 1: Write the failing test** `tests/test_trend_gate_core.py` (root venv):
  `test_constants_and_defaults` (`PACKET_BYTES == 2560`, `HOLD_MAX_PACKETS == 6`,
  `DEFAULT_THRESHOLDS["voice_reject"] == 0.25`, `len(REASONS) == 21`, `CORE_VERSION == 1`);
  `test_two_high_asd_packets_release_the_onset` (`Gate(DEFAULT_THRESHOLDS)`, `reset(7)`, two `step`
  calls: `[]` then two tuples `(0.0, pcm0, True, "kept_asd", True, True)` and
  `(0.08, pcm1, True, "kept_asd", False, True)`); `test_an_unknown_threshold_is_rejected`
  (`ValueError`); `test_separated_takes_none` (returns a list); `test_ints_are_accepted_for_floats`
  (`guest_asd=1`); `test_the_gate_works_from_another_thread` (create in the main thread, call
  `step` in a `threading.Thread`, no exception — Review Focus 5).
- [ ] **Step 2:** `$MAIN/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_trend_gate_core.py`
  fails with `ModuleNotFoundError: trend_gate_core`.
- [ ] **Step 3:** Implement the binding (`#[pyclass]` without `unsendable`; `pcm` in as `&[u8]`
  copied into `Arc<[u8]>`, out as `PyBytes`), build into both venvs.
- [ ] **Step 4:** The test passes in the root venv and with
  `$MAIN/Visual/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_trend_gate_core.py`.
- [ ] **Step 5: Commit** `feat(gate-core): Python binding trend_gate_core`.

### Task 5: Differential check against the Python core

**Files:**
- Create: `scripts/voice_gate_parity.py`, `tests/test_voice_gate_parity.py`,
  `output/gate-core-parity-2026-11-21/` (git-ignored: archived logs, result)

**Interfaces:**
- Consumes: `trend_gate_core.Gate`; `scripts/voice_gate_counterfactual.py` `load_core_from_ref`,
  `read_log`, `signals_from_log`.
- Produces: `scripts/voice_gate_parity.py`:
  - `class RustCore` — an adapter with the Python core's surface (`reset`, `set_owner`,
    `set_enrolment`, `step(Signals)`, `take_tse_requests()`, `separated(id, pcm)`, `may_enroll`,
    `contradicts_voiceprint`) returning plain tuples `(t, pcm, accepted, reason, late, forward)`.
  - `def drive(core, script: list[tuple]) -> list[tuple]` — runs a script of operations
    (`("owner", id)`, `("enrol", vp, tse)`, `("step", Signals)`, `("answer", nth_pending, pcm|None)`,
    `("reset", id)`) and returns every output in order, plus the `may_enroll` /
    `contradicts_voiceprint` answer and the request `(id, packets)` list after each step.
  - `def first_difference(a: list, b: list) -> tuple[int, Any, Any] | None`.
  - `def random_script(seed: int, steps: int) -> list[tuple]` — seeded; draws `speech`,
    `guest_visible`, `others_talking`, `playing`, scores from `{None, NaN, inf, -1.0, 0.0, the ten
    thresholds, each threshold ± 1e-9, 1.0}`, `vad` likewise, `t` mostly `i * 0.08` with 1 % repeats
    and 1 % decreases, `pcm` of 2560 bytes (2 % of other lengths including 0), enrolment flips,
    owner changes (2 %), and answers to pending requests (right length, wrong length, `None`, or
    never) — Review Focus 1 and 2.
  - CLI: `python scripts/voice_gate_parity.py --py-ref REF [--log-dir DIR] [--seeds N --steps M]`
    prints one JSON summary (`logs`, `log_packets`, `seeds`, `fuzz_steps`, `differences`), exit 1
    on any difference. The log replay drives both cores as `replay_detailed` does (owner and
    enrolment per record, every request answered as failed).

- [ ] **Step 1: Write the failing tests** `tests/test_voice_gate_parity.py`:
  `test_a_core_equals_itself` (`drive` of `random_script(1, 2000)` on two Python cores from
  `load_core_from_ref("37d490c")`: `first_difference` is `None`);
  `test_a_changed_threshold_is_found` (the same script on a core with `asd_accept=0.71`: a
  difference is reported); `test_random_scripts_are_reproducible` (same seed, same script);
  `test_the_rust_core_matches_on_20_seeds` (`RustCore` against the Python core at `37d490c`,
  seeds 0-19, 3000 steps each: no difference). This last test pins the port to the Python core of
  `37d490c`; the first intended rule change after the move deletes it (its docstring says so) and
  relies on `tests/test_voice_gate.py` and the Rust tests from then on.
- [ ] **Step 2:** Run them: fail (script missing).
- [ ] **Step 3:** Implement the script.
- [ ] **Step 4:** The tests pass. Any difference is a porting bug in `gate-core`: fix it there,
  with a Rust regression test in `tests/solo.rs` or `tests/overlap.rs` for the minimal script.
- [ ] **Step 5: Run the full check and archive it:** copy `$MAIN/.runtime/voice-gate/gate-*.jsonl`
  to `output/gate-core-parity-2026-11-21/logs/` (numbers only, no audio), then
  `$MAIN/.venv/bin/python scripts/voice_gate_parity.py --py-ref 37d490c --log-dir
  output/gate-core-parity-2026-11-21/logs --seeds 500 --steps 5000 >
  output/gate-core-parity-2026-11-21/result.json`. Expected: `"differences": 0`, at least 30 logs.
- [ ] **Step 6: Commit** `test: differential check of the Rust gate core against the Python core`.

### Task 6: `trendcoffee/voice_gate.py` becomes the facade

**Files:**
- Modify: `trendcoffee/voice_gate.py` (whole file), `pyproject.toml`, `uv.lock`,
  `Visual/requirements.txt`
- Test: `tests/test_voice_gate.py` (unchanged), `tests/test_voice_gate_facade.py` (new)

**Interfaces:**
- Consumes: `trend_gate_core` (Task 4).
- Produces: the same public names as today — constants `PACKET_BYTES`, `PACKET_S`,
  `HOLD_MAX_PACKETS`, `HOLD_WAIT_MAX_PACKETS`, `TSE_HOP_PACKETS`, `TSE_MAX_WAIT_PACKETS`,
  `PHRASE_GAP_PACKETS`, `LEAD_IN_PACKETS` (read from the module); frozen dataclasses `Thresholds`
  (defaults from `DEFAULT_THRESHOLDS` of the module), `Signals`, `Out`, `TseRequest` with today's
  fields and defaults; `DEFAULT_THRESHOLDS = Thresholds()`; `class VoiceGate(thresholds=
  DEFAULT_THRESHOLDS)` with attributes `thresholds`, `owner`, `voiceprint_ready`, `tse_ready` and
  methods `reset`, `set_owner`, `set_enrolment`, `step`, `take_tse_requests`, `separated`,
  `may_enroll(s, *, lip_sync_running=False)`, `contradicts_voiceprint`; the native object is
  `VoiceGate._core`; plus `REQUIRED_CORE_VERSION = 1` (import fails unless it equals the module's
  `CORE_VERSION`). The module docstring keeps the rule descriptions and says where the
  rules now live and how to build (`maturin develop --release` in `native/trend-av/gate-core-py`).

- [ ] **Step 1: Write the failing tests** `tests/test_voice_gate_facade.py`:
  `test_the_gate_runs_on_the_rust_core` (`VoiceGate()._core` is a `trend_gate_core.Gate`);
  `test_public_names_are_unchanged` (the names above exist; `dataclasses.fields(Signals)` names and
  order equal `t pcm speech guest_asd guest_visible others_talking playing guest_voice trend_voice
  guest_sync vad`; `Out` fields `t pcm accepted reason late forward`; `dataclasses.replace(
  DEFAULT_THRESHOLDS, asd_accept=0.8)` works and reaches the core: a packet at ASD 0.75 no longer
  confirms); `test_a_missing_native_module_names_the_build_command` (with
  `sys.modules["trend_gate_core"] = None`, importing a fresh copy of the facade raises `ImportError`
  whose message contains `maturin develop` and `native/trend-av/gate-core-py`);
  `test_a_stale_native_module_is_refused` (a stub module with `CORE_VERSION = 0`: `ImportError`
  naming both versions) — Review Focus 3.
- [ ] **Step 2:** They fail (`_core` missing).
- [ ] **Step 3:** Rewrite `trendcoffee/voice_gate.py` as the facade. Add `trend-gate-core` to the
  root `pyproject.toml` dependencies with `[tool.uv.sources] trend-gate-core = { path =
  "native/trend-av/gate-core-py" }`, run `uv lock`; add to `Visual/requirements.txt` a commented
  line pair: `# The voice gate's rules (Rust): pip install ../native/trend-av/gate-core-py (needs
  cargo; or maturin develop --release there)` and `../native/trend-av/gate-core-py`.
- [ ] **Step 4: Verify.** `tests/test_voice_gate_facade.py`, `tests/test_voice_gate.py` (95),
  `tests/test_gate_session.py`, `tests/test_gate_console.py`, `tests/test_voice_gate_replay.py`,
  `tests/test_voice_gate_trace.py`, `tests/test_voice_gate_counterfactual.py`,
  `tests/test_av_worker_ready.py`, `tests/test_av_worker_queue.py` pass (counterfactual tests that
  load the working tree's core as "new" now run the Rust core; a failure there is handled in Task 7).
  `ruff check` and `ruff format --check` on the changed Python files. Rerun Task 5's full check:
  `"differences": 0`. Rerun `output/voice-gate-rust-bench-2026-11-21/bench_gate.py` from `$MAIN`
  with `PYTHONPATH` at the worktree and save its line to
  `output/gate-core-parity-2026-11-21/bench.txt` (before: p50 2.5 µs, p99 22 µs per packet).
- [ ] **Step 5: Commit** `feat(gate): the voice gate's rules run from the Rust core`.

### Task 7: Counterfactual comparisons across the move

**Files:**
- Modify: `scripts/voice_gate_counterfactual.py`, `tests/test_voice_gate_counterfactual.py`

**Interfaces:**
- Consumes: the facade; `git`, `maturin`.
- Produces: `load_core_from_ref(ref)` keeps working for refs whose `trendcoffee/voice_gate.py` is
  the pure-Python core. For a ref whose file imports `trend_gate_core`, new
  `decisions_at_ref(ref: str, logs: dict[str, list[dict]]) -> dict[str, list[dict]]` checks the ref
  out into a temporary `git worktree`, builds its `gate-core-py` with `maturin build --release`
  into a temporary directory, and runs the replay in a subprocess with `PYTHONPATH` = that wheel's
  unpacked directory + the worktree, returning the same per-packet dicts as `replay_detailed`
  (`t`, `accepted`, `reason`, `delay_ms`). `main` picks the path from the ref's file content. The
  module docstring states it.

- [ ] **Step 1: Write the failing tests:** `test_a_python_core_ref_still_loads_in_process`
  (`load_core_from_ref("37d490c").VoiceGate` exists);
  `test_a_ref_with_the_facade_is_replayed_in_a_subprocess` (monkeypatch the build-and-run helper
  to record its arguments and return canned decisions; `--old-ref HEAD` reaches it and the summary
  counts the canned differences); `test_the_ref_kind_is_read_from_its_source` (a source containing
  `import trend_gate_core` is the facade kind, today's core is not).
- [ ] **Step 2:** fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** The counterfactual tests pass; run once for real:
  `python3 -I scripts/voice_gate_counterfactual.py --old-ref 37d490c` exits 0 with no newly kept
  and no newly cut packets.
- [ ] **Step 5: Commit** `feat(scripts): counterfactual gate replays across the Rust core move`.

### Task 8: Deploy on the kiosk and record it

**Files:**
- Modify: `CLAUDE.md` (two lines under "Stack and structure": the rules live in
  `native/trend-av/gate-core`, `voice_gate.py` is their facade, build command; one line under
  "Style and verification": `cargo test`, `cargo clippy` in `native/trend-av/`),
  `docs/workflows/kiosk-project-rules.md` (voice-gate section: where a rule is changed now, bump
  `CORE_VERSION` and `REQUIRED_CORE_VERSION` together), `docs/PROGRESS.md` (new dated section)

- [ ] **Step 1:** Merge the branch into `main` in the main checkout (ask the user first; other
  sessions' uncommitted hunks stay untouched), build the binding into both venvs from the main
  checkout, run Task 6 Step 4's test list there.
- [ ] **Step 2:** Root suite as in `CLAUDE.md`; expected failures are only the documented ones.
- [ ] **Step 3:** Check `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last API start>'`
  against the restart rule, check `session_active` is false, restart the API
  (`scripts/kiosk.py stop/start --service api`), confirm `av-worker.log` has no error and the
  worker reports ready.
- [ ] **Step 4: Live check** on the first guest sessions: decision logs are written with the same
  fields, reasons are among the 21, no `PanicException`/Traceback in `av-worker.log`; compare the
  reason distribution and on-time `delay_ms` with the day's earlier sessions.
- [ ] **Step 5:** Write the docs lines and the `docs/PROGRESS.md` section (what moved, the parity
  result with its numbers, the bench line, how to roll back: `git revert` of Task 6's commit and an
  API restart). Rollback switch note: until then no environment switch exists for the core.
- [ ] **Step 6: Commit** `docs: the voice gate's rules moved to the Rust core`.
