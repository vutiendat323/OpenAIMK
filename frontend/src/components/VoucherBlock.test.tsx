import { renderToString } from 'react-dom/server'
import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { CodeEntry, VoucherBlock, VoucherLine } from './VoucherBlock'
import { codeStep, voucherErrorText } from '../voucherCode'
import type { Voucher } from '../types'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}
type Props = { 'data-action'?: string; 'data-option'?: string; onClick?: () => void }
const byAction = (node: ReactNode, action: string) =>
  find(node, (el) => (el.props as Props)['data-action'] === action)

const vip: Voucher = {
  title: 'VIP',
  percent: 20,
  discountVnd: 7000,
  off: false,
  options: [
    { title: 'VIP', percent: 20 },
    { title: 'Bạn mới', percent: 10 },
  ],
  error: null,
}
const handlers = () => ({
  onOff: vi.fn(),
  onOn: vi.fn(),
  onChoose: vi.fn(),
})

describe('VoucherLine', () => {
  it('shows the voucher, its percent and the discount', () => {
    const html = renderToString(<VoucherLine voucher={vip} disabled={false} {...handlers()} />)
    expect(html).toContain('VIP')
    expect(html).toContain('Giảm 20%')
    expect(html).toContain('−7.000 đ')
  })

  it('sends voucher_off from the Bỏ button', () => {
    const h = handlers()
    const [off] = byAction(VoucherLine({ voucher: vip, disabled: false, ...h }), 'voucher_off')
    expect(off).toBeDefined()
    ;(off.props as Props).onClick?.()
    expect(h.onOff).toHaveBeenCalledTimes(1)
  })

  it('offers the other vouchers and sends the title of the one tapped', () => {
    const h = handlers()
    const tree = VoucherLine({ voucher: vip, disabled: false, ...h })
    const options = find(tree, (el) => (el.props as Props)['data-option'] !== undefined)
    expect(options.map((el) => (el.props as Props)['data-option'])).toEqual(['Bạn mới'])
    ;(options[0].props as Props).onClick?.()
    expect(h.onChoose).toHaveBeenCalledWith('Bạn mới')
  })

  it('offers to use the voucher again when it is off', () => {
    const h = handlers()
    const off = { ...vip, off: true }
    const tree = VoucherLine({ voucher: off, disabled: false, ...h })
    expect(byAction(tree, 'voucher_off')).toHaveLength(0)
    const [on] = byAction(tree, 'voucher_on')
    ;(on.props as Props).onClick?.()
    expect(h.onOn).toHaveBeenCalledTimes(1)
    expect(renderToString(tree as ReactElement)).toContain('Dùng lại voucher')
  })

  it('does not tap while the order is being placed', () => {
    const html = renderToString(<VoucherLine voucher={vip} disabled {...handlers()} />)
    expect(/<button[^>]*data-action="voucher_off"[^>]*>/.exec(html)?.[0]).toContain(' disabled=""')
  })
})

describe('codeStep', () => {
  it('sends the typed code once and clears it at once', () => {
    const sent = codeStep('  vip20 ')
    expect(sent).toEqual({ draft: '', send: 'vip20' })
    // A second press finds nothing typed: nothing is sent again.
    expect(codeStep(sent.draft).send).toBeUndefined()
  })

  it('sends nothing for an empty code', () => {
    expect(codeStep('   ')).toEqual({ draft: '' })
  })
})

describe('CodeEntry', () => {
  it('is a plain text input for the on-screen keyboard, without autofill', () => {
    const html = renderToString(
      <CodeEntry draft="" disabled={false} onChange={() => {}} onApply={() => {}} />,
    )
    expect(html).toContain('type="text"')
    expect(html).toContain('maxLength="50"')
    expect(html).toContain('autoComplete="off"')
    expect(html).toContain('autoCapitalize="off"')
    expect(html).toContain('Áp dụng')
  })

  it('shows the QR scan button only when the camera can read a voucher', () => {
    const entry = (props: Partial<Parameters<typeof CodeEntry>[0]>) =>
      renderToString(
        <CodeEntry draft="" disabled={false} onChange={() => {}} onApply={() => {}} {...props} />,
      )
    expect(entry({})).not.toContain('data-action="voucher_scan"')
    expect(entry({ scanReady: false, onScan: () => {} })).not.toContain('voucher_scan')
    const html = entry({ scanReady: true, onScan: () => {} })
    expect(html).toContain('data-action="voucher_scan"')
    expect(html).toContain('aria-label="Quét mã QR voucher"')
  })

  it('opens the scan dialog from the scan button, never while disabled', () => {
    const onScan = vi.fn()
    const props = { draft: '', onChange: () => {}, onApply: () => {}, scanReady: true, onScan }
    const [scan] = byAction(CodeEntry({ ...props, disabled: false }), 'voucher_scan')
    ;(scan.props as Props).onClick?.()
    expect(onScan).toHaveBeenCalledTimes(1)
    const [off] = byAction(CodeEntry({ ...props, disabled: true }), 'voucher_scan')
    expect((off.props as { disabled?: boolean }).disabled).toBe(true)
  })

  it('applies the code from the button', () => {
    const onApply = vi.fn()
    const tree = CodeEntry({ draft: 'vip', disabled: false, onChange: () => {}, onApply })
    const [apply] = byAction(tree, 'voucher_code')
    ;(apply.props as Props).onClick?.()
    expect(onApply).toHaveBeenCalledTimes(1)
  })
})

describe('voucherErrorText', () => {
  it('translates each host code', () => {
    expect(voucherErrorText('voucher_needs_member')).toBe(
      'Mã này cần tài khoản Trend — bạn nhập số điện thoại trước nhé',
    )
    expect(voucherErrorText('voucher_not_found')).toBe('Không tìm thấy mã này')
    expect(voucherErrorText('voucher_qr_invalid')).toBe(
      'Mã QR này không phải voucher. Bạn thử phiếu khác nhé',
    )
    expect(voucherErrorText('voucher_scan_busy')).toBe(
      'Bạn trả Xu cho đơn đang chờ trước, rồi quét voucher nhé',
    )
    expect(voucherErrorText('voucher_not_applicable')).toBe('Mã này không dùng được cho đơn này')
    expect(voucherErrorText('voucher_type_unsupported')).toBe(
      'Kiosk chưa hỗ trợ loại voucher này, mời bạn ra quầy',
    )
    expect(voucherErrorText('voucher_no_longer_applies')).toBe(
      'Voucher không còn áp dụng cho giỏ hàng này',
    )
    expect(voucherErrorText('voucher_unavailable')).toBe(
      'Hiện chưa kiểm tra được voucher, bạn thử lại sau nhé',
    )
    expect(voucherErrorText('voucher_needs_cart')).toBe('Bạn chọn món trước rồi nhập mã nhé')
    expect(voucherErrorText('voucher_not_listed')).toBe('Voucher này không có cho giỏ hàng này')
  })

  it('says a POS refusal in Vietnamese and never shows its English reason', () => {
    const cases: [string, string][] = [
      ['User not in user group that can use voucher', 'Mã này không dành cho nhóm của bạn'],
      ['Voucher has expired', 'Mã đã hết hạn'],
      ['Voucher is inactive', 'Mã đã hết hạn'],
      ['Voucher is not active', 'Mã đã hết hạn'],
      ['Voucher has no remaining usage', 'Mã đã hết lượt dùng'],
      ['Voucher is out of uses', 'Mã đã hết lượt dùng'],
      ['Order value is less than min order value', 'Đơn chưa đủ giá trị tối thiểu của mã'],
      ['MINIMUM ORDER VALUE not met', 'Đơn chưa đủ giá trị tối thiểu của mã'],
      ['Voucher is not applicable for these products', 'Mã không áp dụng cho món trong giỏ'],
      ['Product not in voucher', 'Mã không áp dụng cho món trong giỏ'],
      ['Voucher not applicable', 'Mã không áp dụng cho món trong giỏ'],
      [
        'Must verify identity to use voucher',
        'Mã này cần tài khoản Trend — bạn nhập số điện thoại trước nhé',
      ],
      ['Something else entirely', 'Mã không dùng được cho đơn này'],
      ['', 'Mã không dùng được cho đơn này'],
    ]
    for (const [reason, text] of cases) {
      expect(voucherErrorText('voucher_rejected:' + reason), reason).toBe(text)
    }
    expect(voucherErrorText('voucher_rejected')).toBe('Mã không dùng được cho đơn này')
    expect(voucherErrorText('voucher_rejected:Voucher ··· is expired')).not.toContain('expired')
  })

  it('has a generic text for any other code', () => {
    expect(voucherErrorText('whatever')).toBe('Voucher không dùng được')
  })
})

describe('VoucherBlock', () => {
  const block = (props: Partial<Parameters<typeof VoucherBlock>[0]> = {}) =>
    renderToString(
      <VoucherBlock
        voucher={null}
        member={null}
        entryAllowed
        entryOpen={false}
        disabled={false}
        onCode={() => {}}
        onOff={() => {}}
        onOn={() => {}}
        onChoose={() => {}}
        onOpenEntry={() => {}}
        {...props}
      />,
    )

  it('offers the scan button with the code field when the camera can read', () => {
    expect(block({ scanReady: true, onScan: () => {} })).toContain('voucher_scan')
    expect(block({ scanReady: true, onScan: () => {}, entryAllowed: false })).not.toContain(
      'voucher_scan',
    )
  })

  it('shows a labelled code field directly when the host accepts codes', () => {
    expect(block()).toContain('Mã giảm giá')
    expect(block({ entryAllowed: false })).not.toContain('Mã giảm giá')
  })

  it('shows the input without an extra tap and hides it when codes are unavailable', () => {
    expect(block()).toContain('<input')
    expect(block({ entryAllowed: false })).not.toContain('<input')
  })

  it('shows the host error in Vietnamese', () => {
    const html = block({
      voucher: { ...vip, title: null, error: 'voucher_needs_member' },
    })
    expect(html).toContain('Mã này cần tài khoản Trend — bạn nhập số điện thoại trước nhé')
  })

  it('does not tell a member who has just signed in to sign in', () => {
    const html = block({
      member: { label: 'Minh', points: 0, usualItems: [] },
      voucher: { ...vip, title: null, error: 'voucher_needs_member' },
    })
    expect(html).not.toContain('cần tài khoản Trend')
  })
})
