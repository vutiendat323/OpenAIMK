# Onboarding Guide: Trend Coffee

## Overview

Vietnamese café kiosk for touch and voice ordering, sourced menu answers, merchant
payment QR, order progress and invoice printing. HTTP, MCP and native voice share
one Python business service and SQLite database.

Refreshed 2026-11-12 from local manifests, CodeGraph source and recent progress; map,
request lifecycle and status updated 2026-11-27 (PROGRESS through 2026-11-27).
Root `AGENTS.md`'s empty-scaffold description is historical: application source,
Git history and `.codegraph/` now exist. Start with [CLAUDE.md](../CLAUDE.md) and
latest [PROGRESS.md](PROGRESS.md) entries; dated availability is not live status.

## Tech stack

| Layer | Declared technology / constraint |
|---|---|
| Backend | Python ≥3.12, FastAPI ≥0.115,<1, Pydantic, uvicorn |
| Persistence | SQLite WAL + FTS5, direct SQL; no ORM or separate migration framework |
| Frontend | React ^19.2.8, TypeScript ~6.0.2, Vite ^8.3.0, Tailwind ^4.3.3, Radix |
| Voice / perception | Codex native voice, aiortc, local Audio and Visual workers |
| Characters | Whole-face Ditto avatar; separate browser Three.js Pet |
| Tooling | uv/Hatchling, pytest/Ruff; npm, Vitest, Oxlint, Prettier, Playwright |

Frontend/backend application with local perception/avatar workers. `Audio/`,
`Visual/` and `Metric3D/` have separate dependency/configuration surfaces.
No root CI workflow or coverage threshold was found; merge policy is undetermined.

## Architecture

```mermaid
flowchart LR
  UI[React kiosk] --> API[FastAPI REST]
  UI <-->|WebSocket| Host[InteractionHost]
  MCP[MCP stdio] --> Service
  API --> Service
  Host --> Service[Service]
  Service --> Store[Store / SQLite]
  Service --> Merchant[Merchant checkout / payment]
  Service --> Invoice[Invoice worker / CUPS]
  UI --> AV[Audio / Visual gate]
  AV --> Host
  Host <--> Native[Codex native voice]
  UI --> Character[Ditto avatar or browser Pet]
```

## Directory map and entry points

| Location | Responsibility / where to start |
|---|---|
| `trendcoffee/cli.py`, `__main__.py` | Command entry: serve, MCP, import, sync, benchmark |
| `trendcoffee/api.py`, `mcp_server.py` | HTTP validation/auth, kiosk socket, MCP tools |
| `trendcoffee/service.py`, `store.py` | Freshness, pricing, guest ownership, idempotency, SQL schema |
| `trendcoffee/kiosk.py`, `codex_voice.py`, `native_peer.py` | Shared cart/guest lifecycle and native voice; `codex_voice.py` `_voice_start` / `VOICE_CONTEXT` set how the voice starts, `kiosk.py` `watch_open_turn` hands a stuck guest turn to Codex |
| `trendcoffee/session_notices.py`, `claim_guard.py` | Kiosk-written Codex turns and notes (idle, time limit, open guest turn) and checks on what Trend says |
| `trendcoffee/voice_gate.py`, `gate_session.py`, `av_transport.py` | Packet decisions, voiceprint/TSE driver, worker IPC |
| `trendcoffee/kiosk_agents.md` | Codex service rules (thread/start `developerInstructions`); < 1700 words, checked by `tests/test_voice_checkout.py` |
| `trendcoffee/merchant.py`, `invoices.py`, `printer.py` | Merchant orders and payment (staff sign-in `StaffLogin`, member lookup, points, VietQR/Xu), official invoices and CUPS |
| `trendcoffee/face_id.py` | Cross-visit Face-ID; paused, off unless `TREND_FACE_ID=1` |
| `frontend/src/App.tsx`, `state.ts`, `api.ts`, `useKioskVoice.ts` | Touch UI, reducer, HTTP client, voice/media lifecycle |
| `trendcoffee/avatar.py`, `scripts/ditto_server.py`, `scripts/ditto_realtime.py` | Avatar proxy, video service and GPU generation |
| `frontend/public/`, `trendcoffee/static/` | Source public assets; built kiosk and staff console |
| `Audio/`, `Visual/`, `Metric3D/` | Audio/speaker domain, camera/ASD/lip sync, depth integration; `Audio/` and `Visual/` have their own `CLAUDE.md`, venv and tests (`Visual/` is also its own Git repo) |
| `tools/kiosk-monitor/` | Rust read-only monitor behind `scripts/kiosk_sessions.py tui` (build: `cargo build --release --manifest-path tools/kiosk-monitor/Cargo.toml`; Python fallback otherwise) |
| `tests/`, `scripts/`, `data/`, `docs/` | Backend/browser checks, launcher, public knowledge, workflows/evidence |
| `.runtime/`, `output/` | Local database/settings/process records; generated probes/evidence |

## Request lifecycle

Touch ordering calls `api.checkout` → `POST /api/checkout`. Pydantic validates the
body; bearer guest authentication precedes `Service.checkout`, which quotes and
submits in one action. The service owns freshness, fulfillment, prices and notes;
a stable `checkout_id` protects retries. `Store` persists state; merchant mode also
creates/verifies the external order and supplies payment data. `ServiceError(code,
status)` becomes a JSON error, translated by the frontend. QR display does not mean paid.

Voice tools and controlled touch commands share `InteractionHost`'s cart/service. A Codex
tool call enters the `tool` closure in `InteractionHost._open_voice` (`kiosk.py`):
it checks the guest generation and voice connection, returns a repeated `callId`'s cached
result, validates the arguments against `TOOLS` (JSON Schema), then `_tool` dispatches by
name to `Service`. `Service.checkout` is `quote` + `submit`; in merchant mode `submit` sends
the order to `MerchantClient.create` (staff route with the member as owner when signed in,
otherwise the public route) and `initiate` makes the VietQR or Xu QR (Xu needs the staff
sign-in, else `xu_unavailable`).
Microphone audio passes the selected ownership gate before reaching native voice;
guest generations reject retired events. Pet speech uses WebRTC with PCM fallback;
Ditto also sends audio through `/api/avatar` for video generation.

The native voice starts with Codex's own realtime prompt plus the short `VOICE_CONTEXT` (one
developer `initialItems` entry, no startup context), and the voice hands every guest request to
Codex, which owns the menu, cart and tools. A `prompt` parameter replaces Codex's own prompt and,
live, handed 0 of 7 turns over (2026-11-12). The V3 voice has no turn-detection setting and no
event to end a turn, so a guest turn it leaves open for 4 s is handed to Codex by the kiosk
(`watch_open_turn`, words from the transcript deltas). The kiosk layers still around Codex
(promise takeover, open-turn hand-over, the unverified-"paid" stop) are listed in `CLAUDE.md`;
the stop of a result with no kiosk tool behind it was removed on 2026-11-23.

## Conventions and boundaries

- Python: snake_case, constructor injection, async transports, Ruff at 100 columns.
  React: PascalCase components, camelCase hooks/utilities, reducers/hooks for state;
  Prettier uses single quotes, no semicolons, 100 columns.
- Tests: `tests/test_*.py` and frontend `*.test.ts` / `*.test.tsx`; temporary databases
  and merchant/native substitutes. Preserve guest-generation cleanup.
- Git: `feat:`, `fix:`, `chore:` subjects; `feat/`, `fix/`, `perf/` branches.
  Existing worktrees and uncommitted changes require care in the shared workspace.
- Before kiosk behavior changes, read [project rules](workflows/kiosk-project-rules.md).
  These preserve ordering/QR speech, voice, avatar and gate decisions. Use
  [merchant checkout](workflows/merchant-checkout.md) for current ordering semantics.
- Keep credentials, guest capabilities and runtime values private. `.env.example`
  is not auto-loaded. Use fixtures for order/payment/printer checks.

## Common tasks

Backend commands run at the root; frontend commands run inside `frontend/`.
Setup: `uv sync --locked`; frontend: `npm ci` (Node ≥22.12).
For a separate local database with merchant and voice workers disabled:

```bash
TREND_MERCHANT_ENABLED=0 TREND_CODEX_VOICE=0 uv run trendcoffee serve --db .runtime/dev.db --port 18080
```

Vite proxies to backend port 8080: use `uv run trendcoffee serve` there only when
free. Merchant mode requires `TREND_MERCHANT_ENABLED=1`; the kiosk launcher enables
it by default. An empty database imports the public bundle; check menu freshness
before exercising checkout.

| Task | Command / location |
|---|---|
| Frontend / MCP development | `npm run dev` / root: `uv run trendcoffee mcp` |
| Focused backend regression | `.venv/bin/python -m pytest tests/test_service.py -q` |
| Full backend suite | `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'` (expected errors and failures: `CLAUDE.md`) |
| Backend lint / format | `.venv/bin/ruff check trendcoffee tests`; `.venv/bin/ruff format --check trendcoffee tests` |
| Frontend checks | `npm test`; `npm run typecheck`; `npm run lint`; `npm run format:check` |
| Frontend / Python build | `npm run build` / root: `uv build` |
| Voice start / stuck-turn tests | `.venv/bin/python -m pytest -q tests/test_voice_start_policy.py tests/test_open_turn.py tests/test_av_transport.py` |
| Compare voice start configs (real Codex, synthetic speech, fixture tools, ~1 min per session) | `.venv/bin/python -I output/voice-config-ab-2026-11-12/ab_voice.py A,B,E <folder name>`; results go to that folder beside the script; `A` is the production `CodexVoice`, `B` the Codex CLI default, `E` the café text as an initial item; `C1` no longer runs (its long prompt left the code) |
| Inspect owned services | `.venv/bin/python scripts/kiosk.py status` |
| Read kiosk conversations (guest words, Trend, Codex, tools; the kiosk's own Codex home, archived threads) | `.venv/bin/python scripts/kiosk_sessions.py` lists; `show 1` / `show 09:36` opens one (`--chat`: only guest and Trend); `tui` is a live monitor (`scripts/kiosk_monitor.py`: sessions, API log, voice gate, today's orders); or `CODEX_HOME=$PWD/.runtime/codex-home codex resume` |
| Change schema | `Store.__init__` in `trendcoffee/store.py` |

Frontend build writes `trendcoffee/static/`; prebuild removes old `kiosk-assets`.
Build UI changes before viewing them and consider active clients. Worker/device
setup is separate from root sync; see [voice workflow](workflows/kiosk-voice.md) and
[kiosk manager](workflows/kiosk-manager.md) for operations.

## Evidence and unknowns

Status as of 2026-11-27 from `docs/PROGRESS.md` (live state: `scripts/kiosk.py status`).
Voice gate: SyncNet for enrolment only, MossFormer2 separates real overlap (2026-11-16); a scored
guest barge-in over Trend is kept (11-19); Light-ASD runs on TensorRT (11-21); missing ASD with a
visible face was unexplained as of 11-16. Other changes (selection; PROGRESS has all): home-made layers
around Codex were trimmed (11-21, 11-23); Codex runs from the `kiosk_agents.md` rules file with
its unused features off (11-23); a bare item name orders it, and a short answer after a promise
goes to Codex (11-24); Face-ID was built and then paused (11-25); the kiosk signs in to the
merchant as its staff account and has members, points and Xu payment (11-26, not committed); a
question how to pay never picks the method (11-27, live replay still open). Expected test
results and known failures: `CLAUDE.md` (Style and verification); browser tests
(`tests/*_browser.py`) run separately. Physical latency and avatar visual acceptance require
their specific evaluations: [voice](evals/consistent-kiosk-voice.md),
[latency](evals/voice-connection-latency.md), and latest progress.

Voice, 2026-11-12, from `docs/PROGRESS.md` and `output/voice-config-ab-2026-11-12/`: synthetic
A/B of the voice start configuration (12 sessions, 3 more for the current one) and one live test
with the current one (3 guests, 9 turns, 8 handed to Codex, 3 orders placed). Not yet seen live: the stuck
guest-turn watchdog (no turn stuck in the test). Still noisy: the "reply audio arrived while the
speaker was stopped" log fires on most turns and is not shown to be a real loss. Not handled: a
guest who changes their mind while Codex is working gets no hand-over of that sentence.
Runtime availability was probed during this refresh only for the API restart and the voices
endpoint; check `scripts/kiosk.py status` for current state.
