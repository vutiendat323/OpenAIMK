# Kiosk Invite Line Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trend says "Bạn ơi, ghé Trend chọn món yêu thích nhé!" once to a person facing the kiosk at 1.2–2.0 m, without opening a session.

**Architecture:** A third prerecorded boundary clip (`invite`) beside `greeting`/`goodbye`, rendered per voice by `scripts/prepare_voice_clips.py`. A small `InvitePolicy` (new `trendcoffee/invite.py`) reads the same Visual presence events `PresencePolicy` reads and says when to invite; `InteractionHost.observe` feeds it and pushes the clip to the connected speaker.

**Tech Stack:** Python 3.12, asyncio, pytest; Codex app-server realtime v3 voices for the clips.

**Spec:** `docs/superpowers/specs/2026-11-18-kiosk-invite-design.md`

## Global Constraints

- Text, exactly: `Bạn ơi, ghé Trend chọn món yêu thích nhé!`
- Band 1.2–2.0 m inclusive, on a **face** track's `distance_m` (never `body_m`); dwell 1.0 s; each track once; at most one invite per 60 s.
- No invite while a session is active, while a session is starting, or while someone is in the opening wait (`PresencePolicy.candidate`).
- `PresencePolicy` behaviour is unchanged (opening under `presence_distance_m`, staying under `presence_stay_m`).
- Speaker not connected: no invite, nothing queued.
- Shared working tree: `trendcoffee/kiosk.py` and others carry other sessions' uncommitted hunks. Do not commit unless the user asks; never stage, revert or reformat their hunks.

## Review Focus

1. A guest walking away after a session crosses 1.2–2.0 m: must not be invited (their track is marked, and an end starts the 60 s quiet period). Test in Task 3.
2. A person who stays in the band (a nearby table): invited once per track; a new track id (head turn) can be invited again, at most once per 60 s. Pinned in Task 2 (`once per track`, `cooldown`).
3. The kiosk page closed or reconnecting (no speaker): nobody is marked invited, so the person can still be invited once a speaker connects. Test in Task 3.
4. Visual stopped or lagging (event older than 1.5 s): no invite. Test in Task 2.
5. One person in the opening wait at 0.5 m and another at 1.5 m: no invite. Test in Task 3.

---

### Task 1: The invite clip in every voice

**Files:**
- Modify: `trendcoffee/kiosk.py` (`BOUNDARY_TEXT`, about line 61)
- Modify: `scripts/prepare_voice_clips.py` (make a missing source recording)
- Create: `frontend/public/voice/invite.wav` (source), `frontend/public/voice/<voice>/invite.wav`, updated `frontend/public/voice/catalog.json`; the same under `trendcoffee/static/voice/`
- Test: `tests/test_voice_clips.py` (existing; it already requires every available voice to have every `BOUNDARY_TEXT` kind)

**Interfaces:**
- Produces: `BOUNDARY_TEXT["invite"]`; `boundary_speech("invite", voice)` returns `{"text", "voice", "audio"}` like the other kinds.

- [ ] **Step 1:** Add `"invite": "Bạn ơi, ghé Trend chọn món yêu thích nhé!"` to `BOUNDARY_TEXT`.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q tests/test_voice_clips.py`. Expected: FAIL (voices lack `invite`).
- [ ] **Step 3:** In `scripts/prepare_voice_clips.py` add `async def make_source(native: BoundaryRenderer, kind: str) -> None`: when `VOICE_CLIPS / f"{kind}.wav"` is missing, open a default-voice thread (`native.voice = None`, `create_thread`, `start_filtered_voice`), call `native.append_speech(thread, BOUNDARY_TEXT[kind])`, collect output packets and transcript as `render` does, check them with `validate_capture`, write a 48 kHz mono 16-bit wav there, stop the thread. Call it for every kind in `main()` before the voice loop.
- [ ] **Step 4:** Run `PYTHONPATH=. .venv/bin/python scripts/prepare_voice_clips.py`. Expected: `invite verified` for every voice except `porto` and `selva` (already unavailable); greeting/goodbye are skipped (`existing_clip`). Retry a failed voice with `--voice <name>`.
- [ ] **Step 5:** Copy to the served folder: `cp -r frontend/public/voice/. trendcoffee/static/voice/` (no frontend build: it would ship other sessions' frontend edits).
- [ ] **Step 6:** Run `.venv/bin/python -m pytest -q tests/test_voice_clips.py tests/test_voice_settings.py tests/test_speaker.py`. Expected: PASS. Listen to `trendcoffee/static/voice/default/invite.wav` once if a speaker is at hand.

### Task 2: InvitePolicy

**Files:**
- Create: `trendcoffee/invite.py`
- Test: `tests/test_kiosk_invite.py`

**Interfaces:**
- Produces:
  - `class InvitePolicy(near_m=1.2, far_m=2.0, dwell_seconds=1.0, cooldown_seconds=60.0, freshness=1.5)`
  - `observe(event: dict, now: float, wall: float, *, busy: bool) -> tuple[int, float] | None` — the `(track_id, distance_m)` to invite now, or None. Marks that track invited and starts the cooldown when it returns one.
  - `hold(now: float, track: int | None = None) -> None` — starts the cooldown now and marks `track` (if any) as never to invite.
- Event shape (Visual `SceneSnapshot.event`): `{"event", "captured_at", "tracks": [{"track_id", "distance_m", "body_m"}]}`; `distance_m` is None until a face is measured.

- [ ] **Step 1: Write the failing tests** in `tests/test_kiosk_invite.py`, with a helper `ev(wall, *tracks)` building `{"event": "person_near", "captured_at": wall, "tracks": [{"track_id": t, "distance_m": d, "body_m": None} ...]}`:
  - `test_a_face_in_the_band_for_one_second_is_invited_once`: track 7 at 1.5 m at t=0, 0.5 → None; t=1.0 → `(7, 1.5)`; t=2..120 every second → None.
  - `test_band_edges_are_inclusive`: 1.2 and 2.0 invite (separate policies); 1.19 and 2.01 never do.
  - `test_leaving_the_band_restarts_the_second`: 1.5@0, 0.9@0.5, 1.5@0.8, 1.5@1.5 → None; 1.5@1.8 → `(7, 1.5)`.
  - `test_the_kiosk_waits_sixty_seconds_between_invites`: tracks 7 and 8 both at 1.5 from t=0; t=1.0 → one of them; then None until t=61.0 → the other.
  - `test_busy_never_invites_and_does_not_mark`: busy=True from t=0 to 5 → None; busy=False at t=5.0 → `(7, 1.5)`.
  - `test_hold_marks_the_guest_and_starts_the_quiet_period`: `hold(10.0, track=7)`; 7 and 8 in band from 10.0; None until t=70.0 → `(8, 1.5)`; 7 never.
  - `test_body_only_and_stale_events_never_invite`: `distance_m=None, body_m=1.5` → None at any t; a face at 1.5 with `captured_at = wall - 2.0` → None.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q tests/test_kiosk_invite.py`. Expected: FAIL (`No module named trendcoffee.invite`).
- [ ] **Step 3:** Implement `InvitePolicy` in `trendcoffee/invite.py`: a dict track → first time in band (dropped when the track leaves the band or the event), a set of marked tracks (cap it, e.g. the last 256), the last invite time (start at `-inf`). Busy or stale events return None without marking; a busy event keeps dwell times.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q tests/test_kiosk_invite.py` and `.venv/bin/ruff check trendcoffee/invite.py tests/test_kiosk_invite.py && .venv/bin/ruff format --check trendcoffee/invite.py tests/test_kiosk_invite.py`. Expected: PASS, clean.

### Task 3: The kiosk says it

**Files:**
- Modify: `trendcoffee/kiosk.py` — `InteractionHost.__init__` (about line 551), `observe` (about line 2219), `end` (about line 2437)
- Test: `tests/test_kiosk_invite.py` (host tests, using `speaker_host` from `tests/test_speaker.py`)

**Interfaces:**
- Consumes: `InvitePolicy.observe`, `InvitePolicy.hold` (Task 2); `boundary_speech("invite", voice)` (Task 1); `speech_pcm`, `self._speaker_ready()`, `self.speaker.push`.
- Produces: log line `Kiosk invited track %s at %.2f m at %s` (`time.strftime("%H:%M:%S")`); `self.audio_metrics["invites"]` count.

- [ ] **Step 1: Write the failing tests** (host with an attached `FakeSpeaker` via `speaker_offer`; set `host.clock`/`host.wall` to a controlled time; events need increasing `frame_seq`):
  - `test_the_kiosk_speaks_the_invite_once_to_a_face_in_the_band`: track 7 at 1.5 m for 1.0 s → `speaker.pushed` has one PCM equal to `speech_pcm(boundary_speech("invite", host.voice)["audio"])`; `host.active` is False; no `"announcement"` event is sent.
  - `test_no_invite_without_a_speaker`: same events with no `speaker_offer` → nothing pushed; then attach the speaker, next event → pushed once.
  - `test_no_invite_while_someone_waits_to_open_a_session`: track 1 at 0.5 m and track 7 at 1.5 m together for 1.5 s (less than `enter_seconds` 2.0) → nothing pushed.
  - `test_a_guest_leaving_is_not_invited`: a session open for track 7 (`host.begin(manual=True)` or presence enter), `await host.end("customer_left")`, then track 7 and track 9 at 1.5 m for 30 s → nothing pushed after the goodbye.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** In `__init__`: `self.invite = InvitePolicy()`. In `observe`, after the presence handling: `busy` = `self.active` or a running `start_task` or `self.policy.candidate is not None` or `not self._speaker_ready()`; on a result call `self._invite(track, distance)`, which logs, counts and pushes `speech_pcm(boundary_speech("invite", self.voice)["audio"])`. In `end`, before `self.policy.reset(...)`: `self.invite.hold(self.clock(), self.policy.track_id)`.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q tests/test_kiosk_invite.py tests/test_speaker.py tests/test_kiosk_runtime.py tests/test_voice_clips.py`, then the root suite and lint from `CLAUDE.md`. Expected: PASS except the known failures listed in `CLAUDE.md`.

### Task 4: Deploy and record

- [ ] **Step 1:** `find trendcoffee Audio/src Visual -name '*.py' -newermt '2026-11-18 06:41:51'` lists only this session's files (`trendcoffee/codex_voice.py`, `trendcoffee/invite.py`, `trendcoffee/kiosk.py`). If another session's file appears, stop and ask.
- [ ] **Step 2:** Restart the API with the recipe in the handoff (`scripts/kiosk.py stop --service api`, wait for port 8080, `start --service api`); verify `/health`, "Kiosk controller attached", "Visual camera link open", the gate separator line in `.runtime/av-worker.log`. The guest-language change in `codex_voice.py` goes live with it.
- [ ] **Step 3:** Live check: a person faces the kiosk at about 1.5 m for over a second → the line is heard once and `Kiosk invited track …` is in `.runtime/kiosk-api.log`; walking closer than 0.6 m still opens a session as before.
- [ ] **Step 4:** Add a `docs/PROGRESS.md` entry (time, PID, what changed, the four constants, the test counts) and a line in `docs/workflows/kiosk-project-rules.md` (invite behaviour and the user's wording).
