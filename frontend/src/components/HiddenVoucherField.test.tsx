import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { HiddenVoucherField } from './HiddenVoucherField'
import type { HiddenVoucherInfo } from '../hiddenVoucher'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

const info: HiddenVoucherInfo = {
  code: 'TestAI2611',
  voucher: { title: 'TestAI2611', percent: 10, remaining: 1000, ends: '2026-12-31T07:39:59.000Z' },
  problem: null,
}
const field = (props: Partial<Parameters<typeof HiddenVoucherField>[0]> = {}) =>
  renderToString(
    <HiddenVoucherField info={null} draft="" onDraft={() => {}} status={null} {...props} />,
  )

describe('HiddenVoucherField', () => {
  it('shows no code until the staff code has been accepted', () => {
    const html = field({ draft: 'TestAI2611' })
    expect(html).toContain('Nhập mã nhân viên bên dưới để xem và đổi mã.')
    expect(html).not.toContain('TestAI2611')
    expect(html).toMatch(/<input[^>]*disabled/)
  })

  it('shows the code readable, with the voucher’s state, once read', () => {
    const html = field({ info, draft: 'TestAI2611' })
    expect(html).toContain('value="TestAI2611"')
    expect(html).toContain('Đang áp dụng: giảm 10 %')
    expect(html).not.toMatch(/<input[^>]*disabled/)
    expect(html).toContain('kiosk-voucher-code')
    expect(html).not.toContain('kiosk-timing-code')
    expect(html).toContain('autoCapitalize="off"')
  })

  it('shows why reading failed, and a refused save', () => {
    expect(field({ error: 'Mã nhân viên không đúng.' })).toContain('Mã nhân viên không đúng.')
    const refused = field({
      info,
      draft: 'nope',
      status: { kind: 'error', text: 'POS không có mã voucher này.' },
    })
    expect(refused).toContain('role="alert"')
    expect(refused).toContain('POS không có mã voucher này.')
  })
})
