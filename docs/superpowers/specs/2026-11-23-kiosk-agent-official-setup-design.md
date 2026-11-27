# Kiosk Codex agent on official mechanisms: AGENTS.md, a misheard-words memory, kiosk tools over MCP

Date: 2026-11-23. Status: for the user's approval. Approach B (chosen by the user). A builder
check read it; its six questions are answered below as "my call" (decided by the assistant from
the user's stated intent; the user may overrule any of them).

## Intent

The user's rule: "Dùng pattern Codex/OpenAI thì làm, còn chế cháo thì bỏ." The kiosk's Codex agent
should be set up the way Codex itself is meant to be set up: its own `AGENTS.md`, tools through
MCP, nothing for coding (no shell, files, other tasks). It should be smarter in one specific way:
**remember the menu words the voice often mishears** (e.g. "yogurt đá say" for "yogurt đá xay"),
and **never remember anything about a guest**. Latency must not get worse.

## Goals

1. Service rules reach Codex through a kiosk-only `AGENTS.md` in the kiosk's `CODEX_HOME`, with no
   coding instructions anywhere in its context.
2. A reviewed, growing list of misheard menu words, learned from past sessions, reaches Codex's
   name matching (so "yogurt đá say" resolves to the right item without a question). It does NOT
   go into the voice's list of names (my call: that list biases hearing toward the words it holds,
   2026-11-14 A/B, so a wrong form there could make the voice mishear more; the voice already
   gets the correct names).
3. The kiosk tools reach Codex through an MCP server that only serves the kiosk, replacing the
   experimental `dynamicTools`, with today's checks kept.

## Non-goals

- Codex's own memories feature (`features.memories`): it learns from whole chats, cannot be limited
  to menu words, and keeps all chats in one store per `CODEX_HOME` (docs, read 2026-11-23). Stays off.
- Lower latency. None of the three parts makes turns faster; Codex Fast mode
  (`service_tier = "fast"`) is a separate A/B.
- Changing the realtime voice protocol (`thread/realtime/*`, `initialItems`), which has no
  documented alternative.

## Anti-goals (a failure even if it works)

- Any guest's words, name, order or session details stored in any memory, alias file or proposal.
- Codex able to run shell, read files, browse, or reach another guest's cart or order.
- A tool call acting on a guest who has left, or on the next guest (today: generation and
  connection checks in `kiosk.py` `tool`).
- A second invoice worker or second process writing orders (the 2026-11-04 incident: Codex
  started several `trendcoffee mcp` processes, each running `invoice_worker`).
- Slower turns: more than +20 ms p50 per tool call, or a prompt per turn more than 500 characters
  larger than today's (my call: moving the rules into `AGENTS.md` adds its wrapper; the budget lets
  that through but not a growing list or duplicated rules).

## Constraints and findings (2026-11-23)

- **AGENTS.md loading (probe, scratch `CODEX_HOME`):** an `AGENTS.md` in `CODEX_HOME` is loaded even
  with `project_doc_max_bytes = 0`; the repo's coding `AGENTS.md` is not. It arrives as a **user**
  message ("# AGENTS.md instructions … <INSTRUCTIONS>…</INSTRUCTIONS>" plus environment context),
  not as a developer message like today's `developerInstructions`. Codex answered the probe rule
  correctly. Rules carried as user text may carry less weight than developer text: this must be
  measured, not assumed.
- **Prompt today (live rollout 13:48):** developer messages are `BASE_INSTRUCTIONS` (223 chars),
  `INSTRUCTIONS` + menu snapshot (22,606), and a `<multi_agent_role>` block (2,400) plus
  `<multi_agent_mode>` (271) that Codex adds although `--disable multi_agent` is set.
- **Menu snapshot changes hourly** (sync), so it cannot live in a file read once per process; it
  stays in `developerInstructions` per thread (a stable schema field).
- **Aliases already exist:** `menu_knowledge` reads a reviewed file (`REVIEWED_PATH`) and a draft file
  (`AUTO_PATH`); only reviewed `aliases` and `old_names` reach the voice (`spoken_names` →
  `voice_context` → `initialItems`). Adding is manual today.
- **Rollouts hold what the voice heard:** each delegation is a user message
  `<realtime_delegation><input>…heard words…</input><transcript_delta>…</transcript_delta>`; Codex's
  `kiosk_menu` calls and their results (`matches`, `resolved_item_ids`, `requires_clarification`)
  and the following `kiosk_checkout` lines are in the same rollout.
- **MCP config is per `CODEX_HOME`/process** (`config.toml`); no per-thread MCP setting was found in
  the docs. Streamable HTTP servers take `url`, `bearer_token_env_var`, `enabled_tools`,
  `tool_timeout_sec`, and an approval mode (`default_tools_approval_mode`; read from a model
  summary of the docs, to verify). The MCP SDK in the venv (2.3.0, `mcp.server.MCPServer`) has
  `streamable_http_app`, so the server can run inside the API process.
- Today's tool path (`kiosk.py` `tool`): host lock, `_check(generation)`, stale-connection check,
  `callId` de-duplication, schema validation, payment-read counting, `guard.tool`, paid detection
  (`paid_verified`, `paid_reported`), screen state. All of it must survive the move.

## Approaches considered

- **A. Codex mechanisms literally:** kiosk `AGENTS.md`, `features.memories = true`, tools over MCP.
  Rejected: memories store guest talk; `memories.disable_on_external_context` would also keep MCP
  chats out of memory generation, so it may learn nothing.
- **B. Official mechanisms, the "memory" kept by the kiosk (chosen):** kiosk `AGENTS.md`; a
  reviewed misheard-words list mined from rollouts; tools over an in-process MCP server.
- **C. Only the misheard-words memory:** keep `developerInstructions` and `dynamicTools`. Least risk,
  but tools stay on an experimental method.

## Design

Three parts, built and deployed in this order, each on its own; each can stop at its gate.

### Part 1: the kiosk's AGENTS.md

- The service rules (today's `INSTRUCTIONS` in `codex_voice.py`) move to a versioned file in the
  repo (proposal: `trendcoffee/kiosk_agents.md`). At app-server start, `CodexVoice` writes it to
  `.runtime/codex-home/AGENTS.md` (atomic write, only when the content differs), so the kiosk home
  is never hand-edited.
- `developerInstructions` keeps the menu snapshot (and anything per-thread). `BASE_INSTRUCTIONS`
  stays as `baseInstructions`.
- `project_doc_max_bytes = 0` stays (no repo coding `AGENTS.md`).
- The kiosk home is also used by `scripts/menu_knowledge.py` (`codex exec` drafter). The drafter must
  not get the guest-service rules (my call): it moves to its own home
  (`.runtime/codex-home-drafter`, same `auth.json` link, same restrictions). Eval scripts that
  replay the kiosk (`menu_knowledge_eval.py`, `asr_context_eval.py`, the 2026-11-23 evals) keep the
  kiosk home, since they should see what a guest's thread sees.
- **Gate:** the move changes the rules' role from developer to user. Before deploying, run the
  existing behaviour evals with both placements (at least `scripts/menu_knowledge_eval.py` and a
  QR/payment check; the builder picks the set), at least 3 repeats each, and compare. Decision
  rule (my call): AGENTS.md is adopted only if its total passes are at least the developer
  placement's and no single rule loses more than one pass across the repeats; otherwise keep the
  rules in `developerInstructions`, and `AGENTS.md` holds only shop knowledge (Part 2's list, if
  the prompt budget allows). Report the numbers to the user either way.
- Also measure whether an official switch removes the 2,700-char multi-agent block (candidates:
  `thread/start` `multiAgentMode`, a config key); adopt it only if documented or schema-stable,
  else leave it and note it.

### Part 2: the misheard-words memory

- A script (proposal: `scripts/misheard_names.py`) reads kiosk rollouts (guest threads only; eval
  and staff-test threads, e.g. unnamed ones, are skipped) and proposes misheard forms. Evidence
  that counts (my call): (i) the heard `<input>` led to a `kiosk_checkout` line or a `kiosk_menu`
  shown item whose name differs from the heard words in one or two words (Codex silently fixed
  it: the main source, since `INSTRUCTIONS` makes Codex use IDs directly); (ii) a clarification
  the guest answered by ordering one of the suggested items. A confident `kiosk_menu` match alone
  does not count (the matcher already handles it). In code mode tool calls are `custom_tool_call`
  `exec` entries with JavaScript input and text output ("Script completed … Output: {json}"): the
  parser reads that format, and Part 3's MCP format if Part 3 ships.
- It writes **only** proposals to `.runtime/misheard-proposals.json`: the phrase (at most 6 words),
  the item's product id and name, a count, first/last date. Never the guest's sentence, session
  ids, times of day or any other words. Proposals below 2 occurrences are kept but marked weak.
- Storage (my call): NOT the per-product `aliases` (they feed the voice via `spoken_names`, an
  alias owned by two items is only a suggestion in `name_hints`, and `_entry` drops an entry with
  more than 10 aliases). Two kinds, in the reviewed knowledge file:
  - word-level mishearings shared by several items ("say" heard for "xay"): a new `misheard`
    list of [heard word, real word] pairs, read only by the name matching (`menu_matching` /
    `name_hints`), like the existing `synonyms` groups but one-directional;
  - item-level misheard phrases ("dâu đá say" for one item): a new per-product `misheard` field,
    read only by name matching, never by `spoken_names`, with its own cap.
- Review: the user accepts or rejects each proposal (`--list`, `--accept N`, `--reject N`); an
  accepted form is written to the reviewed knowledge file with the same atomic write as
  `scripts/menu_knowledge.py`. Rejections are remembered so they are not proposed again.
- From there Codex gets it through `kiosk_menu` matching. It goes into `AGENTS.md` only if Part 1's
  numbers and the prompt budget allow; matching is the primary path.
- Runs on demand; the builder may add it to the existing knowledge refresh.

### Part 3: kiosk tools over MCP

- **Spike first (throwaway, scratch `CODEX_HOME`, no deploy):** a small streamable-HTTP MCP server
  with one read tool, registered in a scratch home's `config.toml`, used from a kiosk-like thread
  (`approvalPolicy: never`, code mode on). Answer: (a) does any call wait for approval; (b) how
  code mode names MCP tools (`tools.<name>`?) and whether `INSTRUCTIONS`' tool names must change;
  (c) whether the MCP request carries the Codex thread or turn id (in `_meta` or headers);
  (d) per-call time vs a `dynamicTools` call; (e) what happens to calls when the MCP server is down
  or restarts; (f) whether a call carries a stable id across Codex retries (in `_meta`), which
  today's `callId` de-duplication needs. Report results to the user.
- **Gate:** continue only if (a) no approval waits, (c) a call can be tied safely to the current
  guest, (d) at most +20 ms p50, and (f) a retried call can be recognised (a stable id, or a
  replacement key the builder shows is safe for `kiosk_checkout`; the service's persisted
  creation claims are a second line, not the only one). Otherwise keep `dynamicTools` and say why.
- **Build (if the gate passes):** the API mounts an MCP endpoint on loopback (proposal:
  `http://127.0.0.1:8080/mcp/kiosk`) serving the 9 kiosk tools with today's names, descriptions and
  input schemas (`kiosk.py` `TOOLS`). Each call goes through the same code as today's `tool` (lock,
  generation and connection checks, `callId` cache, guards, screen state), routed to the active
  `KioskHost`; with no active guest, or a call from a thread that is not the current guest's, it
  returns an error. A random bearer token, generated per API start and passed to the app-server's
  environment (`bearer_token_env_var`), keeps other local processes out.
- The MCP endpoint is its own server object, not `mcp_server.py`'s (whose lifespan starts
  `invoice_worker`).
- The kiosk home's `config.toml` gets `[mcp_servers.kiosk]` (url, token variable, `enabled_tools` =
  the 9 tools, approval mode as the spike shows, `tool_timeout_sec` as today's slowest call needs:
  merchant checkout 3.5-4.1 s); `restrictions()` keeps disabling every other server there.
  No invoice worker or other background job runs in this endpoint.
- `thread/start` stops sending `dynamicTools`; a setting (proposal `TREND_KIOSK_TOOLS=mcp|dynamic`,
  default `mcp` once live) keeps the old path for rollback during the transition, then is removed.
- The project's `.codex/config.toml` (the coding-session `trendcoffee mcp` server) is unchanged; the
  kiosk home does not trust the project, so it never loads it.

## Verification

- Tests first for each part (repo TDD rule); root suite, ruff; the evals named at each gate.
- Part 1 and 3: the live checks after deploy (no ERROR after `Uvicorn running`, first sessions in
  `scripts/kiosk_sessions.py show N`), as for every voice change.
- Part 2: the proposal file is checked by a test for leaks (no word outside the phrase).

## Left to the builder

- File names and module layout; the exact eval set at the Part 1 gate; CLI shape for review; whether
  Part 2 runs inside the knowledge refresh; the MCP endpoint path; how the thread id is matched if
  the spike shows it is available in more than one place.
