import { describe, expect, it } from 'vitest'
import { becamePaid } from './paymentStatus'

describe('becamePaid', () => {
  it('is true once, when the shown status first becomes paid', () => {
    expect(becamePaid(undefined, 'paid')).toBe(true)
    expect(becamePaid('pending', 'paid')).toBe(true)
    expect(becamePaid('paid', 'paid')).toBe(false)
    expect(becamePaid('pending', 'pending')).toBe(false)
    expect(becamePaid('pending', 'expired')).toBe(false)
  })
})
