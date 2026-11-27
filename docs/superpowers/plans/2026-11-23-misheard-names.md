# Misheard menu names (Part 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Phrases the voice mishears for a menu item ("con rô du xoài" → Cold Brew Yuzu Xoài) are mined from past guest sessions, reviewed by the user one by one, and then resolve to that item in Codex's `kiosk_menu` name matching without a question to the guest.

**Architecture:** A reviewed per-product field `misheard` in `data/menu-knowledge.json`, read by `menu_knowledge.name_hints` as a confident hint (never by `spoken_names`, so the voice's hearing list is unchanged). A script `scripts/misheard_names.py` mines guest rollouts for an unresolved `kiosk_menu` name followed by an order, writes proposals (phrase + item only) to `.runtime/misheard-proposals.json`, and on the user's `--accept N` writes the phrase into the reviewed file. Knowledge is read fresh per `kiosk_menu` call (`Service.menu_knowledge`), so an accepted phrase works without a restart.

**Tech Stack:** Python 3.12, pytest; no new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-23-kiosk-agent-official-setup-design.md` (Part 2).

## Measured before planning (rollouts in `.runtime/codex-home`, 2026-11-23)

- 251 guest threads, 1,223 delegated turns, 96 `kiosk_menu` name lookups, 49 needing clarification.
- Unresolved name followed within 2 delegations by a `kiosk_checkout` line: 38 pairs; about 10 are real mishearings (`matcha gin` → Matcha Trend, `con rô du xoài`/`corrudex` → Cold Brew Yuzu Xoài, `malcy tiramisu`/`mạc tiramisu mousse` → Mousse Tiramisu, `trà lũ nhãn` → Trà Lựu Nhãn, `pizza nudai moro nấm gì đó` → Pizza Njuda & Mushroom); the rest are vague words (`pizza`, `cà phê`, `bánh`) or a different drink.
- No phrase repeats exactly: a learned phrase helps only when the voice mishears the same way again. Expected gain is small and grows with use; the user review keeps the noise out.
- The matcher already fixes one-letter swaps (`bạc sỉu`, `đào nhản`, `xoài đá say` resolve today).

## Global Constraints

- Store only: the phrase (≤ 6 words, ≤ 60 chars), product id, item name, count, first and last date (YYYY-MM-DD). Never the guest's sentence, other words, thread ids, times of day.
- Mine only threads that served a guest: named in `session_index.jsonl` with a name starting `Kiosk ` (unnamed threads are evals/prepared calls).
- Accepted phrases go only to the reviewed file `trendcoffee.menu_knowledge.REVIEWED_PATH`, atomic write (`scripts/menu_knowledge._write_atomic`) under `scripts/menu_knowledge.LOCK_PATH` (`fcntl.flock`, as `run_refresh`).
- `misheard` never reaches `spoken_names` / the voice context.
- At most 20 `misheard` phrases per product, each ≤ 60 chars (`_LISTS`): `--accept` refuses beyond that (an over-long list would drop the whole entry in `_entry`).
- Shared tree: edit only named lines; no commits unless the user asks; ruff check/format clean.
- Ruling vs spec: only item-level phrases; the word-level list ("say" → "xay") is left out — the matcher already fixes one-letter swaps and the data shows no repeated single-word swap.

## Review Focus

1. A misheard phrase equal to a real item name → the real name wins (dropped from hints) (Task 1).
2. The same phrase accepted for two products → only a suggestion for both, never a confident pick (Task 1).
3. A product renamed after the phrase was accepted (entry no longer `applying`) → its phrases stop applying; no crash (Task 1).
4. The proposals file leaks guest words (a whole utterance as the "phrase") → phrase cap and a leak test (Task 2).
5. `--accept` on a stale index after a new `--mine` → indexes are stable ids, not list positions (Task 3).

---

### Task 1: `misheard` phrases resolve in name matching, not in the voice

**Files:**
- Modify: `trendcoffee/menu_knowledge.py` (`_LISTS`, `name_hints`, docstrings)
- Test: `tests/test_menu_matching.py` (next to the alias tests, using its `_hints` helper)

**Interfaces:**
- Produces: knowledge entries may hold `"misheard": [str, …]`; `name_hints(knowledge, catalog)` returns reviewed, uniquely owned, non-real-name `misheard` phrases in `confident`, others in `suggest`; `spoken_names` unchanged (ignores `misheard`).

- [ ] **Step 1: Write the failing tests**

```python
def test_a_reviewed_misheard_phrase_resolves_its_item(tmp_path, rows):
    # reviewed entry for Cold Brew Yuzu Xoài with misheard=["con rô du xoài"]
    # Service.menu_search(queries=["con rô du xoài"]) -> resolved_item_ids == [that item's id],
    # requires_clarification False
def test_a_misheard_phrase_never_reaches_the_voice(rows):
    # spoken_names(knowledge, catalog) does not contain "con rô du xoài"
def test_a_misheard_phrase_equal_to_a_real_name_is_dropped(rows):
    # misheard=["Matcha Latte"] on Matcha Trend -> "Matcha Latte" still resolves to Matcha Latte
def test_a_misheard_phrase_on_two_items_is_only_a_suggestion(rows):
    # same phrase on two products -> neither in confident; both in suggest
def test_a_draft_misheard_phrase_is_only_a_suggestion(rows):
    # misheard in the AUTO (draft) file only -> suggest, not confident
def test_misheard_survives_entry_cleaning_and_its_cap(rows):
    # _entry keeps up to 20 phrases ≤ 60 chars; 21 phrases -> entry is None (same rule as aliases)
```

Use today's catalog fixture the alias tests use (`tests/fixtures/menu-2026-11-19.json`); if Cold Brew Yuzu Xoài is not in it, use any fixture item and a made-up phrase with no word of any item name (e.g. `"con rô du xoài"`).

- [ ] **Step 2:** `.venv/bin/python -m pytest -q tests/test_menu_matching.py -k misheard` → FAIL (phrase unmatched / key dropped).
- [ ] **Step 3:** Add `"misheard": (20, 60)` to `_LISTS`; in `name_hints` treat `entry.get("misheard", [])` like aliases for ownership and confidence (reviewed + unique owner + not a real name + words not all inside another item's name). `spoken_names` stays as is (it reads only `aliases` and `old_names`).
- [ ] **Step 4:** `.venv/bin/python -m pytest -q tests/test_menu_matching.py tests/test_menu_knowledge.py tests/test_voice_names.py` → PASS; ruff clean.

### Task 2: Mine proposals from guest rollouts

**Files:**
- Create: `scripts/misheard_names.py`
- Test: `tests/test_misheard_names.py` (synthetic rollouts written in `tmp_path`)

**Interfaces:**
- Produces: `guest_rollouts(home: Path) -> list[Path]`; `pairs(path: Path, catalog: list[dict]) -> list[tuple[str, str, str]]` (phrase, product_id, date); `propose(pairs, catalog, knowledge, rejected: set[tuple[str, str]]) -> list[dict]` with keys exactly `id, phrase, product_id, name, count, first, last`; `PROPOSALS = ROOT / ".runtime" / "misheard-proposals.json"`.

Rules (`pairs`):
- A `kiosk_menu` call (code-mode `custom_tool_call` whose input contains `kiosk_menu`) whose output has a match with `"resolved_item_ids": []` and `"requires_clarification": true` opens a pending phrase = that match's `query`.
- A pending phrase expires after 2 more `<realtime_delegation>` user messages.
- A later `kiosk_checkout` call: item ids from its input (`item_id:"…"` or `"item_id":"…"`); the pending phrase pairs with the ordered item whose `_normalize`d name has the highest `difflib.SequenceMatcher` ratio with the `_normalize`d phrase; no pair below 0.35 (`MIN_SIMILARITY`).
- Date = the rollout record's `timestamp[:10]`.

Rules (`propose`): drop a phrase longer than 6 words or 60 chars; equal (normalized) to any item name; whose words are all inside two or more item names (`pizza`, `cà phê`, `tiramisu`); already an alias, old name or misheard of that product; or in `rejected`. Group by (normalized phrase, product); `id` = first 8 hex of sha1 of `"{product_id}:{normalized phrase}"`; sort by count desc, then last desc.

- [ ] **Step 1: Write the failing tests**

```python
def test_only_threads_named_kiosk_are_mined(tmp_path)          # session_index name "Kiosk 13:48…" vs "" vs missing
def test_an_unresolved_name_pairs_with_the_closest_ordered_item(tmp_path)
    # "con rô du xoài" unresolved; next checkout orders Cà Phê Đen + Cold Brew Yuzu Xoài
    # -> ("con rô du xoài", <cold brew product>, "2026-11-20")
def test_a_pending_name_expires_after_two_delegations(tmp_path)
def test_a_far_off_order_is_not_paired(tmp_path)               # "nước suối" -> Cà Phê Sữa: below 0.35
def test_vague_and_known_phrases_are_not_proposed(tmp_path)    # "pizza", a real name, an existing alias, a rejected one
def test_proposals_hold_only_the_phrase_and_the_item(tmp_path)
    # json of propose(...) contains no word of the delegation sentence outside the phrase,
    # no thread id, no "T"-time; keys == {"id","phrase","product_id","name","count","first","last"}
def test_proposal_ids_are_stable(tmp_path)                     # same input twice -> same ids
```

- [ ] **Step 2:** `.venv/bin/python -m pytest -q tests/test_misheard_names.py` → FAIL (module missing).
- [ ] **Step 3:** Implement the three functions with the rules above; reuse `trendcoffee.menu_matching._normalize`.
- [ ] **Step 4:** Run the tests → PASS; ruff clean.

### Task 3: Review CLI and writing an accepted phrase

**Files:**
- Modify: `scripts/misheard_names.py` (`main`, `accept`, `reject`)
- Test: `tests/test_misheard_names.py`

**Interfaces:**
- Consumes: Task 2 functions; `scripts.menu_knowledge._write_atomic`, `LOCK_PATH`; `trendcoffee.menu_knowledge.REVIEWED_PATH`.
- Produces: CLI `--mine` (writes `PROPOSALS`, keeps earlier `rejected`), `--list` (id, count, phrase → name), `--accept ID…`, `--reject ID…`; `accept(ids, proposals_path, reviewed_path) -> list[str]` (accepted ids); `reject(ids, proposals_path) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_accept_adds_the_phrase_to_the_reviewed_entry(tmp_path)
    # reviewed file entry for the product gains misheard=[phrase]; other fields and other
    # products unchanged; proposal removed from the file
def test_accept_creates_no_entry_for_an_item_without_one(tmp_path)
    # product with no reviewed entry -> refused with a message (an entry needs name+description
    # written for the current item; run scripts/menu_knowledge.py first)
def test_accept_refuses_a_21st_phrase(tmp_path)
def test_reject_is_remembered_across_mining(tmp_path)          # --reject then --mine: not proposed
def test_an_unknown_id_changes_nothing(tmp_path)
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; `accept` holds `LOCK_PATH` (`fcntl.flock`) for read-modify-write of `REVIEWED_PATH` and sets the file's `reviewed_on` to today (Asia/Ho_Chi_Minh), as a reviewed change. **Step 4:** Run → PASS; root suite (baseline 1020 passed, 4 known failures, 13 collection errors); ruff clean.

### Task 4: First proposals, the user's review, deploy

- [ ] **Step 1:** `PYTHONPATH=. .venv/bin/python scripts/misheard_names.py --mine && … --list`; save the list to `output/misheard-names-2026-11-23/proposals.txt` (phrases and item names only).
- [ ] **Step 2:** Stop: show the list to the user; they accept/reject each (`--accept` / `--reject`).
- [ ] **Step 3:** After acceptance: check `Service.menu_search(queries=[each accepted phrase])` resolves its item (no restart needed: knowledge is read per call); record in the README.
- [ ] **Step 4:** Deploy the Task 1 code change with the user's OK (API restart rules in CLAUDE.md: only this plan's files changed since the last start, `session_active` false, no ERROR after `Uvicorn running`).
- [ ] **Step 5:** PROGRESS entry (counts, accepted phrases, deploy time); one CLAUDE.md line under Menu knowledge (`scripts/misheard_names.py`).
