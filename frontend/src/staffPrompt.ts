// Whether Settings and the microphone buttons ask for the staff code. The server writes its
// TREND_STAFF_PROMPT choice into the page; only an explicit "off" turns the prompt off, so a
// missing or unreadable value (dev server, older page) keeps the prompt on.
// Ctrl+Alt+S (kioskShortcuts) still hides or shows those buttons either way.

export function staffPromptRequired(
  doc: {
    querySelector: (selector: string) => { getAttribute: (name: string) => string | null } | null
  } = document,
) {
  return doc.querySelector('meta[name="staff-prompt"]')?.getAttribute('content') !== 'off'
}
