import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { MemberOffers, PointsSwitch } from './MemberOffers'
import type { Member, Voucher } from '../types'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

const MINH: Member = { label: 'Minh', points: 1200, usualItems: [] }
const VIP: Voucher = {
  title: 'VIP',
  percent: 20,
  discountVnd: 11600,
  off: false,
  options: [{ title: 'VIP', percent: 20 }],
  error: null,
}
const noop = () => {}
const render = (props: Partial<Parameters<typeof MemberOffers>[0]> = {}) =>
  renderToString(
    <MemberOffers
      member={null}
      voucher={null}
      pointsUsed={0}
      disabled={false}
      qrReady={false}
      scanning={false}
      entryAllowed
      entryOpen={false}
      onScan={noop}
      onPhone={noop}
      onForget={noop}
      onCode={noop}
      onOff={noop}
      onOn={noop}
      onChoose={noop}
      onOpenEntry={noop}
      onPoints={noop}
      {...props}
    />,
  )

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}

describe('MemberOffers', () => {
  it('shows only the illustrated sign-in shortcut to a guest with no voucher entry', () => {
    const html = render({ entryAllowed: false })
    expect(html).toContain('Tôi là thành viên')
    expect(html).toContain('member-shortcuts')
    expect(html).not.toContain('10_47_28 AM-1.png')
    expect(html).not.toContain('10_47_30 AM-3.png')
    expect(html).toContain('10_47_32 AM-4.png')
    expect(html).not.toContain('Quyền lợi thành viên')
    expect(html).not.toContain('role="tablist"')
    expect(html).not.toContain('Ví voucher')
    expect(html).not.toContain('Tích điểm')
    expect(html).not.toContain('points-switch')
    expect(html).not.toContain('data-method')
  })

  it('shows the current voucher in the default tab and keeps redemption in its own tab', () => {
    const html = render({ member: MINH, voucher: VIP })
    expect(html).toContain('Tài khoản của tôi')
    expect(html).toContain('10_47_28 AM-1.png')
    expect(html).toContain('10_47_30 AM-3.png')
    expect(html).toContain('10_47_32 AM-4.png')
    expect(html).not.toContain('Minh')
    expect(html).toContain('VIP')
    expect(html).toContain('data-action="voucher_off"')
    expect(html).not.toContain('points-switch')
    expect(html).toContain('Mã giảm giá')
  })

  it('opens the voucher choice when Trend asks the guest to type a code', () => {
    expect(render({ member: MINH, voucher: VIP, entryOpen: true })).toContain('Mã giảm giá')
  })

  it('shows "Không dùng voucher" when the voucher is off', () => {
    expect(render({ member: MINH, voucher: { ...VIP, off: true } })).toContain('Không dùng voucher')
  })

  // Final review I5: a typed code the host refused still says why.
  it('keeps the voucher block open while the host reports a voucher error', () => {
    const refused = { ...VIP, title: null, error: 'voucher_not_found' }
    expect(render({ member: MINH, voucher: refused })).toContain('Không tìm thấy mã này')
  })

  // Owner B, 2026-12-02: a guest with no member may use a voucher that verifies no identity.
  it('shows a guest the voucher wallet without the member tabs', () => {
    const html = render({ voucher: VIP, entryOpen: true })
    expect(html).toContain('guest-vouchers')
    expect(html).toContain('Ví voucher')
    expect(html).toContain('data-action="voucher_off"')
    expect(html).toContain('Mã giảm giá')
    expect(html).toContain('Tôi là thành viên')
    expect(html).not.toContain('role="tablist"')
    expect(html).not.toContain('points-switch')
  })

  // Owner, 2026-12-03: a guest sees "Ví voucher" beside "Tôi là thành viên", never "Tích điểm".
  it('shows a guest the voucher shortcut beside the sign-in one', () => {
    const html = render()
    expect(html).toContain('data-vouchers="true"')
    expect(html).toContain('10_47_28 AM-1.png')
    expect(html).toContain('10_47_32 AM-4.png')
    expect(html).not.toContain('10_47_30 AM-3.png')
    expect(html).not.toContain('Tích điểm')
    expect(html.indexOf('10_47_28 AM-1.png')).toBeLessThan(html.indexOf('10_47_32 AM-4.png'))
  })

  it('tells a guest when a code needs the member', () => {
    const refused = { ...VIP, title: null, options: [], error: 'voucher_needs_member' }
    expect(render({ voucher: refused })).toContain('Mã này cần tài khoản Trend')
  })
})

describe('PointsSwitch', () => {
  it('points tap sends all, then 0', () => {
    for (const [pointsUsed, sent] of [
      [0, 'all'],
      [1200, 0],
    ] as const) {
      const onPoints = vi.fn()
      const [button] = find(
        PointsSwitch({ member: MINH, pointsUsed, disabled: false, onPoints }),
        (el) => (el.props as { className?: string }).className === 'points-switch',
      )
      ;(button.props as { onClick: () => void }).onClick()
      expect(onPoints).toHaveBeenCalledWith(sent)
    }
  })

  it('is absent for a member with no points', () => {
    expect(
      PointsSwitch({
        member: { ...MINH, points: 0 },
        pointsUsed: 0,
        disabled: false,
        onPoints: noop,
      }),
    ).toBeNull()
  })
})
