import { renderToString } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PreferencesProvider } from './preferences'
import { usePreferences } from './usePreferences'

function CharacterName() {
  return <span>{usePreferences().character}</span>
}

const render = () =>
  renderToString(
    <PreferencesProvider>
      <CharacterName />
    </PreferencesProvider>,
  )

const storedCharacter = (value: string) =>
  vi.stubGlobal('localStorage', { getItem: () => value, setItem() {} })

describe('PreferencesProvider', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('gives a browser that never chose a character the Pet (user decision 2026-11-14)', () => {
    const html = render()
    expect(html).toContain('pet')
    expect(html).not.toContain('avatar3d')
  })

  it('restores Robot Trend when staff chose it', () => {
    storedCharacter('trend')
    expect(render()).toContain('<span>trend</span>')
  })

  it('gives Volt to a browser that still stores the removed Robot Noel', () => {
    storedCharacter('santa')
    expect(render()).toContain('<span>pet</span>')
  })
})
