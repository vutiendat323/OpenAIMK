export const PHONE_LENGTH = 10
export const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '⌫', '0', 'Xong']

// One key press on the keypad. The number is typed here and leaves only with "Xong": the digits
// are cleared at once, so a second press cannot send it again and it never stays on screen.
export function keypadStep(digits: string, key: string): { digits: string; send?: string } {
  if (key === '⌫') return { digits: digits.slice(0, -1) }
  if (key === 'Xong')
    return digits.length === PHONE_LENGTH ? { digits: '', send: digits } : { digits }
  if (/^\d$/.test(key) && digits.length < PHONE_LENGTH) return { digits: digits + key }
  return { digits }
}
