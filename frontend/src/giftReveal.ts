import type { Gift, Order } from './types'

// The gift pop-up after a paid order (design 2026-12-09): a closed box, the open box, then the
// ticket with the gift's name until it has been on screen about five seconds in all.
export const GIFT_REVEAL_MS = 5000
export const BOX_OPEN_MS = 1000
export const TICKET_MS = 2000

export const GIFT_LINE = 'Ting ting! Trend AI vừa tặng bạn 1 món quà. Nhớ giữ lại hóa đơn nhé!'

export const DEFAULT_VOUCHER_PERCENT = 15

// The percent on the voucher ticket: the gift's own when it is a number from 1 to 100, else 15.
function voucherPercent(percent: unknown): number {
  return typeof percent === 'number' && Number.isFinite(percent) && percent >= 1 && percent <= 100
    ? percent
    : DEFAULT_VOUCHER_PERCENT
}

// What the ticket's white part says. An item (and the old cup and keychain) carries the shop's own
// name; a voucher says its percent. `t` translates the voucher pattern before the percent goes in.
export function ticketText(
  gift: Gift,
  t: (text: string) => string = (text) => text,
): { title: string; detail: string } {
  if (gift.kind === 'voucher')
    return {
      title: t('Voucher {percent}%').replace('{percent}', String(voucherPercent(gift.percent))),
      detail: 'Cho đơn sau · nhận thẻ tại quầy',
    }
  return { title: gift.name, detail: 'Nhận tại quầy' }
}

// The gift of a paid order: from the order the page holds when it is that order, else from the
// orders fetched from the host. No gift (the campaign is off, or an old order) gives null.
export function pickGiftOrder(orderId: string, shown: Order | null, fetched: Order[]): Gift | null {
  if (shown?.id === orderId && shown.gift) return shown.gift
  return fetched.find((order) => order.id === orderId)?.gift ?? null
}

// The host's orders are read only when the page does not hold the order itself: the copy it holds
// came with the checkout answer and its `gift` (or none) is authoritative.
export function needsGiftFetch(orderId: string, shown: Order | null): boolean {
  return shown?.id !== orderId
}
