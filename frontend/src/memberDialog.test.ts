import { describe, expect, it } from 'vitest'
import { memberDialogOpened } from './state'

describe('memberDialogOpened', () => {
  it('is true only when the host flag turns on', () => {
    expect(memberDialogOpened(false, true)).toBe(true)
    expect(memberDialogOpened(true, true)).toBe(false)
    expect(memberDialogOpened(true, false)).toBe(false)
    expect(memberDialogOpened(false, false)).toBe(false)
  })
})
