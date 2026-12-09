import { describe, expect, it } from 'vitest'
import { characterChoices, isPetCharacter, parseCharacter } from './characters'

describe('kiosk characters', () => {
  it('offers Avatar 3D, Pet and Robot Trend in Settings', () => {
    expect(characterChoices).toEqual([
      { value: 'avatar3d', label: 'Avatar 3D' },
      { value: 'pet', label: 'Pet' },
      { value: 'trend', label: 'Robot Trend' },
    ])
  })

  it('runs Pet and Robot Trend in the browser, the 3D avatar on its video service', () => {
    expect(isPetCharacter('pet')).toBe(true)
    expect(isPetCharacter('trend')).toBe(true)
    expect(isPetCharacter('avatar3d')).toBe(false)
  })

  it('gives Volt to unknown or removed stored characters', () => {
    expect(parseCharacter('trend')).toBe('trend')
    expect(parseCharacter('avatar3d')).toBe('avatar3d')
    expect(parseCharacter('santa')).toBe('pet')
    expect(parseCharacter(null)).toBe('pet')
  })
})
