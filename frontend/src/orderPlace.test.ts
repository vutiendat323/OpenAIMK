import { expect, it } from 'vitest'
import { orderPlace } from './orderPlace'
import { translate } from './translations'

const vi = (text: string) => translate('vi', text)
const en = (text: string) => translate('en', text)

it('names take out and dine in under the order code, in the chosen language', () => {
  expect(orderPlace('takeaway', vi)).toBe('Mang đi')
  expect(orderPlace('takeaway', en)).toBe('Take out')
  expect(orderPlace('at_table', vi)).toBe('Tại quán')
  expect(orderPlace('at_table', en)).toBe('Dine in')
})

it('never shows the table number: the kiosk picks one for the shop, the guest sits anywhere', () => {
  expect(orderPlace('at_table', vi)).toBe('Tại quán')
  expect(orderPlace('at_table', en)).toBe('Dine in')
})

it('shows nothing without a fulfillment', () => {
  expect(orderPlace(undefined, vi)).toBeNull()
  expect(orderPlace('', vi)).toBeNull()
})
