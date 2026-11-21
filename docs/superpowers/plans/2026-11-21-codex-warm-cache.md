# Codex Warm-Up Turn Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a new guest thread is created, run one throwaway Codex turn on it in the background so
the guest's first request finds Codex's prompt cache warm (expected 0.5–1.2 s faster first answer).

**Architecture:** `CodexVoice.warm_up(thread)` starts the turn and returns its turn id.
`InteractionHost._open_voice` starts it without waiting, right after creating a new thread, and its
event/tool callbacks ignore everything carrying the warm-up's turn id.

**Tech Stack:** Python 3.12 asyncio, Codex app-server JSON-RPC (`turn/start`), pytest.

**Spec:** `docs/superpowers/specs/2026-11-21-codex-warm-cache-design.md`

## Global Constraints

- Shared working tree: stage only the files a task names (`git add <paths>`); never `git add -A`,
  `git stash`, revert or reformat other sessions' hunks. `trendcoffee/kiosk.py`,
  `trendcoffee/codex_voice.py` already hold other sessions' uncommitted hunks: commit only your own
  hunks (`git add -p`), or leave the commit to the user if hunks interleave.
- Commit messages via a Python `-F -` script (not a heredoc inside `&&`), ending with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Logs say when, never what (no guest words, no Codex text).
- Warm-up text, verbatim from the measured probe: `"Kiosk system check before the guest speaks: no
  guest request yet. Do not call any tool. Reply with exactly: OK"`.
- Only a newly created thread is warmed; a resumed thread is not.
- The warm-up never delays the greeting and never blocks the session: errors are logged and dropped.
- Ruff, 100 columns. Root tests: `.venv/bin/python -m pytest -q --continue-on-collection-errors
  --ignore-glob='tests/*_browser.py'`; known failures are listed in `CLAUDE.md` (plus two greeting
  tests and flaky `tests/test_kiosk_socket.py`).

## Review Focus

1. The voice is already live when the warm-up's "OK" arrives: the guest must hear nothing — Task 1 (spike).
2. The guest's request is delegated while the warm-up still runs: it must be answered normally —
   Task 1 (spike).
3. `turn/started` for the warm-up arrives before `turn/start` returns its id: still ignored —
   Task 3 test `test_a_warm_up_start_seen_before_its_id_is_known_is_still_ignored`.
4. The warm-up turn calls a kiosk tool anyway: refused, and it never backs a claim — Task 3 test
   `test_a_tool_call_from_the_warm_up_turn_is_refused`.
5. Codex refuses or hangs on the warm-up: greeting still plays, failure logged — Task 3 tests
   `test_a_slow_warm_up_does_not_hold_back_the_greeting`, `test_a_failed_warm_up_is_logged_and_the_session_goes_on`.

---

### Task 1: Spike — what the guest hears and whether an early request survives (throwaway)

Not product code: no tests, lives in git-ignored `output/`. **Gate:** if either scenario makes the
voice speak before the guest or lose/garble the guest's request, stop and report to the user before
Task 2.

**Files:**
- Create: `output/codex-warm-cache-2026-11-21/spike.py` (copy the harness of `probe.py` beside it:
  real `CodexVoice`, real menu, `kiosk_menu` answered, clip `02.wav`)
- Create: `output/codex-warm-cache-2026-11-21/spike.log`, `spike-result.json`

- [ ] **Step 1: Write the spike with two scenarios, 3 threads each**
  - `voice_live`: `create_thread` → `start_turn(thread, WARM_TEXT)` → immediately
    `start_filtered_voice` (do not wait for the warm-up) → feed silence for 8 s (stands in for the
    greeting). Record every `assistantTurn/started`, `outputAudio/delta` and voice transcript
    (`transcript/done` role assistant) before the guest clip, then feed `02.wav` and record the
    usual `old.summarise` row.
  - `early_guest`: `create_thread` → `start_filtered_voice` → `start_turn(thread, WARM_TEXT)` →
    feed `02.wav` at once (warm-up still running). Record whether a guest Codex turn starts
    (`turn/started` after the clip), its tools, `handoff>final`, and the voice's transcript.
- [ ] **Step 2: Run it**

  Run: `PYTHONPATH=. .venv/bin/python output/codex-warm-cache-2026-11-21/spike.py > output/codex-warm-cache-2026-11-21/spike.log 2>&1`
  Expected: 6 rows; per row `voice_before_guest` (count, transcript) and the guest summary.
- [ ] **Step 3: Write the verdict into `output/codex-warm-cache-2026-11-21/README.md`**
  (new section "Spike"): for `voice_live`, did the voice say anything before the guest (0/3 is the
  pass); for `early_guest`, was the request delegated and answered in all 3, and how long. Apply the
  gate above.

### Task 2: `CodexVoice.warm_up`

**Files:**
- Modify: `trendcoffee/codex_voice.py` (constant next to `VOICE_CONTEXT`; method after `start_turn`)
- Test: `tests/test_warm_up.py` (new)

**Interfaces:**
- Produces: `WARM_UP_TEXT: str` (the verbatim text in Global Constraints);
  `async CodexVoice.warm_up(self, thread_id: str) -> str` — sends `turn/start` with
  `{"threadId": thread_id, "input": [{"type": "text", "text": WARM_UP_TEXT}]}`, `timeout=5`, and
  returns `result["turn"]["id"]` (app-server `TurnStartResponse = {turn: Turn}`).

- [ ] **Step 1: Write the failing test** (reuse `voice` from `tests/test_codex_threads.py`, with a
  request stub that returns `{"turn": {"id": "warm-1"}}` for `turn/start`)

```python
def test_warm_up_starts_one_text_turn_and_returns_its_id(tmp_path):
    ...
    assert await codex.warm_up("thread-1") == "warm-1"
    assert sent == [("turn/start", "thread-1",
                     {"input": [{"type": "text", "text": WARM_UP_TEXT}]})]
    assert "no guest request" in WARM_UP_TEXT and "Do not call any tool" in WARM_UP_TEXT
```

- [ ] **Step 2: Run it, expect FAIL** (`ImportError: WARM_UP_TEXT`)

  Run: `.venv/bin/python -m pytest -q tests/test_warm_up.py`
- [ ] **Step 3: Implement `WARM_UP_TEXT` and `warm_up` as in Interfaces**
- [ ] **Step 4: Run it, expect PASS**; then `.venv/bin/ruff check trendcoffee tests` and
  `.venv/bin/ruff format --check trendcoffee/codex_voice.py tests/test_warm_up.py`
- [ ] **Step 5: Commit** `tests/test_warm_up.py` and your hunks of `trendcoffee/codex_voice.py`:
  `feat(voice): Codex warm-up turn on a guest thread`

### Task 3: Warm a new guest thread and ignore the warm-up's events

**Files:**
- Modify: `trendcoffee/kiosk.py` — `_open_voice`: the `created` branch after `_name_thread_later`
  (~line 1584); `event` (~1376: `turn/started`, `item/completed`); `tool` (~1313)
- Test: `tests/test_warm_up.py`

**Interfaces:**
- Consumes: `CodexVoice.warm_up(thread_id) -> str` (Task 2). Call it only when
  `hasattr(self.codex, "warm_up")` (test fakes without it are unaffected).
- Produces (inside `_open_voice`, beside `codex_turn_at`): `warm = {"id": None, "pending": False,
  "at": None}` and a background task (added to `self.cleanup_tasks`, like `_name_thread_later`)
  that sets `pending`, awaits `warm_up`, stores the id. Rules:
  - `turn/started`: turn id is `params["turn"]["id"]`. If it equals `warm["id"]`, or
    `warm["pending"]` and `warm["id"] is None` (the start event raced the response; the voice is not
    live yet), record it as the warm-up's id and return **without** setting `codex_turn_at`.
  - `item/completed` with `params["turnId"] == warm["id"]`: log once
    `"Codex warm-up finished at %s in %.1f s"` and return (never `relay_unheard`).
  - `tool` with `params.get("turnId") == warm["id"]`: raise `KioskError("warm_up_no_tools")`
    before any tool runs or `ClaimGuard.tool` is called.
  - Failure: log `"Codex warm-up failed at %s"` (exception logged, no text) and continue.

- [ ] **Step 1: Write the failing tests.** Helper `warm_host(svc, warm_up)`: like
  `voice_host`/`delegating_host` in `tests/test_claim_guard.py`, but the `Delegating` wrapper gains
  `warm_up` (recording the thread, returning `"warm-1"`, or the given coroutine) **before**
  `host.begin(manual=True)`. Tests:
  - `test_a_new_guest_thread_is_warmed_once`: after `begin` and `gather(*host.cleanup_tasks)`,
    warmed threads == `[host.thread_id]`.
  - `test_a_slow_warm_up_does_not_hold_back_the_greeting`: `warm_up` sleeps 5 s;
    `asyncio.wait_for(host.begin(manual=True), 2)` succeeds and `"announcement"` was emitted
    (template: `test_naming_does_not_hold_back_the_greeting`, `tests/test_codex_threads.py`).
  - `test_a_failed_warm_up_is_logged_and_the_session_goes_on`: `warm_up` raises; `"warm-up failed"`
    in caplog (ERROR/WARNING), greeting emitted, `host.active`.
  - `test_a_resumed_thread_is_not_warmed_again`: after a voice drop that resumes the same thread
    (template: `test_a_voice_drop_reconnects_on_the_same_thread`), warmed threads still has one entry.
  - `test_the_warm_up_turn_does_not_count_as_delegation`: emit `turn/started`
    `{"turn": {"id": "warm-1"}}`, then the promise flow of
    `test_a_promise_with_no_codex_turn_makes_the_kiosk_run_the_request`; the kiosk still runs the
    request (`len(host.codex.turns) == 1`, `undelegated_promises == 1`).
  - `test_the_warm_up_answer_is_never_asked_for_again`: guest asks (helper `guest_asks` in
    `tests/test_unspoken_answer.py`), then `item/completed` `{"turnId": "warm-1", "item":
    {"type": "agentMessage", "text": "OK"}}`; after 0.3 s `host.codex.turns == []` and
    `"unspoken_answers" not in host.audio_metrics`.
  - `test_a_warm_up_start_seen_before_its_id_is_known_is_still_ignored`: `warm_up` fires
    `on_event("turn/started", {"turn": {"id": "warm-1"}})` through the thread's callback before it
    returns; then the promise flow still ends in a kiosk takeover.
  - `test_a_tool_call_from_the_warm_up_turn_is_refused`: `on_tool({"tool": "kiosk_menu",
    "arguments": {}, "callId": "w1", "turnId": "warm-1"})` raises `KioskError` with code
    `warm_up_no_tools`, and a following unbacked result is still stopped (`unbacked_claims == 1`).
- [ ] **Step 2: Run them, expect FAIL** (no warm-up call; events not ignored)

  Run: `.venv/bin/python -m pytest -q tests/test_warm_up.py`
- [ ] **Step 3: Implement the rules in Interfaces in `trendcoffee/kiosk.py`**
- [ ] **Step 4: Run focused tests, expect PASS**

  Run: `.venv/bin/python -m pytest -q tests/test_warm_up.py tests/test_claim_guard.py tests/test_unspoken_answer.py tests/test_open_turn.py tests/test_codex_threads.py tests/test_kiosk_runtime.py tests/test_voice_start_policy.py`
- [ ] **Step 5: Run the root suite and lint/format**; only the known failures may fail.
- [ ] **Step 6: Commit** `tests/test_warm_up.py` and your hunks of `trendcoffee/kiosk.py`:
  `feat(kiosk): warm Codex's cache while a new guest's voice connects`

### Task 4: Deploy and check live

**Files:**
- Modify: `docs/PROGRESS.md` (new dated section at the end; your section only)

- [ ] **Step 1: Pre-restart check.** `find trendcoffee Audio/src Visual -name '*.py' -newermt
  '<last API start>'` lists only `trendcoffee/codex_voice.py`, `trendcoffee/kiosk.py` hunks of this
  plan (other sessions' files: stop and ask the user). Then restart the API only:
  `.venv/bin/python scripts/kiosk.py --service api stop` then `… --service api start`, and
  `.venv/bin/python scripts/kiosk.py status`.
- [ ] **Step 2: One live or staff session.** Expected in `.runtime/kiosk-api.log` (after the last
  `Uvicorn running`): `Codex warm-up finished at … in N s` before the guest's first request; in the
  guest thread's rollout (`.runtime/codex-home/sessions`), the guest's first model call has
  `cached_input_tokens` ≈ 12k (not 0); `scripts/kiosk_sessions.py show 1 --chat` shows no Trend
  line before the guest's first words.
- [ ] **Step 3: Add the PROGRESS entry** (measurement, spike verdict, live check, commits) and
  commit `docs/PROGRESS.md` hunk: `docs: Codex warm-up turn: progress`.
