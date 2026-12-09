import { describe, expect, it } from 'vitest'
import { needsGiftFetch, pickGiftOrder, ticketText } from './giftReveal'
import type { Gift, Order } from './types'

const order = (id: string, gift?: Gift) => ({ id, ...(gift ? { gift } : {}) }) as unknown as Order
const cup: Gift = { kind: 'cup', name: 'Ly TrendAI' }

describe('ticketText', () => {
  it('names the cup and the keychain on the ticket, to be taken at the counter', () => {
    expect(ticketText(cup)).toEqual({ title: 'Ly TrendAI', detail: 'Nhận tại quầy' })
    expect(ticketText({ kind: 'keychain', name: 'Móc khóa TrendAI' })).toEqual({
      title: 'Móc khóa TrendAI',
      detail: 'Nhận tại quầy',
    })
    // The name is the shop's: the title follows it.
    expect(ticketText({ kind: 'cup', name: 'Ly Noel' }).title).toBe('Ly Noel')
  })

  it('says a voucher is for the next order, with the card from the counter', () => {
    expect(ticketText({ kind: 'voucher', name: 'Voucher 15%' })).toEqual({
      title: 'Voucher 15%',
      detail: 'Cho đơn sau · nhận thẻ tại quầy',
    })
  })

  it('takes the voucher percent from the gift, 15 when it is missing or not a percent', () => {
    const voucher = (percent?: unknown) =>
      ticketText({ kind: 'voucher', name: 'Voucher', percent } as Gift).title
    expect(voucher(20)).toBe('Voucher 20%')
    expect(voucher(undefined)).toBe('Voucher 15%')
    expect(voucher(null)).toBe('Voucher 15%')
    for (const bad of [0, -5, 101, Number.NaN, Infinity, 'x'])
      expect(voucher(bad)).toBe('Voucher 15%')
  })

  it('translates the voucher title as a pattern, then puts the percent in', () => {
    const t = (text: string) => (text === 'Voucher {percent}%' ? '{percent}% voucher' : text)
    expect(ticketText({ kind: 'voucher', name: 'Voucher', percent: 20 }, t).title).toBe(
      '20% voucher',
    )
  })

  it("names an item gift by the shop's own name, to be taken at the counter", () => {
    expect(ticketText({ kind: 'item', name: 'Bình giữ nhiệt' })).toEqual({
      title: 'Bình giữ nhiệt',
      detail: 'Nhận tại quầy',
    })
  })
})

describe('pickGiftOrder', () => {
  it('uses the order the page holds when the ids match', () => {
    expect(pickGiftOrder('o1', order('o1', cup), [])).toEqual(cup)
  })

  it('does not take the gift of another order the page holds', () => {
    const other: Gift = { kind: 'voucher', name: 'Voucher 15%' }
    expect(pickGiftOrder('o1', order('o2', other), [])).toBeNull()
    expect(pickGiftOrder('o1', null, [])).toBeNull()
  })

  it('falls back to the orders fetched from the host', () => {
    const fetched = [order('o0'), order('o1', cup)]
    expect(pickGiftOrder('o1', order('o2'), fetched)).toEqual(cup)
    expect(pickGiftOrder('o1', null, fetched)).toEqual(cup)
  })

  it('returns null for an order without a gift', () => {
    expect(pickGiftOrder('o1', order('o1'), [order('o1')])).toBeNull()
    expect(pickGiftOrder('o1', null, [order('o1')])).toBeNull()
  })
})

describe('needsGiftFetch', () => {
  it('does not ask the host for an order the page already holds, with a gift or without', () => {
    expect(needsGiftFetch('o1', order('o1', cup))).toBe(false)
    expect(needsGiftFetch('o1', order('o1'))).toBe(false)
  })

  it('asks the host when the page holds another order or none', () => {
    expect(needsGiftFetch('o1', order('o2', cup))).toBe(true)
    expect(needsGiftFetch('o1', null)).toBe(true)
  })
})
