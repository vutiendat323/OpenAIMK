import { describe, expect, it } from 'vitest'
import { canAgree, faceIdInitial, faceIdOnEvent, memberInitial } from './faceId'

describe('Face-ID screen state', () => {
  it('opens the card on an offer and fills the spoken name', () => {
    const offered = faceIdOnEvent(faceIdInitial, { type: 'face_id_offer' })
    expect(offered.open).toBe(true)
    expect(faceIdOnEvent(offered, { type: 'face_id_name', name: 'Minh' }).name).toBe('Minh')
  })

  it('closes the card and shows Quên tôi once saved', () => {
    const open = { ...faceIdInitial, open: true, name: 'Minh' }
    const saved = faceIdOnEvent(open, { type: 'face_id_saved', name: 'Minh' })
    expect(saved.open).toBe(false)
    expect(saved.recognized).toBe('Minh')
  })

  it('a recognised guest gets Quên tôi; forgetting removes it', () => {
    const known = faceIdOnEvent(faceIdInitial, { type: 'face_id_known', name: 'Lan' })
    expect(known.recognized).toBe('Lan')
    expect(faceIdOnEvent(known, { type: 'face_id_forgotten' }).recognized).toBe('')
  })

  it('a new session or its end clears everything', () => {
    const busy = { open: true, name: 'Minh', recognized: 'Minh', busy: true, error: 'x' }
    expect(faceIdOnEvent(busy, { type: 'session' })).toEqual(faceIdInitial)
    expect(faceIdOnEvent(busy, { type: 'ended' })).toEqual(faceIdInitial)
  })

  it('Đồng ý needs a name of 1 to 40 characters', () => {
    expect(canAgree('')).toBe(false)
    expect(canAgree('   ')).toBe(false)
    expect(canAgree('x'.repeat(41))).toBe(false)
    expect(canAgree(' Minh ')).toBe(true)
  })

  it('the member chip shows the first letter of the name, upper case', () => {
    expect(memberInitial('vu tien dat')).toBe('V')
    expect(memberInitial('  đạt')).toBe('Đ')
    expect(memberInitial('Minh Anh')).toBe('M')
    expect(memberInitial('')).toBe('')
    expect(memberInitial('😀 x')).toBe('😀')
  })
})
