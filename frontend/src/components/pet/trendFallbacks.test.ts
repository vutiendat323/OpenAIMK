import { statSync } from 'node:fs'
import { expect, it } from 'vitest'
import type { PetState } from '../../petState'

const states: PetState[] = ['idle', 'thinking', 'listening', 'speaking', 'error']

it('has a Robot Trend picture for every kiosk state, shown while WebGL loads or if it fails', () => {
  for (const state of states) {
    const file = new URL(`../../../public/pet/trend-${state}.webp`, import.meta.url)
    expect(statSync(file).size, file.pathname).toBeGreaterThan(1000)
  }
})
