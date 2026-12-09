# Kiosk checkout steps: Xem lại giỏ → Thanh toán → Hoàn tất — design

Date: 2026-11-28. Status: **approved by the owner (2026-11-28).** Not committed.

Terms follow `GLOSSARY.md`. Screen labels are Vietnamese, with English in `frontend/src/translations.ts`.

## Intent

Guests get stuck at the **Giỏ hàng** step: it holds too many choices (owner, 2026-11-28). Today one
panel asks for the drinks and notes, Mang đi / Tại quán and the table, the member keypad and camera
QR, points, the voucher and VietQR / Xu, all before the guest can pay.

The owner wants the industry pattern of a **self-order kiosk** (McDonald's, KFC), not an e-commerce
checkout: few steps, one main decision per step, the shop's offers applied for the guest.

Success: a guest who only wants to pay sees the drinks, Mang đi / Tại quán, the total and one button.
A member sees their discount without looking for it.

## How it works today

- The sidebar (`frontend/src/App.tsx:1006-1030`) has three **tabs**, not a linear flow:
  `cart` "Giỏ hàng", `payment` "Thanh toán / QR", `progress` "Đơn đã đặt". Any tab can be opened.
- `Cart` (`frontend/src/components/Cart.tsx`) renders the lines and notes, Mang đi / Tại quán with
  the table picker, `MemberKeypad` (phone keypad, and the C920 reads a Mã QR định danh while it is
  open), points, `VoucherBlock` and `PayMethodSwitch` (VietQR | Xu).
- The dock button "Đến thanh toán" (`App.tsx:1141-1160`) calls `checkout()` (`App.tsx:472`), which
  **places the order and makes its QR in one action**: with voice through the host (`checkout`
  command), without voice through `POST /api/checkout`. The payment method must therefore be known
  before the order is placed (`service.py` `checkout`, `payment_method` argument).
- After placing, the `payment` view shows `CheckoutResult` (`components/OrderDialogs.tsx:143`):
  "THANK YOU!", then `PaymentQr`, a summary and a "CHECK" button to `progress`. The guest reads
  "thank you" while the order is **not paid yet**.
- `ProgressPanel` (`components/ProgressPanel.tsx`) lists **this guest's** orders (session token; it
  remounts at guest reset) with lines, total, QR and refreshes every 15 s.
- Voice: `kiosk_cart`, `kiosk_checkout`, `kiosk_payment`, `kiosk_progress` select the views
  (`trendcoffee/kiosk.py` `SCREEN_TOOLS`). Before placing, Trend asks one question that may combine
  the voucher, the points offer and the payment method (`kiosk_checkout` description, `points_offer`).
- Points default to 0 (`state.ts` `pointsUsed: 0`); the voucher with the largest % is chosen for a
  member automatically (`docs/workflows/merchant-checkout.md`, Vouchers).
- Constraints from the shop: the member must be attached **before** the order is placed (the order
  owner cannot change); points and voucher are fixed before the QR; after a QR only Xu → VietQR is
  allowed.
- The kiosk has **no RFID reader**: a member is found by phone (keypad or voice) or by the Mã QR
  định danh shown to the C920.

## Goals

1. Three linear steps: **Xem lại giỏ → Thanh toán → Hoàn tất**.
2. Xem lại giỏ keeps only: the lines and notes, Mang đi / Tại quán (and the table), one collapsed
   row **"Thành viên & ưu đãi"**, the total and the button.
3. Thanh toán holds the VietQR / Xu choice, then the QR and its status.
4. Hoàn tất appears **only after the shop confirms payment**, and holds what "Đơn đã đặt" holds today.

## Non-goals

- No change to the shop calls, the money rules, member lookup, points or voucher logic.
- No change to what voice tools decide or to `trendcoffee/kiosk_agents.md` (1698 of 1700 words).
  The host may change **which view it shows** (owner, 2026-11-28; see Voice and screen).
- No change to when a guest session ends (camera leave, idle, Hủy).
- Making member functions work without voice: that is the separate draft
  `2026-11-28-kiosk-touch-session-design.md`. This design only moves where they are shown.
- No visual restyle beyond the changed parts (colors, fonts, the menu stay).

## Anti-goals

- A step that adds a tap for a guest who only wants to pay VietQR, beyond the method choice
  (the only other tap: Xác nhận, when the tapped method changes the total).
- An order placed at a total the guest did not see on screen or hear from Trend.
- "Thank you" or "Hoàn tất" shown before `kiosk_payment` / `PaymentQr` reports `paid`.
- The screen and Trend's voice describing different steps.

## Approaches

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | Keep the sidebar and dock; turn the three tabs into three linear steps and move content between them | Smallest change; keeps the project rule "the checkout dock stays full width; cart and checkout results remain in the sidebar" (`docs/workflows/kiosk-project-rules.md`) |
| B | Full-screen wizard pages, like a classic kiosk | Closest to McDonald's, but breaks that rule, hides the menu while voice may still add drinks, much larger change |
| C | Only collapse sections inside the current Giỏ hàng | Least work, but keeps "THANK YOU" before payment and the method choice in the cart |

Owner decisions (2026-11-28): Mang đi / Tại quán **stays in Xem lại giỏ** (not before the menu);
VietQR / Xu **moves to Thanh toán**; the last step becomes **Hoàn tất** using the kiosk
**order confirmation** pattern, not an e-commerce "My orders" button; members use the pattern
**identify → auto-apply the best offer → let the guest change it** (smart defaults + progressive
disclosure).

## Design

### Step bar

The three entries keep their place in the sidebar, relabelled and in order:
`Xem lại giỏ` (ShoppingCart) → `Thanh toán` (QrCode) → `Hoàn tất` (ClipboardCheck or similar).
The current step is highlighted, earlier steps show as done.
*Builder's call (proposed):* before an order is placed, only Xem lại giỏ is clickable, plus Thanh
toán once the cart is ready; after placing, Xem lại giỏ is read-only (placed orders are locked) and
Hoàn tất opens once paid. Internal view ids (`cart`, `payment`, `progress`) may stay, so voice tools
keep working.

### 1. Xem lại giỏ

```
Khách thường                         Thành viên (after identify)
┌───────────────────────────┐        ┌────────────────────────────────┐
│ 2x Cà phê sữa   58.000đ   │        │ 2x Cà phê sữa       58.000đ    │
│ [Mang đi] [Tại quán]      │        │ [Mang đi] [Tại quán]           │
│ ▸ Tôi là thành viên       │        │ ★ Thành viên ···123     [Đổi]  │
│                           │        │   Voucher VIP −20%  −11.600đ   │
│ Tổng: 58.000đ             │        │   ○ Dùng 1.200 điểm            │
│ [ Đến thanh toán ]        │        │ Tổng: 46.400đ                  │
└───────────────────────────┘        └────────────────────────────────┘
```

- Lines, per-cup notes and the order note as today.
- Mang đi / Tại quán and the table picker as today (same validation in `checkout()`).
- **"Thành viên & ưu đãi" row**, collapsed by default:
  - No member: "Tôi là thành viên" opens the existing Tích điểm keypad (and with it the camera
    member QR). Nothing else is shown.
  - Member attached: one summary block: the member label, the applied voucher and its amount, a
    points switch "Dùng N điểm" (**off by default**, as today), and [Đổi], which opens the voucher
    choice, typed code and "Không phải tôi".
  - A voucher that applies without a member (the hidden voucher) shows as one line in the summary.
  - When member functions are unavailable (`loyalty` false today), the row is hidden.
- `PayMethodSwitch` leaves this step.
- The dock button "Đến thanh toán" **goes to Thanh toán; it no longer places the order.**

### 2. Thanh toán

> **Changed by the owner later on 2026-11-28: KFC-style layout.** Title "Thanh toán" with a
> "Quay lại giỏ" pill, the label "Chọn cách thanh toán", a radio list (VietQR, Xu in the Trend
> app), the live total, and one wide rounded **Đặt đơn** button. Selecting a method only sets it
> on the host; Đặt đơn places. A total the method changed is named in a note above the button
> (old → new, and the voucher it dropped), so the guest sees the total before placing. This
> replaces the one-tap placing and the separate Xác nhận panel described below.

```
Before placing                       After placing
┌───────────────────────────┐        ┌───────────────────────────┐
│ Tổng: 46.400đ             │        │ [ QR ]   46.400đ          │
│ [  Chuyển khoản VietQR  ] │        │ Quét bằng app ngân hàng   │
│ [  Xu trong app Trend   ] │        │ Còn 4:32                  │
└───────────────────────────┘        └───────────────────────────┘
```

- Two large buttons. VietQR is first (the default for a plain voice "yes").
- **A tap places the order with that method only if the total stays the one shown** (owner,
  2026-11-28, option 1b). The voucher depends on the method (`kiosk.py` `_voucher_key_now`), so Xu
  can drop it. When the total for the tapped method differs from the total on screen, nothing is
  placed: the step shows "Tổng tiền thay đổi", the old and new total and why (e.g. the voucher does
  not apply to Xu), with **Xác nhận** (places) and **Chọn lại**. The extra tap happens only then.
  Today a screen tap skips `total_changed` and `points_offer` (`kiosk.py` `_touching`, "the screen's
  pay button shows it already"); with this step the screen does show it, so that assumption holds
  again once this confirm exists.
- **No host session** (no Xu, no member functions; `POST /api/checkout` sends no method): there is
  nothing to choose, so "Đến thanh toán" places the order with VietQR at once and shows its QR
  (builder's call, 2026-11-28).
- **Xu without a member:** under the Xu button one line: "Muốn tích điểm? Quay lại Xem lại giỏ, bấm
  Tôi là thành viên trước." (the member cannot be attached after placing; builder's call).
- After placing: the current `PaymentQr` (VietQR QR, the shop's Xu QR, or "show your Xu QR to the
  camera" for `awaiting_scan`), its countdown, and the Xu → VietQR switch, as today.
- No "THANK YOU" on this step.
- Voice: `kiosk_checkout` with a method places and shows this step with the QR, as today.
  `kiosk_payment` opens this step.
- Errors that send the guest back today (`navigate('cart')` in `checkout()`) return to Xem lại giỏ.
- **Orders that are not paid stay here** with their status text: pending QR, `expired`,
  `cancelled`, `rejected`, `review_required`, `uncertain` (`PaymentQr.tsx`), and an earlier unpaid
  order while the guest builds a new one (builder's call, 2026-11-28).

### 3. Hoàn tất

```
┌───────────────────────────────┐
│ ✓ Đã thanh toán               │
│ Thẻ rung số 12                │
│ Lấy thẻ tại đế và bill        │
│ 2x Cà phê sữa      58.000đ    │
│ ▸ Đơn trước (1)               │
└───────────────────────────────┘
```

- Opens by itself when the payment status becomes `paid`.
- Shows the paid order first: "Đã thanh toán", the vibrating card number and how to collect it
  (today's `PaymentQr` paid caption "Lấy thẻ tại đế và bill"), the lines and total.
- Below it, collapsed, this guest's other orders in this session, from today's `ProgressPanel`
  data (same 15 s refresh). This replaces the separate "Đơn đã đặt" tab.
- `kiosk_progress` (voice "đơn của tôi đâu") opens this step.
- `CheckoutResult`'s "THANK YOU!" and "CHECK" move here or go away; the summary is not repeated on
  Thanh toán.
- A local-queue order (`!order.merchant`, no QR, "Đã lưu yêu cầu") has no payment step: it goes
  straight to Hoàn tất with "Đã lưu yêu cầu" instead of "Đã thanh toán" (builder's call).

### Voice and screen

The owner allows `trendcoffee/kiosk.py` to change which view it emits (2026-11-28); what the tools
decide stays the same:

- While Trend asks its one pre-payment question (a held cart with "VietQR hay Xu?", `points_offer`,
  `total_changed`), the host shows **Thanh toán** (`payment` view) with the choices.
- `kiosk_progress` ("đơn của tôi đâu") shows **Hoàn tất** when the guest's newest order is paid or a
  local-queue order, else **Thanh toán**.
- `kiosk_cart` keeps showing Xem lại giỏ; `kiosk_payment` and `kiosk_checkout` keep showing Thanh
  toán.

## Constraints

- Project rules in `docs/workflows/kiosk-project-rules.md` (dock full width; results in the
  sidebar; QR inline; stable checkout ids on retries; per-cup and whole-order notes kept).
- Voice and screen must agree: Trend's one pre-payment question (voucher, points, method) stays; the
  screen shows the same choices on Thanh toán / in the member row.
- `trendcoffee/kiosk_agents.md` has 2 words left; any agent wording change goes in `kiosk.py` tool
  descriptions.
- Shared working tree: the touch-session draft also changes `Cart.tsx`, `App.tsx` and `state.ts`.
  Whichever lands second rebases on the other; this design works with and without a host session.
  Never commit another session's hunks.
- Clickable demo of this design (illustration data, no API):
  https://claude.ai/artifact/W5LMLkpJWdiKRNqCtXpAPt
- Frontend checks: `npm test`, `typecheck`, `lint`, `format:check`, `build` in `frontend/`.

## Left to the builder

- Exact component split (e.g. a new `MemberOffers` row component, a `PayMethodStep`, a `DoneStep`).
- Icons, spacing and the done/current styling of the step bar.
- How long Hoàn tất stays before the existing session-end rules take over (unchanged rules apply).
- How the page learns the total for the tapped method before placing (e.g. set the method on the
  host, read the new `payableVnd`, then confirm or place).
- Tests: the step order, "Đến thanh toán" not placing (with a host session), the method tap placing
  once when the total is unchanged and asking Xác nhận when it changed, Hoàn tất only on `paid` (or
  local queue), voice tools opening the right step.
