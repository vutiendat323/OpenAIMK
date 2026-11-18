# Trend Coffee project instructions

## Read first

- Read `handoff_trendcoffee_kiosk.md` and `docs/ONBOARDING.md` for the architecture, system state, and task-to-file map.
  Dated operational details may be stale; check recent progress and source.
- Before resuming work, read the latest entries in `docs/PROGRESS.md`; later entries
  supersede earlier status and behavior. Root `AGENTS.md`'s empty-scaffold description
  is historical; application source, tests and manifests now exist.
- For voice selection or boundary playback, start with
  `docs/evals/consistent-kiosk-voice.md`; for latency, read
  `docs/evals/voice-connection-latency.md`, including its final acknowledgment section.
  Use source/evidence for implemented behavior and fresh status checks for availability.
- For camera and microphone readiness, read `docs/evals/device-camera-av-readiness.md`
  and `docs/workflows/kiosk-voice.md`; synthetic checks do not prove device performance.
- Follow the CodeGraph-first workflow in root `AGENTS.md`: initialize a missing project index, then use CodeGraph before application source search or reads.

## Stack and structure

- Python ≥3.12, uv/Hatchling, FastAPI, SQLite WAL/FTS5; `trendcoffee/` owns business logic.
- React 19/TypeScript/Vite/Tailwind in `frontend/`; build output is `trendcoffee/static/`.
- HTTP (`api.py`), MCP (`mcp_server.py`) and voice (`kiosk.py`) share `Service`/`Store`.
- `codex_voice.py` and `native_peer.py` implement native voice; `av_transport.py` and
  workers integrate local `Audio/`, `Visual/` and `Metric3D/` environments.
- Voice start (2026-11-12): `codex_voice.py` keeps Codex's own realtime prompt and adds `VOICE_CONTEXT`
  as one `initialItems` entry; a `prompt` parameter replaces Codex's and lost delegation live.
  Evidence: `docs/workflows/kiosk-voice.md` (protocol section), `output/voice-config-ab-2026-11-12/`.
  `kiosk.py` `watch_open_turn` hands the words of a guest turn the native voice left open to Codex.
- Voice gate (`TREND_VOICE_GATE=gate`): `voice_gate.py` decides per 80 ms packet, `gate_session.py` drives it.
  Overlap is separated by MossFormer2 (Fusion mode keeps BSRNN); SyncNet is for enrolment only (2026-11-16, kiosk-project-rules).
- `merchant.py`, `invoices.py`, `printer.py` handle merchant checkout and official invoices.
- `scripts/kiosk.py` manages recorded owned processes; `.runtime/` holds local state.
- Before changing ordering, voice, perception, avatar or kiosk UI behavior, read
  [kiosk project rules](docs/workflows/kiosk-project-rules.md). This reference preserves
  the existing behavior, avatar decisions and voice-gate instructions moved here
  during the 2026-11-12 onboarding refresh; latest progress entries supersede dated rules.

## Style and verification

- Python snake_case; Ruff format/lint, 100-column lines. Domain failures use
  `ServiceError(code, status)`; adapters handle transport presentation.
- React components PascalCase, hooks camelCase; Prettier single quotes, no semicolons,
  100 columns. Follow existing async cleanup and guest-generation checks.
- Root tests: `.venv/bin/python -m pytest -q`; focused tests live in `tests/test_*.py`.
  The 2026-11-11 progress records missing root ML dependencies causing collection errors;
  see `docs/ONBOARDING.md` before interpreting a full-suite result (2026-11-12: 821 passed,
  13 collection errors; `tests/test_kiosk_socket.py` fails about 1 run in 10, also on a clean `HEAD`).
- Root lint: `.venv/bin/ruff check trendcoffee tests`.
- Root format: `.venv/bin/ruff format --check trendcoffee tests`.
- In `frontend/`: `npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm run build`.
  Build first removes `trendcoffee/static/kiosk-assets`; protect active clients.
- Build before `PYTHONPATH=tests:. .venv/bin/python tests/browser_voice_smoke.py`.
  Keep timing-sensitive browser audio tests separate from native network probes.
- Root Git history exists (conventional `feat:`/`fix:`/`chore:` subjects, feature branches, worktrees under
  `.claude/worktrees/`); no CI workflow or coverage threshold was detected.

## Setup and operations

- Setup: `uv sync --locked`; HTTP: `uv run trendcoffee serve`; MCP: `uv run trendcoffee mcp`.
- Frontend: Node ≥22.12, `npm ci` then `npm run dev` in `frontend/`.
- Check runtime with `.venv/bin/python scripts/kiosk.py status` before deployment work.
  Start/stop services only within the requested operational task and protect active guests.
  Staff without a terminal use **Trend Kiosk Manager** (`scripts/kiosk_manager_gui.py`, see `docs/workflows/kiosk-manager.md`).
- Guest sessions: `.venv/bin/python scripts/kiosk_sessions.py` (list, `show N|HH:MM`, `--full`, `--chat`; `tui` is a live monitor of sessions, API log, voice gate and orders). The kiosk's
  Codex home is `.runtime/codex-home`; `CODEX_HOME=$PWD/.runtime/codex-home codex resume` is for reading
  only, because a resumed thread has CLI tools, not kiosk tools.
- Direct serve defaults to local queue. Launcher start enables merchant mode by default;
  use `TREND_MERCHANT_ENABLED=0` for local-only kiosk development.
- Default to C920 local camera priority; explicit device-camera selection overrides it
  only for the owned video stream. Preserve fallback on stream loss and unrelated Jarvis processes.
- `.env.example` is not auto-loaded. Keep credentials, guest tokens and local values private.
- Keep user-facing progress updates concise in Vietnamese.
