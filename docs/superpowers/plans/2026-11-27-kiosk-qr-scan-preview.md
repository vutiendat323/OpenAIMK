# Kiosk QR scan dialog with live camera preview Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** "Tích điểm" opens a POS-like scan dialog (tabs "Mã QR" / "Số điện thoại"), and the dialog and the Xu
waiting panel show the live C920 picture inside orange corner brackets that flash green when a code is read.

**Architecture:** Visual sends downscaled preview JPEGs to the kiosk's video-owner socket while `qr_scan` is on;
the kiosk host forwards the newest one to the page (latest-only, one send in flight) and emits `qr_read` when it
routes a code; the page keeps the frame in a tiny store outside React state so only the preview re-renders.

**Tech Stack:** Python 3.12 (Visual service, FastAPI host, pytest), OpenCV `cv2.imencode`, React 19/TypeScript
(Vitest), the repo's `components/ui/dialog.tsx`.

**Spec:** `docs/superpowers/specs/2026-11-27-kiosk-qr-scan-preview-design.md` (approved 2026-11-27); builds on
`docs/superpowers/specs/2026-11-27-kiosk-camera-qr-design.md` and its implemented plan
`docs/superpowers/plans/2026-11-27-kiosk-camera-qr.md`.

## Global Constraints

- Preview frames: Visual → `{"event": "qr_preview", "jpeg": "<base64 JPEG>"}`, at most **10 per second**,
  **480×360**, JPEG quality **70**, encoded off the event loop, **only `local`-source frames**, **only to the video
  owner**, **only while `qr_scan` is on**; never to monitors/faces/console, never stored or logged.
- The host forwards `emit("qr_preview", jpeg=...)` only while it has sent scanning on (`qr_scan_sent`), the
  session is active and the generation unchanged; keeps only the newest frame; never more than one preview send in
  flight; never passes a preview to `observe()`, Codex or a log. It emits `qr_read` (no payload) whenever a scanned
  code is routed to the member or Xu path.
- The page mirrors the picture with CSS (`transform: scaleX(-1)`); Visual does not mirror.
- Exact copy (Vietnamese source strings; English entries in `frontend/src/translations.ts`):
  - dialog title `Quét QR để tìm thành viên`; dialog description `Quét mã QR định danh hoặc nhập số điện thoại để tích điểm`
  - tabs `Mã QR`, `Số điện thoại`
  - member instruction `Mở app Trend → Mã QR của tôi, rồi đưa mã vào khung`
  - Xu panel text (replaces `Mở app Trend → Thanh toán bằng Xu, rồi đưa mã QR lại gần camera`):
    `Mở app Trend → Thanh toán bằng Xu, rồi đưa mã vào khung`
  - camera not ready `Camera tại kiosk chưa sẵn sàng. Bạn nhập số điện thoại nhé.`
  - remove the keypad line `hoặc đưa mã QR định danh trong app Trend lại gần camera`
- Unchanged: `qr_hint` codes and texts, Trend's spoken sentences, the Xu panel's amount, pickup card, "Đổi sang
  VietQR" and "Không quét được? Hiện mã của quán".
- Shared working tree, no commits (owner's ruling): change only this plan's hunks; never revert or reformat others'
  code; no `npm run build` and no service restarts inside Tasks 1–3 (Task 4 does them).
- Tests: Visual `cd Visual && .venv/bin/python -m pytest -q <file>`; root `.venv/bin/python -m pytest -q <file>`;
  frontend `cd frontend && npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check`;
  root `.venv/bin/ruff check trendcoffee tests`.

## Review Focus

1. **A preview left over from the previous guest or after scanning stops** — the next guest must never see an old
   picture: the host stops forwarding when scanning goes off or the session ends; the page clears the store on a new
   generation and shows the placeholder when no frame is newer than 1 s. Tests in Tasks 2 and 3.
2. **A slow page socket** — previews must not delay `state`/`order`/`qr_hint` events: latest-only, one in flight,
   frames dropped while busy. Test in Task 2.
3. **"Camera thiết bị này" or the C920 down** — no preview frames at all (Visual sends only local frames; the host
   never opens scanning) and the dialog opens on "Số điện thoại" with the camera-not-ready text. Tests in Tasks 1 and 3.
4. **App re-rendering ten times a second** — the frame store is outside React state; only `CameraPreview`
   subscribes. Test in Task 3 (a frame publish does not re-render a sibling).
5. **The dialog closed by ✕, by sending a number, or by a member being attached** — `member_scan` false is sent in
   each case and the preview stops. Test in Task 3.

---

### Task 1: Visual preview frames

**Files:**
- Modify: `Visual/presentation/ws_server.py` (`_qr_loop`, a `preview_jpeg` helper, constants)
- Test: `Visual/tests/presentation/test_qr_scan.py`

**Interfaces:**
- Produces: owner-only event `{"event": "qr_preview", "jpeg": str}`; module constants `PREVIEW_SIZE = (480, 360)`,
  `PREVIEW_QUALITY = 70`; `preview_jpeg(frame: np.ndarray) -> str` (resize with `cv2.INTER_AREA`, `cv2.imencode`
  at `PREVIEW_QUALITY`, base64 ASCII).
- In `_qr_loop`, for a new local frame while `qr.on` and an owner exists, run the scan and `preview_jpeg` in one
  `asyncio.to_thread` call; send the preview after any `qr` events of that frame; drop both if the owner changed or
  scanning went off meanwhile. A remote-source frame sends neither.

- [ ] **Step 1: Write the failing tests:** `test_preview_frames_go_to_the_owner_only_while_scanning` (owner, monitor
  and faces sockets; scanning off → no `qr_preview`; on → owner gets `qr_preview` whose base64 decodes to a
  480×360 JPEG; the others get none), `test_no_preview_for_a_remote_frame`, `test_no_preview_after_release`
  (video released → no more previews), `test_preview_is_never_logged` (caplog has no base64 text).
- [ ] **Step 2: Run** `cd Visual && .venv/bin/python -m pytest -q tests/presentation/test_qr_scan.py`; new tests fail.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** the same file plus `tests/application/test_read_qr.py tests/presentation/test_remote_video.py
  tests/test_architecture.py`; all pass.

### Task 2: Kiosk host forwards previews and read flashes

**Files:**
- Modify: `trendcoffee/kiosk.py`
- Test: `tests/test_kiosk_qr.py`

**Interfaces:**
- Consumes: Task 1's `{"event": "qr_preview", "jpeg"}` on the Visual socket.
- Produces (page events): `{"type": "qr_preview", "generation": n, "jpeg": str}` and `{"type": "qr_read",
  "generation": n}`.
- `_vision_loop`: `qr_preview` → `self._on_qr_preview(event.get("jpeg"))`, `continue` (never `observe()`).
- `_on_qr_preview(self, jpeg) -> None` (sync, never awaits a send): drop unless `str` of 1–200,000 chars, `self.active`
  and `self.qr_scan_sent`; store as `self._preview_latest`; start `_send_previews()` if none is running.
- `async _send_previews(self) -> None`: while a newest frame is waiting and the conditions above still hold, take it,
  `await self.emit("qr_preview", jpeg=...)`, repeat; exits when nothing is waiting. `end()` and scanning off clear
  `_preview_latest`.
- `_on_qr`: after it routes a code to the member lookup or `_pay_xu` (not when it drops it), `await
  self.emit("qr_read")`.

- [ ] **Step 1: Write the failing tests:** `test_previews_are_forwarded_only_while_scanning` (scan off → none; member
  purpose on → `qr_preview` emitted with the same jpeg), `test_a_slow_page_gets_only_the_newest_preview` (a blocking
  `send`; three previews while blocked → after release exactly one more emit, with the third jpeg; a `state` emitted
  meanwhile is not delayed behind previews), `test_no_preview_after_the_session_ends`,
  `test_a_preview_never_reaches_presence` (`observe` not called), `test_a_routed_code_flashes_qr_read` (member code →
  `qr_read`; a code with no purpose → no `qr_read`).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_kiosk_qr.py`; new tests fail.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest -q tests/test_kiosk_qr.py tests/test_kiosk_loyalty.py
  tests/test_vision_link.py tests/test_voice_checkout.py` (known greeting failures only), then ruff check/format on
  the changed files.

### Task 3: Scan dialog, camera preview and Xu panel on the page

**Files:**
- Create: `frontend/src/qrPreview.ts`, `frontend/src/components/CameraPreview.tsx`,
  `frontend/src/components/QrScanDialog.tsx`, tests `frontend/src/qrPreview.test.ts`,
  `frontend/src/components/CameraPreview.test.tsx`, `frontend/src/components/QrScanDialog.test.tsx`
- Modify: `frontend/src/useKioskVoice.ts` (`KioskEvent.jpeg?: string`), `frontend/src/App.tsx` (`qr_preview` →
  `publishPreview`, `qr_read` → `publishRead`, `resetPreview()` on a new generation),
  `frontend/src/components/MemberKeypad.tsx` (the "Tích điểm" button opens `QrScanDialog`; old line removed),
  `frontend/src/components/Cart.tsx` (pass `qrCamera`), `frontend/src/components/PaymentQr.tsx`
  (`XuWaitingPanel` shows `CameraPreview` + the new text), `frontend/src/translations.ts`,
  `frontend/src/components/member-loyalty.css`, `frontend/src/components/MemberKeypad.test.tsx`,
  `frontend/src/components/PaymentQr.test.tsx`

**Interfaces:**
- Consumes: Task 2's page events; snapshot `memberScan`, `qrCamera`; action `{ type: 'member_scan', value: boolean }`.
- `qrPreview.ts`: `publishPreview(jpeg: string): void`, `publishRead(): void`, `resetPreview(): void`,
  `useQrPreview(now?: () => number): { src: string | null; fresh: boolean; flashing: boolean }` built on
  `useSyncExternalStore`; `src` is `data:image/jpeg;base64,…`; `fresh` = newest frame < 1000 ms old; `flashing` =
  `qr_read` < 1000 ms ago (re-evaluated by a 250 ms tick inside the hook only while subscribed).
- `CameraPreview({ label }: { label?: string })`: mirrored image inside four orange corner brackets
  (`data-flash="true"` and green brackets while `flashing`); a QR icon placeholder when `!fresh`.
- `QrScanDialog({ open, onOpenChange, qrCamera, disabled, onPhone })`: `Dialog` with the title/description copy,
  tabs `Mã QR` (default when `qrCamera`) and `Số điện thoại` (default and only usable one when `!qrCamera`, with
  the camera-not-ready text on the QR tab); QR tab = `CameraPreview` + member instruction; phone tab = `KeypadPad`
  with today's digit logic (sending a number calls `onPhone` and closes).
- `MemberKeypad` new prop `qrCamera: boolean`; `onScan(true)` while the dialog is open and no member, `onScan(false)`
  on close (✕, number sent, member attached — the dialog closes then — or unmount); `scanning` no longer used for a
  line (remove the prop if nothing else needs it).

- [ ] **Step 1: Write the failing tests:** `qrPreview.test.ts`: `a published frame is fresh for one second`,
  `a read flashes for one second`, `reset clears the frame`, `publishing a frame does not re-render a non-subscriber`.
  `CameraPreview.test.tsx`: `shows the placeholder without a fresh frame`, `shows the mirrored frame inside the
  brackets`, `turns the brackets green while flashing`. `QrScanDialog.test.tsx`: `opens on Mã QR with the preview
  and instruction when the camera is ready`, `opens on Số điện thoại with the camera-not-ready text when it is not`,
  `sending a number calls onPhone and closes`. `MemberKeypad.test.tsx`: `Tích điểm opens the dialog and starts the
  scan`, `closing, sending a number or a member attached stops the scan`, `the old camera line is gone`.
  `PaymentQr.test.tsx`: `the Xu waiting panel shows the camera preview and the new text`.
- [ ] **Step 2: Run** `cd frontend && npm test`; new tests fail.
- [ ] **Step 3: Implement** the interfaces above (CSS with existing tokens; orange brackets, green while flashing).
- [ ] **Step 4: Run** `npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check`; all pass. No build.

### Task 4: Live check with the owner, V4, docs (inline)

**Files:**
- Modify: `docs/superpowers/specs/2026-11-27-kiosk-qr-scan-preview-design.md` (results),
  `docs/superpowers/specs/2026-11-27-kiosk-camera-qr-design.md` (section 4: fetch-first rule, hint codes
  `xu_checking`/`xu_not_payable`; Task 7 results), `GLOSSARY.md`, `docs/PROGRESS.md`

- [ ] **Step 1:** check that only this work's `.py` files changed since the last API/Visual start
  (`find … -newermt`); `npm run build`; restart Visual and the API; `scripts/kiosk.py status`.
- [ ] **Step 2 (owner, no Xu):** "Tích điểm" → the dialog opens on "Mã QR" with the live mirrored picture; the
  frame flashes green when "Mã QR của tôi" is read and the member card appears; ✕ and the phone tab work.
- [ ] **Step 3 (V4, owner, no Xu):** in one session, dialog open 20 s vs closed 20 s; `scratchpad/qrspike/v4.py`
  each time. Expected: track median within 2 ms of the closed value; record both.
- [ ] **Step 4 (owner):** a Xu order shows the panel with the live picture (ask before any Xu is spent).
- [ ] **Step 5:** docs — spec results (both specs), `GLOSSARY.md` (add **Mã QR định danh** and **Mã QR Xu của
  khách**; extend **Thành viên** and **Xu**; _Tránh_ "Mã QR thanh toán" for the guest's own code), and a dated
  `docs/PROGRESS.md` entry covering both plans (what shipped, live results, known limits).
