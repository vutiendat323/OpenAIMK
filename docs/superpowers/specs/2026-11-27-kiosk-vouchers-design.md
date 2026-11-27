# Kiosk vouchers: member group vouchers, a typed code, points with a voucher — design

Date: 2026-11-27. Status: **approved by the owner 2026-11-27.**

## Intent

The kiosk signs in to the merchant (trendcoffee.net) as staff "NV kiosk" and already serves members
with points and Xu (spec `2026-11-26-kiosk-loyalty-xu-design.md`). The owner now wants the kiosk to
apply the shop's vouchers the way the counter does, so that a guest who is owed a discount gets it
at the kiosk too:

1. A **member in a voucher group** (VIP, staff) gets their group's voucher automatically once they
   give their phone number.
2. A guest who has a **voucher code** (for example the metro-ticket code) **types it on the screen**.
3. A member may use **points and a voucher on the same order**.
4. The shop's **hidden voucher** stays: NV kiosk attaches it silently when no other voucher applies.

Why: today a VIP or staff member, or a guest with the metro code, must go to the counter to get the
discount; the kiosk charges them full price.

## Decisions made by the owner (2026-11-27)

- The hidden voucher stays and NV kiosk applies it automatically. `TestAI`/`Testmon` are inactive
  and out of uses; the owner will set a new code later.
- Points + voucher on one order: **yes**.
- A guest with a voucher code **types/enters the code on the screen**. The kiosk does not take a
  spoken claim ("mình có vé metro") as proof and does not apply a private voucher without its code.
- **The phone number is enough for every group voucher** (owner chose A over B/C): a member's
  group voucher (VIP, staff) is applied automatically once the kiosk finds the member by phone,
  as for points ("như ở quầy"). The owner accepts that anyone who knows a staff or VIP member's
  number gets that member's 20 % on each kiosk order.

- **The guest decides** (owner, 2026-11-27): an applied voucher is a proposal the guest can turn
  off or change, by voice or on screen, before placing. Points stay opt-in as in phase 2 (the guest
  chooses to use them and how many). Nothing is forced on the guest.

## Live facts this design rests on (2026-11-27, NV kiosk token, read-only; no order created)

| Fact | Evidence |
|---|---|
| POS computes **voucher first, then points**: `subtotal = originalSubtotal × (1 − pct) − points` | Paid orders: 35000 → TestAI 10 % → 31500 − 2000 pts = 29500; 35000 − 10 % − 5725 = 25775; 40000 − 20 % − 2000 = 30000; 40000 − 20 % − 28663 = 3337 |
| All live vouchers are `percent_order` | 30 voucher/points orders among the latest 600 |
| Live vouchers: `VIP20%TC` 20 % (`customerType: group`, public, min order 4000), `NHANVIEN20PHANTRAM` 20 % (group, public, max 10 items), `vetaumetro` 10 % (`customerType: all`, **private**), all with `isVerificationIdentity: true`, payment methods incl. `bank-transfer` and `point` | `GET /voucher/specific/public?code=` |
| `POST /voucher/order/eligible` (staff) with the member's `user` slug and the cart returns that member's group voucher; a non-group member and a guest with no user get `[]`; private vouchers are never listed; the public eligible route returns `[]` for all | Probe with owners who used each voucher, and with the owner's test account |
| `POST /voucher/validate {voucher: <slug>, user: <slug>, orderItems}` as NV kiosk: 200 "Voucher has been validated successfully" for a VIP owner; 400 `143434` "User not in user group that can use voucher" for the test account; 422 "Invalid voucher slug" for a bad slug. Validate uses no usage | Probe |
| A voucher is applied by its **slug** in the create payload (`voucher` field of `POST /orders`), not by its code | Hidden voucher on real orders since 2026-11-06 (public route) |
| Orders paid by Xu (`paymentMethod: point`) carry vouchers | `VIP20%TC` orders paid by point |

Not yet seen live: a **staff-route** order created with a group voucher, and a staff-route order with
a voucher and points (see "What the builder verifies first").

## Approaches considered

- **A. In-kiosk business tools (chosen, as in phase 2).** The kiosk server looks up, validates and
  attaches the voucher; Codex and the touch screen call the same server functions; Codex never sees
  merchant tokens or slugs.
- B. Let the POS decide alone (send any typed code, trust the POS amount). Rejected: the kiosk's
  money check must know the expected amount before it shows a QR, and a rejected create costs the
  guest a retry.
- C. Staff applies vouchers at the counter after a kiosk order. Rejected: the QR amount is fixed at
  creation; this is what happens today and is what the owner wants to end.

## Design

### 1. Which voucher an order gets

One voucher per order, chosen when the cart is priced for the guest and again at placing:

1. A **typed code** the POS validated for this cart (and member, if any).
2. Else the **member's group voucher** from `/voucher/order/eligible` (staff) for this cart and
   member; if several, the largest percentage.
3. Else the **hidden voucher**, as today (`hidden_voucher`), now also for orders that use points
   and for Xu orders when the voucher allows `point`.

If both a typed code and a group voucher are valid, the larger discount wins *(my call)*; Trend
says which one was used. Only `percent_order` vouchers are applied; any other type is refused with
"kiosk chưa hỗ trợ loại voucher này" and the guest is invited to the counter *(my call)*.

**Announced vs placed amount** *(my call)*: the voucher and the payable amount the guest heard are
kept with the quote. At placing, the kiosk re-validates the voucher **before** creating the order;
if it no longer applies, nothing is placed and the result says `voucher_dropped` with the new total,
so Trend tells the guest and asks again. After create, a POS amount other than the quoted payable
is `merchant_order_mismatch`, as today.

**Identity rule (live 2026-11-27 11:00).** A voucher with `isVerificationIdentity: true` (all three
live vouchers) works only on an order **owned by a member**: a create with owner NV kiosk (staff
route) or no owner (public route) is refused 400 `143416` "Must verify identity to use voucher"
(nothing is created), and `POST /voucher/validate` needs a customer `user` slug (`INVALID_USER_SLUG`
without one, `143416` with NV kiosk's slug). `TestAI`/`Testmon` have `isVerificationIdentity: false`
and worked with no owner. So:
- A **typed code** is accepted only once the guest is a member. Typed with no member: Trend says
  'Mã này cần tài khoản Trend, bạn đọc hoặc gõ số điện thoại giúp mình nhé.'; a guest with no account
  is invited to the counter (no account creation at the kiosk).
- The **hidden voucher** applies to a non-member order only when its `isVerificationIdentity` is
  false; otherwise only to member orders. The owner should keep the new hidden code with identity off.

**Validation path** *(my call)*: with the staff sign-in and a member, every voucher (typed, group,
hidden) is checked with `POST /voucher/validate` for this cart and member before create. A
non-member order keeps today's public read of the hidden voucher. Without the staff
sign-in there is no group voucher and no typed code (the "Mã giảm giá" button is hidden and
`kiosk_voucher` returns `voucher_unavailable`); the hidden voucher still applies on the public
route, with today's public read.

**Rounding** *(my call)*: exact match only. Menu prices are multiples of 1,000 đ and the live
percentages are 10 % and 20 %, so every live amount is whole.

**Guest choice.** Before placing, the guest can:
- turn the voucher off ("không dùng voucher", or the "Bỏ" button on the voucher line);
- pick another voucher when more than one applies (the screen lists them, largest selected);
- turn it back on.
A declined voucher stays off for this guest's session; it is not offered again unless the guest
asks. With the visible voucher off, the hidden voucher still applies as for any guest *(my call:
it only lowers the price and the guest never sees it)*. Points: unchanged from phase 2 — used only
when the guest says so, amount editable, "Bỏ dùng điểm" cancels before the QR.

### 2. Typed code

- Screen: a "Mã giảm giá" button next to "Tích điểm" in the loyalty block opens an on-screen
  keyboard (letters, digits, `%`), same pattern as the phone keypad. Voice: when the guest mentions
  a voucher, a code or a discount, Trend says "Bạn gõ mã giảm giá trên màn hình nhé" and the tool
  opens the keyboard. Trend never reads or spells a code back.
- Server: `GET /voucher/specific/public?code=` → slug; then `POST /voucher/validate` with the cart
  and the member slug (if any). The POS answer decides; the kiosk does not apply its own group or
  date rules except the type check.
- Errors in Vietnamese from the POS reason: not found, expired/inactive, no uses left, not for your
  group, minimum order not met, not for these drinks. Codes are never logged (mask like phones).
- A code stays for this guest's session until removed or the guest leaves; it is re-validated when
  the cart changes and dropped with a spoken note if it no longer applies.

### 3. Points with a voucher

- Clamp: `points ≤ discounted_total − 1000`, where `discounted_total = total − round(total × pct)`.
- Flow at placing: create with the voucher slug → apply points → fetch → payment → initiate (the
  existing step order; the voucher goes into create).
- Money check (`MerchantClient.payable`): the merchant must echo our voucher slug, keep
  `originalSubtotal` = the listed total, hold the same points, and have
  `subtotal = originalSubtotal − round(originalSubtotal × pct) − points`, where `pct` is the
  applied voucher's own value (replaces the fixed 10 % ceiling). Any other amount stays
  `merchant_order_mismatch`. The QR amount is compared with that payable amount, as today.

### 4. What the guest sees and hears

- Cart: a line "Voucher <title> −<pct> % (−<amount> đ)" with a "Bỏ" button (and the other
  applicable vouchers to pick from) and the total after voucher and points. The
  hidden voucher is shown only as a lower total, as today *(owner to confirm whether to show it)*.
- Trend says the discount from the tool result only: "Bạn được giảm 20 % theo ưu đãi VIP, còn
  X đồng." Never invents a voucher, never promises one before the POS confirms.

### 5. Codex tools and rules

- `kiosk_voucher(action: enter|off|on|choose)`: `enter` opens the screen keyboard (Codex never
  passes a code); `off` turns the applied voucher off; `on` turns it back on; `choose` picks one of
  the listed vouchers by its title. Results carry `voucher {title, percent, discount_vnd}` or a
  reason code.
- `kiosk_checkout` / snapshot results carry the voucher block; descriptions say to announce it and
  to say "voucher không áp dụng được" with the reason when dropped.
- Rules file: one pointer line (word cap < 1700).

### 6. Configuration

- `TREND_HIDDEN_VOUCHER_CODE` in `.runtime/kiosk.env` replaces the hard-coded `TestAI`; empty
  turns the hidden voucher off.

## What the builder verifies first (live, before coding the affected part)

1. A staff-route order with a group voucher: the owner adds the test account to the VIP group on
   the admin page (NV kiosk cannot), the kiosk places one cheap order with `VIP20%TC`, reads
   subtotal/originalSubtotal, then deletes it unpaid.
2. The same with points (1000): subtotal = original − 20 % − 1000.
3. A typed private code (`vetaumetro`) on a staff order with no member: accepted, 10 % off.
4. Rounding on an amount where `pct × total` is not whole, if one exists in the menu with the
   live percentages (else note it untested).
5. One paid acceptance order (owner pays): invoice prints, points earned as the POS computes.
6. Voucher uses on an unpaid order: create with `vetaumetro`, read `remainingUsage`, delete the
   order, read it again. If a deleted order does not give its use back, report it to the owner
   before shipping the typed code (walk-away guests would burn limited uses).

Order of work *(my call)*: verifications 1–3 and 6 run before the code that depends on them. If the
staff route refuses a group voucher at create, or computes voucher and points in another order, the
group voucher and typed code are dropped from this build and only the configurable hidden voucher
(now with points) ships.

## Goals / non-goals / anti-goals

- Goals: the four parts above; correct QR amounts; no extra turn for guests without a voucher.
- Non-goals: creating vouchers, adding users to groups, promotions (`/promotion`), fixed-amount or
  per-product voucher types, spoken codes.
- Anti-goals: a QR for an amount the POS did not compute; a voucher applied that the POS did not
  validate; a code or phone number in logs or spoken back.

## Left to the builder

Keyboard layout, cache times for eligible lookups, exact error mapping from POS reason codes, where
the re-validation hook sits in the cart flow.

## Calls I made (owner, please check)

- Larger discount wins when a typed code and a group voucher both apply.
- Only `percent_order` vouchers.
- The hidden voucher now also applies with points and with Xu (when the voucher allows it).
- The hidden voucher stays invisible except as a lower total.
- If the voucher no longer applies at placing, nothing is placed and Trend asks again.
- One validation path (`/voucher/validate`) for all vouchers when signed in; none but the hidden
  voucher without the staff sign-in.
- Exact amounts only, no ±1 đ.

## Live verification results (2026-11-27 10:58, owner's test account, order deleted unpaid)

One staff-route order (`POST /orders`, owner = the test member, approvalBy = NV kiosk), 1 × Cà Phê
Đen 35,000 đ, `voucher` = the `vetaumetro` slug, description "TEST AI KIOSK - XOA NGAY":

- Verification 3 **passed**: created `pending`, `originalSubtotal` 35,000, `subtotal` 31,500,
  `voucher.code` vetaumetro. A private voucher works on the staff route under a member.
- Verification 2 **passed** (with the private voucher; the group voucher still needs verification
  1): `apply-points 1000` → `subtotal` 30,500 = 35,000 − 3,500 − 1,000, `accumulatedPointsToUse`
  1,000; the member's balance went 1,638 → 638. `cancel-reservation` → 31,500, balance back.
- Verification 6 **passed for an explicit delete**: `remainingUsage` 983 → 982 at create → 983
  after `DELETE /orders/{slug}` (then "Order not found"). Not seen: whether an unpaid order the POS
  drops on its own (observed 2026-11-26) also returns its use.
- `POST /voucher/validate` and `DELETE /orders/{slug}` answer 200 with no `result`; today's
  `_request` treats that as `merchant_invalid_response`, so the builder must accept a 2xx with no
  result for these two calls.
- Verification 1 **passed** (2026-11-27 13:31, test account added to the VIP group by the owner):
  `validate` VIP20%TC → OK (staff voucher still refused); `eligible` lists VIP20%TC; a staff-route
  order 1 × Cà Phê Đen 35,000 with the VIP slug → `subtotal` 28,000, `originalSubtotal` 35,000;
  `apply-points 1000` → 27,000 (balance 1,638 → 638); `cancel-reservation`; `DELETE` → "Order not
  found"; uses 3,699 before and after, balance back to 1,638.
- Still to run: verification 5 (paid acceptance).
