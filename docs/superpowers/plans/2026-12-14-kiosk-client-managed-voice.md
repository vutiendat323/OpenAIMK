# Kiosk voice like Codex CLI `/voice` — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Behind the switch `TREND_VOICE_HANDOFF=client`, the kiosk voice works the way Codex CLI `/voice` is designed. Codex's answers of voice-delegated turns are spoken through `appendSpeech`, and five kiosk-made voice patches are off.

**Architecture:**
- `thread/realtime/start` gains `clientManagedHandoffs: true`.
- `CodexVoice` speaks completed agent messages of voice-delegated turns (`turnInputAccepted`) with `appendSpeech`, one at a time per thread, from a task outside the reader loop.
- `InteractionHost` skips five patches when the switch is `client`.
- `server` (the default) is today's behaviour, unchanged.

**Tech Stack:** Python 3.12, asyncio, Codex app-server 0.177.4 (JSONL), pytest.

**Spec:** `docs/superpowers/specs/2026-12-14-kiosk-voice-like-cli.md` (inventory and CLI facts). Owner's decisions 2026-12-14 are below.

## Owner's decisions (2026-12-14)

- **Follow the CLI's design:** speak only answers of voice-delegated turns, word for word, through `appendSpeech`.
- **Remove 5 kiosk-made layers** (in `client` mode):
  - spec row 9: stop an unbacked "paid" result (`stop_unbacked_result` + `UNVERIFIED_PAID_NOTE`);
  - row 10: wrong pickup card stop (`stop_wrong_card`);
  - row 11: promise takeover (`take_over_promise`);
  - row 12: open guest turn handover (`watch_open_turn`);
  - row 13: spoken drink names pushed to the screen (`show_spoken_items`).
- **Keep kiosk-started Codex turns** (row 15: paid notice, time warning, idle nudge, known guest). In `client` mode their answers are not spoken, by the CLI's rule. Codex still sees them, and the screen still shows paid and warnings.
- **Keep the café context** (`VOICE_CONTEXT` as one `initialItems` entry) in both modes.
- **Keep a switch:** `TREND_VOICE_HANDOFF=server|client`, default `server`.

## Evidence (read before Task 1)

- **CLI (tag `rust-v0.177.4`):**
  - `tui/src/app_server_session/realtime.rs` `thread_realtime_start` sets `version: V3`, `client_managed_handoffs: Some(true)`, `include_startup_context: Some(false)`, `backend_reasoning_status: false`, and nothing else of note.
  - `tui/src/chatwidget/realtime.rs` `speak_completed_realtime_delegation` speaks completed agent messages of delegated turns.
  - It skips reasoning, `MessagePhase::Commentary`, `[ANALYSIS]`/`[COMMENTARY]` without the final phase, empty text, a bare `[FINAL]`, and messages with `questions`. It strips a leading `[FINAL]`.
  - Limit: `MAX_SPEAKABLE_FINAL_TOKENS = 990`. The CLI does not count the request ack as delivery; it waits for a matching assistant caption.
  - Inferred, not seen at the call site: the speech command becomes `thread/realtime/appendSpeech`.
- **Schema 0.177.4 (`.runtime/codex-schema-0.177.4/ts/`):**
  - `ItemCompletedNotification { item, threadId, turnId, completedAtMs }`.
  - Agent message item: `{ type: "agentMessage", id, text, phase, questions, ... }`.
  - Realtime item `turnInputAccepted { turnId, mode: "start" | "steer", ... }` arrives in `thread/realtime/item/started` and `thread/realtime/item/completed`.
  - The kiosk's `initialize` opts out of no notification.
- **Today:** the server relays Codex's text and the voice rewrites it (10:28:38 "Dạ, đã thêm Trà Cherry…" → "Dạ, Trà Cherry đã có trong đơn nhé"). Codex answer → Trend audio was 0.5–2.4 s, median about 1.1 s. All 73 assistant messages of 12-13/14 have phase `final_answer`.
- **`appendSpeech` before:**
  - 11-10: 0.73–0.79 s, word for word 3/3 with the voice idle, but blended into a reply when sent during one.
  - 11-18: not spoken in an open turn (1 trial).
  - 11-30 (Codex 0.169): word for word only with a developer "SAY" item.
  - The 11-10 QR speech ran beside the server relay and was said twice; removed 11-21. `client` has one path only.

## Global Constraints

- Only Codex's own mechanisms. No kiosk-made speech layer, and no `appendText` fallback when a speech request fails (owner, 2026-11-23).
- `server` mode must stay byte-for-byte today's behaviour: every existing test passes unchanged.
- Never restart the API without telling the owner first. Before a restart, `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>'` must list only this plan's files.
- Evals on the Codex account or the GPU run only with no guest session active. Tell the owner first.
- Do not edit `trendcoffee/kiosk_agents.md` (1685 of 1700 words).
- Ruff format/lint, 100 columns. Commit only this plan's hunks, and only with the owner's go. The tree is shared.
- Out of scope (spec row 14, barge-in): the kiosk's speaker hold is its equivalent of the CLI's speaker suppression. It stays as is in this plan; revisit after live use.

## Review Focus

1. In `client` mode a kiosk-started turn (paid notice) is not spoken, and nothing errors; the screen still updates. Test `test_kiosk_started_turn_is_not_spoken` (Task 3); staff check (Task 5).
2. In `client` mode a short guest word the voice leaves open gets no handover. That is by design now. The staff check records what the guest hears (Task 5).
3. Codex finishes an answer after the call ended. Nothing raises into the reader loop; it counts as `handoff_failed`. Test `test_answer_after_call_end_is_dropped_quietly` (Task 3).
4. Two answers of one delegated turn finish close together. Both are spoken, in order. Test `test_answers_are_spoken_in_order` (Task 3).
5. The voice says "đã thanh toán" on its own in `client` mode (no stop any more). The probe counts it (`unbacked_paid`, Task 1); the staff check watches for it (Task 5).

---

### Task 1: Probe — `S` (server) vs `C` (client) on synthetic speech (decision gate)

Harness only.

**Files:**
- Create: `output/voice-handoff-ab-2026-12-14/ab_handoff.py`, adapted from `output/voice-config-ab-2026-11-12/ab_voice.py`. Copy its `speech`, `catalog`, `Fixture` and `SCRIPT`. That file runs on import, so copy rather than import. `output/` is git-ignored.
- Output: `output/voice-handoff-ab-2026-12-14/results-*.json`, `report.md`.

- [ ] **Step 1: Adapt the harness**
  - Use `CodexVoice` with today's `_voice_start` (café context kept). `C` adds `clientManagedHandoffs: True` in a subclass override of `_voice_start`.
  - Extend `trendcoffee.codex_voice.FORWARDED_EVENTS`, inside the harness only, with `item/completed`, `thread/realtime/item/started` and `thread/realtime/item/completed`.
  - In `C`: record `turnInputAccepted` turn ids. For an `agentMessage` of such a turn, apply the speakable rule (inline copy of Task 2) and call `append_speech` from a separate task, one at a time. If no `turnInputAccepted` ever arrives, stop and report.
  - Replace the old `guard.reply(...)` (no longer in `ClaimGuard`) with: `unbacked_paid` = assistant text matching `claim_guard.PAID` while no tool result said paid.
  - Add case `kiosk_turn`: after turn 2, `start_turn(thread, paid_turn(order))` with a fixture order. Expected: heard in `S`, not in `C`. It is reported but is not a criterion.

- [ ] **Step 2: Record per guest request**
  - `answer_start`: clip end → first transcript delta of the assistant item that carries the answer. That is the first assistant item after the tool output with ≥ 50 % word overlap with Codex's answer.
  - `verbatim`: share of Codex's words found, in order, in that item.
  - `heard`, `delegated`, `overlap` (one answer said twice, or two answers merged), `promises`, `unbacked_paid`.

- [ ] **Step 3: Check no guest is active (`scripts/kiosk.py status`; the newest `scripts/kiosk_sessions.py` row has ended). Tell the owner: about 15 min, on the kiosk's Codex account.**

- [ ] **Step 4: Run**

Run: `PYTHONPATH=. .venv/bin/python -I output/voice-handoff-ab-2026-12-14/ab_handoff.py S,C,S,C,S,C,S,C,S,C,S,C`

Expected: 12 result files, no harness error.

- [ ] **Step 5: `report.md` with a table per variant (median, min–max)**

`C` passes only if all of these hold:
- median `answer_start` is no higher than `S`;
- `heard` and `delegated` are no lower than `S`;
- `verbatim` is ≥ 0.9;
- `overlap` = 0;
- `unbacked_paid` is no higher than `S`.

- [ ] **Step 6: Stop and show the owner the table. Fail → PROGRESS entry, plan ends. Pass → ask to build Tasks 2–6.**

### Task 2: Speakable text rule

**Files:** Create `trendcoffee/voice_handoff.py`; Test `tests/test_voice_handoff.py`.

**Interfaces:**
- Produces: `MAX_SPEAKABLE_TOKENS = 990`, `approx_tokens(text: str) -> int` (UTF-8 bytes / 4, rounded up), `speakable_text(item: dict) -> str | None`.

- [ ] **Step 1: Write the failing tests**

```python
from trendcoffee.voice_handoff import MAX_SPEAKABLE_TOKENS, speakable_text

def msg(text, phase="final_answer", **extra):
    return {"type": "agentMessage", "id": "m1", "text": text, "phase": phase, **extra}

def test_final_answer_is_spoken_word_for_word():
    assert speakable_text(msg("Dạ, đã thêm Trà Lê.")) == "Dạ, đã thêm Trà Lê."

def test_no_phase_is_spoken():
    assert speakable_text(msg("Dạ, có ạ.", phase=None)) == "Dạ, có ạ."

def test_commentary_questions_and_non_messages_are_not_spoken():
    assert speakable_text(msg("Mình xem menu", phase="commentary")) is None
    assert speakable_text(msg("Chọn món?", questions=[{"id": "q1"}])) is None
    assert speakable_text({"type": "reasoning", "id": "r1", "text": "x"}) is None

def test_bem_prefixes():
    assert speakable_text(msg("[ANALYSIS] x", phase=None)) is None
    assert speakable_text(msg("[COMMENTARY] x", phase=None)) is None
    assert speakable_text(msg("[FINAL] Dạ, xong rồi ạ.")) == "Dạ, xong rồi ạ."
    assert speakable_text(msg("[FINAL]")) is None
    assert speakable_text(msg("   ")) is None

def test_long_answer_is_not_spoken():
    assert speakable_text(msg("a" * (4 * MAX_SPEAKABLE_TOKENS + 4))) is None
```

- [ ] **Step 2: Run, expect FAIL.** Run: `.venv/bin/python -m pytest -q tests/test_voice_handoff.py`

- [ ] **Step 3: Implement `speakable_text`**, following the CLI rule in Evidence. The docstring names the TUI file and tag. `questions` counts only when it is a non-empty list.

- [ ] **Step 4: Run, expect PASS. Then Ruff check and format check on both files: clean.**

- [ ] **Step 5: Commit (owner's go):** `git commit -m "feat(voice): speakable-text rule of Codex /voice"`

### Task 3: Client-managed handoffs in `CodexVoice`

**Files:**
- Modify: `trendcoffee/codex_voice.py` (`__init__`, `_voice_start` :417, `_read` :465, `start_filtered_voice` :729, `start_audio` :747, `start_voice` :799, `end_call` :819, `stop_voice` :839) and `trendcoffee/api.py` (`kiosk_status` :235).
- Test: `tests/test_voice_client_handoff.py`, with the fake app-server pattern of `tests/test_codex_threads.py` and the `create_app` pattern of `tests/test_api.py`.

**Interfaces:**
- Consumes: `speakable_text` (Task 2), `append_speech` (exists).
- Produces:
  - `CodexVoice.client_handoffs: bool`, read in `__init__` from `os.environ.get("TREND_VOICE_HANDOFF", "server") == "client"`, settable in tests.
  - `CodexVoice.handoff_metrics: dict[str, int]` with keys `handoff_spoken`, `handoff_failed`, `handoff_skipped`.
  - `/api/kiosk/status` → `voice_handoff: {"mode", **handoff_metrics}`.

- [ ] **Step 1: Write the failing tests**
  - `test_server_mode_start_params_unchanged`: today's dict, no `clientManagedHandoffs`.
  - `test_client_mode_sets_client_managed_handoffs`: the key is `True`; other keys are unchanged, `initialItems` included.
  - `test_delegated_answer_is_appended_as_speech`: `turnInputAccepted` for turn `u`, then `item/completed` with an agent message of `u` → one `appendSpeech` with the exact text; `handoff_spoken == 1`.
  - `test_kiosk_started_turn_is_not_spoken`: an agent message of a turn with no `turnInputAccepted` → no request; `handoff_skipped == 1`.
  - `test_server_mode_never_appends`.
  - `test_no_live_call_never_appends`.
  - `test_answers_are_spoken_in_order`: the fake delays its first `appendSpeech` reply by 0.2 s → requests are in order, the second only after the first is answered.
  - `test_answer_after_call_end_is_dropped_quietly`: an error reply → the reader keeps serving a later `item/tool/call`; `handoff_failed == 1`; one warning without the text.
  - `test_reader_loop_is_not_blocked`: `appendSpeech` is never answered → a later `item/tool/call` is still served.
  - `test_status_reports_voice_handoff`.

- [ ] **Step 2: Run, expect FAIL.** Run: `.venv/bin/python -m pytest -q tests/test_voice_client_handoff.py`

- [ ] **Step 3: Implement**
  - `_voice_start` adds `"clientManagedHandoffs": True` only in client mode.
  - `self._live_calls: set[str]`: add the thread on a successful `start_filtered_voice`, `start_voice` or `start_audio`; discard it in `end_call` and `stop_voice`.
  - `self._delegated_turns: dict[str, set[str]]`: filled from realtime items with `type == "turnInputAccepted"`; cleared with the live call.
  - `_read`, on `item/completed` with an agent message, in client mode, for a live call and a delegated `turnId`: compute `speakable_text`; on text, schedule `_speak(thread, text)` in `self.tasks`. **Never await in `_read`.** Other agent messages count as `handoff_skipped`.
  - `_speak` holds a per-thread `asyncio.Lock` and calls `append_speech`. On success `handoff_spoken += 1`. On any exception `handoff_failed += 1` and `logging.warning("Codex answer not spoken at %s: %s", HH:MM:SS, type(error).__name__)`.
  - `api.py` adds `voice_handoff`.

- [ ] **Step 4: Run, expect PASS; then run `tests/test_voice_handoff.py tests/test_voice_client_handoff.py tests/test_codex_threads.py tests/test_voice_start_policy.py tests/test_native_peer.py tests/test_api.py`: all green. Ruff on the touched files.**

- [ ] **Step 5: Commit (owner's go):** `git commit -m "feat(voice): client-managed Codex handoffs behind TREND_VOICE_HANDOFF"`

### Task 4: The five kiosk patches off in `client` mode

**Files:**
- Modify: `trendcoffee/kiosk.py`, the five call sites in `_open_voice`'s `event` handler:
  - `watch_open_turn` task start :1969;
  - `stop_unbacked_result(UNVERIFIED_PAID_NOTE, payment=True)` :2026;
  - `stop_wrong_card` :2033;
  - `show_spoken_items` :2057;
  - `take_over_promise` task start :2059.
- Test: `tests/test_voice_client_layers.py`, reusing the host and fake-Codex fixtures of `tests/test_open_turn.py`, `tests/test_spoken_items.py` and `tests/test_claim_guard.py`.

**Interfaces:**
- Consumes: `CodexVoice.client_handoffs` (Task 3), read as `getattr(self.codex, "client_handoffs", False)` once at the start of `_open_voice` into a local `cli_voice`.

- [ ] **Step 1: Write the failing tests.** Each uses a fake Codex with `client_handoffs = True` and asserts:
  - `test_client_mode_has_no_open_turn_handover`: an open guest turn past `open_turn_wait` → no `start_turn`.
  - `test_client_mode_does_not_stop_paid_claim`: an assistant delta with "đã thanh toán" and no paid tool → no `append_text`, no `start_turn`, the speaker is not stopped.
  - `test_client_mode_does_not_stop_wrong_card`: an assistant delta naming a wrong card → no correction turn.
  - `test_client_mode_does_not_show_spoken_items`: an assistant done naming a drink with no tool → no item event to the screen.
  - `test_client_mode_has_no_promise_takeover`: an assistant done with a promise and no delegation → no `start_turn` after `promise_wait`.
  - `test_client_mode_keeps_kiosk_turns`: the paid notice still calls `start_turn(thread, paid_turn(order))`.
- [ ] **Step 2: Run, expect FAIL.** Run: `.venv/bin/python -m pytest -q tests/test_voice_client_layers.py`
- [ ] **Step 3: Implement.** Guard each of the five call sites with `not cli_voice`. Change nothing else. The bookkeeping around them (history, `guard.guest`/`guard.done`, transcripts to the screen) stays.
- [ ] **Step 4: Run, expect PASS. Then run `tests/test_open_turn.py tests/test_spoken_items.py tests/test_claim_guard.py tests/test_kiosk_runtime.py`, which must be unchanged and green. Ruff on `kiosk.py` and the new test.**
- [ ] **Step 5: Commit (owner's go):** `git commit -m "feat(voice): CLI mode turns off the five kiosk voice patches"`

### Task 5: Staff live check, before guests

**Files:**
- Modify: `.runtime/kiosk.env` (back up to `.runtime/kiosk.env.bak-2026-12-14-handoff`, then add `TREND_VOICE_HANDOFF=client`).
- Output: `output/voice-handoff-live-2026-12-14/staff-check.md`.

- [ ] **Step 1: With the owner's yes and no guest active: back up, add the line, tell the owner the restart time, run the `find … -newermt` check, and restart only the API. Check `/api/kiosk/status`: `voice_handoff.mode == "client"`.**
- [ ] **Step 2: Staff session (mute the RDP laptop first). One result line each:**
  - Add a drink: Trend says Codex's answer word for word (compare in `scripts/kiosk_sessions.py show 1`).
  - Menu question, then checkout to the QR (no payment): answers are heard once each.
  - Barge-in during an answer: Trend stops, the new request is answered.
  - A short word alone ("Có"): record whether it is answered (no handover now).
  - Paid notice (staff test payment or fixture): not spoken; the screen shows Hoàn tất.
  - Any "đã thanh toán" or wrong card said by the voice on its own: record it.
  - `voice_handoff.handoff_failed == 0`.
- [ ] **Step 3: Rollback rule. A lost or doubled answer, a false "paid", or `handoff_failed > 0` → remove the line, tell the owner, restart, record why.**

### Task 6: Guests, measurement, record

**Files:** Modify `docs/PROGRESS.md` and `CLAUDE.md`.

- [ ] **Step 1: Watch the first 3 guest sessions:**
  - clip end → answer start, by the 2026-12-14 timeline method;
  - `handoff_failed == 0`;
  - no doubled answer, no false "paid".
  - Same rollback rule as Task 5.
- [ ] **Step 2: PROGRESS entry** (decisions, CLI evidence, probe table, staff check, live numbers, switch and rollback). **CLAUDE.md**, one line under "Voice start": "`TREND_VOICE_HANDOFF=client` (2026-12-xx): CLI-style voice: answers of voice-delegated turns spoken word for word via `appendSpeech` + `clientManagedHandoffs`; five kiosk patches off (unbacked paid, wrong card, promise takeover, open turn, spoken items); kiosk-started turns kept but not spoken. `server` = old path."
