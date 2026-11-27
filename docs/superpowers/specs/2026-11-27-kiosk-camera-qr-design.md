# Kiosk camera QR: member ID QR and Xu payment QR from the Trend app — design

Date: 2026-11-27. Status: **approved by the owner 2026-11-27.**

## Intent

At the counter, staff use the POS dialog "Quét thẻ / QR" with a hardware reader: the "Mã QR" tab
finds a member (`GET /user?slug=`), and a guest who pays in Xu holds their app's payment QR to the
reader (`POST /payment/initiate {paymentMethod:"point", pointPaymentType:"self", qrToken}`).
The kiosk has **no reader, only cameras**. The owner wants the kiosk camera to read the same two QR
codes from the guest's Trend app:

1. **Member ID QR** (app screen "Mã QR của tôi"): the kiosk finds the member and attaches them to
   the order, exactly as when the guest types their phone number under "Tích điểm".
2. **Xu payment QR** (app screen "Thanh toán bằng Xu"): the kiosk takes the Xu for a placed order
   directly (SELF), like the counter does. Today's Xu flow (spec `2026-11-26-kiosk-loyalty-xu-design.md`)
   is the reverse: the kiosk shows the shop's Xu QR and the guest scans it with the app.

Why: a member at the kiosk today must type their phone number, and a guest paying in Xu must scan
the shop's QR. Showing the app's own QR is what members already do at the counter.

## Decisions made by the owner (2026-11-27)

- **Camera source:** "Camera tại kiosk" (the C920) first. "Camera thiết bị này" comes later.
- **QR codes:** only the two app QRs above. The printed membership card (`GET /user?membershipCard=`)
  is **later**; RFID cards cannot be read by a camera at all.
- **Approach A:** decode in `Visual`, on the 640×480 frames it already has, with `zxing-cpp`.
  The C920 capture mode does not change.
- **Member ID QR only after "Tích điểm":** the kiosk reads a member ID QR only while the guest has
  the "Tích điểm" keypad open, so a bystander's phone or a poster in the C920's view is never looked up.
- **Shop Xu QR stays as a fallback** on the Xu waiting screen ("Không quét được? Hiện mã của quán").
- **Xu by camera only on a member's order** (after V2, 2026-11-27): the merchant takes SELF Xu only
  from the order owner's own token. A Xu order placed with a member attached waits for the scan; a Xu
  order without a member shows the shop Xu QR as today. The Xu choice shows "Bấm Tích điểm trước để
  trả Xu bằng camera" when no member is attached.

## Evidence (spike 2026-11-27, owner holding a phone in front of the C920)

Throwaway script: `scratchpad/qrspike/spike.py` (not in the repo). It captured 1080p MJPG and derived
the frames Visual would see from the same frame. Two runs of 90 s; outdoors, backlit.

- When the phone screen was lit, guests' natural holding distance gave a QR of **≥ 223 px wide in
  1080p** (≈ 100 px in 640×480), about 20–40 cm.
- `zxing-cpp` read **179/184** of those frames at 640×480 (≈ 1 ms per frame) and 180/184 at 1080p
  (≈ 5 ms). Misses were scattered (hand shake), not small codes; the next frame reads.
  OpenCV `QRCodeDetector` read 143/184 at 640×480 and took 6–26 ms: not used.
- Far distances were **not** measured (the phone screen was off then). A synthetic QR needs
  ≥ 130 px in 1080p units to read at 640×480, versus ≥ 60 px at 1080p.
- The C920's native 640×480 view equals 1080p centre-cropped to 4:3 (scale 1.000, shift < 1 px,
  measured twice), so A' below would not shift face sizes, presence distance or depth.
- The two app QRs: **Member ID QR = 10 characters**, constant (same length as a member slug such as
  the one found earlier by `GET /user?slug=`). **Xu QR = 64 characters**; the app shows
  **"Hết hạn sau 15s"** under it, yet the same 64 characters were read over 50 s. Neither value was
  printed or stored by the spike (length and a 6-character hash only).

## Approaches

| | Where the QR is decoded | Trade-off | Verdict |
|---|---|---|---|
| **A** | Visual, on the existing 640×480 frame, `zxing-cpp` | No capture change, ~1 ms per frame; needs the guest to hold the phone within ~40 cm | **Chosen** |
| A' | Visual, C920 captured at 1080p MJPG, decode the full frame, downscale for faces | Reads ~2× farther; C920 gave 22 fps at 1080p, more CPU for every frame | Fallback if guests hold phones far |
| B | Browser, `zxing-wasm` on "Camera thiết bị này" | Full device resolution, but cannot see the C920 | Rejected for now (C920 is the default) |

## Design

### 1. Visual: a QR scanner that only the kiosk session can switch on

- New command from the **video owner** connection only (the kiosk's `_vision_loop` socket, the one
  that sent `video_start`): `{"cmd": "qr_scan", "on": true|false}`. Anyone else is ignored.
  Releasing the video owner (disconnect, `video_stop`) switches scanning off.
- While on, a scanner reads the latest frame (`SharedState`) at most **10 times per second**,
  **only when the frame source is `local`** (the C920), runs `zxing-cpp` restricted to QR codes, and
  sends `{"event": "qr", "text": "<decoded>"}` **to the video owner only** (never to monitors,
  `faces` clients or the console). Text longer than 512 characters is dropped.
- The same text is sent at most once per **3 s** (a guest holds the phone for several frames).
- The decoded text is never logged. A counter of reads may be logged.
- `zxing-cpp` is added to `Visual/requirements.txt` and the Visual venv.
- Builder's call: thread vs `asyncio.to_thread` inside the ws server, module name and placement.
  It must not slow the face track loop (check `SharedState` timings with scanning on).

### 2. Kiosk host: when scanning is on, and what a code means

`InteractionHost` sends `qr_scan on` when either purpose below is open, and `off` when none is:

- **Member purpose:** an active guest session, the camera source is `local`, merchant staff sign-in
  works, **no member is attached**, and **no open order** (`_open_order()` is `None`), the same
  condition under which the keypad may attach a member (`kiosk_customer` raises `order_locked`
  otherwise), **and the guest has the "Tích điểm" keypad open** (owner's decision). The page tells
  the host with a new screen action `{"type": "member_scan", "value": true|false}` when the keypad
  opens or closes; the purpose also closes when a member is attached, the session ends, or after
  60 s without a code. Voice: when a guest asks to collect points, Trend asks them to tap "Tích điểm"
  (tool description, not `kiosk_agents.md`).
- **Xu purpose:** an order of this session is **waiting for a Xu scan** (section 4).

The meaning of a code comes from **what the kiosk is waiting for**, not from guessing its format
(`SLUG_PATTERN` also matches a 64-character token):

1. Xu purpose open → the code is a Xu token (section 4). One payment attempt at a time per order;
   codes that arrive while an attempt is running are dropped.
2. Else member purpose open → the code is a member ID (section 3).
3. Else drop it.

A code that fails both its own check and looks like the other kind (10 characters while waiting for
Xu, 64 while waiting for a member) gets a screen hint: "Đây là mã định danh, hãy mở mã Thanh toán bằng
Xu" / the reverse. The length rule is only for this hint, never for routing.

`_vision_loop` handles `event == "qr"` itself and never passes it to `observe()` (presence policy).
The code is never sent to Codex, the page or a log.

### 3. Member by ID QR

- `MerchantClient.find_member_by_slug(slug)`: staff-only
  `GET /user?role=CUSTOMER&slug=<slug>&page=1&size=20&hasPaging=true`, keep only a row whose `slug`
  equals the code exactly and matches `SLUG_PATTERN`, return the same shape as `find_member(phone)`.
  The code is URL-encoded.
- `Service.find_member` gains the slug path; usual items and errors (`member_lookup_unavailable`)
  are the same as for a phone.
- The kiosk attaches the member through the **same path as the keypad** (`kiosk_customer` find), so
  the member card on screen, "Không phải tôi", points, group vouchers and what Trend is told are
  unchanged. "Not found" shows the keypad's not-found message.

### 4. Xu payment by the guest's app QR (SELF)

- **Placing a Xu order:** the merchant order is created as today (`create`, points, vouchers). When
  the order is **under a member** (`member_attached: true`), the kiosk does **not** call `initiate`
  with `pointPaymentType:"qr"`: the payment becomes `awaiting_scan` and the Xu purpose opens. Without
  a member (or when the merchant did not attach the member) the shop Xu QR is made as today.
- **Screen:** the payment area shows the amount large, and: "Mở app Trend → Thanh toán bằng Xu, rồi
  đưa mã QR lại gần camera". The order's pickup card shows as for other payments. "Đổi sang VietQR"
  stays.
- **On a token:** `Service.pay_xu_self(order, token)` records the attempt on the order **before** the
  POST, then staff-only `POST /payment/initiate {orderSlug, paymentMethod:"point",
  pointPaymentType:"self", qrToken}`, then `fetch` + `payment` as today; "paid" is only what the
  merchant's order says (existing `merchant_payment_mismatch` checks apply).
- **Errors:**

  | Merchant answer | Kiosk does |
  |---|---|
  | 160201 `qrTokenIsInvalidOrExpired`, 160206 not found, 160208 cancelled | Stay `awaiting_scan`; screen: "Mã đã hết hạn, mở lại mã mới trong app" |
  | 160205 "QR token does not belong to the order owner" (live V2) | Stay `awaiting_scan`; screen: the token is not the member's; use that member's app or the shop QR |
  | 160207 `pointQrAlreadyPaid` | `fetch`; paid only if the order says so |
  | 160209 order not payable, 160210/160211 | `review_required` as other merchant failures |
  | Timeout or unclear answer | `fetch` first; accept another scan only if the order is still unpaid |
  | Not enough Xu, or any other code | Stay `awaiting_scan`; "Không trả được bằng Xu", offer VietQR |
  | WAITER not allowed `self` (permission error) | Fall back to today's shop Xu QR for this and later orders, and log it once |

- **Consent:** the amount is on screen before and while the kiosk waits; holding up the payment QR is
  the guest's consent, as at the counter. Whether the guest's phone asks for confirmation on SELF is
  unknown (verification V2).
- **One attempt, one token:** while a SELF attempt is in flight or its result is uncertain, the Xu
  purpose takes no other token and "Đổi sang VietQR" / the fallback button are locked until a `fetch`
  shows a final state. Every token tried on an order is remembered (in memory, as a hash) for the
  order's life and never POSTed again; a refused token held up again only repeats the screen hint
  ("mở lại mã mới trong app"). Builder-check call.
- **Fallback:** a small "Không quét được? Hiện mã của quán" button switches this order to today's
  shop Xu QR (`pointPaymentType:"qr"`) (owner's decision). Locked while a SELF attempt runs.
- **Voice:** the tool descriptions in `kiosk.py` `TOOLS` (not `kiosk_agents.md`, which is at its
  1700-word limit) tell Trend that a Xu order waits for the guest to show the app's Xu QR to the camera,
  and that "paid" is only what `kiosk_payment` reports (unchanged rule).

### 5. "Camera thiết bị này" (not in this version)

When the session's camera source is `device`, no purpose opens: members use the keypad and Xu uses
today's shop QR, exactly as now.

## Verification with the owner before the code is written

The owner's own Trend account, at the kiosk, one at a time; nothing is printed except lengths, error
codes and order states.

- **V1. Member ID QR = slug.** The scanned 10-character code finds the owner by `GET /user?slug=`.
- **V2. SELF works for NV kiosk (WAITER).** A real small order (≈ 7,000 đ) paid in Xu with the
  scanned token. This takes real Xu; the owner approves it at the time. Record: the merchant's
  answer; whether the order is paid **when initiate returns** or only later (for example after the
  phone confirms); the order's `payment` fields when paid (`paymentMethod`, `statusCode`, `amount`,
  `qrCode`), which `MerchantClient.payment()` checks; what the guest's phone shows. If payment is not
  final when initiate returns, section 4's state machine is revised with the owner before code.
  Also record **which response field carries the numeric error codes** (160201…):
  `MerchantError` keeps only the HTTP status and `message` today, and the error table needs the code.
- **V3. Token lifetime.** Scan a Xu QR, wait 30 s, try it on a new order: expect 160201. Try a used
  token again: expect refusal. This decides whether the 15 s on the app screen is real.
- **V4. Visual load.** Track loop timing with scanning on vs off, during a live session.

If V2 fails with a permission error, section 4 is not built; only the member ID QR ships.

## Goals, non-goals, anti-goals

- **Goals:** a member is attached by showing their ID QR; a Xu order is paid by showing the app's Xu
  QR; both with the C920 and in under ~1 s from holding the code up.
- **Non-goals:** printed membership cards, RFID, the device camera, a live camera preview on screen.
- **Anti-goals:** Xu taken without an order and amount on screen; a token or member ID in a log,
  Codex or the page; a second charge on one order; a scanned code treated as the wrong kind.

## Tests

- Visual: `qr_scan` accepted only from the video owner; events only to it; off after release;
  dedupe window; no event for a remote-source frame.
- Merchant: slug lookup exact match and encoding; SELF body; error code mapping.
- Service: Xu order placed as `awaiting_scan` without `initiate`; one attempt in flight; uncertain
  answer → fetch before any new attempt; paid only from the merchant order.
- Kiosk: purposes switch scanning on/off; routing by purpose; `qr` never reaches `observe()`;
  member found by QR goes through the keypad path.
- Frontend: Xu waiting panel, hint texts and fallback button; member keypad line "hoặc đưa mã QR
  định danh lại gần camera"; `member_scan` sent on keypad open/close.

## Builder's calls (from the builder check, for the owner to glance at)

- Member purpose matches the keypad's own rule (no open order) plus the open keypad.
- One SELF attempt at a time; switches locked until a `fetch` shows a final state; a token tried on an
  order is never POSTed again for that order.
- V2 decides whether section 4 holds as written (payment final when initiate returns) and which
  response field carries the 1602xx codes.

## Live verification results (2026-11-27, owner's own account at the kiosk)

Throwaway probe (`scratchpad/qrspike/probe.py`, not in the repo): C920 at 640×480 + `zxing-cpp`, the
code piped to the probe and never printed; orders created through `Service.checkout` on a copy of the
kiosk DB (the live API never saw them, so no invoice was printed for them). 21,000 đ of the owner's Xu
spent on three 7,000 đ orders, with the owner's approval.

- **V1 passed.** The 10-character "Mã QR của tôi" code found exactly one member by
  `GET /user?role=CUSTOMER&slug=` (the row's `slug` equals the code).
- **V2: SELF works for NV kiosk (WAITER) only on an order owned by the token's user.** On a staff order
  (owner = NV kiosk, no member) `initiate` answered HTTP 400, body
  `{"statusCode": 160205, "message": "QR token does not belong to the order owner", ...}`, twice;
  nothing was charged. On an order created under the member (`member_attached: true`), `initiate`
  answered HTTP 200 in 0.5–0.6 s with `result.statusCode: "completed"`, `paymentMethod: "point"`,
  `amount: 7000`, `qrCode: null`; the next `fetch` (≈1 s) read `status: "paid"`, payment
  `{paymentMethod: "point", statusCode: "completed", amount: 7000, qrCode: null, pointPaymentQr, ...}`.
  **Payment is final when initiate returns.** The numeric error code is the error body's top-level
  **`statusCode`** (an int; a success body also has `statusCode: 200` at the top).
- **V3a (used token) not tested:** after each payment the app shows a new token, so the used one could
  not be shown again; sending one token to two orders would have exceeded the approved amount.
- **V3b: a token read and sent 30 s later was still accepted** (paid). The "Hết hạn sau 15s" on the app
  screen is not enforced at 30 s.
- **V4:** with Task 2.

## Changes after the final review (2026-11-27)

- **Fetch first after a lost or unclear SELF answer.** A 200 whose follow-up read fails or shows the order unpaid
  is treated like a lost answer: re-read (QR_RECHECKS × QR_RECHECK_SECONDS); still unpaid → `xu_self_lost_at`,
  then for at least 30 s and until one successful read shows the order unpaid, SELF, the shop-QR fallback and
  the VietQR switch refuse with `xu_attempt_running` ("Đang trừ Xu, bạn chờ một chút nhé.").
- New hint codes: `xu_checking` ("Đang kiểm tra lần trả Xu, bạn chờ một chút nhé.") for an unclear answer,
  `xu_not_payable` ("Đơn này không trả được bằng Xu. Bạn nhờ nhân viên tại quầy giúp nhé.") for 160209–160211.
- Every merchant call carrying a member slug passes it as `secret=` (no slug in logs).
- `qr_available` is true for an `awaiting_scan` payment, so Trend says the scan sentence (`kiosk_agents.md` rule).

## Live results (2026-11-27, owner's account, Task 7)

- Member ID QR read by the C920 attached the member; a wrong-kind code showed its hint.
- Two member Xu orders paid by the guest's Xu QR (17:10 and 17:13), paid about 1 s after the read; both
  invoices printed. Trend said the scan sentence (paraphrased, correct card) and then the paid notice.
- No slug or token in `.runtime/kiosk-api.log`.
- Shop-QR fallback not exercised live (owner's choice; it uses the existing shop Xu QR path).
- V4 (Visual track loop, same live session): see the scan-preview spec's results.
