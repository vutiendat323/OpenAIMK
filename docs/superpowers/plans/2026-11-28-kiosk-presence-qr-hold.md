# Kiosk presence QR hold Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A guest who covers the camera to show a QR keeps their session, and real departures end after 3 s.

**Architecture:** `PresencePolicy` (`trendcoffee/kiosk.py`) gets a `scanning` flag and a longer leave
limit while it is set; `InteractionHost._sync_qr_scan` sets the flag from the same `_qr_purpose()`
it already uses to switch Visual's QR scan. `leave_seconds` 3.0 is a staff setting, set through
`PUT /api/kiosk/timing`.

**Tech Stack:** Python 3.12, pytest, FastAPI (existing).

**Spec:** `docs/superpowers/specs/2026-11-28-kiosk-presence-qr-hold-design.md`

## Global Constraints

- `SCAN_LEAVE_SECONDS = 10.0`, a module constant in `trendcoffee/kiosk.py`, not a staff setting.
- `leave_seconds` = 3.0 (staff timing API); the code default in `trendcoffee/kiosk_timing.py` stays 3.0.
- Only the leave time changes: entering, re-binding (0.6 m), the body fallback (0.6 m) and the stay
  distance (1.0 m) do not.
- Log text, numbers only: `Kiosk guest kept during a QR scan (absent %.1f s) at %H:%M:%S`.
- `trendcoffee/kiosk.py` and `tests/test_kiosk_qr.py` hold other sessions' uncommitted hunks: edit
  only the lines named here, never reformat the file; new tests go in `tests/test_presence_scan.py`.
- No commit unless the owner asks (project rule).

## Review Focus

- Scanning switches on while the guest is already absent → the absence counts against the scan
  limit from its own start (Task 1, `test_scanning_that_starts_during_an_absence_extends_it`).
- A staff `leave_seconds` above 10 s → scanning never shortens it (Task 1,
  `test_scanning_never_shortens_a_longer_leave_time`).
- The camera stops sending while scanning → the session ends after `freshness` + 10 s (Task 1,
  `test_a_stale_camera_during_a_scan_ends_after_the_scan_limit`).
- Scanning stops while the guest is visible → nothing changes (Task 1, in
  `test_scanning_off_restarts_the_absence_clock`).
- The session ends while the kiosk scans → the next guest starts with scanning off (Task 2,
  `test_the_policy_follows_the_kiosks_qr_wait`).

---

### Task 1: `PresencePolicy` holds a scanning guest

**Files:**
- Modify: `trendcoffee/kiosk.py` (constant next to `BLOCK_SECONDS` ~line 151; `PresencePolicy.__init__`,
  `diagnostics`, `tick`; new method `set_scanning`)
- Test: `tests/test_presence_scan.py` (new)

**Interfaces:**
- Produces: `SCAN_LEAVE_SECONDS: float = 10.0`; `PresencePolicy.scanning: bool` (default False);
  `PresencePolicy.set_scanning(on: bool, now: float) -> None`; `diagnostics()["scanning"]`.

Test helpers (top of the new file): reuse `observation(seq, ts, track=7, distance=0.4)` from
`test_kiosk_runtime`; `gone(seq, ts)` = a fresh `no_person` event (`frame_seq` seq, `captured_at` ts,
`tracks` [], `body_m` -1.0); `entered(policy)` feeds `observation` every 0.2 s from t=100 until
`"enter"` and returns the last time. Policy built with `leave_seconds=3.0`.

- [ ] **Step 1: Write the failing tests**

```python
def test_absence_while_scanning_ends_only_after_the_scan_limit():
    # entered at t0; set_scanning(True, t0); gone() every 0.2 s from t0+0.2
    # -> every observe() returns None while t - first_absent < SCAN_LEAVE_SECONDS (10.0),
    #    the first observe() at >= 10.0 s returns "leave"

def test_scanning_off_restarts_the_absence_clock():
    # scanning on, gone() for 6 s (no leave); set_scanning(False, t) -> absent_since == t
    # -> gone() returns None until t+3.0, "leave" at >= t+3.0
    # and: set_scanning(False, now) while present leaves absent_since None

def test_scanning_that_starts_during_an_absence_extends_it():
    # gone() for 2.5 s, then set_scanning(True, t) -> no "leave" at first_absent+3.0,
    # "leave" at first_absent+10.0

def test_scanning_never_shortens_a_longer_leave_time():
    # PresencePolicy(leave_seconds=15.0), scanning on -> no "leave" before 15.0 s of absence

def test_a_stale_camera_during_a_scan_ends_after_the_scan_limit():
    # scanning on, last fresh event at t; tick(t + 1.5 + 9.9) is None; tick(t + 1.5 + 10.0) == "leave"

def test_scanning_does_not_change_entering():
    # set_scanning(True, 100) on an idle policy -> still "enter" after enter_seconds (2.0) of
    # observation(), not earlier

def test_diagnostics_show_scanning():
    # PresencePolicy().diagnostics()["scanning"] is False; after set_scanning(True, 0) it is True

def test_the_hold_logs_once_when_it_keeps_a_guest(caplog):
    # scanning on, gone() for 5 s -> exactly one WARNING matching
    # r"Kiosk guest kept during a QR scan \(absent \d+\.\d s\) at \d\d:\d\d:\d\d";
    # present again (observation), then absent 5 s more -> exactly two such lines in total
```

- [ ] **Step 2: Run them and see them fail**

Run: `.venv/bin/python -m pytest tests/test_presence_scan.py -q`
Expected: FAIL (`set_scanning` missing / `KeyError: 'scanning'`).

- [ ] **Step 3: Implement in `trendcoffee/kiosk.py`**

- `SCAN_LEAVE_SECONDS = 10.0` with a one-line comment citing the spec (camera QR hides face and body).
- `__init__`: `self.scanning = False`, `self.scan_leave_seconds = SCAN_LEAVE_SECONDS`, a private
  "kept already logged" flag.
- `set_scanning(on, now)`: no-op when unchanged; turning it off while `active` and absent sets
  `absent_since = now`.
- `tick(now)`: the limit is `max(self.scan_leave_seconds, self.leave_seconds)` while `scanning`,
  else `leave_seconds`; while scanning, active and absent longer than `leave_seconds`, log the
  warning once per absence (reset the flag whenever `absent_since` is None).
- `diagnostics()`: add `"scanning": self.scanning`.

- [ ] **Step 4: Run the new tests and the existing presence tests**

Run: `.venv/bin/python -m pytest tests/test_presence_scan.py tests/test_kiosk_runtime.py tests/test_presence_diagnostics.py -q`
Expected: all pass, except the two known `test_kiosk_runtime.py` greeting failures named in `CLAUDE.md`.

### Task 2: The host tells the policy when it scans

**Files:**
- Modify: `trendcoffee/kiosk.py` `InteractionHost._sync_qr_scan` (~line 2877)
- Test: `tests/test_presence_scan.py`

**Interfaces:**
- Consumes: `PresencePolicy.set_scanning(on, now)` (Task 1); `qr_host`, `act`, `waiting_xu` from
  `test_kiosk_qr` (import only, do not edit that file).

- [ ] **Step 1: Write the failing test**

```python
def test_the_policy_follows_the_kiosks_qr_wait(svc):
    # host = qr_host(svc, member=False)
    # await act(host, type="member_scan", value=True)  -> host.policy.scanning is True
    # await act(host, type="member_scan", value=False) -> False
    # host.vision = None; await act(host, type="member_scan", value=True) -> False (no C920 link)
    # second host on a fresh svc: await waiting_xu(host) -> True; await host.end("customer_left") -> False
```

- [ ] **Step 2: Run it and see it fail**

Run: `.venv/bin/python -m pytest tests/test_presence_scan.py::test_the_policy_follows_the_kiosks_qr_wait -q`
Expected: FAIL (`scanning` stays False).

- [ ] **Step 3: Implement**

In `_sync_qr_scan`, compute `wanted` (the existing try/except) first, call
`self.policy.set_scanning(wanted, self.clock())`, then do the existing `socket is None` return and
the unchanged send logic.

- [ ] **Step 4: Run the QR and presence suites**

Run: `.venv/bin/python -m pytest tests/test_presence_scan.py tests/test_kiosk_qr.py -q`
Expected: all pass.

### Task 3: Settings, replay, docs and the live check

**Files:**
- Modify: `docs/PROGRESS.md` (new entry at the end), `docs/workflows/kiosk-project-rules.md`
  (the "Guest presence" bullet: leave 3 s, the QR hold)
- Scratch (not in Git): a replay script in the session scratchpad

- [ ] **Step 1: Whole-repo checks**

Run the root suite command from `CLAUDE.md`, then `.venv/bin/ruff check trendcoffee tests` and
`.venv/bin/ruff format --check tests/test_presence_scan.py`.
Expected: only the known failures from `CLAUDE.md`; ruff clean for the new and changed lines.

- [ ] **Step 2: Replay**

Replay today's recording with the new `PresencePolicy`, `leave_seconds=3.0`, calling
`set_scanning` at the QR windows the spec lists (11:38:51–11:39:43, 11:40:23–11:40:37,
12:33:18–12:35:09). Expected: the same enters and leaves as the variant "QR hold + leave 3 s"
(spare 1.0 s; every real departure +1 s).

- [ ] **Step 3: Restart the API, guarded**

Find the last start: the last `Uvicorn running` line of `.runtime/kiosk-api.log`, dated from the
log file's history. Run `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>'`.
Expected: only `trendcoffee/kiosk.py` with only this plan's hunks; otherwise stop and ask the owner.
Then `.venv/bin/python scripts/kiosk.py stop --service api` and `start --service api`;
`scripts/kiosk.py status` shows the API running.

- [ ] **Step 4: Set leave 3 s**

`PUT /api/kiosk/timing` with `{"leave_seconds": 3.0}` and `Authorization: Bearer $TREND_STAFF_TOKEN`
read from `.runtime/kiosk.env` (never printed). Expected: `values.leave_seconds` 3.0;
`/api/kiosk/status` `presence.scanning` exists.

- [ ] **Step 5: Live check and docs**

Restart the presence recorder; the owner pays one order with Xu at the camera and holds the phone
in front of it. Expected: no session end during the scan; if the hold acted, the new log line.
Write the PROGRESS entry (evidence, change, tests, replay, live result) and the rules bullet.
