import { describe, expect, it } from 'vitest'
import { ApiError } from './api'
import { initialState, leavesVoucherScan, voucherScanReady, voucherTap } from './state'

// Final review 2026-12-02, I3 and M3.
describe('voucher scan', () => {
  it('offers the scan button only for a cart with drinks the camera can read for', () => {
    const line = initialState().cart
    const ready = { ...initialState(), memberQrReady: true }
    expect(voucherScanReady(ready)).toBe(false)
    const withDrink = { ...ready, cart: [{ quantity: 1 }] as unknown as typeof line }
    expect(voucherScanReady(withDrink)).toBe(true)
    expect(voucherScanReady({ ...withDrink, memberQrReady: false })).toBe(false)
  })

  it('says why the dialog cannot open, in Vietnamese', () => {
    expect(new ApiError('voucher_scan_busy').message).toBe(
      'Bạn trả Xu cho đơn đang chờ trước, rồi quét voucher nhé',
    )
    expect(new ApiError('voucher_needs_cart').message).toBe('Bạn chọn món trước rồi nhập mã nhé')
    expect(new ApiError('voucher_unavailable').message).toBe(
      'Hiện chưa kiểm tra được voucher, bạn thử lại sau nhé',
    )
  })

  it('closes the open dialog when the host shows another view', () => {
    expect(leavesVoucherScan('payment', true)).toBe(true)
    expect(leavesVoucherScan('progress', true)).toBe(true)
    expect(leavesVoucherScan('cart', true)).toBe(false)
    expect(leavesVoucherScan('payment', false)).toBe(false)
  })
})

// Owner, 2026-12-03: the topbar's voucher icon, as saying "use voucher".
describe('voucherTap', () => {
  const line = initialState().cart
  const ready = {
    ...initialState(),
    memberQrReady: true,
    voucherEntry: true,
    cart: [{ quantity: 1 }] as unknown as typeof line,
  }

  it('opens the scan popup when the camera can read', () => {
    expect(voucherTap(ready)).toBe('scan')
  })

  it('opens the code field when the camera cannot read', () => {
    expect(voucherTap({ ...ready, memberQrReady: false })).toBe('field')
  })

  it('asks for drinks first with an empty cart', () => {
    expect(voucherTap({ ...ready, cart: [] })).toBe('voucher_needs_cart')
  })

  it('says vouchers cannot be checked while no code can be typed', () => {
    expect(voucherTap({ ...ready, voucherEntry: false })).toBe('voucher_unavailable')
  })
})
