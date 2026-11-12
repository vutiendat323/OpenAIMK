import { expect, it } from 'vitest'
import { compileCached } from 'wobnimo'
import { volt as original } from 'wobnimo/characters/volt'
import { volt } from './volt'

it('prints METEK directly on the original body without a board or chest lamp', () => {
  expect(volt.parts).toEqual(
    original.parts.filter(
      (part) => !(part.bone === 'body' && ['rubber', 'lamp'].includes(part.material)),
    ),
  )
  expect(volt.materials).toEqual(original.materials)
  expect(volt.parts.some((part) => part.material === 'lamp')).toBe(false)
  expect(volt.face).toEqual(original.face)
  expect(volt.acting).toEqual(original.acting)
  expect(original.parts.some((part) => part.material === 'lamp')).toBe(true)
  // The cached program is also used after context restoration and by snapshots.
  expect(compileCached(volt).fragment).toContain('sampleMetekLogo')
})
