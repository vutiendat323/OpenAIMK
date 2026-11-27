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
  it('shows the member, points and VietQR|Xu during a voice session', () => {
    const html = render(true)
    expect(html).toContain('kfc-cart-loyalty')
    expect(html).toContain('points-switch')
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
  it('shows the voucher line and the code button in the loyalty block', () => {
    const html = render(true, { ...state, voucher, voucherEntry: true, payableVnd: 28000 })
    expect(html).toContain('Voucher VIP')
    expect(html).toContain('Mã giảm giá')
  })

  it('hides the code button when the host cannot take a code', () => {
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
