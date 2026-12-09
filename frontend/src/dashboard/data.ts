/** What the staff dashboard asks the server for, and the small rules the page follows. */

export type MethodKey = 'cash' | 'bank' | 'card' | 'xu'
export type Totals = {
  revenue_vnd: number
  orders: number
  methods: Record<MethodKey, { orders: number; revenue_vnd: number }>
}
export type Overview = {
  from: string
  to: string
  group: 'day' | 'hour'
  totals: Totals
  unpaid_orders: number
  rows: (Totals & { key: string })[]
  generated_at: string
}
export type DashboardOrder = {
  id: string
  created_at: string
  vibrating_card: number | null
  lines: {
    name: string
    quantity: number
    options: Record<string, string>
    note: string
    subtotal_vnd: number
  }[]
  total_vnd: number
  charged_vnd: number | null
  method: MethodKey
  paid: boolean
  payment_state: string
  fulfillment: string | null
  table_label: string | null
  print_state: string | null
  voucher_discount_vnd: number | null
  points_used: number | null
  member: string | null
  shop_slug: string | null
}
export type OrderPage = { orders: DashboardOrder[]; total: number; page: number; pages: number }
export type Range = { from: string; to: string }
export type Preset = 'today' | 'week' | 'month'
export type OrderQuery = Range & {
  paid: 'all' | 'paid' | 'unpaid'
  method: 'all' | MethodKey
  q: string
  page: number
}

export const methodLabels: [MethodKey, string][] = [
  ['cash', 'Tiền mặt'],
  ['bank', 'Chuyển khoản'],
  ['card', 'Thẻ tín dụng'],
  ['xu', 'Xu'],
]

export const paymentStates: Record<string, string> = {
  pending: 'Đang chờ',
  awaiting_scan: 'Chờ quét Xu',
  expired: 'Hết hạn',
  cancelled: 'Đã hủy',
  failed: 'Thất bại',
  refund_pending: 'Chờ hoàn tiền',
  refunded: 'Đã hoàn tiền',
}
export const printStates: Record<string, string> = {
  waiting: 'Chờ hóa đơn',
  checking: 'Đang kiểm tra',
  processing: 'Đang in',
  submitting: 'Đang gửi in',
  held: 'Tạm giữ',
  releasing: 'Đang gửi in',
  submitted: 'Đã gửi máy in',
  completed: 'Đã in',
  failed: 'Lỗi in',
  unknown: 'Không rõ',
  abandoned: 'Không in (chưa trả)',
}

/** The status badge: paid, else why not, else only that it is not. */
export const orderStatus = (order: DashboardOrder) =>
  order.paid ? 'Đã trả' : (paymentStates[order.payment_state] ?? 'Chưa trả')

/** A second badge for an invoice that may not have come out of the printer. */
export const printAlert = (order: DashboardOrder) =>
  order.print_state === 'failed' ? 'Lỗi in' : order.print_state === 'unknown' ? 'In không rõ' : null

export const IDLE_LOCK_MS = 300_000
export const REFRESH_MS = 60_000

// en-CA writes a date as YYYY-MM-DD.
const shopDay = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Ho_Chi_Minh',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})

export function presetRange(preset: Preset, now: Date): Range {
  const to = shopDay.format(now)
  if (preset === 'today') return { from: to, to }
  if (preset === 'month') return { from: to.slice(0, 8) + '01', to }
  return { from: shopDay.format(new Date(now.getTime() - 6 * 86_400_000)), to }
}

/** Bar heights in pixels; the largest value gets `max`, and any sale shows at least 1. */
export function barHeights(values: number[], max: number): number[] {
  const top = Math.max(0, ...values)
  return values.map((value) => (value > 0 ? Math.max(1, Math.round((value / top) * max)) : 0))
}

export const idleExpired = (lastTouch: number, now: number) => now - lastTouch >= IDLE_LOCK_MS

/** Wraps requests so that an answer or failure older than the newest request is dropped. */
export function latestOnly() {
  let newest = 0
  return async <T>(work: Promise<T>): Promise<T | undefined> => {
    const mine = ++newest
    try {
      const value = await work
      return mine === newest ? value : undefined
    } catch (error) {
      if (mine === newest) throw error
      return undefined
    }
  }
}

export type RangeChoice = { preset: Preset | 'custom'; custom: Range }

/** A date field that was cleared leaves nothing to ask the server for. */
export const rangeComplete = ({ from, to }: Range) => from !== '' && to !== ''

/** The hours or days worth a line in the table: those that sold. */
export const soldRows = <T extends { orders: number }>(rows: T[]) =>
  rows.filter((row) => row.orders > 0)

export const chosenRange = ({ preset, custom }: RangeChoice, now: Date): Range =>
  preset === 'custom' ? custom : presetRange(preset, now)

const shopClock = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Ho_Chi_Minh',
  day: '2-digit',
  month: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** "04/12 09:15" in Vietnam time. */
export function shopTime(iso: string) {
  const part = Object.fromEntries(
    shopClock.formatToParts(new Date(iso)).map(({ type, value }) => [type, value]),
  )
  return `${part.day}/${part.month} ${part.hour}:${part.minute}`
}

/** "3 đơn", "3 orders", "1 order": only English has a singular. */
export const orderCount = (count: number, language: 'vi' | 'en', t: (text: string) => string) =>
  `${count} ${language === 'en' && count === 1 ? 'order' : t('đơn')}`
