# Kiosk agent opens the member sign-in (Tích điểm) by voice — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Codex opens and closes the ĐĂNG NHẬP dialog with a new `kiosk_scan` tool; the dialog
stays open until the guest says bỏ, taps close, is attached, an order is placed or the session ends.

**Architecture:** `InteractionHost` owns one flag, `member_dialog`, set by `kiosk_scan` (voice) and
the existing `member_scan` screen action (touch). The snapshot sends it as `memberDialog`;
`memberScan` (the C920 reads member codes) becomes `memberDialog` and no member and the camera
ready. `MemberKeypad` follows `memberDialog`. The 60 s scan timeout goes.

**Tech Stack:** Python 3.12 / asyncio (`trendcoffee/kiosk.py`), pytest; React 19 / TypeScript /
vitest (`frontend/`).

**Spec:** `docs/superpowers/specs/2026-11-30-kiosk-agent-member-scan-design.md`

## Global Constraints

- `trendcoffee/kiosk_agents.md` must not grow (1698 of 1700 words; `tests/test_voice_checkout.py`).
- The agent never opens the dialog unless the guest mentioned membership; never chooses the
  payment method; never reads a phone back; no slug, phone or QR text in results, events or logs.
- No change to the Xu path (`_qr_wait` "xu", `awaiting_scan`, one SELF attempt at a time).
- Shared working tree: stage only this plan's hunks; commit only on the owner's word. Before an
  API restart, `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>'` lists only
  this plan's files.
- Ruff (100 columns) and Prettier (single quotes, no semicolons, 100 columns) clean.

## Review Focus

1. Touch close while Codex just opened it (race): the flag ends false, the camera stops
   (`vision.scans()` ends with False). Test in Task 1.
2. A member attached by phone (`kiosk_customer find`) while the dialog is open closes it like a
   QR read. Test in Task 1.
3. `kiosk_scan open` twice is idempotent: one scan start, `_member_misses` reset only on a new
   open. Test in Task 1.
4. A new guest (`_reset_qr`) never inherits an open dialog. Test in Task 1.
5. The dialog opened by the host, then the member read: the screen still shows the read for
   `READ_HOLD_MS` before closing (no instant close when the flag drops). Test in Task 2.

---

### Task 1: Host flag and the `kiosk_scan` tool

**Files:**
- Modify: `trendcoffee/kiosk.py` — `SCREEN_TOOLS` (~373), `MEMBER_SCAN_SECONDS` (390, remove),
  `TOOLS` (add after `kiosk_customer`, ~550, and edit its description), `snapshot` (~873),
  `_run_tool` (~2150, dispatch), placement (`self.submitted[checkout_id] = order`, ~2536),
  `_attach_member` (~2755), `_reset_qr` (~2853), `_member_window` (~2881), `_qr_tick` (~2941),
  member QR read (`_member_misses` window, ~3033/3048), `member_scan` action (~3281).
- Create: `tests/test_kiosk_scan.py`
- Modify: `tests/test_kiosk_qr.py` — `test_the_keypad_opens_member_scanning_for_60_seconds`
  (154) and the `member_scan_until` asserts (169, 191).

**Interfaces:**
- Produces: `InteractionHost.member_dialog: bool`; `InteractionHost.member_dialog_serial: int`
  (incremented on each closed→open, replaces `member_scan_until` as the misses window key);
  snapshot keys `memberDialog: bool` (new) and `memberScan: bool` (same name, new rule); Codex tool
  `kiosk_scan(action: "open" | "close")` returning
  `{"opened": True, "camera": bool, **snapshot}` / `{"opened": False, **snapshot}` for close /
  `KioskError("already_member")` / `KioskError("order_locked")`.

- [ ] **Step 1: Write the failing tests** in `tests/test_kiosk_scan.py`, reusing `qr_host`, `act`,
  `scan`, `hints` from `tests/test_kiosk_qr.py` and `Shop`, `ROW`, `SLUG`, `placed` from where
  `test_kiosk_qr.py` imports them (`test_kiosk_loyalty`, `test_service_loyalty`):
  - `test_kiosk_scan_opens_the_dialog_and_the_camera`: `await host._tool("kiosk_scan", {"action": "open"})`
    → result `opened is True`, `camera is True`; `snapshot()["memberDialog"] is True`,
    `["memberScan"] is True`; `vision.scans() == [True]`; last `state` event has `memberDialog` True.
  - `test_the_dialog_has_no_timeout`: open, `host.clock.now += 600`, `await host._qr_tick()` →
    `memberDialog` and `memberScan` still True, `vision.scans() == [True]`.
  - `test_kiosk_scan_close_and_touch_close_share_the_flag`: open by tool, `act(type="member_scan",
    value=False)` → `memberDialog` False, scans end with False; open by touch, close by tool →
    the same.
  - `test_open_twice_is_one_window`: two opens → `vision.scans() == [True]`, `member_dialog_serial`
    increased once.
  - `test_without_camera_the_dialog_opens_for_the_keypad`: host whose C920 is not ready →
    `opened True`, `camera False`, `memberDialog True`, `memberScan False`.
  - `test_refusals`: with a member attached → raises `KioskError("already_member")`; with an
    open order → `KioskError("order_locked")`; `action="maybe"` → `KioskError("invalid_action")`.
  - `test_attach_by_phone_or_qr_closes_it`: open, `kiosk_customer find` with the `ROW` phone →
    `memberDialog False`; again with a QR read (`scan(host, SLUG)`) → `memberDialog False`.
  - `test_placing_an_order_closes_it`: open, `placed(host)` → `memberDialog False`.
  - `test_a_new_guest_starts_closed`: open, `host._reset_qr()` → `member_dialog is False`.
  - `test_no_slug_or_phone_in_results`: `SLUG` and the phone are absent from `json.dumps` of every
    `kiosk_scan` result and event.

- [ ] **Step 2: Run them to see them fail**
  Run: `.venv/bin/python -m pytest tests/test_kiosk_scan.py -q`
  Expected: FAIL (unknown tool `kiosk_scan` / KeyError `memberDialog`).

- [ ] **Step 3: Implement** in `trendcoffee/kiosk.py`:
  - Replace `member_scan_until` by `member_dialog` + `member_dialog_serial` (init in `_reset_qr`).
    `_member_window()` = `member_dialog and member is None and _member_qr_ready()`. A miss is
    remembered only if `member_dialog_serial` is unchanged since the lookup began.
  - `_qr_tick`: drop the timeout branch; keep `elif self.qr_scan_sent: await self._sync_qr_scan()`.
  - One helper `async def _set_member_dialog(self, open: bool)`: no-op if unchanged; on open
    `member_dialog_serial += 1` and `_member_misses = {}`; then `await self.state()`. Used by the
    `member_scan` action and `kiosk_scan`. `_attach_member`, the placement at ~2536 and
    `_reset_qr` set `member_dialog = False` (no extra state; their own state follows).
  - `kiosk_scan` in `_run_tool`: check `action` (`invalid_action`), `already_member`,
    `order_locked` (`self._open_order() is not None`), then `_set_member_dialog(...)`; return as in
    Interfaces. Add `"kiosk_scan"` to `SCREEN_TOOLS`. Snapshot: add `"memberDialog": self.member_dialog`.
  - `TOOLS`: `_tool("kiosk_scan", <description>, {"action": {"enum": ["open", "close"]}}, ["action"])`.
    Description, at most 90 words: "Open (action=open) the Tích điểm sign-in on screen when the
    guest says they are a member or wants to sign in, earn or use points (tôi là thành viên, đăng
    nhập, tích điểm, dùng điểm, có tài khoản app Trend); never for a guest who did not mention it.
    Then say 'Dạ, bạn mở app Trend, vào Mã QR của tôi và đưa trước camera, hoặc đọc số điện thoại
    cho em ạ.' (camera=false: drop the camera part). Close (action=close) when the guest says bỏ,
    thôi or không cần while it is open. already_member: say the label and points. order_locked: the
    member counts from the next order."
  - `kiosk_customer` description: replace "ask them to tap Tôi là thành viên and hold it near the
    camera" by "call kiosk_scan(action=open)".
  - Update `tests/test_kiosk_qr.py` 154–176 to the no-timeout rule (rename to
    `test_the_keypad_opens_member_scanning_until_closed`) and replace `member_scan_until is None`
    asserts with `member_dialog is False`.

- [ ] **Step 4: Run the tests**
  Run: `.venv/bin/python -m pytest tests/test_kiosk_scan.py tests/test_kiosk_qr.py tests/test_kiosk_loyalty.py tests/test_kiosk_points_offer.py tests/test_kiosk_vouchers.py tests/test_voice_checkout.py -q`
  Expected: all pass (word-cap test unchanged).

- [ ] **Step 5: Lint**
  Run: `.venv/bin/ruff check trendcoffee tests && .venv/bin/ruff format --check trendcoffee tests`
  Expected: clean for the touched files.

- [ ] **Step 6: Commit** (owner's word only; this task's hunks only)
  `git add -p trendcoffee/kiosk.py tests/test_kiosk_qr.py && git add tests/test_kiosk_scan.py`
  `git commit -m "feat(kiosk): Codex opens the Tích điểm sign-in with kiosk_scan; no 60 s timeout"`

### Task 2: The screen follows `memberDialog`

**Files:**
- Modify: `frontend/src/state.ts` (`memberDialog: boolean`, default false, next to `memberScan`),
  `frontend/src/App.tsx` (235, 263: `memberDialog: event.memberDialog === true`),
  `frontend/src/components/Cart.tsx` (348–352: pass `dialogOpen={state.memberDialog}`),
  `frontend/src/components/MemberOffers.tsx` (pass through), `frontend/src/components/MemberKeypad.tsx`.
- Test: `frontend/src/components/MemberKeypad.test.tsx`

**Interfaces:**
- Consumes: snapshot `memberDialog` from Task 1; the existing `member_scan` action.
- Produces: `MemberKeypad` prop `dialogOpen: boolean`.

- [ ] **Step 1: Write the failing tests** in `MemberKeypad.test.tsx`:
  - `opens when the host opens the dialog`: rerender with `dialogOpen` false→true → the ĐĂNG NHẬP
    dialog is visible; `onScan` not called with false.
  - `closes when the host closes it without a member`: true→false → dialog gone.
  - `a member read keeps the dialog for READ_HOLD_MS`: `dialogOpen` true→false together with
    `member` set → dialog still visible, gone after 600 ms (fake timers).
  - `touch still opens and closes`: tap "Tôi là thành viên" → `onScan(true)`; close → `onScan(false)`.

- [ ] **Step 2: Run them to see them fail**
  Run: `cd frontend && npm test -- MemberKeypad`
  Expected: FAIL (`dialogOpen` ignored).

- [ ] **Step 3: Implement** in `MemberKeypad.tsx`: keep the local `open` state; an effect on
  `dialogOpen`: true → `setOpen(true)`; false with no member → `setOpen(false)`; false with a
  member → leave it to the existing `READ_HOLD_MS` timer. The existing open/close effect keeps
  sending `onScan` (the host treats a repeat as a no-op).

- [ ] **Step 4: Run checks**
  Run: `cd frontend && npm test && npm run typecheck && npm run lint && npm run format:check`
  Expected: all pass.

- [ ] **Step 5: Commit** (owner's word only)
  `git commit -m "feat(kiosk): the Tích điểm dialog follows the host's memberDialog"` with only these files' hunks.

### Task 3: Deploy, gate and live check

**Files:**
- Modify: `docs/PROGRESS.md` (new entry, 2026-11-30), `docs/workflows/merchant-checkout.md`
  ("Member, points and Xu": the agent opens the sign-in).

- [ ] **Step 1: Root suite**
  Run: `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`
  Expected: the 2026-11-28 baseline plus the new tests (the 4 known failures, 13 collection errors).

- [ ] **Step 2: Build** `cd frontend && npm run build` (removes `trendcoffee/static/kiosk-assets`;
  reload the kiosk and Katana browsers afterwards).

- [ ] **Step 3: Rules gate and latency** with the 2026-11-23 harness
  (`output/agents-md-gate-2026-11-23`, `developer` placement) plus three new checks: "tôi là thành
  viên" → `kiosk_scan open`; "bỏ" while open → `kiosk_scan close`; an order with no membership
  words → no `kiosk_scan`. Expected: 69/69 + 3/3, ordering turn ≤ 4.13 s + 10 %.

- [ ] **Step 4: Restart the API only** (`scripts/kiosk.py stop/start --service api` after the
  `find -newermt` check), status shows port 8080 listening.

- [ ] **Step 5: Live check** (owner at the kiosk): "tôi là thành viên" opens the dialog with the
  camera; "bỏ" closes it; a member QR attaches and Trend offers voucher / points / VietQR or Xu.

- [ ] **Step 6: Write the PROGRESS entry and the workflow line; commit on the owner's word.**
