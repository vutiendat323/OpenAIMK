import { describe, expect, it } from 'vitest'
import { staffPromptRequired } from './staffPrompt'

const page = (content: string | null) => ({
  querySelector: () => (content === null ? null : { getAttribute: () => content }),
})

describe('staffPromptRequired', () => {
  it('asks for the staff code unless the server turned the prompt off', () => {
    expect(staffPromptRequired(page('on'))).toBe(true)
    expect(staffPromptRequired(page('off'))).toBe(false)
  })

  it('keeps asking when the setting is missing or unreadable (dev server, old page)', () => {
    expect(staffPromptRequired(page(null))).toBe(true)
    expect(staffPromptRequired(page('__STAFF_PROMPT__'))).toBe(true)
    expect(staffPromptRequired(page(''))).toBe(true)
  })
})
