import { describe, expect, it } from 'vitest'
import { compileCached } from 'wobnimo'
import { volt } from 'wobnimo/characters/volt'
import { trend, trendPalette } from './trend'
import { trendSpec } from './trendSpec'

describe('Robot Trend', () => {
  it('is its own character, named for Settings', () => {
    expect(trend.id).toBe('trend')
    expect(trend.name).toBe('Robot Trend')
  })

  it('stays within Wobnimo’s 48 parts and has a robot screen face', () => {
    expect(trend.parts.length).toBeLessThanOrEqual(48)
    expect(trend.face?.kind).toBe('screen')
  })

  it('copies no part of Volt', () => {
    const voltParts = new Set(volt.parts.map((part) => JSON.stringify(part)))
    expect(trend.parts.filter((part) => voltParts.has(JSON.stringify(part)))).toEqual([])
  })

  it('prints Trend AI only in the kiosk’s compiled shader, not in the plain spec', () => {
    expect(compileCached(trend).fragment).toContain('sampleTrendText')
    expect(compileCached(trendSpec).fragment).not.toContain('sampleTrendText')
  })

  it('smiles with ^ ^ eyes when idle, as in the picture, only in the kiosk’s shader', () => {
    const idleSmile = 'is(state, E_HAPPY) || is(state, E_IDLE)'
    expect(compileCached(trend).fragment).toContain(idleSmile)
    expect(compileCached(trendSpec).fragment).not.toContain(idleSmile)
  })

  it('draws its face in smooth glowing lines, not LED dots, only in the kiosk’s shader', () => {
    expect(compileCached(trend).fragment).not.toContain('face(cellCentre')
    expect(compileCached(trend).fragment).toContain('trendHappyEyes(')
    expect(compileCached(trendSpec).fragment).toContain('face(cellCentre')
  })

  it('draws every state with faces in the picture’s style, none of the engine’s (Volt’s) set', () => {
    const faceFor = (fragment: string) => {
      const start = fragment.indexOf('float faceFor(')
      return fragment.slice(start, fragment.indexOf('\n}\n', start))
    }
    const kiosk = faceFor(compileCached(trend).fragment)
    for (const engineFace of ['faceEyes(', 'faceMouth(', 'faceZ(', 'fxStarLed(']) {
      expect(kiosk).not.toContain(engineFace)
    }
    for (const state of ['THINKING', 'LISTENING', 'SPEAKING', 'SLEEPING', 'WORKING', 'ERROR']) {
      expect(kiosk).toContain(`is(state, E_${state})`)
    }
    expect(faceFor(compileCached(trendSpec).fragment)).toContain('faceEyes(')
  })

  it('does not glitch its screen like an LED matrix', () => {
    expect(compileCached(trend).fragment).toContain('float glitch = 0.0;')
    expect(compileCached(trendSpec).fragment).not.toContain('float glitch = 0.0;')
  })

  it('stands on two legs and points with its right arm when idle', () => {
    const parents = new Map(trend.bones.map((bone) => [bone.name, bone.parent]))
    expect(parents.get('legL')).toBe('body')
    expect(parents.get('legR')).toBe('body')
    expect(Object.keys(trend.acting?.idle ?? {})).toContain('shoulderR')
  })

  it('gives every material a palette colour', () => {
    expect(Object.keys(trendPalette).sort()).toEqual(Object.keys(trend.materials).sort())
  })
})
