# Kiosk voucher QR scan (C920) and vouchers for non-members — design

Date: 2026-12-02. Status: **approved by the owner 2026-12-02.**

## Intent

The POS has a scan button beside "Nhập mã giảm giá" that opens "Quét mã QR voucher": staff hold the
voucher QR on a guest's coupon (paper or the staff/app screen) to a reader, and the POS applies that
voucher. The owner wants the same on the kiosk's **VÍ VOUCHER** block, so that a guest who holds a
voucher QR does not have to type a code (screenshots 2026-12-02: the kiosk block, the POS field
with its scan icon, the POS dialog "Quét mã QR voucher / Dùng đầu đọc để quét mã QR trên phiếu giảm
giá của khách / Đang chờ quét mã QR… / Đưa mã QR vào đầu đọc / Đóng").

## Owner decisions (2026-12-02)

- **Reader: the C920 camera**, the same way as the member ID QR (spec
  `2026-11-27-kiosk-camera-qr-design.md`). No hardware reader.
- **(B) Non-members may use a voucher** that does not require identity verification
  (`isVerificationIdentity: false`, e.g. TestAI2611). A voucher that requires identity still asks
  the guest to sign in first ("Mã này cần tài khoản Trend — bạn nhập số điện thoại trước nhé").
- **(1) The guest's voucher always applies.** A scanned or typed voucher replaces the hidden one,
  even when it is smaller. This is today's rule for members. A non-member who scans a voucher under
  10 % pays more than with the hidden voucher; the owner accepts this, because the screen then
  always says what is applied.

## Facts found (2026-12-02)

- **What the QR holds.** The owner's sample QR "Mã QR voucher" decodes (zxing-cpp, the reader Visual
  uses) to `ffc6043e7a`, which is a voucher **slug**, not its code.
  - Looking it up by code fails on both routes: `GET /voucher/specific/public?code=ffc6043e7a` and
    `GET /voucher/specific?code=…` both return 400 "Voucher not found".
  - Looking it up by slug works on both routes: `GET /voucher/specific/public?slug=ffc6043e7a` and the
    staff route return TestAI2611 (`percent_order` 10 %, `isPrivate: true`,
    `isVerificationIdentity: false`, 974 uses left, valid until 2026-12-31).
  - The URL the owner gave (`/voucher/specific?code=`) is the staff form of the same lookup.
- **What the POS does with a scanned text** (merchant web bundle, `.runtime/merchant-research/main.js`,
  functions `Z_e` and `lookupVoucherByQr`).
  - It parses the text. A URL is accepted only when its path is exactly `/voucher/<id>`, and `<id>`
    is URI-decoded. Any other text must have no whitespace. In both cases the id is at most 128 chars.
  - It then calls `GET /voucher/specific[/public]` with `slug=<id>`. If nothing is found, it tries
    `code=<id>`. If that also finds nothing, it says "voucher not found from QR code" with the hint
    "Phiếu này không dùng được. Thử phiếu khác."
- **Validation without a member.** The bundle has `POST /voucher/validate/public` beside
  `POST /voucher/validate`. Both take `{voucher: <slug>, user: <slug or "">, orderItems: [...]}`.
  - The POS sends `user: ""` when no customer is attached.
  - The public route's behaviour with `user: ""` has **not been tried live**. Plan task 0 must try it,
    using no voucher use, as `validate` does.
- **Kiosk today (all member-only).** Each of these refuses or drops a voucher when there is no member:
  - `kiosk.py`: `_voucher_code` refuses with `voucher_needs_member`, and `_refresh_vouchers` clears the
    typed voucher.
  - `service.py`: `voucher_options` and `quote` refuse with `voucher_needs_member`. `_typed_voucher`,
    `recheck_voucher` and the voucher check before submit all call `merchant.validate_voucher` with
    `member["slug"]`.
  - The hidden voucher already goes on non-member orders (`merchant.hidden_voucher`, identity false).
    So an order created with a voucher slug and the kiosk staff as owner is a known-good path.
- **The POS does discount such an order.** The local DB holds 8 recent non-member, staff-owned
  orders that carried TestAI2611 (2026-12-01 10:02 to 2026-12-02 11:11). Every one has a
  merchant payment amount of exactly 90 % of the listed total; for example 40,000 → 36,000, and
  3 of the 8 are paid. On 2026-11-06 the voucher *slug* applied while the code alone was ignored
  (PROGRESS, "Hidden 10% voucher").

## Approaches

1. **Host-owned scan window on the existing camera path (chosen; the only sensible one).**
   - A third QR purpose, `voucher`, sits beside `member` and `xu` in `_qr_wait`.
   - While the voucher scan dialog is open, Visual scans (`qr_scan` on) and presence holds the guest
     (`set_scanning`).
   - `_on_qr` routes the text to a voucher lookup, which feeds the same checks a typed code gets.
2. *The browser reads the QR itself.* This is ruled out: Visual owns the C920, and the camera QR spec
   keeps decoding in Visual.
3. *Put the scanned text into the code field for "Áp dụng".* This is ruled out on three counts:
   - It sends QR text to the page, which the camera QR spec forbids.
   - It shows a private slug on screen.
   - It adds a press, and the typed path looks up by code only.

## Design

### Screen (frontend)

- **`CodeEntry`** (`VoucherBlock.tsx`) gets a square outline icon button at the right of the input.
  It uses the scan icon of the POS mock and the label `Quét mã QR voucher`.
  - It is shown when `voucherEntry` is true and the C920 can read now (snapshot `memberQrReady`: the C920 works and staff is signed in).
  - It is disabled when the block is disabled. Pressing it sends the page action
    `voucher_scan` with value `true`.
- **New `VoucherScanDialog`.** It reuses the `QrScanDialog` look, `CameraPreview` and the `qr_read`
  flash.
  - Title: "Quét mã QR voucher".
  - Lead: "Đưa mã QR trên phiếu giảm giá vào camera của kiosk".
  - Live preview, then the status line "Đang chờ quét mã QR…" (or "Đang kiểm tra mã…" after a read).
  - Error line, then the button "Đóng".
  - Closing the dialog (button, ✕ or overlay) sends `voucher_scan` with value `false`.
- **The host owns the dialog.** The snapshot gains `voucherDialog` (bool) and `voucherScan` (`idle`,
  `checking` or `done`), so the dialog and the host never disagree.
  - On success the host closes the dialog. The voucher then shows in `VoucherLine` as "Đang áp dụng"
    with its title.
  - On a refusal the dialog **stays open**. It shows the error text from `voucherErrorText` and waits
    for another QR.
- New error code `voucher_qr_invalid` shows "Mã QR này không phải voucher. Bạn thử phiếu khác nhé".
  Every other refusal reuses the existing texts.

### Host (`kiosk.py`)

- **State.**
  - `voucher_dialog` is opened by the `voucher_scan` action and closed by it, by a success, and by
    session end (`_reset_vouchers` / `_reset_qr`).
  - Opening is refused in three cases:
    - when `_voucher_unlocked` refuses (`order_locked`);
    - when the cart is empty (`voucher_needs_cart`, as for typed codes);
    - **while a placed order waits for the guest's own Xu QR** (`_waits_for_xu`), with error
      `voucher_scan_busy`. Otherwise `_qr_wait` would route a voucher QR to `_pay_xu` as a Xu token.
      If a Xu wait starts while the dialog is open, the host closes the dialog. (Builder's call.)
- **`_qr_wait` priority.** The xu order comes first, then the member keypad, then
  `("voucher", None)` while `voucher_dialog` is open and the C920 is ready. The purpose gives the
  code its meaning, as today.
- **`_on_qr`.** With purpose `voucher` and no lookup running, it spawns `_find_scanned_voucher(text)`
  (not awaited, one at a time, like `_find_scanned_member`) and flashes `qr_read`. Repeats of the
  same text are already held back for 3 s by Visual.
- **`_find_scanned_voucher(text)`.**
  - It parses the text as the POS does (helper `voucher_qr_id(text)`). An id it cannot parse gives
    `voucher_qr_invalid`.
  - It then runs the same steps as `_voucher_code`, but the lookup is by id (slug first, then code)
    instead of by typed code.
  - Under the host lock it re-checks the session token, and that the dialog is still open, before
    applying anything.
- **The QR text and the slug are secrets**, like a typed code. They never reach Codex, a result, an
  event, the page or the log; the merchant log masking takes them as `secret`.
- **Voucher source and title.** A scanned voucher is stored as source `"typed"`, so it stays for the
  session and wins over group and hidden vouchers, exactly like a typed one.
  - Its title is masked to `Mã giảm giá` when the voucher's own `code` appears in its title. This
    extends today's check, which compares the typed text, to use the merchant's `code` field.
  - TestAI2611 therefore shows as "Mã giảm giá · Giảm 10%".
- **Codex.** No new tool, and nothing in `kiosk_agents.md` (no words free). Codex sees the applied
  voucher in the snapshot as it sees a typed one.
  - Trend opening the scan dialog by voice is **out of scope**.

### Non-members (decision B), typed and scanned codes alike

- **The same rule for both entries.** Allowing a scanned voucher but refusing the identical code
  typed would be inconsistent. (Builder's call, flagged for the owner.)
- **Identity.** A guest voucher record carries `identity` (the merchant's `isVerificationIdentity`).
  - With no member and `identity` true, the answer is `voucher_needs_member`.
  - With no member and `identity` false, the voucher is validated through
    `merchant.validate_voucher(slug, None, lines)`, which uses `POST /voucher/validate/public` with
    `user: ""`.
  - With a member, today's staff route is kept.
- **Where the member-only refusals are lifted.** Each lift holds only for a voucher whose `identity`
  is false:
  - `kiosk._voucher_code` and `kiosk._refresh_vouchers`: the typed voucher is kept and rechecked
    without a member, while group vouchers stay member-only.
  - `service.voucher_options`, `service._typed_voucher`, `service.recheck_voucher`, `service.quote`,
    and the voucher check before submit (`quote["member"]` may be None).
- **If the public validate route proves unusable** in task 0 (it refuses `user: ""`, needs sign-in,
  or uses up a voucher use), non-member vouchers skip `validate`. They are then checked locally,
  as the hidden voucher is today: `merchant.voucher_record` for active, dates, uses left, minimum
  order, products and payment method, and `identity` false. The exact-amount check in `payable`
  still guards the money; the 8 orders above show the POS applies such a voucher. (Builder's
  call, from that evidence.)
- **Signing in or out.** When a member signs in after the voucher was applied, the refresh rechecks
  it through the staff route. A member never signs out mid-session.
- **An identity voucher scanned by a non-member is not remembered.** The guest is told to sign in.
  After signing in, they scan again; the dialog can be reopened at once. No secret is held for an
  unapplied voucher. (Builder's call.)
- **Placing the order.** A non-member order with a guest voucher is created like one with the hidden
  voucher: the voucher slug, with the kiosk staff as owner and approver.
  - The payable check (`merchant.payable`) and the money rule are unchanged: voucher first, and no
    points without a member.
- **Before the QR.** If the merchant refuses the voucher, the existing `voucher_dropped` and
  `voucher_unverified` paths apply.

### Visual

No change. Scanning is already on/off per `qr_scan`, it is C920-only, and it drops repeats.

## Goals, non-goals, anti-goals

- **Goals.**
  - A guest holds a voucher QR (paper or phone) to the C920, and the voucher applies to the cart
    within about 2 s, exactly as if its code had been typed.
  - A non-member can use a voucher that does not verify identity.
- **Non-goals.**
  - A hardware reader.
  - Opening the dialog by voice.
  - Reading a voucher QR at any other time; the dialog must be open.
  - Voucher types other than `percent_order`.
  - The device camera ("Camera thiết bị này").
- **Anti-goals.** Any of these makes the work a failure, even if the scan works:
  - A bystander's or poster's QR is ever looked up.
  - A slug or private code appears on screen, in speech or in a log.
  - A non-member order is priced with a voucher the merchant then ignores, so the QR amount differs
    from what the screen said.
  - Scanning breaks the member or Xu QR flows.

## Verification

- **Tests written first.**
  - Unit tests for `voucher_qr_id`: plain id, `/voucher/<id>` URL, other URLs, whitespace, over
    128 chars.
  - Host tests for the `voucher` purpose priority, the dialog lifecycle, a stale-session drop, the
    masking, and non-member refresh and recheck.
  - Service tests for the public validate route and the identity refusal.
  - Frontend tests for the button visibility and the dialog states.
- **Live check before deployment (plan task 0).**
  - `POST /voucher/validate/public` with `user: ""` for TestAI2611 and a small cart: does it accept,
    and does it use no voucher use?
  - A `percent_order` identity voucher (e.g. VIP20%TC) on the same route, to see the refusal text.
- **Live check after deployment**, staff at the kiosk with the owner's QR:
  - **TestAI2611 is also the hidden voucher.** A non-member order gets it silently anyway, so a
    scan test with it proves nothing. For the check, use another voucher with no identity check,
    or have staff turn the hidden voucher off in Settings → Kiosk and restore it afterwards. Ask the
    owner which, at that time.
  - Confirm through the stored order: source `typed`, and `voucher_hidden` false.
  - A non-member cart with the scanned voucher: it is applied, the order is placed, and the POS
    order shows the voucher and the expected subtotal.
  - A member cart.
  - A scan of a non-voucher QR.

## Left to the builder

- Icon component and CSS details. Match `member-loyalty.css`.
- Whether `voucherScan` `checking` needs its own event or rides on `state`.
- Test file names. Root and frontend suites as in `CLAUDE.md`.
