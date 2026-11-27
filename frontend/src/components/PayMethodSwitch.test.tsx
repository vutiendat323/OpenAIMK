import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { PayMethodSwitch } from './PayMethodSwitch'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}
type Props = { 'data-method'?: string; onClick?: () => void }
const buttons = (element: ReactElement) =>
  find(element, (el) => 'data-method' in (el.props as Props))

describe('PayMethodSwitch', () => {
  it('shows VietQR and Xu with the chosen one pressed', () => {
    const html = renderToString(<PayMethodSwitch value="xu" onChange={() => {}} />)
    expect(html).toContain('VietQR')
    expect(html).toContain('Xu')
    expect(/<button[^>]*data-method="xu"[^>]*>/.exec(html)?.[0]).toContain('aria-checked="true"')
    expect(/<button[^>]*data-method="vietqr"[^>]*>/.exec(html)?.[0]).toContain(
      'aria-checked="false"',
    )
  })

  it('sends the other method when it is tapped', () => {
    const onChange = vi.fn()
    const found = buttons(PayMethodSwitch({ value: 'vietqr', onChange }))
    for (const button of found) (button.props as Props).onClick?.()
    expect(onChange).toHaveBeenCalledTimes(1)
    expect(onChange).toHaveBeenCalledWith('xu')
  })

  it('sends nothing while disabled', () => {
    const html = renderToString(<PayMethodSwitch value="vietqr" disabled onChange={() => {}} />)
    for (const tag of html.match(/<button[^>]*>/g) ?? []) expect(tag).toContain(' disabled=""')
  })

  it('the Xu choice asks a guest without a member to tap Tích điểm first', () => {
    const line = 'Bấm Tích điểm trước để trả Xu bằng camera'
    const render = (value: 'vietqr' | 'xu', member: boolean, qrCamera: boolean) =>
      renderToString(
        <PayMethodSwitch value={value} member={member} qrCamera={qrCamera} onChange={() => {}} />,
      )
    expect(render('xu', false, true)).toContain(line)
    expect(render('xu', true, true)).not.toContain(line)
    expect(render('xu', false, false)).not.toContain(line)
    expect(render('vietqr', false, true)).not.toContain(line)
    expect(renderToString(<PayMethodSwitch value="xu" onChange={() => {}} />)).not.toContain(line)
  })
})
