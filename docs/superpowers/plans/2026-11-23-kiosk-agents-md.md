# Kiosk AGENTS.md (Part 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The kiosk's service rules can reach Codex through a kiosk-only `AGENTS.md` in the kiosk's `CODEX_HOME`, switched on only if a measured gate shows no loss against today's `developerInstructions`.

**Architecture:** The rules move from a Python string to a versioned file `trendcoffee/kiosk_agents.md`; `codex_voice.INSTRUCTIONS` still holds the same text. `CodexVoice` gains an explicit Codex home and a rules placement (`developer`, today's behaviour and the default, or `agents_md`); in `agents_md` it writes the file to `<home>/AGENTS.md` at start and sends only the menu snapshot as `developerInstructions`. The menu drafter gets its own home. A gate eval in scratch homes decides the default.

**Tech Stack:** Python 3.12, asyncio, pytest, Codex CLI 0.171.0 app-server (stdio JSON-RPC).

**Spec:** `docs/superpowers/specs/2026-11-23-kiosk-agent-official-setup-design.md` (Part 1).

## Global Constraints

- Shared working tree with other sessions' uncommitted hunks in `trendcoffee/codex_voice.py` and `tests/test_codex_threads.py`: work in the main tree (no worktree: it would lose them), edit only the lines a task names, never commit unless the user asks; if asked, stage with `git add -p` only this plan's hunks.
- Never write into `.runtime/codex-home` from tests or evals: the live API reads it for every guest thread. Evals use scratch homes under the session scratchpad or `tmp_path`.
- `project_doc_max_bytes = 0` stays (the repo's coding `AGENTS.md` must not load).
- Prompt budget: a guest thread's prompt at most 500 characters larger than today's.
- Gate rule: `agents_md` is adopted only if its total passes ≥ `developer`'s and no single check loses more than one pass across ≥ 3 repeats per placement.
- Adopt a multi-agent switch only if it is documented or schema-stable.
- Ruff: `.venv/bin/ruff check trendcoffee tests`, `.venv/bin/ruff format --check trendcoffee tests`, 100 columns.
- Root suite expected baseline: 996 passed, 9 skipped, 1 xfailed, 4 known failures, 13 collection errors (`tests/test_kiosk_socket.py` is flaky).

## Review Focus

1. Switching back from `agents_md` to `developer` leaves the old `AGENTS.md` in the home, so a guest thread gets the rules twice → `developer` start removes a kiosk-written `AGENTS.md` (Task 2).
2. A test, eval or second `CodexVoice` writes `AGENTS.md` into the live kiosk home → all writes go to `self.home`; the gate refuses the kiosk home (Tasks 2, 5).
3. An `AGENTS.md` in the home that the kiosk did not write (hand edit) is silently lost → it is replaced only with a warning naming the backup file `AGENTS.md.replaced` (Task 2).
4. `TREND_CODEX_RULES` set to an unknown value → falls back to `developer` with a warning, never crashes the API (Task 2).
5. The rules file is missing from an installed wheel → `INSTRUCTIONS` import fails at API start; a test reads it through the package path (Task 1).

---

### Task 1: The rules live in `trendcoffee/kiosk_agents.md`

**Files:**
- Create: `trendcoffee/kiosk_agents.md` (today's `INSTRUCTIONS` text, byte for byte)
- Modify: `trendcoffee/codex_voice.py` (the `INSTRUCTIONS = """…"""` block, lines ~27-145, and the comment above it)
- Test: `tests/test_kiosk_agents.py`

**Interfaces:**
- Produces: `codex_voice.RULES_FILE: pathlib.Path` (`Path(__file__).with_name("kiosk_agents.md")`); `codex_voice.INSTRUCTIONS: str` = that file's text, unchanged value.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_rules_are_read_from_the_versioned_file():
    from trendcoffee import codex_voice
    assert codex_voice.RULES_FILE.name == "kiosk_agents.md"
    assert codex_voice.INSTRUCTIONS == codex_voice.RULES_FILE.read_text(encoding="utf-8")

def test_the_rules_file_has_no_coding_instructions():
    from trendcoffee.codex_voice import INSTRUCTIONS
    assert INSTRUCTIONS.startswith("You serve Trend Coffee guests at the kiosk")
    for word in ("git ", "pytest", "commit", "refactor"):
        assert word not in INSTRUCTIONS
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q tests/test_kiosk_agents.py`; expected FAIL (`RULES_FILE` missing).
- [ ] **Step 3:** Before editing, save `INSTRUCTIONS`' current value (`.venv/bin/python -c "from trendcoffee.codex_voice import INSTRUCTIONS; open('/tmp/…/rules-before.txt','w').write(INSTRUCTIONS)"` into the scratchpad). Write that exact text to `trendcoffee/kiosk_agents.md`; replace the string literal with `RULES_FILE = Path(__file__).with_name("kiosk_agents.md")` and `INSTRUCTIONS = RULES_FILE.read_text(encoding="utf-8")`; keep the history comment above it.
- [ ] **Step 4:** Run the new tests plus every test importing `INSTRUCTIONS` (`tests/test_qr_speech.py tests/test_voice_tone.py tests/test_menu_filters.py tests/test_menu_knowledge.py tests/test_voice_checkout.py tests/test_table_number_silence.py`); expected PASS. Check `cmp` of the saved text against `kiosk_agents.md`: identical.
- [ ] **Step 5:** Check the wheel carries the file: `uv build --wheel -o /tmp/…/wheel && unzip -l /tmp/…/wheel/*.whl | grep kiosk_agents.md` → one line. Delete the build output.
- [ ] **Step 6: Commit** (only if the user asked): `git add trendcoffee/kiosk_agents.md tests/test_kiosk_agents.py` and `git add -p trendcoffee/codex_voice.py`; `refactor(kiosk): service rules in a versioned kiosk_agents.md`.

### Task 2: A Codex home and a rules placement in `CodexVoice`

**Files:**
- Modify: `trendcoffee/codex_voice.py` (`CodexVoice.__init__`, `environment`, `restrictions`, `start`, `_create_thread`)
- Test: `tests/test_kiosk_agents.py`

**Interfaces:**
- Consumes: `RULES_FILE`, `INSTRUCTIONS` (Task 1).
- Produces: `CodexVoice(cwd, *, executable="codex", request_timeout=25, home: Path | None = None, rules: str | None = None)`; `self.home: Path` (default `cwd/.runtime/codex-home`); `self.rules: str` in `{"developer", "agents_md"}`, from the argument, else env `TREND_CODEX_RULES`, else `"developer"`; `AGENTS_MARK: str` = `"<!-- Written by trendcoffee from kiosk_agents.md at app-server start. Do not edit here. -->"`; `CodexVoice.sync_agents_md() -> None`; `BASE_INSTRUCTIONS_AGENTS_MD: str` = `BASE_INSTRUCTIONS` with "Follow the developer's service instructions." replaced by "Follow the kiosk's service instructions in AGENTS.md." (`BASE_INSTRUCTIONS` itself unchanged for `developer`).

- [ ] **Step 1: Write the failing tests** (fake `request` as in `tests/test_codex_threads.py`; never start a real process)

```python
def test_agents_md_placement_writes_the_rules_and_sends_only_the_menu(tmp_path, monkeypatch):
    # CodexVoice(tmp_path, home=tmp_path / "home", rules="agents_md"); sync_agents_md();
    # file text == AGENTS_MARK + "\n" + INSTRUCTIONS; _create_thread(catalog=[one item]) sends
    # developerInstructions that do not contain "QR PAYMENT RULE" and do contain the item id;
    # baseInstructions == BASE_INSTRUCTIONS_AGENTS_MD (names AGENTS.md, not "the developer's");
    # config project_doc_max_bytes == 0.

def test_developer_placement_is_today_and_removes_a_kiosk_written_agents_md(tmp_path):
    # home/AGENTS.md = AGENTS_MARK + "\nold"; CodexVoice(..., rules="developer").sync_agents_md()
    # -> file gone; developerInstructions start with INSTRUCTIONS (today's value).

def test_a_foreign_agents_md_is_kept_aside_with_a_warning(tmp_path, caplog):
    # home/AGENTS.md = "hand written"; agents_md sync -> AGENTS.md.replaced holds "hand written",
    # AGENTS.md holds the rules, a WARNING names AGENTS.md.replaced. In developer placement a
    # foreign file is left alone and a WARNING says it reaches every guest thread.

def test_an_unknown_placement_falls_back_to_developer(tmp_path, monkeypatch, caplog):
    # TREND_CODEX_RULES="both" -> voice.rules == "developer", one WARNING.

def test_the_home_is_the_one_given(tmp_path):
    # environment()["CODEX_HOME"] == str(home); auth link created inside home only;
    # restrictions() reads home / "config.toml" (an mcp server defined there is disabled).

def test_an_unchanged_agents_md_is_not_rewritten(tmp_path):
    # sync twice; the file's mtime_ns is unchanged by the second call.
```

- [ ] **Step 2:** Run them; expected FAIL (`home`/`rules` unknown).
- [ ] **Step 3:** Implement. `environment()` and `restrictions()` use `self.home` instead of `self.cwd / ".runtime" / "codex-home"`. `sync_agents_md()` does the file work (atomic write via temp file + `os.replace`, only when content differs; backup of a foreign file to `AGENTS.md.replaced`); `start()` calls it before spawning the app-server. `_create_thread`: `instructions = INSTRUCTIONS if self.rules == "developer" else ""`, then the catalog appended as today (no leading newline when empty); `baseInstructions` is `BASE_INSTRUCTIONS` or `BASE_INSTRUCTIONS_AGENTS_MD` by placement.
- [ ] **Step 4:** Run `tests/test_kiosk_agents.py tests/test_codex_threads.py tests/test_voice_start_policy.py tests/test_prepared_voice.py`; expected PASS. Ruff check and format check clean.
- [ ] **Step 5: Commit** (only if asked): `feat(voice): Codex home and rules placement (developer default)`.

### Task 3: The menu drafter gets its own Codex home

**Files:**
- Modify: `scripts/menu_knowledge.py` (`codex_drafter`)
- Test: `tests/test_menu_knowledge.py`

**Interfaces:**
- Consumes: `CodexVoice(cwd, home=…)`, `CodexVoice.environment()`, `restrictions(code_mode=False)` (Task 2).
- Produces: `DRAFTER_HOME = ROOT / ".runtime" / "codex-home-drafter"` in `scripts/menu_knowledge.py`.

- [ ] **Step 1: Write the failing test** `test_the_drafter_runs_in_its_own_codex_home`: monkeypatch `subprocess.run` to capture `env` and write a valid draft to the `-o` path; call `codex_drafter(item)`; assert `env["CODEX_HOME"]` ends with `.runtime/codex-home-drafter` and is not the kiosk home. Use `monkeypatch.setattr(menu_knowledge_script, "ROOT", tmp_path)` (or `DRAFTER_HOME`) so nothing is created under the real `.runtime`.
- [ ] **Step 2:** Run it; expected FAIL (env is the kiosk home).
- [ ] **Step 3:** `codex = CodexVoice(ROOT, home=DRAFTER_HOME)`; `env = codex.environment()` (creates the auth link there); keep every other argument.
- [ ] **Step 4:** Run `tests/test_menu_knowledge.py`; expected PASS.
- [ ] **Step 5: Commit** (only if asked): `fix(menu-knowledge): draft in a Codex home without the guest rules`.

### Task 4: Can an official switch remove the multi-agent block?

**Files:**
- Create: `output/multi-agent-block-2026-11-23/probe.py`, `README.md`
- Modify (only if a switch qualifies): `trendcoffee/codex_voice.py` `restrictions()`; test in `tests/test_kiosk_agents.py`

**Interfaces:**
- Consumes: `CodexVoice(cwd, home=…)` (Task 2).

- [ ] **Step 1:** Probe in a scratch home (auth link only): start a thread as the kiosk does, run one turn, and read the rollout's developer messages. Candidates, one per run: today's flags; `--disable multi_agent_v2`; `-c features.multi_agent=false`; any key `codex features list` or the config reference names for agents/delegation. Record for each: is the `<multi_agent_role>` block present, its length, is the switch documented (config reference) or schema-stable.
- [ ] **Step 2:** Write the README table. If a documented or schema-stable switch removes the block: add it to `restrictions()` with a test asserting the flag is in `argv()`, and run the root suite. Otherwise change nothing and say so.

### Task 5: The gate eval (scratch homes, both placements)

**Files:**
- Create: `output/agents-md-gate-2026-11-23/gate.py` (adapted from `output/instructions-ab-2026-11-13/instr_ab.py`), `README.md`, `results/`

**Interfaces:**
- Consumes: `CodexVoice(cwd, home=…, rules=…)` (Task 2); `instr_ab.py`'s `SCRIPT_FLOW`/`check_flow`, `SWAP_SCRIPT`/`check_swap`, mock merchant and database copy.

- [ ] **Step 1:** Copy the harness; replace its OLD/NEW variants with placements `developer` and `agents_md`, each run with `CodexVoice(ROOT, home=<scratch>/home-<placement>, rules=<placement>)` (subclass or patch where the harness builds `CodexVoice`). At start, `assert home.resolve() != (ROOT / ".runtime/codex-home").resolve()`.
- [ ] **Step 2:** Per run record: each check's pass/fail, turn times, model calls, and the first model call's input tokens (from the rollout's token records).
- [ ] **Step 3:** Run both scripts × 2 placements × 3 repeats, interleaved (`developer,agents_md,developer,agents_md,developer,agents_md`). Expected time: ~2 × 6 × 35 s.
- [ ] **Step 3b:** Run `scripts/menu_knowledge_eval.py --knowledge` once per placement × 3 repeats with the same scratch homes (it builds `CodexVoice(ROOT)`: patch it to pass `home=`/`rules=`, never the kiosk home). Its checks count in the gate: per question, the expected tool use as its README/output defines it (e.g. `kiosk_menu` with `ingredient=` for ingredient questions) and no invented item.
- [ ] **Step 4:** Apply the gate rule from Global Constraints and the prompt budget (input tokens × ~4 chars as a cross-check against the rollout text sizes). Write the README: table per check, totals, median turn time, prompt size per placement, decision.
- [ ] **Step 5:** Stop and report the numbers and the decision to the user. Do not change the default or restart anything in this task.

### Task 6: Apply the decision

**Files:**
- Modify (if the gate passed and the user agrees): `trendcoffee/codex_voice.py` default placement → `agents_md`; its test
- Modify: `docs/PROGRESS.md`, `CLAUDE.md` (one line on where the rules live)

- [ ] **Step 1:** If adopting: change the default, update the test asserting the default, run the root suite (baseline above) and ruff.
- [ ] **Step 2:** Deploy only with the user's OK: `.venv/bin/python scripts/kiosk.py status`; `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>' -not -path '*/.venv/*'` lists only this plan's files; `session_active` false; `scripts/kiosk.py stop --service api` then `start --service api`; no ERROR after the last `Uvicorn running`; `.runtime/codex-home/AGENTS.md` starts with `AGENTS_MARK`.
- [ ] **Step 3:** After the first guest sessions: `scripts/kiosk_sessions.py show N` and the rollout's first user message is "# AGENTS.md instructions…" with the rules (or, in `developer`, no such message).
- [ ] **Step 4:** PROGRESS entry (gate numbers, decision, deploy time, snapshot path); CLAUDE.md line updated.
