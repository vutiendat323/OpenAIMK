import type { Character } from './usePreferences'

// Settings → Nhân vật. The Pet (Volt) stays the default (user decision 2026-11-14); Robot Trend
// is the owner's Trend AI robot (docs/superpowers/specs/2026-12-02-kiosk-trend-robot-design.md).
export const characterChoices: readonly { value: Character; label: string }[] = [
  { value: 'avatar3d', label: 'Avatar 3D' },
  { value: 'pet', label: 'Pet' },
  { value: 'trend', label: 'Robot Trend' },
]

export type PetCharacter = Exclude<Character, 'avatar3d'>

// Browser pets draw themselves with Wobnimo and speak through the Pet speaker; only the 3D
// avatar uses its video service.
export function isPetCharacter(character: Character): character is PetCharacter {
  return character !== 'avatar3d'
}

// A stored or chosen value; anything unknown (such as the removed 'santa') is the Pet.
export function parseCharacter(value: string | null): Character {
  return characterChoices.find((choice) => choice.value === value)?.value ?? 'pet'
}
