import { describe, expect, it } from 'vitest'
import {
  APPLYING,
  HIDDEN_VOUCHER_PROBLEMS,
  hiddenVoucherChanged,
  hiddenVoucherStatus,
} from './hiddenVoucher'
import type { HiddenVoucherInfo } from './hiddenVoucher'
import { translate } from './translations'

const applying: HiddenVoucherInfo = {
  code: 'TestAI2611',
  voucher: { title: 'TestAI2611', percent: 10, remaining: 1000, ends: '2026-12-31T07:39:59.000Z' },
  problem: null,
}
const vi = (text: string) => text
const en = (text: string) => translate('en', text)

describe('hiddenVoucherStatus', () => {
  it('says the percent, the uses left and the last day in the shop’s time zone', () => {
    expect(hiddenVoucherStatus(applying, vi)).toBe(
      'Đang áp dụng: giảm 10 %, còn 1000 lượt, đến 31/12/2026.',
    )
    expect(hiddenVoucherStatus(applying, en)).toBe(
      'Applies: 10 % off, 1000 uses left, until 31/12/2026.',
    )
  })

  it('names why the voucher does not apply instead', () => {
    const used: HiddenVoucherInfo = { ...applying, problem: 'used_up' }
    expect(hiddenVoucherStatus(used, vi)).toBe('Mã đã hết lượt dùng nên không đơn nào được giảm.')
    const off: HiddenVoucherInfo = { code: '', voucher: null, problem: 'off' }
    expect(hiddenVoucherStatus(off, vi)).toContain('Đang tắt')
  })

  it('says it is paused while a gift campaign runs', () => {
    const paused: HiddenVoucherInfo = { ...applying, problem: 'gift_campaign' }
    expect(hiddenVoucherStatus(paused, vi)).toBe('Tạm tắt khi có chương trình quà đang chạy.')
    expect(hiddenVoucherStatus(paused, en)).toBe('Paused while a gift campaign is running.')
  })

  it('has an English line for every case', () => {
    for (const text of [APPLYING, ...Object.values(HIDDEN_VOUCHER_PROBLEMS)])
      expect(translate('en', text), text).not.toBe(text)
  })
})

describe('hiddenVoucherChanged', () => {
  it('is false until the code is read, and ignores spaces around it', () => {
    expect(hiddenVoucherChanged(null, 'NEW')).toBe(false)
    expect(hiddenVoucherChanged(applying, ' TestAI2611 ')).toBe(false)
    expect(hiddenVoucherChanged(applying, 'TestAI3011')).toBe(true)
    expect(hiddenVoucherChanged(applying, '')).toBe(true)
  })
})
