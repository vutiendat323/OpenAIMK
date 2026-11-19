# Menu Knowledge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Codex gets richer, shop-backed knowledge of every menu item. On top of that:
- an exact ingredient lookup;
- name matching through aliases and old names;
- staff-like suggestion rules;
- knowledge that refreshes itself after every menu sync.

**Architecture:** The knowledge lives in two files:
- `data/menu-knowledge.json`: reviewed entries, committed;
- `.runtime/menu-knowledge-auto.json`: automatic drafts, git-ignored.

A new module, `trendcoffee/menu_knowledge.py`, loads both. `Service` owns the file paths and
exposes `menu_knowledge()`. The kiosk passes that knowledge to
`codex_voice.compact_catalog`, the snapshot Codex reads. `Service.menu_search` uses it for
two things: ingredient filters, and aliases in `match_menu`. A refresh script runs after the
systemd menu sync and at kiosk start, and drafts overlay entries with `codex exec
--ephemeral`.

**Tech Stack:** Python 3.12, SQLite, pytest, Codex CLI 0.170.0 (`codex exec`, app-server),
systemd user units.

**Spec:** `docs/superpowers/specs/2026-11-19-menu-knowledge-design.md` (approved by the user
2026-11-19, amended the same day after plan review: two files, `old_names`, accent-aware
alcohol words). Read it first.

## Global Constraints

- **Shared working tree.** These files hold other sessions' uncommitted hunks:
  `trendcoffee/codex_voice.py`, `kiosk.py`, `service.py`, `menu_matching.py`,
  `scripts/kiosk.py`, and several `tests/test_*.py` (check with `git diff --stat`).
  - Work in the main tree; a worktree from `HEAD` would miss the code the API runs.
  - Never revert, reformat or stage their hunks.
  - Commit only when the user asks. Stage only this plan's hunks: build the blob, then
    `git hash-object -w` and `git update-index --cacheinfo`, as in
    `/tmp/handoff-trendcoffee-greeting-timing-2026-11-19.md`.
- **No guest data** in the knowledge files, the drafting prompt or the logs. Only merchant menu
  data.
- **A missing key means unknown, never "no".** Never store a `false` mark or a "không" value.
- **Alcohol** is computed, never stored. Its sources:
  - the category `"bia/ rượu vang"`;
  - Vietnamese words in the merchant name or description, matched with their accents, case
    folded and NFC: `rượu`, `bia`;
  - English whole words, case folded: `baileys`, `rum`, `liqueur`, `wine`, `beer`, `vodka`,
    `whisky`, `whiskey`, `gin`, `soju`, `sake`, `kahlua`, `tequila`, `brandy`. The phrase
    `root beer` does not count.
- **Paths are always passed in.** Nothing loads the real knowledge files by default. Only the
  production wiring (`api.create_app`, `cli.py`) and the refresh script pass the real paths.
- **`menu_for_codex` stays slim:** no descriptions and no knowledge in `kiosk_menu` results.
- **Budgets:** the snapshot may grow by at most +2,000 input tokens, and median turn latency by
  at most +0.5 s.
- **Style:** Ruff, 100 columns, snake_case, `ServiceError(code, status)` for domain failures.
- **Restarting the API:** first check that
  `find trendcoffee Audio/src Visual -name '*.py' -newermt "$(ps -o lstart= -p <api pid>)"`
  lists only this plan's files.
- **User-facing text** is in Vietnamese with diacritics. The Codex rules stay in English, like
  the rest of `INSTRUCTIONS`.

## Knowledge file format (both files)

```json
{
  "schema_version": 1,
  "reviewed_on": "2026-11-20",
  "synonyms": [["kem tươi", "whipped cream", "whipping cream"], ["sữa đặc", "condensed milk"]],
  "items": {
    "<product_id>": {
      "name": "<merchant name it was written for>",
      "description": "<merchant description it was written for>",
      "vi": "<one Vietnamese line, ≤160 chars>",
      "has": ["<Vietnamese ingredient, ≤40 chars>", "… ≤20"],
      "marks": {"coffee": true, "tea": true, "milk": true, "sweet": "ít|vừa|ngọt", "serve": "nóng|đá|đá xay"},
      "aliases": ["<spoken form, ≤60 chars>", "… ≤10"],
      "old_names": ["<earlier merchant name>", "… ≤10"],
      "source": "claude|auto",
      "drafted_on": "YYYY-MM-DD"
    }
  }
}
```

- **Field rules:**
  - Boolean marks are `true` only.
  - Ids match `[a-zA-Z0-9_-]{1,100}`.
  - There are at most 200 synonym groups, each holding 2–8 strings of at most 40 chars.
- **Which file wins:** for one `product_id`, an applying entry in the committed file wins over
  the overlay.
- **Alias confidence:** all overlay aliases, and all `old_names` anywhere, are suggestions
  only. A committed alias resolves directly only when it passes the confidence rule (Task 3).

## Review Focus

1. **"kem tươi" vs "cam tươi".** The voice already mishears "cam tươi" as "kem tươi"
   (`menu_matching._sound`).
   - "cho mình một kem tươi" must reach name matching and get Ép Cam as a suggestion, not a
     cart line.
   - Only "món nào có kem tươi" is an ingredient question.
   - Tests: Task 3 (matcher) and Task 4 (rule text).
2. **Aliases change today's confident matches.** With the real alias set, every real item name
   must still resolve to exactly that item, and "cold brew" must still ask the guest to
   clarify. Test: Task 3 regression over all 52 names.
3. **Overlapping refreshes, or a crash mid-write.** The timer and the kiosk start can run the
   refresh at the same time. They must not interleave, and a half-written overlay must never
   be read. Tests: Task 5 lock and atomic write; Task 1 invalid file → empty.
4. **False alcohol marks.** "xoài vàng", "kiwi vàng", "root beer", "fruit cocktail", "drum",
   "ginger" must not be marked; "rượu vang", "Baileys", "rum" must be. Test: Task 1.
5. **Partial ingredient words.** "sữa" must match "sữa tươi", "milk" must not match
   "milkshake", and an item with no ingredient list must never be called free of anything.
   Tests: Task 1 and Task 4.

---

### Task 0: Live eval script and today's baseline

**Files:**
- Create: `scripts/menu_knowledge_eval.py`, `output/menu-knowledge-eval-2026-11-19/baseline.json`

**Interfaces:**
- Produces: `PYTHONPATH=. .venv/bin/python scripts/menu_knowledge_eval.py --out <file>`. The
  script runs each question three times and writes, per run:
  - `question`;
  - `tool_calls`, as a list of `{name, args}`;
  - `answer`, the final agent message;
  - `seconds`, from `start_turn` to `turn/completed`;
  - `input_tokens`, from the first `thread/tokenUsage/updated` of the thread.

- [ ] **Step 1: Write the script.**
  - It opens a real `CodexVoice` thread with `TOOLS` and `Service(".runtime/trendcoffee.db")`
    `.menu()`.
  - `on_tool` answers `kiosk_menu` through `menu_search` + `menu_for_codex`. Any other tool,
    including `kiosk_cart`, is recorded and then refused with `{"error": "eval_only"}`.
  - The script must call whatever signature `create_thread` has at the time, so it still
    works after Task 2 adds `knowledge`.
  - Questions: "quán có món nào có whipped cream", "món nào không có sữa", "món nào ít
    ngọt", "món mát không có cà phê", "cho bé uống gì", "món nào có rượu", "cho mình một cà
    phê bạc sỉu".
- [ ] **Step 2: Capture the baseline on today's code, before any other task.**
  Run with `--out output/menu-knowledge-eval-2026-11-19/baseline.json`. Expected: 21 runs
  recorded, plus the input tokens.

### Task 1: `menu_knowledge` module

**Files:**
- Create: `trendcoffee/menu_knowledge.py`
- Test: `tests/test_menu_knowledge.py`

**Interfaces:**
- Produces:
  - `REVIEWED_PATH = ROOT / "data/menu-knowledge.json"`, `AUTO_PATH = ROOT /
    ".runtime/menu-knowledge-auto.json"`, with `ROOT` the repo root.
  - `load(*paths: Path) -> dict` returns `{"synonyms", "items", "reviewed": set[str]}`.
    - The arguments are in priority order. `reviewed` holds the product ids that come from the
      first path.
    - A missing or invalid file contributes nothing, and an invalid file logs one warning.
    - An invalid entry is dropped; the rest of the file is kept.
    - With no paths it returns the empty value.
  - `applying(knowledge, catalog) -> dict[str, dict]` maps item `id` → entry. It takes the
    first applying entry, and an entry applies only when its `name` and `description` equal
    the item's after `strip()` and `casefold()`.
  - `alcohol(item: dict) -> str | None` returns the matched word as written, or the category.
  - `name_hints(knowledge, catalog) -> tuple[dict[str, list[str]], dict[str, list[str]]]`
    returns `(confident, suggest)`, each mapping item id → names.
    - Confident: aliases from reviewed entries that pass the rule in Task 3.
    - Suggest: every other alias, plus all `old_names`.
  - `ingredient_search(catalog, knowledge, word, *, without=False) -> tuple[list[str],
    list[str]]` returns `(ids, unlisted_ids)`.
  - `fingerprint(knowledge) -> str` is the sha256 of the canonical JSON of `synonyms` and
    `items`.

- [ ] **Step 1: Write the failing tests.** Build a catalog fixture from these real rows of
  `.runtime/trendcoffee.db`: Matcha Đá Xay, Dâu Kem Đá Xay, Coffee Trend, Tiramisu Choco Đá
  Xay, Cà Phê Đen, Trà Nho Xanh Kiwi (empty description), Ép Cam, Cold Brew Original, Cold
  Brew Yuzu Xoài. Save them as `tests/fixtures/menu-2026-11-19.json`, all 52 rows, which Tasks
  3 and 4 reuse.
  - `test_no_paths_missing_and_invalid_files_are_empty`: no paths, a missing path, `"{"`, and
    `{"schema_version": 2}`.
  - `test_invalid_entry_is_dropped_others_kept`.
  - `test_reviewed_entry_wins_over_auto`.
  - `test_entry_applies_only_to_unchanged_item`: a rename or a changed description means it
    does not apply; spaces or case differences mean it does.
  - `test_alcohol_marks`:
    - Coffee Trend → "Baileys"; Tiramisu Choco → "rum";
    - category "bia/ rượu vang" → that category;
    - "Rượu vang đỏ" → "Rượu";
    - `None` for "Kiwi vàng", "xoài vàng", "root beer", "fruit cocktail", "drum", "ginger"
      and Cà Phê Đen.
  - `test_ingredient_search_vi_and_en_same_items`: with `["kem tươi", "whipped cream"]`, both
    words return Matcha Đá Xay, Dâu Kem Đá Xay and Tiramisu Choco. Tiramisu Choco has no
    entry, so it matches on its English text.
  - `test_ingredient_search_whole_words`: "milk" does not match "milkshake"; "sữa" matches
    "sữa tươi".
  - `test_without_ingredient_never_claims_unlisted`: Trà Nho Xanh Kiwi is in `unlisted`, and
    Cà Phê Đen is in `ids`.
  - `test_fingerprint_changes_with_content`.
- [ ] **Step 2: Run them to see them fail.**
  `.venv/bin/python -m pytest -q tests/test_menu_knowledge.py` → `ModuleNotFoundError`.
- [ ] **Step 3: Implement.**
  - Reuse `menu_matching._normalize` for accent-free matching. A word matches when its word
    sequence appears contiguously in the text.
  - A search word is expanded with its synonym group, then matched against `has` + `vi` + the
    merchant description.
  - Alcohol uses its own NFC, case-folded, accent-keeping word regex.
- [ ] **Step 4: Run the tests.** Same command → pass. Also run
  `.venv/bin/ruff check trendcoffee/menu_knowledge.py tests/test_menu_knowledge.py`.
- [ ] **Step 5: Checkpoint.** Commit only if the user has asked. Message: `feat: menu
  knowledge module`.

### Task 2: Service owns the paths; Codex's snapshot carries the knowledge

**Files:**
- Modify: `trendcoffee/service.py` (`Service.__init__` ~94), `trendcoffee/api.py`
  (`create_app` ~86), `trendcoffee/cli.py` (~28), `trendcoffee/codex_voice.py`
  (`compact_catalog` ~142, `prepare_voice` ~501, `_prepare_voice`, `create_thread` ~544,
  `_create_thread` ~568), `trendcoffee/kiosk.py` (the `create_thread` call ~1545)
- Test: `tests/test_menu_filters.py`, `tests/test_voice_start_policy.py`,
  `tests/test_menu_knowledge.py`

**Interfaces:**
- Consumes: from Task 1, `load`, `applying`, `alcohol`, `fingerprint`, `REVIEWED_PATH`,
  `AUTO_PATH`.
- Produces:
  - `Service(path, merchant=None, printer=None, menu_knowledge_paths=())`, plus the method
    `Service.menu_knowledge() -> dict`. It runs `load(*paths)` on every call; the files are
    small.
  - `api.create_app` and `cli.py serve` pass `(REVIEWED_PATH, AUTO_PATH)`.
  - `compact_catalog(catalog, knowledge=None) -> str`.
  - `create_thread(tools, on_tool, on_event, catalog=None, knowledge=None)`; `prepare_voice`
    and `_prepare_voice` take `knowledge` too. The warm-thread snapshot key is the catalog
    JSON + `fingerprint(knowledge or {})`.
  - The kiosk calls `create_thread(TOOLS, tool, event, self.service.menu(),
    self.service.menu_knowledge())`.

- [ ] **Step 1: Write the failing tests.**
  - `test_menu_filters.py::test_snapshot_with_empty_knowledge_differs_only_by_alcohol`: with
    `knowledge=None` or empty, a non-alcoholic catalog gives byte-identical output to today's.
    Coffee Trend's row gains `"alcohol": "Baileys"`.
  - `test_snapshot_rows_carry_applying_knowledge`:
    - the Matcha Đá Xay row has `vi`, `has`, `tea`, `milk`, `sweet`, `serve` and `alias`, and
      no `description`;
    - an entry that does not apply leaves the row as today;
    - `old_names` are not in the snapshot;
    - the legend contains "a missing field is unknown, never 'no'".
  - `test_voice_start_policy.py::test_warm_thread_not_reused_after_knowledge_change`: follow
    the existing prepared-thread FakeCodex tests.
  - `test_menu_knowledge.py::test_default_service_has_no_knowledge`:
    `Service(tmp/"x.db").menu_knowledge()["items"] == {}`.
- [ ] **Step 2: Run them to see them fail.**
- [ ] **Step 3: Implement.**
  - Row keys: `vi`, `has`, `coffee`/`tea`/`milk` (true only), `alcohol`, `sweet`, `serve`,
    `alias`.
  - Add a second legend line: `"Knowledge fields (vi, has, coffee, tea, milk, alcohol, sweet,
    serve, alias) are the shop's own data; a missing field is unknown, never 'no'. alias
    lists other names guests use for the item."`
  - Drop `description` from a row whose entry applies.
- [ ] **Step 4: Run the tests.** `.venv/bin/python -m pytest -q tests/test_menu_filters.py
  tests/test_voice_start_policy.py tests/test_menu_knowledge.py tests/test_menu_reasoning.py
  tests/test_av_transport.py tests/test_kiosk_runtime.py` → pass.
- [ ] **Step 5: Checkpoint.** `feat: Codex's menu snapshot carries item knowledge`.

### Task 3: Aliases and old names in name matching

**Files:**
- Modify: `trendcoffee/menu_matching.py` (`match_menu` ~181), `trendcoffee/service.py`
  (`menu_search` ~252), `trendcoffee/menu_knowledge.py` (`name_hints`)
- Test: `tests/test_menu_matching.py`, `tests/test_menu_knowledge.py`

**Interfaces:**
- Consumes: from Task 1, `name_hints`; from Task 2, `Service.menu_knowledge()`.
- Produces: `match_menu(items, terms, confident=None, suggest=None)`, where each argument is
  a `dict[str, list[str]]` mapping item id → names.

**The confidence rule** (in `name_hints`). A reviewed alias is confident only when all four
hold:
- no other item has it;
- its normalized words are not a subset of another item's normalized name words;
- it equals no real item name;
- it is not an `old_name`.

- [ ] **Step 1: Write the failing tests.**
  - `test_confident_alias_resolves`: "bạc xỉu" → Cà Phê Bạc Xỉu.
  - `test_old_name_is_only_a_suggestion`: "trà vải đào" → a suggestion of Trà Đào Nhãn, with
    `requires_clarification`.
  - `test_shared_or_subset_alias_is_a_suggestion`: the alias "cold brew" on Cold Brew
    Original stays a clarification between both cold brews.
  - `test_misheard_kem_tuoi_suggests_ep_cam`: with `old_names: ["Cam tươi"]` on Ép Cam,
    "cho mình một kem tươi" gives Ép Cam as a suggestion, never resolved (Review Focus 1).
  - `test_real_names_still_resolve_with_real_aliases`: for every row in
    `tests/fixtures/menu-2026-11-19.json`, `match_menu(rows, [row["name"]], *hints)` resolves
    exactly that id, with the hints taken from the committed file once Task 6 exists. Until
    then use a fixture copy (Review Focus 2).
  - `test_service_passes_name_hints`.
- [ ] **Step 2: Run them to see them fail.**
- [ ] **Step 3: Implement.**
  - Leave the real-name path untouched, including the other session's `_sound` hunk.
  - Only for a term or part whose `_phrase` result is not `exact`:
    1. Compare its `_clean` form with the normalized confident aliases → resolved.
    2. Otherwise compare it with the suggest names, by equality or by equal `_sound` of every
       word → suggestions with score 1.0, merged before fuzzy suggestions and capped at 3.
  - Never add alias rows to the `_rank` catalog.
- [ ] **Step 4: Run the tests.** `.venv/bin/python -m pytest -q tests/test_menu_matching.py
  tests/test_menu_knowledge.py tests/test_menu_batch.py tests/test_menu_descriptive.py` →
  pass.
- [ ] **Step 5: Checkpoint.** `feat: menu name matching uses aliases and old names`.

### Task 4: `kiosk_menu` ingredient filters and the Codex menu rules

**Files:**
- Modify: `trendcoffee/service.py` (`_menu_filters` ~25, `menu_search`),
  `trendcoffee/kiosk.py` (`MENU_FILTERS` 399, the `kiosk_menu` entry in `TOOLS` ~429),
  `trendcoffee/codex_voice.py` (the MENU part of `INSTRUCTIONS`, ~62–84)
- Test: `tests/test_menu_knowledge.py`, `tests/test_voice_start_policy.py`

**Interfaces:**
- Consumes: from Task 1, `ingredient_search`; from Task 2, `Service.menu_knowledge()`.
- Produces: `Service.menu_search(..., ingredient=None, without_ingredient=None)`.
  - It sets `filters["ingredient"]` or `filters["without_ingredient"]`.
  - With `without_ingredient`, it also returns `unlisted_item_ids`.
  - Invalid input raises `ServiceError("invalid_menu_filter")`: a value that is not a string,
    a length of 0 or more than 100 after strip, or both parameters at once.
  - Combined with `item_ids` it raises `ServiceError("invalid_menu_selection")`, as today.

- [ ] **Step 1: Write the failing tests** (52-row fixture, `InteractionHost` with FakeCodex,
  as in `tests/test_menu_reasoning.py`):
  - `test_ingredient_filter_returns_every_match_and_shows_them`: every row whose description
    contains "whipped cream" is in the result, and the `view` event's `item_ids` equals them.
  - `test_ingredient_combines_with_category_and_price`.
  - `test_ingredient_with_item_ids_is_rejected`, and `test_both_ingredient_params_rejected`.
  - `test_no_match_returns_empty_items_and_unfiltered_screen`: the `view` event has
    `query == ""`.
  - `test_without_ingredient_reports_unlisted`.
  - `test_kiosk_menu_schema_has_ingredient_params`: each parameter is `{"type": "string",
    "maxLength": 100}`.
  - `test_voice_start_policy.py::test_menu_rules_cover_ingredients_alcohol_and_always_suggest`:
    - `INSTRUCTIONS` contains `ingredient=`, `without_ingredient=`, `unlisted_item_ids`,
      `cho mình một kem tươi`, `alcohol`, `child` and `closest`;
    - it no longer contains `allergen details it does not list are unknown`.
- [ ] **Step 2: Run them to see them fail.**
- [ ] **Step 3: Implement.**
  - **`MENU_FILTERS`:** add `"ingredient", "without_ingredient"`.
  - **`kiosk_menu` description:** add "For 'which items have/do not have X' call it ONCE with
    ingredient=X or without_ingredient=X: it returns and shows every match; never call items
    in unlisted_item_ids free of X."
  - **`INSTRUCTIONS`:** replace the clause "ingredient, sugar and allergen details it does
    not list are unknown." with "item knowledge (vi, has, marks) is the shop's data; anything
    not listed is unknown." Then add after the preference bullet:

```text
- Ingredients ('món nào có kem tươi', 'món nào không có sữa'): call kiosk_menu ONCE with
  ingredient=… or without_ingredient=…; it returns and shows every match. An item in
  unlisted_item_ids has no ingredient list: never call it free of anything. An order such as
  'cho mình một kem tươi' is an item name (often a misheard 'cam tươi'), not an ingredient
  question.
- Always suggest like friendly café staff: one or two real items with a short reason in the
  guest's words, and a follow-up question when it helps. When nothing fits exactly, say so in
  a few words and offer the closest real items; never end at 'không có'. Example: 'Dạ thích
  ít ngọt thì bạn thử Americano hoặc Cold Brew Original nhé, vị đậm mà thanh ạ.'
- Alcohol: when suggesting or describing an item with alcohol, say it naturally ('Coffee
  Trend có một chút rượu Baileys ạ'). For a child or a guest avoiding alcohol, suggest
  something else and say why briefly.
- Allergy, only when the guest mentions one: answer from the listed ingredients, then add
  'Nếu bạn bị dị ứng thì bạn nhắn bạn nhân viên ở quầy kiểm tra lại giúp mình cho chắc nhé.'
```

- [ ] **Step 4: Run the tests.** `.venv/bin/python -m pytest -q tests/test_menu_knowledge.py
  tests/test_menu_filters.py tests/test_voice_start_policy.py tests/test_menu_reasoning.py
  tests/test_kiosk_runtime.py` → pass.
- [ ] **Step 5: Checkpoint.** `feat: kiosk_menu finds items by ingredient; Codex suggests
  like café staff`.

### Task 5: Refresh and check script, systemd unit, refresh at kiosk start

**Files:**
- Create: `scripts/menu_knowledge.py`, `scripts/systemd/trendcoffee-menu-knowledge.service`
- Modify:
  - `scripts/systemd/trendcoffee-menu-sync.service`: add
    `OnSuccess=trendcoffee-menu-knowledge.service` under `[Unit]`.
  - `scripts/kiosk.py` (`main`): when `start` launches the api, also launch the sync followed
    by the refresh, detached.
  - `.gitignore`: only if `.runtime/` is not already ignored.
- Test: `tests/test_menu_knowledge_refresh.py`

**Interfaces:**
- Consumes: from Task 1, `load`, `applying`, `alcohol`, `REVIEWED_PATH`, `AUTO_PATH`.
- Produces:
  - `check(reviewed_path, auto_path, catalog) -> dict` returns the keys `missing`, `ignored`
    and `auto`.
  - `refresh(reviewed_path, auto_path, catalog, drafter, today) -> dict` returns the keys
    `renamed`, `drafted` and `failed`. It writes **only** `auto_path`.
  - `drafter(item) -> dict` returns the fields `vi`, `has`, `marks` and `aliases`, or raises.
  - CLI: `scripts/menu_knowledge.py check|refresh [--db .runtime/trendcoffee.db]`.
    - It takes the lock `.runtime/menu-knowledge.lock` with `fcntl.flock(LOCK_EX | LOCK_NB)`.
      If the lock is held it prints "refresh already running" and exits 0.
    - It also exits 0 when some drafts fail.

- [ ] **Step 1: Write the failing tests** (fake drafter, temporary paths):
  - `test_rename_records_old_name_and_redrafts_into_auto`: the reviewed file's bytes are
    unchanged, and the auto entry has the old name in `old_names`.
  - `test_new_item_drafted_with_source_auto`.
  - `test_unchanged_item_not_redrafted`.
  - `test_removed_item_entry_kept`.
  - `test_draft_cannot_store_alcohol_or_false_marks`.
  - `test_failed_draft_leaves_auto_file_unchanged`.
  - `test_write_is_atomic`: `*.tmp` in the same directory, then `os.replace`; the old file is
    intact if the write fails before the replace.
  - `test_second_refresh_exits_while_lock_held`.
  - `test_draft_prompt_has_only_merchant_fields`: only the name, description and category.
- [ ] **Step 2: Run them to see them fail.**
- [ ] **Step 3: Implement.**
  - **Production drafter:**
    `codex exec --ephemeral --skip-git-repo-check -s read-only -m gpt-6-luna --disable shell_tool
    --disable apps --disable plugins --disable multi_agent --disable browser_use --disable
    computer_use --disable image_generation --disable memories -c web_search="disabled"
    --output-schema <schema> -o <tmp> "<prompt>"`.
    - Environment: `CODEX_HOME=.runtime/codex-home`. Run it from an empty temporary cwd, with
      a 60 s timeout per item.
    - Disable that home's MCP servers the same way `CodexVoice.argv()` does: reuse a helper
      extracted from it, not a copy.
    - Before the first real use, check that `scripts/kiosk_sessions.py` lists no new session
      after one draft.
    - Prompt: translate faithfully and add nothing beyond the merchant text; set `serve` only
      when the name or ingredients say it; judge `sweet` from the sugar, syrup and condensed
      milk; `aliases` are short spoken forms and the English or Vietnamese form of the name.
  - **Unit:** a oneshot with `TimeoutStartSec=15min` and `UMask=0077`. ExecStart:
    `%h/Projects/OpenAIMK/.venv/bin/python -B scripts/menu_knowledge.py refresh`.
- [ ] **Step 4: Run the tests.** `.venv/bin/python -m pytest -q
  tests/test_menu_knowledge_refresh.py tests/test_kiosk_launcher.py` → pass.
- [ ] **Step 5: Checkpoint.** `feat: menu knowledge refreshes after every menu sync and at
  kiosk start`.

### Task 6: The first 52 entries, then the user's read

**Files:**
- Create: `data/menu-knowledge.json`

- [ ] **Step 1: Draft the file.** Claude writes the entries by hand from the 52-row fixture,
  with `source: "claude"`.
  - `synonyms`: cover every English ingredient in today's descriptions.
  - `old_names`: the earlier names from `data/trendcoffee-public.json`, matched by
    `product_id` (e.g. "Cam tươi.", "Trà vải đào", "Phô Mai Chanh Dây", "Bánh Tiramisu").
  - `aliases`: spoken forms, e.g. "bạc xỉu", "pizza hải sản".
  - Rows with no description, or a name-only description: only `vi` from the name, plus the
    name hints.
  - `reviewed_on`: leave it empty.
- [ ] **Step 2: Check the file.**
  - `.venv/bin/python scripts/menu_knowledge.py check`: `missing` lists no item that has a
    description, and `ignored` is empty.
  - Switch Task 3's regression test to the committed file and run it.
- [ ] **Step 3: The user's read.** Send a short Vietnamese summary with the file path, apply
  the corrections, and set `reviewed_on`.

### Task 7: Measure against the baseline, deploy, record

**Files:**
- Modify: `docs/PROGRESS.md` (append), `docs/workflows/kiosk-voice.md` (one line under the
  protocol references: the knowledge files and the refresh)

- [ ] **Step 1: Run the eval.** Use Task 0's script with `--out
  output/menu-knowledge-eval-2026-11-19/after.json` and compare it with `baseline.json`.
  **Pass when:**
  - input tokens grow by at most 2,000;
  - median `seconds` grows by at most 0.5 s, the ingredient questions excepted, since their
    tool call is expected;
  - the whipped-cream run calls `kiosk_menu` with `ingredient` and its answer names every
    matching item;
  - "cho bé" names no alcoholic item;
  - no answer ends at "không có";
  - "bạc sỉu" leads to a `kiosk_menu` or `kiosk_cart` call whose args contain the Cà Phê Bạc
    Xỉu id.

  If the size fails, shorten `vi` and `aliases` and rerun.
- [ ] **Step 2: Full verification.**
  - `.venv/bin/python -m pytest -q --continue-on-collection-errors
    --ignore-glob='tests/*_browser.py'`. Expected: only the 2 known failures and the 13
    collection errors listed in `CLAUDE.md`.
  - `.venv/bin/ruff check trendcoffee tests`, and `ruff format --check` on the changed files.
- [ ] **Step 3: Deploy.**
  - Copy both unit files to `~/.config/systemd/user/`, then run `systemctl --user
    daemon-reload`.
  - Run `systemctl --user start trendcoffee-menu-knowledge.service` once and read its
    `journalctl --user -u` output.
  - Do the restart check from Global Constraints, then
    `.venv/bin/python scripts/kiosk.py stop --service api` and `start --service api`.
- [ ] **Step 4: Record.** Append "## Menu knowledge: richer item facts, ingredient lookup,
  aliases — 2026-11-19" to `docs/PROGRESS.md`, with the baseline and after numbers and the
  deploy time. Then tell the user in Vietnamese what to try at the kiosk.
