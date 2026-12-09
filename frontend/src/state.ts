import type {
  CartLine,
  Fulfillment,
  Member,
  MenuItem,
  Options,
  PaymentMethod,
  Quote,
  Voucher,
} from './types'

export interface KioskState {
  cart: CartLine[]
  fulfillment: Fulfillment
  tableLabel: string
  orderNote: string
  quote: Quote | null
  revision: number
  // Owned by the kiosk host: the page only shows them and sends the actions below.
  member: Member | null
  pointsUsed: number
  paymentMethod: PaymentMethod
  voucher: Voucher | null
  // The cart total after voucher and points; null with no drinks.
  payableVnd: number | null
  // Whether a voucher code can be typed now.
  voucherEntry: boolean
  // The C920 is reading member ID codes now (the keypad is open and no member is attached).
  memberScan: boolean
  // The host's Tích điểm dialog is open: Trend (kiosk_scan) or the guest's tap opened it.
  memberDialog: boolean
  // The C920 can read QR codes: a Xu order may be paid by showing the app's code to the camera.
  qrCamera: boolean
  // The C920 works and the staff is signed in: a member ID QR can be read and looked up.
  memberQrReady: boolean
  // The host's "Quét mã QR voucher" dialog is open, and a scanned voucher is being checked.
  voucherDialog: boolean
  voucherChecking: boolean
}
export const initialState = (): KioskState => ({
  cart: [],
  fulfillment: '',
  tableLabel: '',
  orderNote: '',
  quote: null,
  revision: 0,
  member: null,
  pointsUsed: 0,
  paymentMethod: 'vietqr',
  voucher: null,
  payableVnd: null,
  voucherEntry: false,
  memberScan: false,
  memberDialog: false,
  qrCamera: false,
  memberQrReady: false,
  voucherDialog: false,
  voucherChecking: false,
})
export type Action =
  | { type: 'hydrate'; state: KioskState; newGuest?: boolean }
  | { type: 'add'; item: MenuItem; quantity: number; options: Options }
  | { type: 'quantity'; key: string; value: number }
  | { type: 'remove'; key: string }
  | { type: 'line_note'; key: string; value: string }
  | { type: 'order_note'; value: string }
  | { type: 'fulfillment'; value: Fulfillment }
  | { type: 'table'; value: string }
  | { type: 'quote'; quote: Quote; revision: number }
  | { type: 'member_phone'; value: string }
  | { type: 'member_forget' }
  | { type: 'member_scan'; value: boolean }
  | { type: 'xu_shop_qr' }
  | { type: 'points'; value: number | 'all' }
  | { type: 'pay_method'; value: PaymentMethod }
  | { type: 'voucher_code'; value: string }
  | { type: 'voucher_off' }
  | { type: 'voucher_on' }
  | { type: 'voucher_choose'; value: string }
  | { type: 'voucher_scan'; value: boolean }
  | { type: 'clear' }
  | { type: 'reset' }

const HOST_ACTIONS: string[] = [
  'member_phone',
  'member_forget',
  'member_scan',
  'xu_shop_qr',
  'points',
  'pay_method',
  'voucher_code',
  'voucher_off',
  'voucher_on',
  'voucher_choose',
  'voucher_scan',
]
const validQuantity = (n: number) => Number.isInteger(n) && n >= 1 && n <= 100
const signature = (id: string, options: Options, note = '') =>
  id + JSON.stringify([Object.entries(options).sort(), note.trim()])
// The host's Tích điểm dialog has just opened: the cart, which holds it, is shown (2026-11-30).
export function memberDialogOpened(before: boolean, after: boolean): boolean {
  return after && !before
}

// The voucher QR scan (final review 2026-12-02 I3): the button only where a voucher can apply.
export function voucherScanReady(state: KioskState): boolean {
  return state.memberQrReady && state.cart.length > 0
}

// A tap on the topbar's voucher icon (owner 2026-12-03), as saying "use voucher": the scan popup
// when the C920 can read, else the cart's code field; or the code of why neither can happen.
export function voucherTap(
  state: KioskState,
): 'scan' | 'field' | 'voucher_needs_cart' | 'voucher_unavailable' {
  if (!state.cart.length) return 'voucher_needs_cart'
  if (!state.voucherEntry) return 'voucher_unavailable'
  return voucherScanReady(state) ? 'scan' : 'field'
}

// M3: the dialog lives in the cart view; another view shown by the host closes it.
export function leavesVoucherScan(view: string, voucherDialog: boolean): boolean {
  return voucherDialog && view !== 'cart'
}

export function reducer(state: KioskState, action: Action): KioskState {
  if (action.type === 'hydrate')
    return action.newGuest || action.state.revision >= state.revision ? action.state : state
  if (action.type === 'quote')
    return action.revision === state.revision ? { ...state, quote: action.quote } : state
  // Loyalty and payment method live on the kiosk host; without it the page has nothing to change.
  if (HOST_ACTIONS.includes(action.type)) return state
  if (action.type === 'reset') return { ...initialState(), revision: state.revision + 1 }
  if (action.type === 'clear')
    return { ...state, cart: [], orderNote: '', quote: null, revision: state.revision + 1 }
  let next = state
  switch (action.type) {
    case 'add': {
      if (!validQuantity(action.quantity)) return state
      const identity = signature(action.item.id, action.options)
      const key = `${identity}#${state.revision + 1}`
      const existing = state.cart.find(
        (line) => signature(line.item.id, line.options, (line.note || '').trim()) === identity,
      )
      if (existing && !validQuantity(existing.quantity + action.quantity)) return state
      const cart = existing
        ? state.cart.map((line) =>
            line.key === existing.key
              ? { ...line, quantity: line.quantity + action.quantity }
              : line,
          )
        : [
            ...state.cart,
            {
              key,
              item: action.item,
              quantity: action.quantity,
              options: action.options,
              note: '',
            },
          ]
      if (cart.reduce((sum, line) => sum + line.quantity, 0) > 100 || cart.length > 20) return state
      next = { ...state, cart }
      break
    }
    case 'quantity':
      if (
        !validQuantity(action.value) ||
        state.cart.every((line) => line.key !== action.key || line.quantity === action.value)
      )
        return state
      if (
        state.cart.reduce(
          (sum, line) => sum + (line.key === action.key ? action.value : line.quantity),
          0,
        ) > 100
      )
        return state
      next = {
        ...state,
        cart: state.cart.map((line) =>
          line.key === action.key ? { ...line, quantity: action.value } : line,
        ),
      }
      break
    case 'remove': {
      const cart = state.cart.filter((line) => line.key !== action.key)
      next = { ...state, cart, orderNote: cart.length ? state.orderNote : '' }
      break
    }
    case 'line_note': {
      if (action.value.length > 300) return state
      if (state.cart.every((line) => line.key !== action.key || line.note === action.value))
        return state
      const cart = state.cart.map((line) => {
        if (line.key !== action.key) return line
        return { ...line, note: action.value }
      })
      next = { ...state, cart }
      break
    }
    case 'order_note':
      if (action.value.length > 1000) return state
      if (state.orderNote === action.value) return state
      next = { ...state, orderNote: action.value }
      break
    case 'fulfillment':
      if (state.fulfillment === action.value) return state
      next = {
        ...state,
        fulfillment: action.value,
        tableLabel: action.value === 'takeaway' ? '' : state.tableLabel,
      }
      break
    case 'table':
      if (state.tableLabel === action.value) return state
      next = { ...state, tableLabel: action.value }
      break
  }
  return { ...next, quote: null, revision: state.revision + 1 }
}
