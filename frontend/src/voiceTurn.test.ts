import { describe, expect, it } from 'vitest'
import { voiceTurnAction } from './voiceTurn'

// 2026-11-23: a guest turn into silence must not mute Trend's next reply (four short replies
// were never heard live at 16:28); a guest cutting Trend off still holds it.
describe('voiceTurnAction', () => {
  it('only drops the queue when the server did not hold Trend', () => {
    expect(voiceTurnAction({ type: 'voice_turn', role: 'user', hold: false })).toBe('stop')
  })
  it('holds Trend when the guest cut it off or the kiosk stopped a reply', () => {
    expect(voiceTurnAction({ type: 'voice_turn', role: 'user', hold: true })).toBe('interrupt')
  })
  it('holds when an older server sends no hold field', () => {
    expect(voiceTurnAction({ type: 'voice_turn', role: 'user' })).toBe('interrupt')
  })
  it("resumes on Trend's turn", () => {
    expect(voiceTurnAction({ type: 'voice_turn', role: 'assistant' })).toBe('resume')
  })
})
