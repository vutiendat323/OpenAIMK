import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { renderToString } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { FaceIdConsent, FaceIdMember } from './FaceIdConsent'
import { PreferencesProvider } from '../preferences'

const noop = () => {}
const render = (element: React.ReactElement) =>
  renderToString(<PreferencesProvider>{element}</PreferencesProvider>)

const card = (name: string) =>
  render(
    <FaceIdConsent
      open
      name={name}
      busy={false}
      error=""
      onNameChange={noop}
      onAgree={noop}
      onDecline={noop}
    />,
  )

describe('FaceIdConsent', () => {
  it('renders the consent copy and both buttons', () => {
    const html = card('Minh')
    for (const text of [
      'Lần sau Trend nhớ bạn nhé?',
      'Trend lưu tên bạn, dãy số đặc trưng khuôn mặt (không lưu ảnh) và các món bạn đã đặt.',
      'Dãy số khuôn mặt chỉ lưu trên máy kiosk này, có mã hóa. Tên và món bạn hay gọi được gửi cho trợ lý AI của Trend để trò chuyện với bạn.',
      'Tên của bạn',
      'Đồng ý',
      'Không',
    ])
      expect(html).toContain(text)
  })

  it('Đồng ý is disabled while the name is empty', () => {
    expect(card('')).toMatch(
      /data-face-id-agree="true"[^>]*disabled|disabled[^>]*data-face-id-agree="true"/,
    )
    expect(card('Minh')).not.toMatch(
      /data-face-id-agree="true"[^>]*disabled=""|disabled=""[^>]*data-face-id-agree="true"/,
    )
  })
})

describe('FaceIdMember (top bar chip, KFC style)', () => {
  const chip = render(<FaceIdMember name="vu tien dat" onForget={noop} />)

  it('shows the initial, the name and a Quên tôi action', () => {
    expect(chip).toContain('face-id-member')
    expect(chip).toContain('face-id-member-avatar')
    expect(chip).toMatch(/face-id-member-avatar[^>]*>V</)
    expect(chip).toContain('vu tien dat')
    expect(chip).toMatch(/<button[^>]*data-face-id-forget="true"[^>]*>.*Quên tôi/s)
  })

  it('names the chip for screen readers', () => {
    expect(chip).toMatch(/aria-label="[^"]*vu tien dat/)
  })

  it('renders nothing without a name', () => {
    expect(render(<FaceIdMember name="" onForget={noop} />)).toBe('')
  })
})

describe('Face-ID styling', () => {
  const css = readFileSync(resolve(__dirname, '../index.css'), 'utf8')
  const rule = (selector: string) =>
    new RegExp(selector.replace(/\./g, '\\.') + '\\s*\\{([^}]*)\\}').exec(css)?.[1] ?? ''

  it('the chip is part of the top bar flow, not a floating layer', () => {
    expect(rule('.face-id-member')).not.toMatch(/position:\s*fixed/)
    expect(css).not.toMatch(/\.face-id-forget/)
  })

  it('the chip is as tall as the cart bucket beside it (about 42px), not bigger', () => {
    const px = (selector: string, property: string) =>
      Number(new RegExp(property + ':\\s*(\\d+)px').exec(rule(selector))?.[1])
    expect(px('.face-id-member-avatar', 'width')).toBeLessThanOrEqual(32)
    expect(px('.face-id-member-name', 'font-size')).toBeLessThanOrEqual(16)
    expect(px('.face-id-member-forget', 'font-size')).toBeLessThanOrEqual(11)
    expect(rule('.face-id-member-forget')).not.toMatch(/min-height/)
    // The visible chip stays small; the tap target of Quên tôi grows invisibly around it.
    expect(css).toMatch(/\.face-id-member-forget::after\s*\{[^}]*inset:/)
  })

  it('the avatar is yellow and the action red, as in the KFC member chip', () => {
    expect(rule('.face-id-member-avatar')).toMatch(/background:\s*#f[0-9a-f]{5}/i)
    expect(rule('.face-id-member-forget')).toMatch(/color:\s*#e4002b/i)
  })

  it('the consent card sits above every kiosk layer', () => {
    const z = Number(/\.face-id-consent\s*\{[^}]*z-index:\s*(\d+)/.exec(css)?.[1])
    const dock = Number(/\.checkout-dock\s*\{[^}]*z-index:\s*(\d+)/.exec(css)?.[1])
    expect(z).toBeGreaterThan(dock)
    expect(card('Minh')).toContain('face-id-consent')
  })
})
