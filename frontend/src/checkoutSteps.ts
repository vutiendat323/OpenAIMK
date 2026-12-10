import type { SidebarView } from './navigation'
import type { Fulfillment, MenuItem, Options, Order, PaymentMethod } from './types'

// The three checkout steps, in order (design 2026-11-28: Xem lại giỏ → Thanh toán → Hoàn tất).
export const STEP_LABELS: Record<SidebarView, string> = {
  cart: 'Xem lại giỏ',
  payment: 'Thanh toán',
  progress: 'Hoàn tất',
}
const ORDER: Record<SidebarView, number> = { cart: 0, payment: 1, progress: 2 }

export function stepStatus(i: {
  view: SidebarView
  cartReady: boolean
  awaitingPayment: boolean
  hasDone: boolean
}): Record<SidebarView, { current: boolean; done: boolean; enabled: boolean }> {
  const allowed: Record<SidebarView, boolean> = {
    cart: !i.awaitingPayment,
    payment: i.cartReady || i.awaitingPayment,
    progress: i.hasDone,
  }
  const status = (view: SidebarView) => {
    const current = i.view === view
    return { current, done: ORDER[view] < ORDER[i.view], enabled: current || allowed[view] }
  }
  return { cart: status('cart'), payment: status('payment'), progress: status('progress') }
}

// Hoàn tất holds orders the shop confirmed as paid, and local-queue orders (no payment step).
export const isDoneOrder = (o: Order) => o.payment_status === 'paid' || !o.merchant

export function doneOrders(orders: Order[]): { latest: Order | null; earlier: Order[] } {
  const done = orders.filter(isDoneOrder)
  return { latest: done[0] ?? null, earlier: done.slice(1) }
}

// Tại quán is lit until the guest says otherwise, and an unanswered order is placed as dine-in
// (owner 2026-12-10). `autoTable`: the shop's order system picks the table, so none is needed here.
export const shownFulfillment = (fulfillment: Fulfillment) => fulfillment || 'at_table'

export function fulfillmentReady(
  fulfillment: Fulfillment,
  tableLabel: string,
  autoTable: boolean,
): boolean {
  if (fulfillment === 'takeaway') return true
  return Boolean(tableLabel.trim()) || (fulfillment === '' && autoTable)
}

export type DockAction =
  'need_fulfillment' | 'go_payment' | 'checkout' | 'show_payment' | 'show_progress'

// With voice the method is chosen on Thanh toán; without it there is only VietQR, placed at once.
export function dockAction(i: {
  voiceActive: boolean
  cartCount: number
  cartReady: boolean
  success: Order | null
}): DockAction {
  if (i.cartCount > 0) {
    if (!i.cartReady) return 'need_fulfillment'
    return i.voiceActive ? 'go_payment' : 'checkout'
  }
  if (i.success) return isDoneOrder(i.success) ? 'show_progress' : 'show_payment'
  return 'need_fulfillment'
}

// Thanh toán, KFC style (owner 2026-11-28): the guest selects VietQR or Xu, the total follows the
// host, and only "Đặt đơn" places. A total the method changed is named above the button.
export type MethodTap = {
  pending: { method: PaymentMethod; shownTotal: number; voucherTitle: string | null } | null
  change: {
    method: PaymentMethod
    from: number
    // Follows the host, so the total on screen is the one Đặt đơn places.
    to: number
    // The voucher the guest had before the change and lost with this method.
    droppedVoucher: string | null
  } | null
}
export const initialMethodTap: MethodTap = { pending: null, change: null }

export function selectMethod(
  s: MethodTap,
  i: {
    method: PaymentMethod
    current: PaymentMethod
    shownTotal: number
    voucherTitle: string | null
  },
): { next: MethodTap; effect: 'set_method' | 'none' } {
  if (s.pending || i.method === i.current) return { next: s, effect: 'none' }
  return {
    next: {
      pending: { method: i.method, shownTotal: i.shownTotal, voucherTitle: i.voucherTitle },
      change: null,
    },
    effect: 'set_method',
  }
}

export function hostStateArrived(
  s: MethodTap,
  i: { paymentMethod: PaymentMethod; payableVnd: number | null; voucherTitle: string | null },
): { next: MethodTap } {
  const { pending, change } = s
  if (i.payableVnd === null) return { next: pending || change ? initialMethodTap : s }
  if (change) {
    if (i.paymentMethod !== change.method) return { next: initialMethodTap }
    if (i.payableVnd === change.to) return { next: s }
    return { next: { pending: null, change: { ...change, to: i.payableVnd } } }
  }
  if (!pending || i.paymentMethod !== pending.method) return { next: s }
  if (i.payableVnd === pending.shownTotal) return { next: initialMethodTap }
  const dropped =
    pending.voucherTitle && pending.voucherTitle !== i.voucherTitle ? pending.voucherTitle : null
  return {
    next: {
      pending: null,
      change: {
        method: pending.method,
        from: pending.shownTotal,
        to: i.payableVnd,
        droppedVoucher: dropped,
      },
    },
  }
}

// Đặt đơn waits while a method change is on its way to the host.
export const canSend = (s: MethodTap) => s.pending === null

// Where a placed order shows itself; never while the guest builds the next cart (final review I6).
export function successView(order: Order, cartCount: number): 'payment' | 'progress' | null {
  if (cartCount > 0) return null
  return order.merchant ? 'payment' : 'progress'
}

// The shop confirmed this order's payment: the page's copy of it is paid too (final review I2).
export function markPaid(order: Order | null, orderId: string | undefined): Order | null {
  if (!order || order.id !== orderId || order.payment_status === 'paid') return order
  return { ...order, payment_status: 'paid' }
}

// The paid notice (a `progress` view with an order id) never pulls a guest off a new cart.
export const acceptsView = (view: string, i: { orderId?: string; cartCount: number }) =>
  !(view === 'progress' && i.orderId !== undefined && i.cartCount > 0)

// "Đặt lại đơn" (owner 2026-11-28): the order's drinks still on the menu, with their quantity and
// options; the ones gone or sold out are named so the guest can be told.
export function reorderLines(
  order: Order,
  menu: MenuItem[],
): { lines: { item: MenuItem; quantity: number; options: Options }[]; missing: string[] } {
  const lines: { item: MenuItem; quantity: number; options: Options }[] = []
  const missing: string[] = []
  for (const line of order.lines) {
    const item = menu.find((candidate) => candidate.id === line.item_id)
    if (!item || item.availability === 'sold_out') missing.push(line.name)
    else lines.push({ item, quantity: line.quantity, options: { ...line.options } })
  }
  return { lines, missing }
}
