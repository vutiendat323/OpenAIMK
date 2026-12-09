import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { MemberGreeting } from './MemberGreeting'

vi.mock('../usePreferences', () => ({ usePreferences: () => ({ t: (text: string) => text }) }))

// Owner 2026-11-28: a KFC-style greeting on the menu once a member is known.
describe('MemberGreeting', () => {
  it('greets the member by name with their points and MEMBER', () => {
    const html = renderToString(
      <MemberGreeting member={{ label: 'Phong', points: 1200, usualItems: [] }} />,
    )
    expect(html).toContain('Chào Phong')
    expect(html).toContain('1.200')
    expect(html).toContain('THÀNH VIÊN')
  })

  it('shows the Xu wallet next to the points when the kiosk read it', () => {
    const html = renderToString(
      <MemberGreeting member={{ label: 'Phong', points: 1200, xu: 50000, usualItems: [] }} />,
    )
    expect(html).toContain('50.000')
    expect(html).toContain('Xu')
    expect(html.indexOf('1.200')).toBeLessThan(html.indexOf('50.000'))
  })

  it('leaves the Xu out when it was not read', () => {
    const html = renderToString(
      <MemberGreeting member={{ label: 'Phong', points: 1200, usualItems: [] }} />,
    )
    expect(html).not.toContain('Xu')
  })

  it('says "Chào bạn" when the account has no usable name', () => {
    for (const label of ['Thành viên ···123', 'Thành viên']) {
      const html = renderToString(<MemberGreeting member={{ label, points: 0, usualItems: [] }} />)
      expect(html).toContain('Chào bạn')
      expect(html).not.toContain('···')
    }
  })

  it('shows nothing without a member', () => {
    expect(renderToString(<MemberGreeting member={null} />)).toBe('')
  })
})
