# Kiosk camera QR Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The C920 reads the guest's Trend-app member ID QR (attach the member) and Xu payment QR
(pay the placed order in Xu with `pointPaymentType:"self"`).

**Architecture:** Visual decodes QR codes with `zxing-cpp` on its existing 640×480 frames, only
while the kiosk's video-owner socket asks (`qr_scan`), and sends each code to that socket only.
`InteractionHost` decides what a code means from what it waits for (member purpose: "Tích điểm"
keypad open; Xu purpose: a Xu order in `awaiting_scan`) and calls new `Service`/`MerchantClient`
methods. The page shows the keypad line, the Xu waiting panel, the fallback button and hints.

**Tech Stack:** Python 3.12 (FastAPI host, Visual service, pytest), `zxing-cpp` 3.x in the Visual
venv, React 19/TypeScript (Vitest).

**Spec:** `docs/superpowers/specs/2026-11-27-kiosk-camera-qr-design.md` (approved 2026-11-27).

## Global Constraints

- The decoded text (a member slug or a Xu token) never goes to a log, Codex, the page, an event to the
  page, or a merchant rejection log line. Merchant calls that carry it pass it as `secret=` to
  `MerchantClient._request`/`_staff_request` (the existing masking). Logs may show length and kind.
- Visual: scan at most **10 times per second**, **only `local`-source frames**, text **≤ 512
  characters**, the same text at most once per **3 s**, events to the **video owner only**.
- Member purpose closes **60 s** after the keypad opened without a code.
- Visual layering (`Visual/tests/test_architecture.py`): `zxing-cpp` is imported only under
  `Visual/infrastructure/`; `presentation/` never imports `infrastructure/`.
- Do not edit `trendcoffee/kiosk_agents.md` (under 1700 words); voice guidance goes in `kiosk.py` `TOOLS`.
- Shared working tree: `Visual/application/ports.py`, `Visual/requirements.txt`,
  `Visual/presentation/ws_server.py`, `Visual/main.py`, `trendcoffee/kiosk.py` and others already
  hold other sessions' uncommitted hunks. Stage only this plan's hunks (`git add -p`), never revert or
  reformat theirs. Before restarting the API or Visual, `find trendcoffee Audio/src Visual -name '*.py'
  -newermt '<last start>'` must list only this plan's files.
- Commit only when the owner has allowed commits for this work; subjects `feat:`/`fix:`/`docs:`/`test:`.
- Root tests: `.venv/bin/python -m pytest -q <file>`; Visual tests: `cd Visual && .venv/bin/python -m
  pytest -q <file>`; frontend: `cd frontend && npm test -- <file>`, `npm run typecheck`, `npm run lint`.
- Screen copy (exact, Vietnamese source strings; add English entries in `frontend/src/translations.ts`):
  - keypad line: `hoặc đưa mã QR định danh trong app Trend lại gần camera`
  - Xu panel heading: `Trả bằng Xu`
  - Xu panel text: `Mở app Trend → Thanh toán bằng Xu, rồi đưa mã QR lại gần camera`
  - fallback button: `Không quét được? Hiện mã của quán`
  - hints (`qr_hint` code → text):
    `xu_token_refused` → `Mã đã hết hạn hoặc đã dùng. Bạn mở lại mã mới trong app nhé.`;
    `xu_failed` → `Chưa trả được bằng Xu. Bạn thử lại, hoặc đổi sang VietQR nhé.`;
    `member_qr_while_xu` → `Đây là mã định danh. Bạn mở mã Thanh toán bằng Xu nhé.`;
    `xu_qr_while_member` → `Đây là mã thanh toán Xu. Bạn mở Mã QR của tôi trong app nhé.`;
    `member_not_found` → `Chưa thấy thành viên với mã này.`;
    `member_lookup_unavailable` → `Chưa kiểm tra được thành viên lúc này.`;
    `xu_not_owner` → `Mã Xu này không phải của thành viên đã tích điểm. Bạn dùng đúng app đó, hoặc bấm Hiện mã của quán.`
  - Xu choice line (no member attached, C920 scanning available): `Bấm Tích điểm trước để trả Xu bằng camera`
- Trend's sentence for a Xu order waiting for the scan (`session_notices.py`):
  `XU_SCAN_SENTENCE = "Bạn mở app Trend, chọn Thanh toán bằng Xu rồi đưa mã QR lại gần camera nhé"`,
  with the card as `xu_qr_sentence` does (`…, thẻ của bạn là số {card}.`).

## Review Focus

1. **A second charge on one order.** Two tokens (or the same token twice) arrive while an attempt runs,
   or the fallback/VietQR switch is tapped mid-attempt: exactly one `initiate` POST per attempt, and the
   switches refuse with `xu_attempt_running`. Tests in Task 4 and Task 5.
2. **A slug or token leaking.** A merchant rejection that echoes the token, or a not-found lookup:
   nothing in `caplog`, events, Codex results or the snapshot contains the code. Tests in Tasks 3–5.
3. **The camera source changes mid-session** (local → device) while a purpose is open: scanning goes off
   and a Xu order still has a way to pay (VietQR switch / fallback). Test in Task 5.
4. **The Visual link drops and reconnects** while a purpose is open: the kiosk sends `qr_scan on` again
   on the new socket. Test in Task 5.
5. **The guest leaves (session ends) during a Xu attempt:** the attempt's result is still saved by the
   service (paid stays paid); the next guest gets no hint and no scanning. Test in Task 5.

---

### Task 1: Live verification with the owner (gate for the Xu tasks)

No repo code. A throwaway probe in the scratchpad, run with the owner at the kiosk. Visual is stopped
while the probe holds the C920 and started again after (as in the spike's `run.sh`).

**Files:**
- Create (scratchpad, not the repo): `qrspike/probe.py`
- Modify: `docs/superpowers/specs/2026-11-27-kiosk-camera-qr-design.md` (add "Live verification results")

- [ ] **Step 1: Write `probe.py`** with three subcommands; each opens the C920 at 640×480, decodes with
  `zxing-cpp` until one QR is read (60 s limit), and never prints the text (length and 6-hex hash only).
  It builds `Service(".runtime/trendcoffee.db", merchant=from_environment())` with the staff variables
  from `.runtime/kiosk.env`.
  - `member`: `GET /user?role=CUSTOMER&slug=<code>&page=1&size=20&hasPaging=true` through
    `merchant._staff_only(..., secret=code)`; print row count and whether one row's `slug` equals the code.
  - `xu-order`: with `svc.merchant.initiate` replaced by a no-op for this call (so, as in production,
    the order has no shop QR), `svc.checkout(token, [cheapest available item], "takeaway",
    checkout_id=…, payment_method="xu")`; print order id, merchant slug, amount.
  - `xu-self <order_id>`: read a token, then raw `merchant._staff_request("POST", "/payment/initiate",
    {orderSlug, paymentMethod:"point", pointPaymentType:"self", qrToken}, secret=token)`; print the
    HTTP status, the JSON **keys** of the answer or error body and any numeric code field; then `fetch`
    and print `status`, `payment.paymentMethod`, `payment.statusCode`, `payment.amount`, whether
    `payment.qrCode` is present, and the time from POST to paid.
- [ ] **Step 2: V1.** Owner shows "Mã QR của tôi"; run `member`. Expected: 1 row, slug equals code.
- [ ] **Step 3: V2 (real Xu; ask the owner right before).** `xu-order`, then `xu-self` with the owner's
  "Thanh toán bằng Xu" QR. Record: accepted or refused (permission?); paid when initiate returned or
  later; what the phone showed; the paid order's payment fields; the error-code field name.
- [ ] **Step 4: V3 (ask the owner before each; each may take real Xu).** (a) `xu-order` + `xu-self` with
  the token already used in Step 3: expect a refusal code. (b) `xu-order`, read a fresh token, wait 30 s,
  `xu-self`: expect 160201 if the 15 s on the app screen is real.
- [ ] **Step 5: Record** the results in the spec under "Live verification results" (no tokens, slugs,
  names or phone numbers), and the decision: if V2 was refused for permission, stop after Task 3's
  member part and skip the Xu parts of Tasks 3–6. If V2 showed payment is **not** final when initiate
  returns, stop and revise section 4 with the owner. Fill `MERCHANT_CODE_FIELD` for Task 3 from V2.

### Task 2: Visual QR scanner

**Files:**
- Create: `Visual/infrastructure/qr/__init__.py`, `Visual/infrastructure/qr/zxing_reader.py`
- Create: `Visual/application/read_qr.py`
- Modify: `Visual/application/ports.py` (add `QrReader`), `Visual/presentation/ws_server.py`
  (`qr_scan` command, `_qr_loop`), `Visual/main.py` and `trendcoffee/visual_worker.py` (build and pass
  the scanner), `Visual/requirements.txt` (`zxing-cpp>=3.2`)
- Test: `Visual/tests/application/test_read_qr.py`, `Visual/tests/presentation/test_qr_scan.py`,
  `Visual/tests/infrastructure/test_zxing_reader.py`

**Interfaces:**
- Produces (Visual wire protocol, used by Task 5):
  - command from the video owner: `{"cmd": "qr_scan", "on": true|false}`; anything else ignored.
  - event to the video owner only: `{"event": "qr", "text": "<decoded>"}`.
- `class QrReader(Protocol): def read(self, frame: np.ndarray) -> list[str]` (ports.py).
- `ZxingQrReader().read(frame) -> list[str]`: QR format only, valid non-empty texts.
- `class QrScan` (`application/read_qr.py`):
  `__init__(self, reader: QrReader, *, clock=time.monotonic, repeat_secs=3.0, max_chars=512)`;
  `on: bool` property; `set(self, on: bool) -> None` (off also clears the repeat memory);
  `scan(self, frame: np.ndarray, source: str) -> list[str]` returns texts to send: `[]` when off, when
  `source != "local"`, texts over `max_chars`, and texts sent within `repeat_secs`.
- `VisionWSServer(..., qr: QrScan | None = None)`; `_qr_loop()` runs every 0.1 s while `qr.on` and a
  video owner exists, reads `state.frame_snapshot()` (`FrameSnapshot.frame/.seq/.source`; skip an unchanged `seq`), calls
  `asyncio.to_thread(qr.scan, frame, source)` and sends each text to `self._video_owner`.
  `_release_video` calls `qr.set(False)`.

- [ ] **Step 1: Write the failing tests**
  - `test_read_qr.py`: `test_off_returns_nothing`, `test_remote_frames_are_never_scanned`
    (`scan(frame, "remote") == []` and the reader is not called), `test_the_same_text_waits_three_seconds`
    (fake clock: t=0 → `["abc"]`, t=2.9 → `[]`, t=3.1 → `["abc"]`), `test_long_text_is_dropped`
    (513 chars → `[]`), `test_switching_off_forgets_the_repeat_window`.
  - `test_qr_scan.py` (use `_Sock`/`_send` from `test_ws_server.py`, a fake `QrScan` reader):
    `test_only_the_video_owner_can_switch_scanning` (non-owner `qr_scan on` → `qr.on is False`),
    `test_a_read_code_goes_to_the_owner_only` (owner + a `monitor` socket + a `faces` socket; drive one
    `_qr_loop` iteration; only the owner's events contain `{"event": "qr", "text": "abc"}`),
    `test_releasing_the_video_switches_scanning_off`, `test_the_text_is_never_logged` (caplog).
  - `test_zxing_reader.py`: `test_reads_a_generated_qr_at_640x480` (generate with
    `zxingcpp.create_barcode`/`write_barcode_to_image`, paste 100 px wide into a 640×480 frame →
    `["a1b2c3d4e5"]`), `test_a_blank_frame_reads_nothing`.
- [ ] **Step 2: Run them; expect failures** (`ModuleNotFoundError` / missing `qr` argument).
- [ ] **Step 3: Install and implement.** `cd Visual && .venv/bin/pip install 'zxing-cpp>=3.2'`; add the
  line to `requirements.txt`; implement the interfaces above; wire `QrScan(ZxingQrReader())` into both
  composition roots. `Visual/tests/test_architecture.py` must still pass.
- [ ] **Step 4: Run** `cd Visual && .venv/bin/python -m pytest -q tests/application/test_read_qr.py
  tests/presentation/test_qr_scan.py tests/infrastructure/test_zxing_reader.py tests/test_architecture.py
  tests/presentation/test_remote_video.py`. Expected: all pass.
- [ ] **Step 5: V4 (live).** Restart Visual (restart rule above). With a scripted owner socket switching
  `qr_scan` on, compare Visual's track timing (`SharedState` timings, as reported by the console
  `info`/monitor events) for 60 s on vs 60 s off. Expected: track loop median within 1 ms. Record in the
  spec's results section.
- [ ] **Step 6: Commit** `feat(visual): read QR codes for the kiosk's video owner`.

### Task 3: Merchant calls (member by slug, Xu SELF)

**Files:**
- Modify: `trendcoffee/merchant.py`
- Test: `tests/test_merchant_loyalty.py`

**Interfaces:**
- `MerchantError.merchant_code: int | None` (new attribute, default None), filled in `_request` from the
  rejection body's top-level `"statusCode"` when it is an int (live V2: `{"statusCode": 160205,
  "message": "QR token does not belong to the order owner", ...}`).
- `MerchantClient.find_member_by_slug(self, slug: str) -> dict | None`: `ServiceError("invalid_member")`
  unless `SLUG_PATTERN.fullmatch(slug)`; staff-only
  `GET /user?role=CUSTOMER&slug={quote(slug)}&page=1&size=20&hasPaging=true` with `secret=slug`; the
  row whose `slug == slug` → same dict shape as `find_member` (`slug`, `label`, `points`); label from
  `firstName` as `find_member` does, else `"Thành viên"` (no phone digits: the phone is not known here).
  Refactor the row → member dict into one helper used by both.
- `MerchantClient.initiate_xu_self(self, order: dict, qr_token: str) -> dict`: staff-only `POST
  /payment/initiate {"orderSlug", "paymentMethod": "point", "pointPaymentType": "self", "qrToken"}`,
  `timeout=INITIATE_TIMEOUT`, `secret=qr_token`; `MerchantError("merchant_xu_unavailable")` when not
  signed in.
- `XU_TOKEN_REFUSED = {160201, 160206, 160208}`, `XU_NOT_OWNER = 160205`, `XU_ALREADY_PAID = 160207`,
  `XU_NOT_PAYABLE = {160209, 160210, 160211}` (module constants).
- Live V2 shape of a SELF-paid order: `status: "paid"`, payment `{paymentMethod: "point", statusCode:
  "completed", amount: <payable>, qrCode: null, pointPaymentQr: ...}`; `payment()` already reads it as
  paid (add a test that pins it).

- [ ] **Step 1: Write the failing tests** (the file's `Shop`/`client` fakes):
  `test_a_member_is_found_by_the_exact_slug_only` (rows `u1` and `u10` for slug `u1` → `u1`; query has
  `slug=u1`, bearer set), `test_a_bad_slug_never_reaches_the_merchant` (`"a b"`, `"x"*101` →
  `invalid_member`, no call), `test_the_slug_is_masked_in_a_rejection_log` (400 body echoing the slug →
  not in caplog), `test_xu_self_sends_the_token_once_with_the_self_body`,
  `test_the_token_is_masked_in_a_rejection_log`, `test_a_rejection_carries_the_merchant_code`
  (body `{"statusCode": 160205, "message": "QR token does not belong to the order owner"}` →
  `exc.merchant_code == 160205`), `test_a_self_paid_order_reads_paid` (the live V2 shape),
  `test_xu_self_needs_the_staff_sign_in`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_merchant_loyalty.py`; expect the new tests to fail.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** the same command plus `tests/test_merchant.py tests/test_merchant_staff.py`; all pass.
- [ ] **Step 5: Commit** `feat(merchant): member by slug and Xu paid from the guest's QR`.

### Task 4: Service (awaiting scan, SELF payment, fallback)

**Files:**
- Modify: `trendcoffee/service.py`
- Test: `tests/test_service_loyalty.py` (extend its stateful `Shop` with a `/payment/initiate` SELF
  branch: a `self_answers` list of responses to pop; a SELF success sets `paid=True`, `method="point"`
  and no `qrCode`, matching what Task 1 recorded)

**Interfaces:**
- `Service.find_member_by_slug(self, slug: str) -> dict`: same result and errors as `find_member`
  (`{"found": False}`, `member_lookup_unavailable`, usual items); shares one private helper with it.
- `Service.checkout(..., xu_scan: bool = False)`: stored as `order["merchant"]["xu_scan"]` when
  `payment_method == "xu"`. In `_send_merchant_steps`, a `xu_scan` order skips `initiate` **only when
  `merchant.member_attached` is true**; otherwise it sets `xu_scan=False` and makes the shop Xu QR as
  today (SELF needs the token's user to own the order: live V2).
- Payment status `"awaiting_scan"`: whenever a `xu_scan` order's computed payment is `pending` without
  `qr_image` (end of `_send_merchant_steps`, `_payment`, `pay_xu_self`). One helper
  `_scan_status(order, payment) -> dict`. `amount_vnd` stays in it (the panel shows it).
- `Service.pay_xu_self(self, token: str, order_id: str, qr_token: str) -> dict` (the payment):
  - refuses `ServiceError("xu_scan_closed", 409)` unless the order is this session's, `xu`, `xu_scan`,
    has an `order_slug`, is not paid, not `switching`/`switch_pending`;
  - claims `merchant.xu_self_pending = True` in one write (as `switch_payment` claims `switching`);
    already set → `ServiceError("xu_attempt_running", 409)`; the flag is cleared on every exit;
  - success → `fetch` + `payment` → save (paid fires the paid listeners through `_save_order`);
  - `merchant_code in XU_TOKEN_REFUSED` → `ServiceError("xu_token_refused", 409)`;
    `XU_NOT_OWNER` → `ServiceError("xu_not_owner", 409)`;
    `XU_ALREADY_PAID` → `fetch`; paid → return it, else `xu_token_refused`;
    `XU_NOT_PAYABLE` → save `merchant.state="review_required"`, `error="merchant_xu_self_failed"`, raise
    `ServiceError("xu_order_not_payable", 409)`;
    HTTP 403 → `ServiceError("xu_self_forbidden", 403)`;
    `uncertain` → `fetch`; paid → return it; else `ServiceError("xu_uncertain", 409)`;
    anything else → `ServiceError("xu_failed", 409)`.
- `Service.show_shop_xu_qr(self, token: str, order_id: str) -> dict`: for an unpaid `xu_scan` order with
  no SELF attempt pending: set `xu_scan=False`, `payment_initiated=True`, call today's
  `merchant.initiate` (shop Xu QR), `fetch` + `payment`, save, return the payment (with `qr_image`).
  Refusals: `xu_attempt_running`, `xu_scan_closed`.
- `switch_payment` also refuses (`payment_method_locked`) while `xu_self_pending`.

- [ ] **Step 1: Write the failing tests:** `test_a_scan_xu_order_without_a_member_gets_the_shop_qr`,
  `test_a_token_of_another_user_is_refused_as_not_owner` (160205 → `xu_not_owner`, still waiting),
  `test_a_scan_xu_order_waits_without_a_shop_qr` (member order; no
  `/payment/initiate` call; status `awaiting_scan`; `amount_vnd` set), `test_a_non_scan_xu_order_still_shows_the_shop_qr`,
  `test_the_guest_token_pays_the_order_once` (paid; one SELF body; paid listener called once),
  `test_a_refused_token_keeps_the_order_waiting` (160201 → `xu_token_refused`, status still
  `awaiting_scan`, `xu_self_pending` cleared), `test_already_paid_reads_the_order`,
  `test_not_payable_goes_to_review`, `test_forbidden_self_is_reported`,
  `test_an_uncertain_answer_reads_the_order_before_anything_else` (timeout then paid on fetch → paid; no
  second POST), `test_a_second_attempt_while_one_runs_is_refused` (set the flag in the store → second
  call `xu_attempt_running`, zero POSTs), `test_switch_and_fallback_wait_for_a_running_attempt`,
  `test_the_fallback_shows_the_shop_xu_qr` (body `pointPaymentType:"qr"`; `qr_image`; then
  `pay_xu_self` → `xu_scan_closed`), `test_find_member_by_slug_matches_find_member`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_service_loyalty.py`; new tests fail.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest -q tests/test_service_loyalty.py tests/test_merchant.py
  tests/test_service_vouchers.py tests/test_invoice_printing.py`; all pass.
- [ ] **Step 5: Commit** `feat(service): Xu orders wait for the guest's QR and pay by SELF`.

### Task 5: Kiosk host (scanning purposes, routing, actions, voice text)

**Files:**
- Modify: `trendcoffee/kiosk.py`, `trendcoffee/session_notices.py`
- Test: `tests/test_kiosk_qr.py` (new; reuse `host_for`, `with_member`, `placed` from
  `tests/test_kiosk_loyalty.py`, and the fake Visual socket pattern of `tests/test_vision_link.py`)

**Interfaces:**
- Consumes: Task 2 wire protocol; Task 4 `find_member_by_slug`, `checkout(xu_scan=)`, `pay_xu_self`,
  `show_shop_xu_qr`, error codes; `session_notices.xu_scan_sentence(card) -> str` (new, Global Constraints).
- New host state: `member_scan_until: float | None`, `qr_scan_sent: bool`, `xu_self_disabled: bool`
  (process lifetime), `_xu_tried: dict[str, set[str]]` (order id → sha256 hex of tokens),
  `_xu_attempt: asyncio.Task | None`.
- `_qr_purpose(self) -> str | None`: `None` unless `self.active` and `self.camera_source == "local"`;
  `"xu"` when `_open_order()` is a `xu` order whose payment status is `awaiting_scan`; `"member"` when
  `member_scan_until` is in the future, `self.member is None`, `_open_order() is None`, and the merchant
  has staff; else `None`.
- `async _sync_qr_scan(self) -> None`: sends `{"cmd": "qr_scan", "on": bool}` on `self.vision` when the
  wanted state differs from `qr_scan_sent`. Called at the end of `state()`, after the Visual link opens
  (reset `qr_scan_sent=False` first), from `_ticks` (60 s timeout), and in `end()` (off).
- `_vision_loop`: an `{"event": "qr"}` event goes to `await self._on_qr(event.get("text"))` and never
  to `observe()`.
- `async _on_qr(self, text) -> None`: drop unless `str` of 1–512 chars. Purpose `"xu"` → start
  `_xu_attempt` unless one runs (drop the code). Purpose `"member"` → under `_touch_lock()`:
  `find_member_by_slug`; found → `_attach_member(found)` and `member_scan_until=None`; not found → hint
  `xu_qr_while_member` if `len(text) == 64` else `member_not_found`; `member_lookup_unavailable` → hint.
- `async _attach_member(self, found: dict) -> dict`: the body now in the `kiosk_customer` find branch
  after the lookup (set member, points 0, `_changed`, `state`, return the label/points/usual items +
  `_voucher_reply()`); the phone path calls it too.
- `async _pay_xu(self, order_id: str, text: str) -> None`: hash in `_xu_tried[order_id]` → hint
  `xu_token_refused`, return; add it; `pay_xu_self` in a thread; on success emit `order`
  (`public_order` of the stored order) and `state`; codes → hints: `xu_token_refused`/`xu_scan_closed`
  → `xu_token_refused` (if `len(text) == 10` → `member_qr_while_xu`); `xu_failed`/`xu_uncertain`/
  `xu_order_not_payable` → `xu_failed`; `xu_not_owner` → `xu_not_owner`; `xu_self_forbidden` → `xu_self_disabled=True`, log once
  (`"Xu SELF refused for NV kiosk; shop Xu QR from now on"`), `show_shop_xu_qr`, emit `order`.
- Hints: `await self.emit("qr_hint", code=<code>)`; codes exactly as Global Constraints.
- `kiosk_checkout` passes `xu_scan=self.payment_method == "xu" and self.member is not None and
  self._qr_camera()`, where `_qr_camera(self) -> bool` is `self.camera_source == "local" and
  self.vision is not None and not self.xu_self_disabled`. The member points leave the shown balance
  also when the payment status is `awaiting_scan` (today: `qr_image` or `paid`).
- `_qr_reply(payment, card, method)`: `awaiting_scan` → `{"qr_reply": xu_scan_sentence(card)}`.
- Screen actions in `command` (inside the existing `action` block): `member_scan` (`value` bool →
  `member_scan_until = clock() + 60` or `None`; `state()`; return snapshot) and `xu_shop_qr` (the open
  Xu order → `show_shop_xu_qr`; emit `order`; return it). `xu_shop_qr` and `pay_method` raise
  `KioskError("xu_attempt_running", 409)` while `_xu_attempt` runs.
- `snapshot()["memberScan"]`: `member_scan_until` in the future, no member, camera `local` (no DB read).
- `snapshot()["qrCamera"]`: `_qr_camera()` (the page shows the Xu choice line from it).
- `TOOLS` text: `kiosk_customer` adds "A member may instead show the Mã QR định danh from the Trend app:
  ask them to tap Tích điểm and hold it near the camera."; `kiosk_checkout`/`kiosk_payment` add "A Xu
  order may wait for the guest to show the app's Thanh toán bằng Xu QR to the camera (status
  awaiting_scan): say qr_reply; paid is only what kiosk_payment reports."

- [ ] **Step 1: Write the failing tests:** `test_the_keypad_opens_member_scanning_for_60_seconds`
  (`member_scan` true → `{"cmd":"qr_scan","on":true}` sent; clock +61, tick → off),
  `test_a_member_id_code_attaches_the_member_like_the_keypad` (snapshot member set; slug not in events,
  snapshot, caplog), `test_a_code_while_nothing_waits_is_dropped` (no lookup),
  `test_a_qr_event_never_reaches_presence` (`observe` not called),
  `test_a_xu_order_placed_on_the_c920_waits_for_the_scan` (member attached; `xu_scan=True` passed;
  `qr_reply` is the scan sentence; scanning on), `test_a_xu_order_without_a_member_keeps_the_shop_qr`
  (`xu_scan=False`), `test_the_device_camera_keeps_the_shop_xu_qr` (`xu_scan=False`; scanning off),
  `test_a_token_of_another_user_hints_not_owner`,
  `test_a_xu_token_pays_once_and_scanning_stops`, `test_tokens_during_an_attempt_are_dropped`
  (two `_on_qr` while `pay_xu_self` blocks → one call), `test_a_refused_token_is_never_sent_again`,
  `test_a_ten_character_code_while_waiting_for_xu_hints_the_member_qr`,
  `test_switches_wait_for_a_running_attempt` (`pay_method` and `xu_shop_qr` → `xu_attempt_running`),
  `test_forbidden_self_falls_back_to_the_shop_qr_for_later_orders`,
  `test_scanning_is_sent_again_after_the_visual_link_reconnects`,
  `test_a_camera_switch_to_the_device_closes_scanning`,
  `test_a_new_guest_starts_with_scanning_off_and_no_hints` (end during an attempt; the stored order is
  still paid by the service).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_kiosk_qr.py`; they fail.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest -q tests/test_kiosk_qr.py tests/test_kiosk_loyalty.py
  tests/test_kiosk_vouchers.py tests/test_vision_link.py tests/test_voice_checkout.py
  tests/test_kiosk_runtime.py`; all pass except the two known greeting failures (CLAUDE.md). Then
  `.venv/bin/ruff check trendcoffee tests` and `.venv/bin/ruff format --check trendcoffee tests`.
- [ ] **Step 5: Commit** `feat(kiosk): the C920 reads the member ID and Xu QR codes`.

### Task 6: Screen (keypad line, Xu waiting panel, hints)

**Files:**
- Modify: `frontend/src/types.ts` (`KioskState.memberScan: boolean`, `KioskState.qrCamera: boolean`),
  `frontend/src/components/PayMethodSwitch.tsx` (the Xu choice line), `frontend/src/state.ts`
  (actions `{ type: 'member_scan'; value: boolean }`, `{ type: 'xu_shop_qr' }`, both in `HOST_ACTIONS`,
  no-op in the local reducer; `memberScan: false` in the initial state), `frontend/src/App.tsx`
  (forward both actions to the host like `member_phone`; hydrate `memberScan`; on event `qr_hint`
  show the hint text through `setError`; pass `onShowShopQr` to `PaymentQr`),
  `frontend/src/components/MemberKeypad.tsx`, `frontend/src/components/Cart.tsx`,
  `frontend/src/components/PaymentQr.tsx`, `frontend/src/translations.ts`,
  `frontend/src/components/member-loyalty.css` (panel and line styles, existing tokens only)
- Create: `frontend/src/qrHints.ts` (`QR_HINTS: Record<string, string>`, the Global Constraints texts)
- Test: `frontend/src/components/MemberKeypad.test.tsx`, `frontend/src/components/PaymentQr.test.tsx`,
  `frontend/src/components/PayMethodSwitch.test.tsx`

**Interfaces:**
- `MemberKeypad` new props `scanning: boolean`, `onScan: (open: boolean) => void`: `onScan(true)` when
  the keypad opens, `onScan(false)` when it closes, sends a number, or unmounts while open; the keypad
  line shows only while open and `scanning`.
- `PaymentQr` new prop `onShowShopQr?: () => void`. `method === 'xu' && status === 'awaiting_scan'`:
  heading `Trả bằng Xu`, the panel text, amount from `payment.amount_vnd`, the fallback button, the
  existing "Đổi sang VietQR" (`canSwitch` true); the poll keeps running for `awaiting_scan`.

- `PayMethodSwitch` shows `Bấm Tích điểm trước để trả Xu bằng camera` when Xu is chosen, no member is
  attached and `qrCamera` is true (new props `member: boolean`, `qrCamera: boolean` or the state it reads).

- [ ] **Step 1: Write the failing tests:** `PayMethodSwitch.test.tsx`: `the Xu choice asks a guest
  without a member to tap Tích điểm first` (and not when a member is attached or `qrCamera` false).
  `MemberKeypad.test.tsx`: `opening the keypad starts the
  scan and closing stops it` (`onScan` calls `[true]`, then `[false]`), `the camera line shows only
  while the host scans` (`scanning` false → no line). `PaymentQr.test.tsx`: `a Xu order waiting for
  the scan shows the amount and how to pay` (status `awaiting_scan`, `amount_vnd: 35000` → `35.000đ`,
  panel text, no `img.merchant-qr`), `the fallback button asks for the shop Xu QR` (click →
  `onShowShopQr` called once), `the waiting panel keeps polling until paid`.
- [ ] **Step 2: Run** `cd frontend && npm test -- MemberKeypad PaymentQr`; they fail.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check`; all pass.
  Then `npm run build` only when no guest is in a session (the build removes `kiosk-assets` first).
- [ ] **Step 5: Commit** `feat(frontend): keypad QR line and the Xu waiting panel`.

### Task 7: Live end-to-end, glossary and progress

**Files:**
- Modify: `GLOSSARY.md`, `docs/PROGRESS.md`, the spec's results section

- [ ] **Step 1: Restart** Visual and the API (restart rule; `scripts/kiosk.py`), check
  `.venv/bin/python scripts/kiosk.py status`.
- [ ] **Step 2: Member, live.** Owner starts a session on the C920, taps "Tích điểm", shows "Mã QR của
  tôi". Expected: the member card appears in under 1 s; `.runtime/kiosk-api.log` has no slug.
- [ ] **Step 3: Xu, live (real Xu; ask the owner right before).** Owner orders the cheapest drink with Xu,
  shows "Thanh toán bằng Xu". Expected: paid on screen, Trend says the paid notice, invoice job as usual.
  Then one order where the owner taps "Không quét được? Hiện mã của quán" and pays by scanning the shop QR.
- [ ] **Step 4: Glossary.** Add **Mã QR định danh** (the member's own QR in the Trend app, screen "Mã QR
  của tôi"; the kiosk reads it after "Tích điểm") and **Mã QR Xu của khách** (the guest's own QR on
  "Thanh toán bằng Xu"; the kiosk takes the Xu with it; _Tránh_: Mã QR thanh toán, which is the shop's);
  extend **Thành viên** (phone number or Mã QR định danh) and **Xu** (scan the shop's Xu QR, or show the
  Mã QR Xu của khách to the kiosk camera).
- [ ] **Step 5: Progress.** A dated `docs/PROGRESS.md` entry: what shipped, V1–V4 results, the live run,
  known limits (device camera, printed cards, far distances untested).
- [ ] **Step 6: Commit** `docs: kiosk camera QR live results, glossary and progress`.
