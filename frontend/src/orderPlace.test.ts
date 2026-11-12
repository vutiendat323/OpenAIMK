import { expect, it } from 'vitest'
import { orderPlace } from './orderPlace'
import { translate } from './translations'

const vi = (text: string) => translate('vi', text)
const en = (text: string) => translate('en', text)

it('names take out and dine in under the order code, in the chosen language', () => {
  expect(orderPlace('takeaway', null, vi)).toBe('Mang đi')
  expect(orderPlace('takeaway', null, en)).toBe('Take out')
  expect(orderPlace('at_table', null, vi)).toBe('Tại quán')
  expect(orderPlace('at_table', null, en)).toBe('Dine in')
})

it('adds the table for dine in when there is one', () => {
  expect(orderPlace('at_table', '3', vi)).toBe('Tại quán · Bàn 3')
  expect(orderPlace('at_table', ' 3 ', en)).toBe('Dine in · Table 3')
  expect(orderPlace('takeaway', '3', vi)).toBe('Mang đi')
})

it('shows nothing without a fulfillment', () => {
  expect(orderPlace(undefined, null, vi)).toBeNull()
  expect(orderPlace('', null, vi)).toBeNull()
})
