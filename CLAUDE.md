# Trend Coffee project instructions

## Read first

- Read [ONBOARDING.md](docs/ONBOARDING.md) for the architecture, local setup and entry points.
  Read `GLOSSARY.md` for Vietnamese guest and turn terms. For the old handoff, run
  `git show e732ec9^:handoff_trendcoffee_kiosk.md`.
- Read the latest `docs/PROGRESS.md` entries before resuming work. They supersede earlier status
  and behavior. The scaffold description in root `AGENTS.md` predates the application.
- For voice selection or boundary playback, start with
  `docs/evals/consistent-kiosk-voice.md`; for latency, read
  `docs/evals/voice-connection-latency.md`, including its final acknowledgment section.
  Use source/evidence for implemented behavior and fresh status checks for availability.
- Camera/mic readiness: `docs/evals/device-camera-av-readiness.md`, `docs/workflows/kiosk-voice.md` (synthetic
  checks do not prove device performance); mic chain, raw-audio taps: [voice lifecycle](docs/ONBOARDING.md#voice-lifecycle).
- Follow the CodeGraph-first workflow in root `AGENTS.md`: initialize a missing project index, then use CodeGraph before application source search or reads.

## Stack and structure

- Python ≥3.12, uv/Hatchling, FastAPI, SQLite WAL/FTS5; `trendcoffee/` owns business logic.
- The `trendcoffee` CLI entry point is `trendcoffee/cli.py`; HTTP and MCP start via its subcommands.
- React 19/TypeScript/Vite/Tailwind in `frontend/`; build output is `trendcoffee/static/`.
- HTTP (`api.py`), MCP (`mcp_server.py`) and voice (`kiosk.py`) share `Service`/`Store`.
- `codex_voice.py` and `native_peer.py` implement native voice; `av_transport.py` and
  workers integrate local `Audio/`, `Visual/` and `Metric3D/` environments.
- Voice start (2026-11-12): `codex_voice.py` keeps Codex's own realtime prompt and adds `VOICE_CONTEXT`
  as one `initialItems` entry; a `prompt` parameter replaces Codex's and lost delegation live.
  Evidence: `docs/workflows/kiosk-voice.md` (protocol section), `output/voice-config-ab-2026-11-12/`.
  `kiosk.py` `watch_open_turn` hands the words of a guest turn the native voice left open to Codex.
- For Codex promise takeover, open turns, payment claims or pickup cards, start with `kiosk.py`,
  `claim_guard.py` and `session_notices.py`. The [voice lifecycle](docs/ONBOARDING.md#voice-lifecycle) records
  the retained safeguards, removed paths and probe results.
- Codex setup (2026-11-23): service rules in `trendcoffee/kiosk_agents.md` (sent as thread/start
  `developerInstructions`, `TREND_CODEX_RULES` default `developer`); `agents.enabled=false`, goals and
  sleep_tool off; the repo is forced untrusted for the kiosk app-server (its `.codex` MCP server leaked in).
  `kiosk_agents.md` must stay under 1700 words (`tests/test_voice_checkout.py`; 1685 on 2026-12-10, 14 to spare):
  put new agent guidance in the tool descriptions in `kiosk.py` `TOOLS`, or trim the rules first.
- Voice gate (`TREND_VOICE_GATE=gate`): `voice_gate.py` decides per 80 ms packet, `gate_session.py` drives it.
  Overlap: AV-MossFormer2 (lips), after the TSE enrolment with a 2 s voice check (pick ③, 2026-12-05, live since the API
  restart); once enrolled MossFormer2 + voiceprint take what AV cannot (`TREND_TSE`; Fusion: BSRNN); SyncNet for enrolment
  only (2026-11-16, kiosk-project-rules). AV live since the 2026-12-05 06:39 reboot: PROGRESS 2026-12-05.
- Voice gate follow-ups (2026-12-07/08): single-AEC (Easy Effects owns AEC; Chromium `echoCancellation: false` in
  `frontend/src/useKioskVoice.ts`), `gate_fade.py` (5 ms edge fades), `gate_console.py` (headphones monitor requires
  `TREND_TARGET_AUDIO_SINK`), plus `kept_tail` and pre-voiceprint barge-in ramp in `voice_gate.py`.
- Characters (`frontend/src/characters.ts`): `pet` (Volt, default) and `trend` (Robot Trend) render via Wobnimo 0.2
  WebGL2 (`frontend/src/components/pet/{volt,trend}.ts`); `avatar3d` uses `trendcoffee/avatar.py` and
  `scripts/ditto_server.py` (or LiveTalking).
- Face-ID (2026-11-25): only in-session re-identification is live, in `Visual/` (`bytetrack.py`, a lost
  face resumes its id at cosine ≥0.45 within 30 s). Cross-visit Face-ID (`face_id.py`, greeting, consent,
  Quên tôi) is paused by the user: off unless `TREND_FACE_ID=1`. See PROGRESS 2026-11-25.
- `merchant.py`, `invoices.py`, `printer.py` handle merchant checkout and official invoices.
  Staff sign-in (2026-11-26): `StaffLogin` needs `TREND_MERCHANT_PHONE`/`TREND_MERCHANT_PASSWORD`, which
  only the launcher loads from `.runtime/kiosk.env`; a direct `serve` without them uses the public routes,
  so Xu and member lookup fail (`xu_unavailable`, `member_lookup_unavailable`). Keep the staff token out of Codex.
  Members, points, Xu, vouchers (2026-11-26/27): `docs/workflows/merchant-checkout.md`; a voucher is rechecked
  before `submit`; Codex opens the host-owned member dialog with the `kiosk_scan` tool (11-30). Camera QR (`Visual/` zxing-cpp, only on `qr_scan`): `docs/superpowers/specs/2026-11-27-kiosk-camera-qr-design.md`.
- `scripts/kiosk.py` manages recorded owned processes; `.runtime/` holds local state.
- For checkout steps, start at `frontend/src/checkoutSteps.ts`. Touch orders use `/api/checkout`
  without an active voice session and `/api/kiosk` when `InteractionHost` owns the cart.
  HTTP checkout passes from `frontend/src/api.ts` through `api.py` to `Service.checkout`,
  which quotes, rechecks any voucher, and submits; `Store` persists the order.
- Staff dashboard `/dashboard` (PROGRESS 2026-12-08): `trendcoffee/dashboard.py` and `frontend/src/dashboard/`, totals
  from this kiosk's database only; `Service.new_session` copies paid orders to `sales_history` before the purge. Keep
  UI changes in that folder (`index.css`, `package.json`, `src/components/` also shape the guest page). Ship it alone:
  in `frontend/`, `OUT=<scratch> node --input-type=module < ../.superpowers/sdd/2026-12-08-kiosk-dashboard-redesign/check/build.mjs`
  (git-ignored, this host only); after the owner's yes back up the live `dashboard.html` to a new `.runtime/dashboard-rollback-<name>/`, `cp -n`
  the new assets, then `cp` the page. A full `npm run build` changes the guest page too: ask first.
  Its Reward / Marketing section (receipt-gift campaigns; lab, not live; PROGRESS 2026-12-09): `campaigns.py`,
  `campaign_store.py`; nothing is given unless the owner sets `TREND_CAMPAIGNS=1` (API restart: ask first).
- Before changing ordering, voice, perception, avatar or kiosk UI behavior, read [kiosk project
  rules](docs/workflows/kiosk-project-rules.md); latest progress entries supersede its dated rules.

## Style and verification

- Python snake_case; Ruff format/lint, 100-column lines. Domain failures use
  `ServiceError(code, status)`; adapters handle transport presentation.
- React components PascalCase, hooks camelCase; Prettier single quotes, no semicolons,
  100 columns. Follow existing async cleanup and guest-generation checks.
- Backend tests use `tests/test_*.py`; frontend tests use `*.test.ts` and `*.test.tsx`.
- Root tests run with `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`.
  The 2026-12-01 run recorded 1460 passed, 9 skipped, 1 xfailed and 13 collection errors
  from missing avatar/ML dependencies. Two failures came from the expired public bundle
  (`test_api.py::test_real_faq_routing_…`, `test_runtime.py::test_actual_public_bundle_import`). Two
  came from outdated greetings (`test_kiosk_runtime.py::test_greeting_waits_…`, `test_speaker.py::test_webrtc_speaker_…`).
  `tests/test_kiosk_socket.py` fails about 1 run in 10, also on a clean `HEAD`. WebRTC peer tests (`test_camera_rtc.py`,
  `test_speaker.py::test_speaker_peer_…`) time out in a network-less sandbox and pass outside it. Gate/session tests run in the
  perception venv via subprocesses.
- `Visual/` and `Audio/` are also their own Git repositories (the root repo tracks their files too); check `git status` in
  each. `Visual/`'s venv is Python 3.12: run `.venv/bin/python -m pytest` inside `Visual/`; `test_ports.py` (needs
  3.13) and `test_mission_control.py` (no pytest-asyncio) fail there. New `Visual/models/*.onnx` stay out of Git.
- In `Audio/`, run `uv run pytest -q` and `uv run ruff check src tests tools`. The Rust TUI behind
  `scripts/kiosk_sessions.py tui` lives in `tools/kiosk-monitor/` (`rustfmt.toml` 100 columns; build with
  `cargo build --release --manifest-path tools/kiosk-monitor/Cargo.toml`).
- Root checks run with `.venv/bin/ruff check trendcoffee tests` and `.venv/bin/ruff format --check trendcoffee tests`.
- In `frontend/`, use `npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check` and `npm run build`.
  Build first removes `trendcoffee/static/kiosk-assets`; protect active clients.
- Build before `PYTHONPATH=tests:. .venv/bin/python tests/browser_voice_smoke.py`.
  Keep timing-sensitive browser audio tests separate from native network probes.

## Setup and operations

- Follow [First local run](docs/ONBOARDING.md#first-local-run) for an isolated HTTP and Vite setup.
  Start the stdio MCP server with `uv run trendcoffee mcp`.
- Check runtime with `.venv/bin/python scripts/kiosk.py status` before deployment work.
  Start/stop services only within the requested operational task and protect active guests.
  Staff without a terminal use **Trend Kiosk Manager** (`scripts/kiosk_manager_gui.py`, see `docs/workflows/kiosk-manager.md`).
- The working tree is shared by sessions with uncommitted hunks in the same files, and a restart loads
  all of it: before restarting the API, `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>'`
  must list only your files. Never commit, revert or reformat other sessions' hunks.
- Guest sessions: `.venv/bin/python scripts/kiosk_sessions.py` (list, `show N|HH:MM`, `--full`, `--chat`; `tui` is a live monitor of sessions, API log, voice gate and orders). The kiosk's
  Codex home is `.runtime/codex-home`; `CODEX_HOME=$PWD/.runtime/codex-home codex resume` is for reading
  only, because a resumed thread has CLI tools, not kiosk tools.
- `.runtime/kiosk-api.log` and `av-worker.log` have no dates: cut at the last `Uvicorn running` line or date
  events from Codex rollouts, never by time of day alone. Sort runtime files with `ls -t`, not `ls | tail`.
- Direct serve defaults to local queue. Launcher start enables merchant mode by default;
  use `TREND_MERCHANT_ENABLED=0` for local-only kiosk development.
- Default to C920 local camera priority; explicit device-camera selection overrides it
  only for the owned video stream. Preserve fallback on stream loss and unrelated Jarvis processes.
- `.env.example` is not auto-loaded. Keep credentials, guest tokens and local values private.
- Keep user-facing progress updates concise in Vietnamese.

## Menu knowledge

- For ingredient answers and aliases, see `trendcoffee/menu_knowledge.py`, `trendcoffee/menu_matching.py` and `scripts/menu_knowledge.py`; review the latest `docs/PROGRESS.md` for freshness and live behavior.
