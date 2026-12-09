import type { ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { ProductPanel } from './OrderDialogs'
import type { MenuItem } from '../types'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))
// A dialog renders its content in a portal, which a string render skips.
vi.mock('./ui/dialog', () => {
  const part = ({ children }: { children?: ReactNode }) => <div>{children}</div>
  return {
    Dialog: part,
    DialogClose: part,
    DialogContent: part,
    DialogDescription: part,
    DialogTitle: part,
  }
})

const item = { id: 'a', name: 'Bạc xỉu', price_vnd: 39000, options: {} } as unknown as MenuItem

describe('ProductPanel', () => {
  // Owner, 2026-12-03: the Trend Coffee logo tops every popup.
  it('has the Trend Coffee logo above the drink', () => {
    // The panel remembers what had the focus, to give it back on close.
    vi.stubGlobal('document', { activeElement: null })
    const html = renderToString(
      <ProductPanel item={item} images={{}} onClose={() => {}} onAdd={() => {}} />,
    )
    expect(html).toContain('class="popup-logo" src="/logo-trend.png" alt="Trend Coffee"')
    expect(html.indexOf('popup-logo')).toBeLessThan(html.indexOf('Bạc xỉu'))
  })
})
