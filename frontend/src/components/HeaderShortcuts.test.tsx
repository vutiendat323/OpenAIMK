import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { HeaderShortcuts } from './HeaderShortcuts'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

const base = { member: false, disabled: false, onVoucher: () => {}, onMember: () => {} }
const render = (props: Partial<typeof base> = {}) =>
  renderToString(<HeaderShortcuts {...base} {...props} />)

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}

// Owner, 2026-12-03: "Ví voucher" and "Tôi là thành viên" in the topbar, icons only.
describe('HeaderShortcuts', () => {
  it('shows the two icons with no text, named for screen readers', () => {
    const html = render()
    expect(html).toContain('aria-label="Ví voucher"')
    expect(html).toContain('aria-label="Tôi là thành viên"')
    expect(html).toContain('10_47_28 AM-1.png')
    expect(html).toContain('10_47_32 AM-4.png')
    expect(html).not.toContain('<span')
    expect(html.indexOf('Ví voucher')).toBeLessThan(html.indexOf('Tôi là thành viên'))
  })

  it('names the member icon for a signed-in member', () => {
    expect(render({ member: true })).toContain('aria-label="Tài khoản của tôi"')
  })

  it('sends each tap to its own handler', () => {
    const onVoucher = vi.fn()
    const onMember = vi.fn()
    const buttons = find(
      HeaderShortcuts({ ...base, onVoucher, onMember }),
      (element) => typeof (element.props as { onClick?: unknown }).onClick === 'function',
    )
    expect(buttons).toHaveLength(2)
    for (const button of buttons) (button.props as { onClick: () => void }).onClick()
    expect(onVoucher).toHaveBeenCalledTimes(1)
    expect(onMember).toHaveBeenCalledTimes(1)
  })
})
