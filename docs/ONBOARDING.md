# Onboarding Guide: Trend Coffee

## Overview

Vietnamese café kiosk for touch and voice ordering, sourced menu answers, merchant
payment QR, order progress and invoice printing. HTTP, MCP and native voice share
one Python business service and SQLite database.

Refreshed 2026-11-12 from local manifests, CodeGraph source and recent progress.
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
| `trendcoffee/kiosk.py`, `codex_voice.py`, `native_peer.py` | Shared cart/guest lifecycle and native voice |
| `trendcoffee/voice_gate.py`, `gate_session.py`, `av_transport.py` | Packet decisions, voiceprint/TSE driver, worker IPC |
| `trendcoffee/merchant.py`, `invoices.py`, `printer.py` | Merchant verification, official invoices and CUPS |
| `frontend/src/App.tsx`, `state.ts`, `api.ts`, `useKioskVoice.ts` | Touch UI, reducer, HTTP client, voice/media lifecycle |
| `trendcoffee/avatar.py`, `scripts/ditto_server.py`, `scripts/ditto_realtime.py` | Avatar proxy, video service and GPU generation |
| `frontend/public/`, `trendcoffee/static/` | Source public assets; built kiosk and staff console |
| `Audio/`, `Visual/`, `Metric3D/` | Audio/speaker domain, camera/ASD/lip sync, depth integration |
| `tests/`, `scripts/`, `data/`, `docs/` | Backend/browser checks, launcher, public knowledge, workflows/evidence |
| `.runtime/`, `output/` | Local database/settings/process records; generated probes/evidence |

## Request lifecycle

Touch ordering calls `api.checkout` → `POST /api/checkout`. Pydantic validates the
body; bearer guest authentication precedes `Service.checkout`, which quotes and
submits in one action. The service owns freshness, fulfillment, prices and notes;
a stable `checkout_id` protects retries. `Store` persists state; merchant mode also
creates/verifies the external order and supplies payment data. `ServiceError(code,
status)` becomes a JSON error, translated by the frontend. QR display does not mean paid.

Voice tools and controlled touch commands share `InteractionHost`'s cart/service.
Microphone audio passes the selected ownership gate before reaching native voice;
guest generations reject retired events. Pet speech uses WebRTC with PCM fallback;
Ditto also sends audio through `/api/avatar` for video generation.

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
| Full backend suite | `.venv/bin/python -m pytest -q` (environment caveat below) |
| Backend lint / format | `.venv/bin/ruff check trendcoffee tests`; `.venv/bin/ruff format --check trendcoffee tests` |
| Frontend checks | `npm test`; `npm run typecheck`; `npm run lint`; `npm run format:check` |
| Frontend / Python build | `npm run build` / root: `uv build` |
| Inspect owned services | `.venv/bin/python scripts/kiosk.py status` |
| Change schema | `Store.__init__` in `trendcoffee/store.py` |

Frontend build writes `trendcoffee/static/`; prebuild removes old `kiosk-assets`.
Build UI changes before viewing them and consider active clients. Worker/device
setup is separate from root sync; see [voice workflow](workflows/kiosk-voice.md) and
[kiosk manager](workflows/kiosk-manager.md) for operations.

## Evidence and unknowns

Latest 2026-11-11 progress records SyncNet actively vetoing ASD-only audio below 3.0;
it is no longer shadow-only. Short phrases without a sync score still pass on ASD;
missing ASD with a visible face remains unexplained. That progress also records
13 root-suite collection errors from missing ML dependencies; root sync does not
provision all worker environments. These are historical results, not tests run
for this refresh. Physical latency and avatar visual acceptance require their
specific evaluations: [voice](evals/consistent-kiosk-voice.md),
[latency](evals/voice-connection-latency.md), and latest progress.
Runtime availability was not probed during onboarding.
