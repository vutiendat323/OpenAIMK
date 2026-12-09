# Kiosk checkout steps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the kiosk sidebar's three tabs into three linear steps, Xem lại giỏ → Thanh toán → Hoàn tất, with fewer choices in the cart.

**Architecture:** Pure step logic goes in a new `frontend/src/checkoutSteps.ts` (tested without React). Three components change or are added: a member row in the cart, a payment method step, and the Hoàn tất panel. `App.tsx` wires them to the existing `dispatch`, `checkout()` and navigation. The host (`trendcoffee/kiosk.py`) changes only **which view it emits**.

**Tech Stack:** React 19, TypeScript, Vite and Vitest (`renderToString` tests) in `frontend/`; Python 3.12 with pytest in `trendcoffee/`.

**Spec:** `docs/superpowers/specs/2026-11-28-kiosk-checkout-steps-design.md` (approved 2026-11-28). Demo: https://claude.ai/artifact/W5LMLkpJWdiKRNqCtXpAPt

## Global Constraints

- **Step labels** (vi, then en in `frontend/src/translations.ts`): `Xem lại giỏ` / `Review cart`, `Thanh toán` / `Payment`, `Hoàn tất` / `Done`.
- **View ids stay** `cart`, `payment`, `progress` (`frontend/src/navigation.ts`); voice tools and tests use them.
- **Points switch** is off by default (`pointsUsed: 0`). Do not change voucher choice, points, money or shop calls.
- **`trendcoffee/kiosk_agents.md` must not change** (1698 of 1700 words). Agent wording goes in `kiosk.py` tool descriptions.
- **Style:** Prettier with single quotes, no semicolons, 100 columns. Ruff with 100 columns. React components PascalCase.
- **Do not commit** unless the owner asks. The working tree is shared: never stage, revert or reformat another session's hunks. The touch-session draft (`2026-11-28-kiosk-touch-session-design.md`) also edits `Cart.tsx`, `App.tsx` and `state.ts`. Rebase on it if it lands first.
- **Before `npm run build`:** run `.venv/bin/python scripts/kiosk.py status`. The build removes `trendcoffee/static/kiosk-assets`, so do not build while a guest is being served.

## Review Focus

1. **A double tap on a method button** places one order, not two. Test: Task 1, `tapMethod` ignores a tap while one is pending.
2. **Voice empties the cart while a method change is pending:** the host state arrives with `payableVnd: null`, nothing is placed and the pending tap clears. Test: Task 1.
3. **Voice adds a drink while the guest is on Thanh toán:** the total at tap time differs from the host's new total, so the page asks Xác nhận and does not place. Test: Task 1.
4. **The shop confirms payment of order 1 while the guest builds order 2:** the paid notice must not pull them away from Xem lại giỏ. Test: Task 1, `acceptsView`.
5. **The guest leaves (session reset) while the confirm panel is open:** the next guest sees no confirm and nothing pending. Test: Task 1, the `reset` path.

---

### Task 1: Step logic (`checkoutSteps.ts`)

**Files:**
- Create: `frontend/src/checkoutSteps.ts`
- Test: `frontend/src/checkoutSteps.test.ts`

**Interfaces:**
- Consumes: `SidebarView` from `./navigation`; `Order`, `PaymentMethod` from `./types`.
- Produces:
  - `STEP_LABELS: Record<SidebarView, string>` = `{ cart: 'Xem lại giỏ', payment: 'Thanh toán', progress: 'Hoàn tất' }`
  - `stepStatus(i: { view: SidebarView; cartReady: boolean; awaitingPayment: boolean; hasDone: boolean }): Record<SidebarView, { current: boolean; done: boolean; enabled: boolean }>`
  - `isDoneOrder(o: Order): boolean`: `o.payment_status === 'paid' || !o.merchant`
  - `doneOrders(orders: Order[]): { latest: Order | null; earlier: Order[] }`: keeps only done orders, in the given order (newest first, as `/api/progress` returns them)
  - `type DockAction = 'need_fulfillment' | 'go_payment' | 'checkout' | 'show_payment' | 'show_progress'`
  - `dockAction(i: { voiceActive: boolean; cartCount: number; cartReady: boolean; success: Order | null }): DockAction`
  - `type MethodTap = { pending: { method: PaymentMethod; shownTotal: number } | null; confirm: { method: PaymentMethod; from: number; to: number } | null }`; `initialMethodTap: MethodTap`
  - `tapMethod(s: MethodTap, i: { method: PaymentMethod; current: PaymentMethod; shownTotal: number }): { next: MethodTap; effect: 'place' | 'set_method' | 'none' }`
  - `hostStateArrived(s: MethodTap, i: { paymentMethod: PaymentMethod; payableVnd: number | null }): { next: MethodTap; effect: 'place' | 'none' }`
  - `acceptsView(view: string, i: { orderId?: string; cartCount: number }): boolean`

- [ ] **Step 1: Write the failing tests** in `frontend/src/checkoutSteps.test.ts`:

```ts
const order = (o: Partial<Order>) => ({ id: 'o1', lines: [], total_vnd: 0, fulfillment: 'takeaway', table_label: null, notice: '', status: 'submitted', payment_status: 'unverified', created_at: '', delivery: '', ...o }) as Order

it('labels the three steps', () => expect(Object.values(STEP_LABELS)).toEqual(['Xem lại giỏ', 'Thanh toán', 'Hoàn tất']))
it('marks earlier steps done and locks the cart while an order waits for payment', () => {
  const s = stepStatus({ view: 'payment', cartReady: false, awaitingPayment: true, hasDone: false })
  expect(s.cart).toEqual({ current: false, done: true, enabled: false })
  expect(s.payment).toEqual({ current: true, done: false, enabled: true })
  expect(s.progress).toEqual({ current: false, done: false, enabled: false })
})
it('opens Thanh toán only for a ready cart', () => {
  expect(stepStatus({ view: 'cart', cartReady: false, awaitingPayment: false, hasDone: false }).payment.enabled).toBe(false)
  expect(stepStatus({ view: 'cart', cartReady: true, awaitingPayment: false, hasDone: false }).payment.enabled).toBe(true)
})
it('keeps paid and local-queue orders for Hoàn tất, newest first', () => {
  const paid = order({ id: 'p', payment_status: 'paid', merchant: { state: 'ok' } })
  const unpaid = order({ id: 'u', merchant: { state: 'ok' } })
  const local = order({ id: 'l' })
  expect(doneOrders([unpaid, paid, local])).toEqual({ latest: paid, earlier: [local] })
  expect(doneOrders([unpaid])).toEqual({ latest: null, earlier: [] })
})
it('dock: voice goes to Thanh toán, no voice places VietQR at once', () => {
  const base = { cartCount: 2, cartReady: true, success: null }
  expect(dockAction({ ...base, voiceActive: true })).toBe('go_payment')
  expect(dockAction({ ...base, voiceActive: false })).toBe('checkout')
  expect(dockAction({ ...base, voiceActive: true, cartReady: false })).toBe('need_fulfillment')
  expect(dockAction({ voiceActive: true, cartCount: 0, cartReady: false, success: order({ merchant: { state: 'ok' } }) })).toBe('show_payment')
  expect(dockAction({ voiceActive: true, cartCount: 0, cartReady: false, success: order({ payment_status: 'paid', merchant: { state: 'ok' } }) })).toBe('show_progress')
})
it('tapping the current method places at once', () => {
  expect(tapMethod(initialMethodTap, { method: 'vietqr', current: 'vietqr', shownTotal: 46400 }).effect).toBe('place')
})
it('tapping the other method sets it and waits for the host total', () => {
  const r = tapMethod(initialMethodTap, { method: 'xu', current: 'vietqr', shownTotal: 46400 })
  expect(r).toEqual({ next: { pending: { method: 'xu', shownTotal: 46400 }, confirm: null }, effect: 'set_method' })
  expect(hostStateArrived(r.next, { paymentMethod: 'xu', payableVnd: 46400 })).toEqual({ next: initialMethodTap, effect: 'place' })
  expect(hostStateArrived(r.next, { paymentMethod: 'xu', payableVnd: 58000 })).toEqual({ next: { pending: null, confirm: { method: 'xu', from: 46400, to: 58000 } }, effect: 'none' })
  expect(hostStateArrived(r.next, { paymentMethod: 'vietqr', payableVnd: 46400 }).effect).toBe('none') // not yet set
})
// Review Focus 1, 2, 3, 5
it('ignores a second tap while one is pending or confirming', () => {
  const pending = tapMethod(initialMethodTap, { method: 'xu', current: 'vietqr', shownTotal: 1 }).next
  expect(tapMethod(pending, { method: 'xu', current: 'vietqr', shownTotal: 1 })).toEqual({ next: pending, effect: 'none' })
})
it('drops a pending tap when the cart was emptied', () => {
  const pending = tapMethod(initialMethodTap, { method: 'xu', current: 'vietqr', shownTotal: 46400 }).next
  expect(hostStateArrived(pending, { paymentMethod: 'xu', payableVnd: null })).toEqual({ next: initialMethodTap, effect: 'none' })
})
it('asks again when a drink was added after the total was shown', () => {
  const pending = tapMethod(initialMethodTap, { method: 'xu', current: 'vietqr', shownTotal: 46400 }).next
  expect(hostStateArrived(pending, { paymentMethod: 'xu', payableVnd: 75000 }).next.confirm).toEqual({ method: 'xu', from: 46400, to: 75000 })
})
it('the reset state holds nothing', () => expect(initialMethodTap).toEqual({ pending: null, confirm: null }))
it('a paid notice does not pull a guest away from a new cart', () => {
  expect(acceptsView('progress', { orderId: 'o1', cartCount: 2 })).toBe(false)
  expect(acceptsView('progress', { orderId: 'o1', cartCount: 0 })).toBe(true)
  expect(acceptsView('progress', { cartCount: 2 })).toBe(true) // "đơn của tôi đâu"
  expect(acceptsView('payment', { cartCount: 2 })).toBe(true)
})
```

- [ ] **Step 2: Run them and see them fail**

Run: `cd frontend && npx vitest run src/checkoutSteps.test.ts`
Expected: FAIL, because `./checkoutSteps` does not exist.

- [ ] **Step 3: Implement `checkoutSteps.ts`** with the signatures above.
  - `stepStatus`: use the order `cart < payment < progress`. `done` means the step comes before `view`. `enabled`: `cart` when `!awaitingPayment`; `payment` when `cartReady || awaitingPayment`; `progress` when `hasDone`. A `current` step is always enabled.
  - `dockAction`, when `cartCount > 0`:
    - `!cartReady` gives `need_fulfillment`.
    - `voiceActive` gives `go_payment`.
    - Otherwise it gives `checkout`.
  - `dockAction`, when `cartCount === 0` and `success` is set: `isDoneOrder(success)` gives `show_progress`, otherwise `show_payment`.

- [ ] **Step 4: Run them and see them pass.** Same command. Expected: PASS.

---

### Task 2: Host shows the right step (`kiosk.py`)

**Files:**
- Modify: `trendcoffee/kiosk.py`, at four places:
  - the `hold` branch, near line 2401
  - the `points_offer` and `total_changed` returns, near lines 2434-2446
  - `kiosk_progress`, near line 2684
  - `_announce_paid`, near line 3837
- Modify: `trendcoffee/kiosk.py:515`, the `kiosk_customer` description: change "tap Tích điểm" to "tap Tôi là thành viên".
- Modify: `tests/test_paid_notice.py:94,166`, which now expect `view == "progress"`.
- Create: `tests/test_kiosk_checkout_steps.py`

**Interfaces:**
- Produces: view events the page already handles. Cart ready means `self.fulfillment and (self.fulfillment != "at_table" or self.table_label)`.
  - A held cart: `payment` when the cart is ready, else `cart`.
  - `points_offer` and `total_changed`: `payment`, emitted before returning.
  - `kiosk_progress`: `progress` when the newest order (`service.progress(...)["orders"][0]`) has `payment_status == "paid"` or no `"merchant"` key; `payment` otherwise, including when there are no orders.
  - The paid notice: `progress`, keeping its `order_id`.

- [ ] **Step 1: Write the failing tests** in `tests/test_kiosk_checkout_steps.py`. Reuse the helpers `host_for(svc, events)`, `with_member`, `recording_checkout` (`test_kiosk_loyalty`), `voucher_host`, `act`, `PHONE`, `VIP` (`test_kiosk_vouchers`), `VoucherShop` (`test_service_vouchers`) and `coffee` (`test_kiosk_points_offer`).
  - `test_a_held_cart_that_is_ready_shows_payment`: hold with `fulfillment="takeaway"`, then the last view event is `"payment"`.
  - `test_a_held_cart_without_fulfillment_shows_cart`: hold with no fulfillment, then the last view is `"cart"`.
  - `test_points_offer_shows_payment`: the setup of `test_a_member_found_by_touch_is_offered_points_at_the_first_spoken_pay` gives `error == "points_offer"`, and the last view is `"payment"`.
  - `test_total_changed_shows_payment`: the setup of `test_points_offer_wins_over_total_changed_and_counts_as_told`, with points already decided, gives `error == "total_changed"`, and the last view is `"payment"`.
  - `test_progress_shows_done_only_for_a_paid_or_local_order`: call `kiosk_progress` three times:
    - no orders: `"payment"`
    - newest order unpaid with merchant: `"payment"`
    - newest order paid: `"progress"`
  - `test_customer_tool_names_the_member_button`: `"Tôi là thành viên"` is in the `kiosk_customer` description and `"tap Tích điểm"` is not.

- [ ] **Step 2: Run them and see them fail**

Run: `.venv/bin/python -m pytest -q tests/test_kiosk_checkout_steps.py tests/test_paid_notice.py`
Expected: the new tests FAIL. The two paid-notice tests FAIL on `"progress"`.

- [ ] **Step 3: Implement** the emits listed in Interfaces, plus the description text. Do not touch any decision logic, `_touching`, or `kiosk_agents.md`.

- [ ] **Step 4: Run them and see them pass.** Same command, then `.venv/bin/python -m pytest -q tests/test_kiosk_points_offer.py tests/test_kiosk_vouchers.py tests/test_kiosk_loyalty.py tests/test_voice_checkout.py tests/test_kiosk_qr.py`.
Expected: all PASS. If an older test asserts `view == "cart"` for a ready held cart, update it to `"payment"` and name it in the task report.

- [ ] **Step 5: Lint.** Run `.venv/bin/ruff check trendcoffee tests` and `.venv/bin/ruff format --check trendcoffee tests`. Expected: clean.

---

### Task 3: "Thành viên & ưu đãi" row in Xem lại giỏ

**Files:**
- Create: `frontend/src/components/MemberOffers.tsx`
- Test: `frontend/src/components/MemberOffers.test.tsx`
- Modify: `frontend/src/components/MemberKeypad.tsx`, adding the prop `triggerLabel?: string` (default `'Tích điểm'`).
- Modify: `frontend/src/components/Cart.tsx:341-391`. Replace the `kfc-cart-loyalty` block with `<MemberOffers …/>` and remove `PayMethodSwitch` from the cart.
- Modify: `frontend/src/translations.ts`. Add `'Tôi là thành viên': 'I am a member'`, `'Tích điểm, dùng điểm và voucher': 'Collect points, use points and vouchers'`, `'Đổi': 'Change'`, `'Không dùng voucher': 'No voucher'`.

**Interfaces:**
- Consumes: `MemberKeypad`, `VoucherBlock` (their props stay the same, plus `triggerLabel`); `Member` and `Voucher` from `../types`.
- Produces: the `MemberOffers` props are:
  - `member: Member | null`, `voucher: Voucher | null`, `pointsUsed: number`
  - `disabled: boolean`, `qrReady: boolean`, `scanning: boolean`
  - `entryAllowed: boolean`, `entryOpen: boolean`
  - `onScan(open: boolean)`, `onPhone(phone: string)`, `onForget()`
  - `onCode(code: string)`, `onOff()`, `onOn()`, `onChoose(title: string)`, `onOpenEntry(open: boolean)`
  - `onPoints(value: number | 'all')`
- Behaviour:
  - **No member:** only `MemberKeypad` with `triggerLabel="Tôi là thành viên"` and the subtitle "Tích điểm, dùng điểm và voucher". If a voucher applies (`voucher?.title && !voucher.off`), add one line: `title −percent%`.
  - **Member attached:** one summary block with:
    - the member label and a `Đổi` button (`aria-expanded`),
    - one voucher line (`title −percent% −discountVnd`, or "Không dùng voucher" when `voucher.off`),
    - the points switch moved from `Cart.tsx:365-377`, unchanged, shown only when `member.points > 0`.
  - **`Đổi` opens** `VoucherBlock` and the keypad's forget button ("Không phải tôi"). It is closed by default.

- [ ] **Step 1: Write the failing tests** (the `renderToString` and `find` style of `PayMethodSwitch.test.tsx`):
  - `shows only the member button with no member` checks:
    - the html contains `Tôi là thành viên`,
    - it contains no `points-switch`,
    - it contains no `data-method`.
  - `summarises member, voucher and points closed`: with `member={label:'Minh',points:1200,usualItems:[]}` and `voucher={title:'VIP',percent:20,discountVnd:11600,off:false,options:[],error:null}`:
    - the html contains `Minh`, `VIP`, `−20%` and `Dùng 1200 điểm`,
    - the `Đổi` button has `aria-expanded="false"`,
    - there is no voucher code field.
  - `shows "Không dùng voucher" when the voucher is off`.
  - `points tap sends all, then 0` calls the `onPoints` mock with `'all'` when `pointsUsed=0`, and with `0` when `pointsUsed=1200`.

- [ ] **Step 2: Run them and see them fail.** Run `cd frontend && npx vitest run src/components/MemberOffers.test.tsx`. Expected: FAIL (no module).

- [ ] **Step 3: Implement** `MemberOffers`, the `triggerLabel` prop and the `Cart.tsx` swap. `Cart` passes `dispatch` actions exactly as the old block did. Keep the `count > 0 && loyalty` guard.

- [ ] **Step 4: Run them and see them pass.** Then run `npx vitest run src/components/Cart.test.tsx src/components/MemberKeypad.test.tsx src/components/VoucherBlock.test.tsx`. If a Cart test expected `PayMethodSwitch` in the cart, change it to expect its absence. Expected: PASS.

---

### Task 4: Thanh toán step

**Files:**
- Create: `frontend/src/components/PayMethodStep.tsx`
- Test: `frontend/src/components/PayMethodStep.test.tsx`
- Modify: `frontend/src/components/PaymentQr.tsx`, adding `onPaid?: () => void`. Call it once when the shown status first becomes `'paid'`.
- Modify: `frontend/src/components/PaymentQr.test.tsx`, adding a test for `onPaid`.
- Modify: `frontend/src/App.tsx`:
  - the `MethodTap` state and effects,
  - the dock button (lines 1141-1160) through `dockAction`,
  - the `payment` view (lines 1048-1063),
  - `clearGuestState` (line 369), which resets `MethodTap`.
- Delete: `CheckoutResult` from `frontend/src/components/OrderDialogs.tsx` (lines 143-217), once nothing imports it.
- Modify: `frontend/src/translations.ts`. Add `'Bạn trả bằng cách nào?': 'How would you like to pay?'`, `'Chuyển khoản VietQR': 'VietQR bank transfer'`, `'Xu trong app': 'Xu in the app'`, `'Tổng tiền thay đổi': 'The total changed'`, `'Xác nhận': 'Confirm'`, `'Chọn lại': 'Choose again'`, `'Muốn tích điểm? Quay lại Xem lại giỏ, bấm Tôi là thành viên trước.': 'Want points? Go back to Review cart and tap I am a member first.'`

**Interfaces:**
- Consumes: from Task 1, `tapMethod`, `hostStateArrived`, `initialMethodTap`, `dockAction` and `MethodTap`.
- Produces: the `PayMethodStep` props are:
  - `totalVnd: number`, `member: boolean`, `disabled: boolean`
  - `confirm: { from: number; to: number } | null`
  - `onChoose(method: PaymentMethod)`, `onConfirm()`, `onBack()`
- Buttons carry `data-method="vietqr"` and `data-method="xu"`. VietQR comes first.
- With a `confirm`, the step hides both method buttons. It shows `Tổng tiền thay đổi`, `money(from)`, `money(to)`, `Xác nhận` and `Chọn lại`.
- How `App.tsx` uses it:
  - **The `payment` view:**
    - `success?.merchant` shows `PaymentQr` with the same props as `CheckoutResult` passed today, plus `onPaid={() => showView('progress')}`.
    - Without `success`, and with `voice.isActive()` and `cartCount > 0`, it shows `PayMethodStep` with `totalVnd = state.payableVnd ?? <cart subtotal>`.
    - Otherwise it shows `PaymentQr token`, as today.
  - **A tap:** `tapMethod(methodTap, { method, current: state.paymentMethod, shownTotal: totalVnd })`.
    - `place` calls `checkout()`.
    - `set_method` dispatches `{ type: 'pay_method', value: method }`.
  - **An effect on `[state.paymentMethod, state.payableVnd]`:** calls `hostStateArrived` and runs `checkout()` on `place`.
  - **`onConfirm`:** clears `MethodTap`, then `checkout()`.
  - **`onBack`:** dispatches `pay_method` back to `vietqr`, then clears `MethodTap`.
  - **A local-queue `success`** (`!success.merchant`): `showView('progress')`.
  - **The dock:**
    - `need_fulfillment` runs the error and focus code that `checkout()` has today (lines 474-490). Move it into a helper used by both.
    - `go_payment` calls `showView('payment')`.
    - `checkout` calls `checkout()`.
    - `show_payment` and `show_progress` call `showView(...)`.
  - **The dock label:** `Đến thanh toán` when `cartCount > 0`, `Xem thanh toán` for `show_payment`, `Xem đơn` (add the translation `'View order'`) for `show_progress`.

- [ ] **Step 1: Write the failing tests:**
  - `PayMethodStep` `offers VietQR then Xu with the total`: `data-method` order is `['vietqr','xu']`, and the html contains `money(46400)`.
  - `PayMethodStep` `hints members only to a non-member`: the hint is present with `member=false` and absent with `member=true`.
  - `PayMethodStep` `shows the changed total and hides the methods`: with `confirm={from:46400,to:58000}`:
    - the html contains `Tổng tiền thay đổi`, `46.400đ` and `58.000đ`,
    - there is no `data-method`,
    - the `Xác nhận` click calls `onConfirm`.
  - `PaymentQr` `calls onPaid once when the payment becomes paid`: follow the existing poll test in `PaymentQr.test.tsx`; a second `paid` poll does not call it again.

- [ ] **Step 2: Run them and see them fail.** Run `cd frontend && npx vitest run src/components/PayMethodStep.test.tsx src/components/PaymentQr.test.tsx`. Expected: FAIL.

- [ ] **Step 3: Implement** `PayMethodStep`, `onPaid`, the `App.tsx` wiring above, and the removal of `CheckoutResult`.

- [ ] **Step 4: Run them and see them pass.** Run `npx vitest run` (all) and `npm run typecheck`. Expected: PASS, and no type errors.

---

### Task 5: Hoàn tất panel and step bar

**Files:**
- Create: `frontend/src/components/DoneOrders.tsx`, a presentational component.
- Test: `frontend/src/components/DoneOrders.test.tsx`
- Modify: `frontend/src/components/ProgressPanel.tsx`. Keep its fetch, the 15 s refresh and the handoff cards. Render `<DoneOrders orders={progress.orders} />` in place of the order list. The heading becomes `Hoàn tất`.
- Modify: `frontend/src/App.tsx:1008-1030`, the step bar:
  - labels from `STEP_LABELS`,
  - icons `ShoppingCart`, `QrCode`, `ClipboardCheck` (lucide),
  - `disabled` from `stepStatus` (`!enabled`),
  - `aria-current="step"` on the current step, and a done mark class `sidebar-step-done`.
- Modify: `frontend/src/App.tsx:232-240`. Show a view event only when `acceptsView(event.view, { orderId: event.order_id, cartCount })`; add `order_id?: string` to `KioskEvent`.
- Modify: `frontend/src/index.css` (or the stylesheet that holds `.sidebar-step`): add the done and disabled step styles.
- Modify: `frontend/src/translations.ts`. Add `'Hoàn tất': 'Done'`, `'Xem lại giỏ': 'Review cart'`, `'Đã thanh toán'` (exists, keep it), `'Đã lưu yêu cầu'` (exists), `'Thẻ rung số': 'Vibrating card no.'`, `'Lấy thẻ tại đế và bill'` (exists), `'Đơn trước': 'Earlier orders'`, `'Chưa có đơn đã thanh toán': 'No paid order yet'`.

**Interfaces:**
- Consumes: `doneOrders`, `stepStatus`, `STEP_LABELS`, `acceptsView` (Task 1).
- Produces: `DoneOrders({ orders }: { orders: Order[] })`.
  - **Latest card:** `Đã thanh toán`, or `Đã lưu yêu cầu` for a local-queue order; `Thẻ rung số {vibrating_card}` when the card is set; `Lấy thẻ tại đế và bill`; the lines (`{quantity}x {name}` and `money(subtotal_vnd)`); and `money(total_vnd)`.
  - **Earlier orders:** in `<details>`, closed, with the summary `Đơn trước ({n})`.
  - **No done order:** `Chưa có đơn đã thanh toán`.
- For the step bar: `cartReady` is `cartCount > 0 && state.fulfillment && (state.fulfillment !== 'at_table' || state.tableLabel.trim())`; `awaitingPayment` is `Boolean(success?.merchant) && !isDoneOrder(success)`; `hasDone` is true when the progress data has a done order, or when `success` is done.

- [ ] **Step 1: Write the failing tests** for `DoneOrders`:
  - `shows the paid order with its card first`: html has `Đã thanh toán`, `Thẻ rung số 12`, `2x Cà phê sữa`, and `Đơn trước (1)` inside a `<details` without `open`.
  - `says Đã lưu yêu cầu for a local-queue order`.
  - `leaves unpaid orders out`: only an unpaid order gives `Chưa có đơn đã thanh toán`.

- [ ] **Step 2: Run them and see them fail.** Run `cd frontend && npx vitest run src/components/DoneOrders.test.tsx`. Expected: FAIL.

- [ ] **Step 3: Implement** `DoneOrders`, the `ProgressPanel` swap, the step bar, the `acceptsView` filter, the styles and the translations.

- [ ] **Step 4: Run them and see them pass.** Run `npx vitest run src/components/DoneOrders.test.tsx src/navigation.test.ts`. Expected: PASS.

---

### Task 6: Whole-change verification

- [ ] **Step 1: Frontend checks.** In `frontend/`, run `npm test`, `npm run typecheck`, `npm run lint` and `npm run format:check`. Expected: all pass. The test count is 190 (2026-11-28) plus the new tests.
- [ ] **Step 2: Root checks.**
  - Run `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`. Expected: only the known failures from `CLAUDE.md`, which are four tests and an occasional `test_kiosk_socket.py`.
  - Run `.venv/bin/ruff check trendcoffee tests`. Expected: clean.
  - Run `wc -w trendcoffee/kiosk_agents.md`. Expected: still 1698.
- [ ] **Step 3: Build.** Run `.venv/bin/python scripts/kiosk.py status` first. Build only when no guest is being served: `cd frontend && npm run build`. Expected: success.
- [ ] **Step 4: Report** to the owner, in Vietnamese and short:
  - what changed,
  - the test counts,
  - which existing tests were updated (`test_paid_notice.py`, any Cart test),
  - that nothing is committed.
