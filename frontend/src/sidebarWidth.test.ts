import { describe, expect, it } from 'vitest'
import { defaultSidebarWidth } from './sidebarWidth'

// Owner 2026-11-28: a wider sidebar (it was 40% of the screen, now 56%).
describe('defaultSidebarWidth', () => {
  it('takes 56% of a kiosk-sized screen', () => {
    expect(defaultSidebarWidth(1280)).toBe(717)
    expect(defaultSidebarWidth(1920)).toBe(1075)
  })

  it('never goes below 420px', () => {
    expect(defaultSidebarWidth(600)).toBe(420)
  })

  it('is still wider than before at every size', () => {
    for (const width of [768, 1024, 1280, 1920]) {
      expect(defaultSidebarWidth(width)).toBeGreaterThan(Math.max(360, Math.round(width * 0.4)))
    }
  })
})
