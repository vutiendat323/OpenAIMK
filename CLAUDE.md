# Trend Coffee project instructions

## Read first

- Read `docs/ONBOARDING.md` for the architecture, system state, and task-to-file map. The old
  `handoff_trendcoffee_kiosk.md` is deleted in the working tree (`git show HEAD:<name>` reads it).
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
- Layers around Codex (audit: PROGRESS 2026-11-17): `kiosk.py` takes over undelegated promises, hands
  open turns over, stops an unverified "paid" claim and a wrong pickup card; the turn texts live in
  `claim_guard.py` and `session_notices.py`. Removed (user: "chế cháo thì bỏ"): 2026-11-21 `say_qr` and its
  repeat stop, the unheard-answer relay; 2026-11-23 the stop of a result with no kiosk tool behind it and
  the `appendText` notes after a promise takeover or open-turn hand-over, and the paid fallback note; the
  wrong-card fix is a `turn/start`. Kept: the note after the unverified-"paid" recovery (8/8 repeats without
  it). `thread/inject_items` never reaches the realtime voice: `output/inject-steer-probe-2026-11-23/`.
- Codex setup (2026-11-23): service rules in `trendcoffee/kiosk_agents.md` (sent as thread/start
  `developerInstructions`, `TREND_CODEX_RULES` default `developer`); `agents.enabled=false`, goals and
  sleep_tool off; the repo is forced untrusted for the kiosk app-server (its `.codex` MCP server leaked in).
  `kiosk_agents.md` must stay under 1700 words (`tests/test_voice_checkout.py`; 1696 on 2026-11-27):
  put new agent guidance in the tool descriptions in `kiosk.py` `TOOLS`, or trim the rules first.
- Voice gate (`TREND_VOICE_GATE=gate`): `voice_gate.py` decides per 80 ms packet, `gate_session.py` drives it.
  Overlap is separated by MossFormer2 (Fusion mode keeps BSRNN); SyncNet is for enrolment only (2026-11-16, kiosk-project-rules).
- Face-ID (2026-11-25): only in-session re-identification is live, in `Visual/` (`bytetrack.py`, a lost
  face resumes its id at cosine ≥0.45 within 30 s). Cross-visit Face-ID (`face_id.py`, greeting, consent,
  Quên tôi) is paused by the user: off unless `TREND_FACE_ID=1`. See PROGRESS 2026-11-25.
- `merchant.py`, `invoices.py`, `printer.py` handle merchant checkout and official invoices.
  Staff sign-in (2026-11-26): `StaffLogin` needs `TREND_MERCHANT_PHONE`/`TREND_MERCHANT_PASSWORD`, which
  only the launcher loads from `.runtime/kiosk.env`; a direct `serve` without them uses the public routes,
  so Xu and member lookup fail (`xu_unavailable`, `member_lookup_unavailable`). Keep the staff token out of Codex.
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
- Root tests: `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`;
  focused tests live in `tests/test_*.py`. The root venv lacks avatar/ML dependencies, so 13 collection
  errors are expected (2026-11-25: 1075 passed, 9 skipped, 1 xfailed). Four failures are expected: the knowledge
  in `data/trendcoffee-public.json` (verified 2026-10-16) expired (`test_api.py::test_real_faq_routing_…`,
  `test_runtime.py::test_actual_public_bundle_import`), and two greeting tests still expect "Chào bạn"
  (`test_kiosk_runtime.py::test_greeting_waits_…`, `test_speaker.py::test_webrtc_speaker_…`).
  `tests/test_kiosk_socket.py` fails about 1 run in 10, also on a clean `HEAD`. Gate/session tests run in the
  perception venv via subprocesses.
- `Visual/` is also its own Git repository (the root repo tracks its files too); check `git status` in
  both. Its venv is Python 3.12: run `.venv/bin/python -m pytest` inside `Visual/`; `test_ports.py` (needs
  3.13) and `test_mission_control.py` (no pytest-asyncio) fail there. New `Visual/models/*.onnx` stay out of Git.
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
