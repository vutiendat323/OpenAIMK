# Onboarding Guide: Trend Coffee

## Overview

Vietnamese café kiosk for touch and voice ordering, sourced menu answers, merchant
payment QR, order progress and invoice printing. HTTP, MCP and native voice share
one Python business service and SQLite database.

Architecture and entry points checked against the 2026-12-07 working tree. The empty
scaffold described in `AGENTS.md` predates the application. For project instructions,
dated operational evidence and Vietnamese domain terms, see [CLAUDE.md](../CLAUDE.md),
[PROGRESS.md](PROGRESS.md) and [GLOSSARY.md](../GLOSSARY.md).

## First local run

From the repository root, install the locked Python dependencies, run a fixture-backed
service test, then serve the built kiosk UI and API with a separate local database.

```bash
uv sync --locked
.venv/bin/python -m pytest tests/test_service.py -q
TREND_MERCHANT_ENABLED=0 TREND_CODEX_VOICE=0 uv run trendcoffee serve --db .runtime/dev.db --port 18080
```

Open `http://127.0.0.1:18080/` for the packaged UI. For live frontend edits, run the same
API command on port `8080` when it is free, then run `npm ci` and `npm run dev` in
`frontend/` using Node 22.12 or newer. Vite forwards `/api` and WebSockets to `8080`.
The public demo bundle can expire. Use the pytest fixtures for repeatable checkout tests.

## Tech stack

| Layer | Declared technology / constraint |
|---|---|
| Backend | Python ≥3.12, FastAPI ≥0.115,<1, Pydantic, uvicorn |
| Persistence | SQLite WAL + FTS5, direct SQL; no ORM or separate migration framework |
| Frontend | React ^19.2.8, TypeScript ~6.0.2, Vite ^8.3.0, Tailwind ^4.3.3, Radix |
| Voice / perception | Codex native voice, aiortc, local Audio and Visual workers |
| Characters | Whole-face Ditto avatar (`.runtime/trend-avatar.json` `engine: ditto`; LiveTalking wav2lip without it); browser Pet: Wobnimo 0.2 SDF ray marching in WebGL2, character `volt` (`frontend/src/components/pet/volt.ts`) |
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
| `trendcoffee/cli.py`, `__main__.py` | CLI entry point for HTTP, MCP, bundle import, sync and benchmarks |
| `trendcoffee/api.py`, `mcp_server.py` | FastAPI `create_app`, kiosk WebSocket and stdio MCP `create_server` |
| `trendcoffee/service.py`, `store.py` | Catalog freshness, pricing, guest ownership, idempotency and SQLite schema |
| `trendcoffee/kiosk.py`, `codex_voice.py`, `native_peer.py` | Shared cart/guest lifecycle and native voice; `codex_voice.py` `_voice_start` / `VOICE_CONTEXT` set how the voice starts, `kiosk.py` `watch_open_turn` hands a stuck guest turn to Codex |
| `trendcoffee/session_notices.py`, `claim_guard.py` | Kiosk-written Codex turns and notes (idle, time limit, open guest turn) and checks on what Trend says |
| `trendcoffee/voice_gate.py`, `gate_session.py`, `av_transport.py` | Packet decisions, voiceprint/TSE driver, worker IPC; `gate_fade.py` smooths gate edges, `gate_console.py` feeds Visual's operator console and target-audio monitor |
| `trendcoffee/next_say.py`, `kiosk_timing.py`, `invite.py` | Kiosk-decided next sentence (`say` in tool results), staff-tuned session boundaries, far-guest invite without opening a session |
| `trendcoffee/hidden_voucher.py`, `voucher_qr.py`, `semantic.py` | Staff-set hidden voucher (`.runtime/kiosk-voucher.json`), voucher id inside a scanned QR, optional semantic evidence selection |
| `trendcoffee/kiosk_agents.md` | Codex service rules (thread/start `developerInstructions`); < 1700 words, checked by `tests/test_voice_checkout.py` |
| `trendcoffee/merchant.py`, `invoices.py`, `printer.py` | Merchant orders and payment (staff sign-in `StaffLogin`, member lookup, points, vouchers, VietQR/Xu), official invoices and CUPS |
| `frontend/src/components/MemberKeypad.tsx`, `VoucherBlock.tsx`, `QrScanDialog.tsx`; `Visual/application/read_qr.py` | Member keypad, vouchers, camera QR scan dialog; the C920 reads QR (zxing-cpp, 640×480) only while the kiosk asks (`qr_scan`) |
| `trendcoffee/face_id.py` | Cross-visit Face-ID; paused, off unless `TREND_FACE_ID=1` |
| `frontend/src/App.tsx`, `state.ts`, `api.ts`, `useKioskVoice.ts` | Touch UI, reducer, HTTP client, voice/media lifecycle |
| `frontend/src/checkoutSteps.ts` | Checkout state transitions for cart review, payment and completed orders |
| `frontend/src/components/` | `PayMethodStep.tsx` for method selection, `DoneOrders.tsx` for order history, `MemberOffers.tsx` and `MemberGreeting.tsx` for loyalty |
| `trendcoffee/avatar.py`, `scripts/ditto_server.py`, `scripts/ditto_realtime.py` | Avatar proxy, video service and GPU generation |
| `frontend/public/`, `trendcoffee/static/` | Source public assets; built kiosk and staff console |
| `Audio/`, `Visual/`, `Metric3D/` | Audio/speaker domain, camera/ASD/lip sync, depth integration; `Audio/` and `Visual/` have their own `CLAUDE.md`, venv and tests (both are also their own Git repos) |
| `tools/kiosk-monitor/` | Rust read-only monitor behind `scripts/kiosk_sessions.py tui` (build: `cargo build --release --manifest-path tools/kiosk-monitor/Cargo.toml`; Python fallback otherwise) |
| `tests/`, `scripts/`, `data/`, `docs/` | Backend/browser checks, launcher, public knowledge, workflows/evidence |
| `.runtime/`, `output/` | Local database/settings/process records; generated probes/evidence |

## Request lifecycle

Touch checkout without an active voice session starts in `App.tsx` and calls
`api.checkout` → `POST /api/checkout`. Pydantic validates the body and the HTTP
adapter requires a bearer guest token. `Service.checkout` quotes and submits in one
action. It owns freshness, fulfillment, prices and notes. The frontend reuses the
`checkout_id` when retrying the same payload. `Store` persists the result in SQLite.
FastAPI serializes `ServiceError(code, status)` and the frontend translates the code.

With an active voice session, `useKioskVoice.ts` sends the browser's checkout command
over `/api/kiosk` to `InteractionHost`. The checkout view sends a method change separately
and waits for the host's updated total. The guest presses **Đặt đơn** to place the order.
`checkoutSteps.ts` shows completed orders once the merchant confirms payment or when the
order was accepted into the local queue.

Voice tools and controlled touch commands share `InteractionHost`'s cart/service. A Codex
tool call enters the `tool` closure in `InteractionHost._open_voice` (`kiosk.py`):
it checks the guest generation and voice connection, returns a repeated `callId`'s cached
result, validates the arguments against `TOOLS` (JSON Schema), then `_tool` dispatches by
name to `Service`. `Service.checkout` is `quote` + `submit`; a quote with a voucher is first
rechecked with the merchant (`_recheck_voucher`: `voucher_dropped` / `voucher_unverified`, nothing
placed). In merchant mode `submit` sends the order to `MerchantClient.create` (staff route with
the member as owner when signed in, otherwise the public route) and `initiate` makes the VietQR
or Xu QR (Xu needs the staff sign-in, else `xu_unavailable`). A member's Xu order with `xu_scan`
waits for the guest's own Xu QR, read by the camera and paid by `Service.pay_xu_self`.
When the guest mentions membership, Codex calls the `kiosk_scan(open|close)` tool. The host owns
`member_dialog`, shared with the touch `member_scan`; the dialog has no timeout and stays open
until the guest closes it, a member is attached, the order is placed or the guest leaves.
A placed order that waits for payment keeps its owner, points and voucher but no longer blocks
sign-in (2026-12-01): the result carries `applies_from_next_order`, and with drinks in a new cart
the points and voucher go to that cart (`tests/test_member_after_order.py`). The merchant order
description ends "(AI ORDER)" (`merchant.order_description`, 2026-12-02; older orders keep the
id form, which `validate` still accepts).

## Voice lifecycle

Microphone audio passes the selected ownership gate before reaching native voice;
guest generations reject retired events. Pet speech uses WebRTC with PCM fallback;
Ditto also sends audio through `/api/avatar` for video generation. On the kiosk the browser
records `easyeffects_source`, not the mic: Generalplus mic (source volume 70 %) → Easy Effects
preset `Generalplus-Giam-nhac-Nen` (echo canceller, RNNoise, compressor +12 dB below −32 dBFS,
limiter −2 dBFS; PROGRESS 2026-12-01). Easy Effects moves every recording stream onto its
source, so a raw-mic measurement needs an unlinked `pw-record` joined with `pw-link`.

The native voice starts with Codex's own realtime prompt plus the short `VOICE_CONTEXT` (one
developer `initialItems` entry, no startup context), and the voice hands every guest request to
Codex, which owns the menu, cart and tools. A `prompt` parameter replaces Codex's own prompt and,
live, handed 0 of 7 turns over (2026-11-12). The V3 voice has no turn-detection setting and no
event to end a turn, so a guest turn it leaves open for 4 s is handed to Codex by the kiosk
(`watch_open_turn`, words from the transcript deltas). A hand-over reaches Codex as a
`<realtime_delegation>` whose `<input>` is the voice's own rewrite and whose `transcript_delta`
holds the guest's words; the rewrite can drop items or quantities (live 2026-12-02 08:56: "Trà
sữa Olong, hai trà sữa gạo rang" became `<input>` "trà sữa gạo rang"). The kiosk also takes over undelegated
promises, stops unverified payment claims and corrects pickup cards. See the
[2026-11-17 audit](PROGRESS.md#audit-how-often-each-kiosk-layer-around-codex-fires-and-what-it-achieved--2026-11-17).

At the owner's request to remove ad hoc behavior, the 2026-11-21 changes removed
`say_qr`, its repeat stop and the unheard-answer relay.
The 2026-11-23 changes removed the stop for results without a kiosk tool, the `appendText`
notes after promise takeover or open-turn hand-over, and the paid fallback note. The wrong-card
correction uses `turn/start`. The unverified-payment recovery retains its follow-up note after
repeated claims in 8 of 8 trials without it. `thread/inject_items` failed to reach the realtime
voice in the 2026-11-23 probe (`output/inject-steer-probe-2026-11-23/`).

## Conventions and boundaries

- Python: snake_case, constructor injection, async transports, Ruff at 100 columns.
  React: PascalCase components, camelCase hooks/utilities, reducers/hooks for state;
  Prettier uses single quotes, no semicolons, 100 columns.
- Tests: `tests/test_*.py` and frontend `*.test.ts` / `*.test.tsx`; temporary databases
  and merchant/native substitutes. Preserve guest-generation cleanup.
- Git history uses subjects such as `feat(kiosk):` and branches under `feat/`, `fix/`
  and `perf/`. History includes merge commits and local fast-forwards. The required PR merge
  strategy is undetermined. Check `.claude/worktrees/` when working alongside other sessions.
- Before kiosk behavior changes, read [project rules](workflows/kiosk-project-rules.md).
  These preserve ordering/QR speech, voice, avatar and gate decisions. Use
  [merchant checkout](workflows/merchant-checkout.md) for current ordering semantics.
- Keep credentials, guest capabilities and runtime values private. `.env.example`
  is not auto-loaded. Use fixtures for order/payment/printer checks.

## Common tasks

Backend commands run at the root; frontend commands run inside `frontend/`.
The kiosk launcher enables merchant mode by default. Use the separate database and
explicit environment settings in [First local run](#first-local-run) for development.

| Task | Command / location |
|---|---|
| Frontend / MCP development | `npm run dev` / root: `uv run trendcoffee mcp` |
| Focused backend regression | `.venv/bin/python -m pytest tests/test_service.py -q` |
| Checkout UI and host state | `npm test -- src/checkoutSteps.test.ts src/components/MemberOffers.test.tsx` / root: `.venv/bin/python -m pytest tests/test_kiosk_checkout_steps.py tests/test_kiosk_member_greeting.py tests/test_kiosk_scan.py -q` |
| Full backend suite | `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'` (expected errors and failures: `CLAUDE.md`) |
| Backend lint / format | `.venv/bin/ruff check trendcoffee tests`; `.venv/bin/ruff format --check trendcoffee tests` |
| Frontend checks | `npm test`; `npm run typecheck`; `npm run lint`; `npm run format:check` |
| Frontend / Python build | `npm run build` / root: `uv build` |
| Voice start / stuck-turn tests | `.venv/bin/python -m pytest -q tests/test_voice_start_policy.py tests/test_open_turn.py tests/test_av_transport.py` |
| Compare voice start configs (real Codex, synthetic speech, fixture tools, ~1 min per session) | `.venv/bin/python -I output/voice-config-ab-2026-11-12/ab_voice.py A,B,E <folder name>`; results go to that folder beside the script; `A` is the production `CodexVoice`, `B` the Codex CLI default, `E` the café text as an initial item; `C1` no longer runs (its long prompt left the code) |
| Inspect owned services | `.venv/bin/python scripts/kiosk.py status` |
| Check the mic chain | `easyeffects -a input` (must print `Generalplus-Giam-nhac-Nen`; the CLI needs the session's `DISPLAY`, `WAYLAND_DISPLAY` and `DBUS_SESSION_BUS_ADDRESS`, else it dumps core); `pactl list source-outputs` shows Chromium on `easyeffects_source` |
| Read kiosk conversations (guest words, Trend, Codex, tools; the kiosk's own Codex home, archived threads) | `.venv/bin/python scripts/kiosk_sessions.py` lists; `show 1` / `show 09:36` opens one (`--chat`: only guest and Trend); `tui` is a live monitor (`scripts/kiosk_monitor.py`: sessions, API log, voice gate, today's orders); or `CODEX_HOME=$PWD/.runtime/codex-home codex resume` |
| Change schema | `Store.__init__` in `trendcoffee/store.py` |

Frontend build writes `trendcoffee/static/`; prebuild removes old `kiosk-assets`.
Build UI changes before viewing them and consider active clients. Worker/device
setup is separate from root sync; see [voice workflow](workflows/kiosk-voice.md) and
[kiosk manager](workflows/kiosk-manager.md) for operations.

## Evidence and unknowns

Historical status from `docs/PROGRESS.md`. Use `scripts/kiosk.py status` for live state.
Voice gate: SyncNet for enrolment only (2026-11-16); overlap goes to AV-MossFormer2 (the guest's lips), also
after the TSE enrolment with a 2 s voice check; once enrolled, MossFormer2 + voiceprint take what AV cannot
(pick ③, live 2026-12-05); a scored
guest barge-in over Trend is kept (11-19); Light-ASD runs on TensorRT (11-21); missing ASD with a
visible face was unexplained as of 11-16. Other changes (selection; PROGRESS has all): home-made layers
around Codex were trimmed (11-21, 11-23); Codex runs from the `kiosk_agents.md` rules file with
its unused features off (11-23); a bare item name orders it, and a short answer after a promise
goes to Codex (11-24); Face-ID was built and then paused (11-25); the kiosk signs in to the
merchant as its staff account and has members, points and Xu payment (11-26); a question how to
pay never picks the method (11-27, live replay still open); vouchers and camera QR for members
and Xu (11-27). That 11-26/27 work was committed on 2026-11-27 on `feat/kiosk-loyalty-qr`
(`main..e732ec9`, five commits). On 2026-11-28 `main` was fast-forwarded locally to `5ae6010`.
That commit also extends the presence hold during QR scanning. The latest checkout steps and
member offer panel were inspected in the working tree, which includes uncommitted edits. On the
afternoon of 11-30, two uncommitted changes were deployed: `kiosk_scan` and the voice gate's
`ASD_LAG_PACKETS = 2` (a lagging ASD no longer cuts word starts), plus Xu and member words in the
voice context. Live traces of 12-01 and 12-02 (PROGRESS) showed the sign-in beside an unpaid
order working and the compressor preset surviving a reboot. Open from those traces: the voice
adds "Quý khách lấy thẻ và nhận nước tại quầy" (`VOICE_CONTEXT`) after a QR sentence, before any
payment; delegation rewrites that drop items; the 15 s idle nudge is not held while the sign-in
dialog is open; Trend answers guests' side talk and does not stay quiet when told to. Expected test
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
The 2026-11-12 refresh probed the API restart and voices endpoint. The 2026-11-30 refresh
used local source and focused tests; the 2026-12-02 refresh added live kiosk traces, gate logs and
mic measurements. Device and live merchant status require a separate check.
