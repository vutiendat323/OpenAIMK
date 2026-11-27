import { renderToString } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { PreferencesProvider } from './preferences'
import { usePreferences } from './usePreferences'

function CharacterName() {
  return <span>{usePreferences().character}</span>
}

describe('PreferencesProvider', () => {
  it('gives a browser that never chose a character the Pet (user decision 2026-11-14)', () => {
    const html = renderToString(
      <PreferencesProvider>
        <CharacterName />
      </PreferencesProvider>,
    )
    expect(html).toContain('pet')
    expect(html).not.toContain('avatar3d')
  })
})
