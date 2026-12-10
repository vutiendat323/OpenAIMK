import { describe, expect, it } from 'vitest'
import {
  STEP_LABELS,
  acceptsView,
  dockAction,
  doneOrders,
  fulfillmentReady,
  hostStateArrived,
  shownFulfillment,
  initialMethodTap,
  markPaid,
  stepStatus,
  successView,
  reorderLines,
  selectMethod,
  canSend,
} from './checkoutSteps'
import type { MethodTap } from './checkoutSteps'
import type { MenuItem, Order } from './types'

const order = (o: Partial<Order>) =>
  ({
    id: 'o1',
    lines: [],
    total_vnd: 0,
    fulfillment: 'takeaway',
    table_label: null,
    notice: '',
    status: 'submitted',
    payment_status: 'unverified',
    created_at: '',
    delivery: '',
    ...o,
  }) as Order

describe('checkout steps', () => {
  it('labels the three steps', () =>
    expect(Object.values(STEP_LABELS)).toEqual(['Xem lại giỏ', 'Thanh toán', 'Hoàn tất']))

  it('marks earlier steps done and locks the cart while an order waits for payment', () => {
    const s = stepStatus({
      view: 'payment',
      cartReady: false,
      awaitingPayment: true,
      hasDone: false,
    })
    expect(s.cart).toEqual({ current: false, done: true, enabled: false })
    expect(s.payment).toEqual({ current: true, done: false, enabled: true })
    expect(s.progress).toEqual({ current: false, done: false, enabled: false })
  })

  it('opens Thanh toán only for a ready cart', () => {
    const base = { view: 'cart' as const, awaitingPayment: false, hasDone: false }
    expect(stepStatus({ ...base, cartReady: false }).payment.enabled).toBe(false)
    expect(stepStatus({ ...base, cartReady: true }).payment.enabled).toBe(true)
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
    const empty = { voiceActive: true, cartCount: 0, cartReady: false }
    expect(dockAction({ ...empty, success: order({ merchant: { state: 'ok' } }) })).toBe(
      'show_payment',
    )
    expect(
      dockAction({
        ...empty,
        success: order({ payment_status: 'paid', merchant: { state: 'ok' } }),
      }),
    ).toBe('show_progress')
  })
})

describe('method choice (select, then Đặt đơn; KFC style, owner 2026-11-28)', () => {
  const selectXu = (s = initialMethodTap) =>
    selectMethod(s, { method: 'xu', current: 'vietqr', shownTotal: 46400, voucherTitle: 'VIP' })
  const host = (s: MethodTap, payableVnd: number | null, voucherTitle: string | null, m = 'xu') =>
    hostStateArrived(s, { paymentMethod: m as 'xu' | 'vietqr', payableVnd, voucherTitle })

  it('selecting the chosen method does nothing', () => {
    expect(
      selectMethod(initialMethodTap, {
        method: 'vietqr',
        current: 'vietqr',
        shownTotal: 46400,
        voucherTitle: null,
      }),
    ).toEqual({ next: initialMethodTap, effect: 'none' })
  })

  it('selecting the other method sets it on the host and waits', () => {
    expect(selectXu()).toEqual({
      next: { pending: { method: 'xu', shownTotal: 46400, voucherTitle: 'VIP' }, change: null },
      effect: 'set_method',
    })
  })

  it('never places by itself: the guest sends the order', () => {
    const r = host(selectXu().next, 46400, 'VIP')
    expect(r).toEqual({ next: initialMethodTap })
  })

  it('names a changed total and the voucher the method dropped', () => {
    expect(host(selectXu().next, 58000, null).next).toEqual({
      pending: null,
      change: { method: 'xu', from: 46400, to: 58000, droppedVoucher: 'VIP' },
    })
  })

  it('keeps the changed total live and clears it when the cart empties or the method changes', () => {
    const changed = host(selectXu().next, 58000, null).next
    expect(host(changed, 90000, null).next.change?.to).toBe(90000)
    expect(host(changed, null, null).next).toEqual(initialMethodTap)
    expect(host(changed, 46400, 'VIP', 'vietqr').next).toEqual(initialMethodTap)
  })

  it('waits while the host has not switched, and drops the wait when the cart empties', () => {
    const pending = selectXu().next
    expect(host(pending, 46400, 'VIP', 'vietqr').next).toBe(pending)
    expect(host(pending, null, null).next).toEqual(initialMethodTap)
  })

  it('ignores a second selection while one is pending', () => {
    const pending = selectXu().next
    expect(selectXu(pending)).toEqual({ next: pending, effect: 'none' })
  })

  it('sends only when no method change is pending', () => {
    expect(canSend(initialMethodTap)).toBe(true)
    expect(canSend(selectXu().next)).toBe(false)
    expect(canSend(host(selectXu().next, 58000, null).next)).toBe(true)
  })

  it('the reset state holds nothing', () =>
    expect(initialMethodTap).toEqual({ pending: null, change: null }))
})

describe('orders from the host', () => {
  const placed = order({ id: 'o2', merchant: { state: 'ok' } })

  // Final review I6: a new or re-sent order never pulls a guest off a cart they are building.
  it('shows a placed order only when no new cart is open', () => {
    expect(successView(placed, 0)).toBe('payment')
    expect(successView(placed, 2)).toBe(null)
    expect(successView(order({ id: 'l' }), 0)).toBe('progress')
    expect(successView(order({ id: 'l' }), 2)).toBe(null)
  })

  // Final review I2: the paid notice and onPaid mark the shown order paid.
  it('marks the shown order paid when its own payment is confirmed', () => {
    expect(markPaid(placed, 'o2')).toEqual({ ...placed, payment_status: 'paid' })
    expect(markPaid(placed, 'other')).toBe(placed)
    expect(markPaid(null, 'o2')).toBe(null)
  })
})

describe('acceptsView', () => {
  it('a paid notice does not pull a guest away from a new cart', () => {
    expect(acceptsView('progress', { orderId: 'o1', cartCount: 2 })).toBe(false)
    expect(acceptsView('progress', { orderId: 'o1', cartCount: 0 })).toBe(true)
    expect(acceptsView('progress', { cartCount: 2 })).toBe(true) // "đơn của tôi đâu"
    expect(acceptsView('payment', { cartCount: 2 })).toBe(true)
  })
})

// Owner 2026-11-28: "Đặt lại đơn" puts an order's drinks back in the cart.
describe('reorderLines', () => {
  const menu = [
    { id: 'coffee', name: 'Cà phê sữa', price_vnd: 30000, availability: 'unknown' },
    { id: 'sold', name: 'Hết món', price_vnd: 20000, availability: 'sold_out' },
  ] as MenuItem[]
  const line = (item_id: string, quantity: number, options = {}) => ({
    item_id,
    name: item_id,
    quantity,
    options,
    unit_price_vnd: 0,
    subtotal_vnd: 0,
  })

  it('takes each drink still on the menu with its quantity and options', () => {
    const r = reorderLines(order({ lines: [line('coffee', 2, { size: 'Lớn' })] }), menu)
    expect(r).toEqual({
      lines: [{ item: menu[0], quantity: 2, options: { size: 'Lớn' } }],
      missing: [],
    })
  })

  it('names the drinks that are gone or sold out', () => {
    const r = reorderLines(
      order({ lines: [line('sold', 1), line('gone', 1), line('coffee', 1)] }),
      menu,
    )
    expect(r.lines.map((l) => l.item.id)).toEqual(['coffee'])
    expect(r.missing).toEqual(['sold', 'gone'])
  })
})

describe('dine-in is the default (owner 2026-12-10)', () => {
  it('lights Tại quán until the guest says otherwise', () => {
    expect(shownFulfillment('')).toBe('at_table')
    expect(shownFulfillment('at_table')).toBe('at_table')
    expect(shownFulfillment('takeaway')).toBe('takeaway')
  })

  it('lets an unanswered cart be paid when the shop picks the table', () => {
    expect(fulfillmentReady('', '', true)).toBe(true)
    expect(fulfillmentReady('', '', false)).toBe(false)
    expect(fulfillmentReady('takeaway', '', false)).toBe(true)
  })

  it('still wants a table for a chosen dine-in', () => {
    expect(fulfillmentReady('at_table', ' ', true)).toBe(false)
    expect(fulfillmentReady('at_table', '3', false)).toBe(true)
  })
})
