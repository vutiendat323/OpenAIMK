import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { Cart } from './Cart'
import { initialState } from '../state'
import type { KioskState } from '../state'
import type { MenuItem } from '../types'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

const item: MenuItem = {
  id: 'coffee',
  name: 'Cà phê sữa',
  category: 'Cà phê',
  price_vnd: 35000,
} as MenuItem
const state: KioskState = {
  ...initialState(),
  cart: [{ key: 'k1', item, quantity: 1, options: {} }],
  member: { label: 'Minh', points: 1638, usualItems: [] },
}
const render = (loyalty: boolean, cartState: KioskState = state) =>
  renderToString(
    <Cart
      state={cartState}
      dispatch={() => {}}
      images={{}}
      submitting={false}
      onFulfillment={() => {}}
      tables={[]}
      tablesLoading={false}
      merchantConnected
      tablePickerVisible={false}
      loyalty={loyalty}
      voucherEntryOpen={false}
      onVoucherEntry={() => {}}
    />,
  )

describe('Cart loyalty controls', () => {
  it('shows the loyalty shortcuts without the member balance in the cart', () => {
    const html = render(true)
    expect(html).toContain('kfc-cart-loyalty')
    expect(html).toContain('Tài khoản của tôi')
    expect(html).not.toContain('1.638 điểm')
    expect(html).toContain('Ví voucher')
    expect(html).toContain('Tích điểm')
    expect(html).not.toContain('data-method') // VietQR | Xu is on Thanh toán (2026-11-28)
  })

  it('hides them without a voice session, where taps would do nothing', () => {
    const html = render(false)
    expect(html).not.toContain('kfc-cart-loyalty')
    expect(html).not.toContain('points-switch')
    expect(html).not.toContain('VietQR')
  })
})

describe('Cart voucher', () => {
  const voucher = {
    title: 'VIP',
    percent: 20,
    discountVnd: 7000,
    off: false,
    options: [{ title: 'VIP', percent: 20 }],
    error: null,
  }
  it('shows the current voucher and the code field together', () => {
    const html = render(true, { ...state, voucher, voucherEntry: true, payableVnd: 28000 })
    expect(html).toContain('data-action="voucher_off"')
    expect(html).toContain('VIP')
    expect(html).toContain('aria-label="Mã giảm giá"')
  })

  it('hides the code field when the host cannot take a code', () => {
    expect(render(true)).not.toContain('Mã giảm giá')
  })

  it('shows the total after voucher and points when the host sends it', () => {
    expect(render(true, { ...state, payableVnd: 28000 })).toContain('28.000')
    expect(render(true)).toContain('35.000')
  })

  it('has no voucher block without a voice session', () => {
    const html = render(false, { ...state, voucher, voucherEntry: true })
    expect(html).not.toContain('voucher-block')
  })
})

// Trend opens the Tích điểm dialog before any drink (kiosk_scan, 2026-11-30): the block that
// holds it must be on the page even with an empty cart while the host's dialog is open.
describe('Cart member dialog', () => {
  const empty: KioskState = { ...initialState(), cart: [] }

  it('shows the loyalty block with an empty cart while the host dialog is open', () => {
    expect(render(true, { ...empty, memberDialog: true })).toContain('kfc-cart-loyalty')
  })

  it('keeps it hidden with an empty cart and no dialog', () => {
    expect(render(true, empty)).not.toContain('kfc-cart-loyalty')
  })

  // Final review I2: the read closes the host dialog with the member attached; the block stays,
  // so the read shows for its hold and "Tài khoản của tôi" is there before any drink.
  it('keeps the block for an attached member with an empty cart', () => {
    const html = render(true, { ...empty, member: { label: 'Minh', points: 1638, usualItems: [] } })
    expect(html).toContain('kfc-cart-loyalty')
    expect(html).toContain('Tài khoản của tôi')
  })
})
