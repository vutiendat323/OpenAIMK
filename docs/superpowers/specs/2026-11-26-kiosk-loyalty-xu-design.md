# Kiosk as "NV kiosk": member points, Xu payment and best-seller suggestions — design

Date: 2026-11-26. Status: **approved by the owner 2026-11-26**; live verifications started the same day.

## Intent

The kiosk already signs in to the merchant (trendcoffee.net) as the shop's own staff account
"NV kiosk" (role WAITER). Phase 1 shipped on 2026-11-26: staff orders and the staff payment route
(`trendcoffee/merchant.py` `StaffLogin`, see `docs/PROGRESS.md`). The owner now wants Trend, the
kiosk agent (Codex native voice), to serve a guest the way a counter employee does, with real
write access on the POS. There are three parts:

1. **Pay by VietQR or by Xu.** The guest chooses the bank-transfer QR (today's only way) or the
   shop's Xu QR. Xu is the coin wallet in the guest's Trend account. The guest scans the Xu QR with
   their own phone, and the Xu comes off the account that scans.
2. **Member and points.** A guest with an existing Trend account gives their phone number, by voice
   or by typing it on an on-screen keypad. The kiosk finds the account, places the order under it
   so the guest earns loyalty points ("điểm tích lũy"), and tells the guest their points. The guest
   may also spend points on the order.
3. **Advice and suggestions** from the week's best sellers and, for a recognised member, from that
   member's own recent orders.

Why: the owner wants the kiosk to sell and serve "like NV kiosk", not like an anonymous guest page.

## Decisions made by the owner (2026-11-26)

- Approach **A**: business tools inside the kiosk server, with real writes (place under a member,
  spend points, switch payment method). Codex never holds the merchant token or calls raw merchant
  routes. The touch screen uses the same server functions as the voice.
- Writes on the POS are approved (POST/PATCH/DELETE). Tools are not limited to reading.
- The guest gives the phone **by voice or on an on-screen keypad**.
- **No new accounts.** A guest without an account buys as today. The kiosk is not a sign-up point,
  and `POST /user` is not used.
- The focus is members, points, VietQR/Xu and best sellers. **Out of scope:** vouchers and
  promotions (none are live; 6 of 200 recent orders used a voucher), drink-ready status (the
  counter never updates chef orders: 199/199 were `pending`) and stock (not tracked).

## Live facts this design rests on (2026-11-26, NV kiosk token; test orders deleted)

| Fact | Evidence |
|---|---|
| Member search: `GET /user?role=CUSTOMER&phonenumber=…` matches a **substring** (the last 4 digits found a member). | live |
| Member record: `slug`, names, `accumulatedPoint.totalPoints`, `membershipCard`. 24 of the 50 newest members have points (max 14,950). | live |
| Points: `GET /accumulated-point/user/{slug}/points`; spend `POST /accumulated-point/order/{orderSlug}/apply-points {pointsToUse}`; undo `POST …/cancel-reservation`; history types `add/use/reserve/refund`. | bundle; read live; **spending not yet tried live** |
| A member's orders: `GET /orders?owner={slug}`. | live |
| **The owner cannot change after creation.** `PATCH /orders/{slug}` answers 200, but `owner` stays the same (also after payment initiation). The member must be known **before** `POST /orders`. | live |
| WAITER may take payment by `bank-transfer` and `point` (SPA `VZe`). | bundle |
| Xu QR: `POST /payment/initiate {orderSlug, paymentMethod:"point", pointPaymentType:"qr"}` returns 200 and puts a **PNG data image in `payment.qrCode`**, the same field as VietQR. `payment.paymentMethod` becomes `point`, `statusCode` is `pending`, and `amount` is the order total. | live |
| Switching method on one order (Xu → VietQR → Xu) works, each time with 200 and a new QR. | live |
| Xu is a separate balance from loyalty points ("Mất điểm tích lũy và xu còn lại"). An order paid in Xu still earns points. Xu payment needs a customer account on the scanning phone. | bundle strings |
| Best sellers: `GET /product-analysis/top-sell/branch/{branch}?type=day&startDate&endDate` returns `totalQuantity` and `product`. This week: Cà Phê Sữa, Cà Phê Đen, Nước Dừa, Trà Lựu Nhãn, Matcha Latte. | live |
| Recent orders: 186/200 had owner = the staff member, 8 a named member, 6 the public guest. Payment methods: 130 bank-transfer, 50 cash, 17 card, 3 point. | live |
| **Points are credited on payment**, with no "complete" step. Eight paid member orders each got an `add` row 0–150 s after payment: bank transfer, card and cash. Each earned **5 % of the subtotal** (35,000 → 1,750). History rows carry `type, points, lastPoints, orderSlug, createdAt`. | live (read) |
| Spending points on a real order (ref 36655, subtotal 170,000, 3,000 points): `reserve 3000` → `refund 3000` → `reserve 3000` (re-applied) → on payment `use 3000` and `add 8500`. Points are earned on the subtotal after points (36655: original 173,000, 3,000 points, subtotal 170,000, earned 8,500). 1 point = 1 đ. | live (read) |

## Approaches considered

- **A. Kiosk business tools with writes (chosen).** Each capability is a server function used by a
  Codex tool and by the touch UI. The screen, the local order record and payment polling stay in
  step with the POS.
- **B. One open tool `kiosk_merchant(method, path, body)` limited by a list of allowed routes.**
  Rejected: the POS and the screen drift apart, touch guests cannot use it, and a guest could talk
  Codex into reading someone else's data or deleting orders.
- **C. A for the three parts plus B read-only.** Rejected: one more path to keep safe, and nothing in
  the three parts needs it.

## Design

### 1. Member at the kiosk

- **When:** before the order is placed (the owner cannot change later). A member found after
  placing does not move the placed order. Trend says the points start with the next order. *Builder's call
  allowed:* if the placed order is unpaid **and** has no payment initiated yet, it may be re-created
  under the member. Never re-create once a QR exists, because the guest may already have paid it.
- **Input:** voice (`kiosk_customer(phone=…)`) or a "Tích điểm" button in the checkout dock that
  opens a digits-only keypad (10 digits, Vietnamese mobile format `0[35789]\d{8}`).
- **Matching:** query the POS, then keep only a member whose `phonenumber` equals the 10 digits
  exactly. If there is no exact match, the result is "no account" and nothing else is said. Never
  list other matches.
- **What the guest sees and hears:** a masked name (first given name, or "Thành viên ···456" when it
  is missing) and the current points. Never the full phone number or the surname, and Trend never
  reads the number back in full.
- **Session state:** the member (slug, masked label, points) belongs to the guest session. It
  goes on a new guest, on "Không phải tôi" or "Bỏ" on screen, or on `kiosk_customer(action="forget")`.
  The phone number is not stored, only the slug. It is not logged.
- **Order:** `create` sends `owner = member slug` (`approvalBy` stays NV kiosk). The local order
  record keeps `member` (slug and label) for the monitor and later checks.

### 2. Spending points (member only)

- **Decided before the QR appears, never after.** The guest chooses points (and the payment method,
  part 3) while the cart is held, before placing. One checkout call then does create (owner = member)
  → `apply-points` → initiate. This avoids two problems: re-initiating over a QR the guest may already
  have paid, and Codex having to learn about a later screen tap (notes to the voice were removed and
  `inject_items` never reaches it).
- Voice: `kiosk_points(action="use", points=N|"all")` / `action="cancel"` sets the choice on the held
  cart. Touch: a "Dùng điểm" switch under the total, shown only for a member with points. Under the
  ask-before-paying rule, Trend's single question before placing may mention the points once: "Bạn có
  N điểm, có muốn dùng không ạ?". Trend asks only when the member has points.
- Once the QR exists, points cannot change. Trend says "đơn này đã chốt" as for other changes.
- The amount shown and validated (`payable`) follows the merchant's total after points. The exact
  field (`payment.amount` vs `subtotal - accumulatedPointsToUse`) is verification 1 below.
- The phone number alone is enough to spend points, as at the counter ("Answered by the owner" 1).

### 3. VietQR or Xu

- `kiosk_checkout(..., method="vietqr"|"xu")` and `kiosk_payment(method=…)`. The guest picks before
  placing (voice: "trả bằng xu"; touch: "VietQR | Xu" switch in the checkout dock). The default is
  VietQR (today's behaviour).
- **Switching after the QR is shown:** never away from a VietQR, because a bank transfer to a
  replaced QR cannot be refused. From a Xu QR to VietQR is allowed only if verification 4 shows the
  replaced Xu QR is rejected when scanned. Otherwise no switching after the QR either.
- Xu is offered to everyone. A member does not need to be recognised, because the scanning account
  pays. Trend explains it briefly: "Bạn mở ứng dụng Trend trên điện thoại và quét mã này để trả
  bằng xu."
- Validation: `payment.paymentMethod` must equal the method the kiosk initiated (`bank-transfer` or
  `point`), and `amount` must equal the payable total. Paid means `statusCode == "completed"` or the
  order is `paid`, for both methods. The invoice worker is unchanged: it waits for completed payment
  and the official PDF.
- The 15-minute expiry and polling are unchanged for both methods.

### 4. Advice and suggestions

- `kiosk_menu(sort="best_sellers")` orders the catalog by this week's POS quantities (last 7 days,
  cached about 10 minutes) and marks the top 5 as `best_seller: true`.
- `kiosk_customer` returns the member's **usual items**: the 3 most frequent menu items in their last
  20 merchant orders that are still on the menu. Trend may suggest them ("Lần trước bạn hay uống
  …"). The usual items are only said aloud to the guest who gave the number.
- Trend's rules: suggest at most 2 drinks per turn, from best sellers or usual items. Never invent
  popularity. "Bán chạy" is said only for items marked by the POS data.

### 5. Codex tools and rules (summary)

| Tool | Does |
|---|---|
| `kiosk_customer(phone?, action="find"\|"forget")` | Find and attach a member to this guest session (before ordering). Returns `{found, label, points, usual_items}` or `{found:false}`. |
| `kiosk_points(action="use"\|"cancel", points?)` | Set or clear spending points on this guest's held cart (before placing). |
| `kiosk_checkout(..., method?)`, `kiosk_payment(method?)` | VietQR or Xu; switching re-initiates. |
| `kiosk_menu(sort="best_sellers")` | Best-seller order with POS evidence. |

`trendcoffee/kiosk_agents.md` gets short rules for these: when the guest mentions points, an account
or a phone number, call `kiosk_customer`; never read the phone back; say points only from tool
results; offer Xu when the guest asks how to pay or mentions Xu or the app. Trend does **not** ask
every guest for a phone number. *(My call; see "Calls I made".)*

### 6. Safety and privacy

- The token and password never reach Codex. A phone number that the guest **speaks** reaches Codex
  as the tool argument and stays in the Codex rollouts (`.runtime/codex-home`). This follows the
  owner's 2026-11-25 decision to keep rollouts unredacted (names there already). The kiosk's own
  logs, the API log and the monitor (`scripts/kiosk_sessions.py` prints tool arguments) must show the
  number masked (`···456`). A number typed on the keypad never goes to Codex: the tool result says
  only that a member was attached. Codex sees only the masked label, points and usual items of the
  member this guest named.
- The tools only act on the current guest session's own order and member. There are no tools to
  delete orders, list customers or read other members.
- POS failures: member lookup or best sellers failing gives "không tra được lúc này" and the sale
  continues without them. A failed Xu initiation falls back to offering VietQR.

## What the builder verifies first (live, before coding the affected part)

1. **Spending points end to end.** With the owner's test account ("Answered by the owner" 2; never a real guest),
   check how `apply-points` changes `subtotal`, `accumulatedPointsToUse` and `payment.amount`, the
   point-to-VND rate, the minimum and maximum, and that `cancel-reservation` restores the points. Do
   this before writing `payable` rules for points.
2. **Xu paid state.** On the owner's 7,000 đ Xu payment ("Answered by the owner" 2), record `statusCode`
   and `status`, confirm the invoice PDF exports, and confirm that points are credited.
3. Whether `GET /user` for a member includes the Xu balance. It is not shown today and is not needed
   for paying.
4. **A replaced Xu QR is dead.** Initiate Xu, switch to VietQR, and have the test account scan the old
   Xu QR. It must be refused ("Không tìm thấy QR thanh toán xu" or similar). If not, no switching
   after a QR.
5. **Deleting an unpaid order releases reserved points** (expect a `refund` row). The kiosk relies on
   this when a guest walks away from an order that has points on it.

## Goals / non-goals / anti-goals

- **Goals:** a member earns points on kiosk orders; any guest can pay in Xu; Trend suggests from real
  best sellers and the member's own habits; voice and touch both work.
- **Non-goals:** creating accounts, vouchers, promotions, drink-ready status, stock.
- **Anti-goals:** showing or saying another person's data; changing points or method under a VietQR the guest may have paid;
  re-creating an order after a QR exists; Trend pressing every guest for a phone number.

## Left to the builder

File layout and names; caching details; the keypad's look (it follows the existing checkout dock);
test fixtures (`httpx.MockTransport`, never the real shop, except the verification steps above);
the exact Vietnamese wording within the rules above.

## Calls I made (owner, please check)

1. Trend does not ask every guest for a phone number; the "Tích điểm" button and the guest's own
   mention start it.
2. Points and payment method are chosen before the QR appears; after that only a Xu→VietQR switch is
   possible, and only if verification 4 passes.
3. The name shown is masked (first given name only), and the phone number is never shown or read back.
   A spoken number stays in the Codex rollouts, as names do today; everything else is masked.
4. A member given after the order is placed only counts from the next order. One exception: an order
   with no payment initiated yet may be re-created.
5. Xu is offered to every guest, and VietQR stays the default.

## Answered by the owner (2026-11-26)

1. **A phone number is enough, as at the counter.** With the exact 10-digit number a guest earns
   points, sees the points and may spend them. No OTP or second check. The owner accepts the risk
   that someone who knows a member's number could spend that member's points.
2. **Test account for the verifications:** the owner's own member account (CUSTOMER, slug
   `a1b2c3d4e5`, 1,288 points on 2026-11-26; the number was given in chat and is not recorded
   here). **The owner scans the Xu QRs** with their phone. Verifications 1, 2, 4 and 5 run with the
   owner present, before the points and Xu code is written. Verification 2 is a real 7,000 đ order
   paid in Xu.

## Live verification results (2026-11-26, owner's test account, owner scanning)

All four checks passed. These results now fix the rules above.

1. **Spending points.**
   - `apply-points {pointsToUse:1000}` on a 7,000 order sets `subtotal` 6,000, keeps
     `originalSubtotal` 7,000 and `accumulatedPointsToUse` 1,000. The member's balance drops at once
     (a `reserve` row).
   - A VietQR initiated afterwards has `payment.amount` 6,000. **1 point = 1 đ.**
   - `cancel-reservation` **after** initiation puts `subtotal` back to 7,000, but `payment.amount`
     stays 6,000: the order and its QR disagree. This confirms the rule: points never change once a
     QR exists. The payable amount is `payment.amount`, which must equal `subtotal`.
2. **Xu paid state** (order ref 36709, slug `396a07d7e8`, 7,000 đ, paid 15:56:56).
   - The order shows `status: paid` and `payment` `point / completed / completed / 7000`.
   - `invoice` is present (`paymentMethod: point`). The chef order was created at payment.
   - `/invoice/export/public` returns the PDF.
   - The member got `add 350` (5 %) at the same second.
   - The guest's phone shows "Xác nhận trả xu" with the order slug, wallet balance and "Điểm tích lũy
     của đơn sẽ được cộng cho bạn".
   - The Xu wallet (259,725) and the loyalty points (1,288) are separate balances.
4. **A replaced Xu QR is dead.** Initiate Xu, then switch to VietQR. Scanning the old Xu QR shows
   that the payment was cancelled ("đã bị hủy"). Switching from Xu to VietQR after the QR is shown is
   therefore allowed. Switching away from VietQR stays forbidden.
5. **Deleting an unpaid order releases reserved points.** The balance returns at once (1,288).
   The order's point rows disappear with it.

Also seen:
- An unpaid test order (slug `a6fc312034`, created 15:05, VietQR initiated) was gone ("Order not
  found") by about 15:43 without any delete from the kiosk. A second unpaid order still existed after
  10 minutes. The POS (or staff) removes unpaid orders at some point; the exact rule is unknown. The
  kiosk must treat "Order not found" on its own unpaid order as final: stop polling, and say the order
  was cancelled. This is also the open handoff item about the poller that never stops.
- Not checked: whether `GET /user` shows the Xu balance (not needed).
