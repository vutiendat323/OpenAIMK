import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { PayMethodStep } from './PayMethodStep'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

const noop = () => {}
const props = {
  totalVnd: 46400,
  pointsUsed: 0,
  method: 'vietqr' as const,
  member: true,
  disabled: false,
  sendDisabled: false,
  change: null,
  onSelect: noop,
  onSend: noop,
  onBackToCart: noop,
  earlier: null,
  onShowEarlier: noop,
  onDropPoints: noop,
}
function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}
type Props = { 'data-method'?: string; className?: string; onClick?: () => void }
const byClass = (element: ReactElement, name: string) =>
  find(element, (el) => (el.props as Props).className === name)[0].props as Props

describe('PayMethodStep (KFC style)', () => {
  // Owner, 2026-12-03: points are used by default, so the guest sees them and can refuse here.
  it('says the points used and lets the guest keep them', () => {
    expect(renderToString(<PayMethodStep {...props} />)).not.toContain('pay-step-points')
    const html = renderToString(<PayMethodStep {...props} pointsUsed={2747} />)
    expect(html).toContain('Đã dùng 2.747 điểm')
    expect(html).toContain('Bỏ đổi điểm')
    const onDropPoints = vi.fn()
    const step = PayMethodStep({ ...props, pointsUsed: 2747, onDropPoints })
    byClass(step, 'pay-step-points-drop').onClick?.()
    expect(onDropPoints).toHaveBeenCalledOnce()
  })

  it('shows the title, the way back and the methods as a radio list', () => {
    const html = renderToString(<PayMethodStep {...props} />)
    expect(html).toContain('Thanh toán')
    expect(html).toContain('Quay lại giỏ')
    expect(html).toContain('Chọn cách thanh toán')
    expect(html).toContain('role="radiogroup"')
    expect([...html.matchAll(/data-method="(\w+)"/g)].map((m) => m[1])).toEqual(['vietqr', 'xu'])
    expect(/<button[^>]*data-method="vietqr"[^>]*>/.exec(html)?.[0]).toContain(
      'aria-checked="true"',
    )
    expect(/<button[^>]*data-method="xu"[^>]*>/.exec(html)?.[0]).toContain('aria-checked="false"')
    expect(html).toContain('46.400đ')
    expect(html).toContain('Đặt đơn')
  })

  it('selecting a row sends its method; it never places', () => {
    const onSelect = vi.fn()
    const onSend = vi.fn()
    const rows = find(PayMethodStep({ ...props, onSelect, onSend }), (el) =>
      Boolean((el.props as Props)['data-method']),
    )
    for (const row of rows) (row.props as Props).onClick?.()
    expect(onSelect.mock.calls).toEqual([['vietqr'], ['xu']])
    expect(onSend).not.toHaveBeenCalled()
  })

  it('Đặt đơn places, and Quay lại giỏ goes back', () => {
    const onSend = vi.fn()
    const onBackToCart = vi.fn()
    const element = PayMethodStep({ ...props, onSend, onBackToCart })
    byClass(element, 'pay-step-send').onClick?.()
    byClass(element, 'pay-step-back-cart').onClick?.()
    expect(onSend).toHaveBeenCalledTimes(1)
    expect(onBackToCart).toHaveBeenCalledTimes(1)
  })

  it('holds Đặt đơn while a method change is on its way', () => {
    const html = renderToString(<PayMethodStep {...props} sendDisabled />)
    expect(/<button[^>]*pay-step-send[^>]*>/.exec(html)?.[0]).toContain('disabled=""')
  })

  // Owner 2026-11-28: an earlier unpaid order is one line here; its QR opens on its own.
  it('names an earlier unpaid order in one line, with a button to its QR', () => {
    const onShowEarlier = vi.fn()
    const earlier = { card: 8, totalVnd: 65000 }
    const html = renderToString(<PayMethodStep {...props} earlier={earlier} />)
    expect(html).toContain('Đơn số 8 chưa thanh toán')
    expect(html).toContain('65.000đ')
    expect(html).toContain('Xem mã QR')
    expect(html).not.toContain('<img')
    byClass(
      PayMethodStep({ ...props, earlier, onShowEarlier }),
      'pay-step-earlier-open',
    ).onClick?.()
    expect(onShowEarlier).toHaveBeenCalledTimes(1)
  })

  it('shows no earlier-order line without one', () => {
    expect(renderToString(<PayMethodStep {...props} />)).not.toContain('chưa thanh toán')
  })

  it('hints members only to a non-member', () => {
    const hint = 'Muốn tích điểm? Quay lại Xem lại giỏ, bấm Tôi là thành viên trước.'
    expect(renderToString(<PayMethodStep {...props} member={false} />)).toContain(hint)
    expect(renderToString(<PayMethodStep {...props} />)).not.toContain(hint)
  })

  it('names the voucher the chosen method drops, above the button', () => {
    const change = { method: 'xu' as const, from: 46400, to: 58000, droppedVoucher: 'VIP' }
    const html = renderToString(<PayMethodStep {...props} method="xu" change={change} />)
    expect(html).toContain('Tổng tiền thay đổi')
    expect(html).toContain('Voucher VIP không áp dụng khi trả bằng Xu')
    expect(html).toContain('46.400đ')
    expect(html).toContain('58.000đ')
    expect(html.indexOf('Tổng tiền thay đổi')).toBeLessThan(html.indexOf('Đặt đơn'))
  })

  it('gives a general reason when no voucher was dropped', () => {
    const change = { method: 'xu' as const, from: 46400, to: 75000, droppedVoucher: null }
    const html = renderToString(<PayMethodStep {...props} method="xu" change={change} />)
    expect(html).toContain('Giỏ hàng hoặc ưu đãi vừa thay đổi.')
  })
})
