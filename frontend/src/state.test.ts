import { describe, expect, it } from 'vitest'
import { initialState, reducer } from './state'
import type { MenuItem, Quote } from './types'

const item: MenuItem = {
  id: 'coffee',
  name: 'Cà phê sữa',
  price_vnd: 35000,
  options: { size: ['tiêu chuẩn'] },
  category: 'cà phê',
  variant_name: 'tiêu chuẩn',
  availability: 'unknown',
  stale: false,
  source_url: 'https://trendcoffee.net/menu',
  verified_at: '2026-10-16T15:00:00Z',
}
const quote = {
  id: 'q1',
  confirmation_token: 'opaque',
  lines: [],
  total_vnd: 70000,
  fulfillment: 'takeaway',
  table_label: null,
  notice: 'Chờ xác nhận',
  expires_at: Date.now() / 1000 + 300,
} as Quote

describe('kiosk order lifecycle', () => {
  it('combines identical cups but keeps distinct options separate', () => {
    let s = reducer(initialState(), {
      type: 'add',
      item,
      quantity: 1,
      options: { size: 'tiêu chuẩn' },
    })
    s = reducer(s, { type: 'add', item, quantity: 2, options: { size: 'tiêu chuẩn' } })
    expect(s.cart).toHaveLength(1)
    expect(s.cart[0].quantity).toBe(3)
    s = reducer(s, { type: 'add', item, quantity: 1, options: { size: 'L' } })
    expect(s.cart).toHaveLength(2)
  })
  it('keeps the same drink with different notes separate and note edits invalidate the quote', () => {
    let s = reducer(initialState(), { type: 'add', item, quantity: 1, options: {} })
    s = reducer(s, { type: 'line_note', key: s.cart[0].key, value: 'less ice' })
    s = reducer(s, { type: 'add', item, quantity: 1, options: {} })
    expect(s.cart).toHaveLength(2)
    expect(s.cart.map((line) => line.note)).toEqual(['less ice', ''])
    s = reducer(s, { type: 'quote', quote, revision: s.revision })
    const key = s.cart[1].key
    s = reducer(s, { type: 'line_note', key, value: 'no sugar' })
    expect(s.cart[1].key).toBe(key)
    expect(s.quote).toBeNull()
    expect(s.revision).toBeGreaterThan(0)
  })
  it('clears whole-order notes between guests and invalidates checkout revision on edits', () => {
    let s = reducer(initialState(), { type: 'order_note', value: 'call when ready ' })
    expect(s.orderNote).toBe('call when ready ')
    s = reducer(s, { type: 'clear' })
    expect(s.orderNote).toBe('')
    s = reducer(s, { type: 'order_note', value: 'call when ready' })
    const beforeReset = s.revision
    s = reducer(s, { type: 'reset' })
    expect(s.orderNote).toBe('')
    expect(s.revision).toBe(beforeReset + 1)
  })
  it('invalidates the quote after quantity, mode, table or removal changes', () => {
    let s = reducer(initialState(), { type: 'add', item, quantity: 1, options: {} })
    s = reducer(s, { type: 'fulfillment', value: 'takeaway' })
    s = reducer(s, { type: 'quote', quote, revision: s.revision })
    expect(s.quote).toBe(quote)
    for (const action of [
      { type: 'quantity', key: s.cart[0].key, value: 2 } as const,
      { type: 'fulfillment', value: 'at_table' } as const,
      { type: 'table', value: 'Bàn 3' } as const,
      { type: 'remove', key: s.cart[0].key } as const,
    ])
      expect(reducer(s, action).quote).toBeNull()
  })
  it('rejects late quote responses for a previous cart revision', () => {
    const s = reducer(initialState(), { type: 'add', item, quantity: 1, options: {} })
    expect(reducer(s, { type: 'quote', quote, revision: s.revision - 1 }).quote).toBeNull()
  })
  it('clears private state between guests and rejects an old quote', () => {
    let s = reducer(initialState(), { type: 'add', item, quantity: 1, options: {} })
    const revision = s.revision
    s = reducer(s, { type: 'reset' })
    expect(s.cart).toEqual([])
    expect(s.fulfillment).toBe('')
    expect(s.tableLabel).toBe('')
    expect(s.quote).toBeNull()
    expect(reducer(s, { type: 'quote', quote, revision }).quote).toBeNull()
  })
  it('never permits zero, decimal, negative, or excessive quantity', () => {
    const s = reducer(initialState(), { type: 'add', item, quantity: 1, options: {} })
    for (const value of [0, -2, 1.5, 101, NaN]) {
      expect(reducer(s, { type: 'quantity', key: s.cart[0].key, value }).cart[0].quantity).toBe(1)
    }
  })
})

it('hydrates the shared voice cart without resurrecting an older revision', () => {
  const current = { ...initialState(), revision: 7 }
  const server = {
    ...initialState(),
    revision: 8,
    cart: [{ key: 'coffee[]', item, quantity: 3, options: {} }],
  }
  const next = reducer(current, { type: 'hydrate', state: server })
  expect(next.cart[0].quantity).toBe(3)
  expect(reducer(next, { type: 'hydrate', state: { ...server, revision: 6 } })).toBe(next)
})

describe('loyalty and payment method', () => {
  it('start with no member, no points and VietQR', () => {
    const state = initialState()
    expect(state.member).toBeNull()
    expect(state.pointsUsed).toBe(0)
    expect(state.paymentMethod).toBe('vietqr')
  })

  it('hydrate from the host snapshot', () => {
    const member = { label: 'Anh Minh', points: 120, usualItems: [] }
    const server = { ...initialState(), revision: 3, member, pointsUsed: 120, paymentMethod: 'xu' }
    const next = reducer(initialState(), { type: 'hydrate', state: server as never })
    expect(next.member).toEqual(member)
    expect(next.pointsUsed).toBe(120)
    expect(next.paymentMethod).toBe('xu')
  })

  it('are only requested from the host: the page reducer changes nothing', () => {
    const state = initialState()
    for (const action of [
      { type: 'member_phone', value: '0912345678' },
      { type: 'member_forget' },
      { type: 'member_scan', value: true },
      { type: 'xu_shop_qr' },
      { type: 'points', value: 'all' },
      { type: 'pay_method', value: 'xu' },
      { type: 'voucher_code', value: 'VIP20' },
      { type: 'voucher_off' },
      { type: 'voucher_on' },
      { type: 'voucher_choose', value: 'VIP' },
      { type: 'voucher_scan', value: true },
    ] as const)
      expect(reducer(state, action)).toBe(state)
  })

  it('start with the voucher scan dialog closed', () => {
    const state = initialState()
    expect(state.voucherDialog).toBe(false)
    expect(state.voucherChecking).toBe(false)
  })

  it('hydrate the voucher, the payable total and the code entry flag', () => {
    const voucher = {
      title: 'VIP',
      percent: 20,
      discountVnd: 7000,
      off: false,
      options: [],
      error: null,
    }
    const server = {
      ...initialState(),
      revision: 3,
      voucher,
      payableVnd: 28000,
      voucherEntry: true,
    }
    const next = reducer(initialState(), { type: 'hydrate', state: server })
    expect(next.voucher).toEqual(voucher)
    expect(next.payableVnd).toBe(28000)
    expect(next.voucherEntry).toBe(true)
    expect(initialState().voucher).toBeNull()
    expect(initialState().voucherEntry).toBe(false)
  })

  it('hydrate the camera scan flags, both off at the start', () => {
    const next = reducer(initialState(), {
      type: 'hydrate',
      state: { ...initialState(), revision: 1, memberScan: true, qrCamera: true },
    })
    expect(next.memberScan).toBe(true)
    expect(next.qrCamera).toBe(true)
    expect(initialState().memberScan).toBe(false)
    expect(initialState().qrCamera).toBe(false)
  })
})
