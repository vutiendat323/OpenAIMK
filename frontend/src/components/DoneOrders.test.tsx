import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { DoneOrders } from './DoneOrders'
import type { MenuItem, Order } from '../types'

vi.mock('../usePreferences', () => ({
  usePreferences: () => ({ t: (text: string) => text, language: 'vi' }),
}))

const line = {
  item_id: 'coffee',
  name: 'Cà phê sữa',
  quantity: 2,
  options: { size: 'Lớn' },
  note: 'ít đá',
  unit_price_vnd: 29000,
  subtotal_vnd: 58000,
}
const order = (o: Partial<Order>) =>
  ({
    id: 'o1',
    lines: [line],
    total_vnd: 58000,
    fulfillment: 'takeaway',
    table_label: null,
    notice: '',
    status: 'submitted',
    payment_status: 'unverified',
    created_at: '2026-11-28T05:00:00Z',
    delivery: '',
    ...o,
  }) as Order
const merchant = { state: 'ok' }
const items = [{ id: 'coffee', name: 'Cà phê sữa', product_id: 'p1' }] as MenuItem[]
const render = (orders: Order[]) =>
  renderToString(<DoneOrders orders={orders} items={items} images={{}} onReorder={() => {}} />)

// Owner 2026-11-28: Hoàn tất keeps the kiosk's KFC order cards: a field, a dropdown, an image.
describe('DoneOrders', () => {
  it('lists each done order as a KFC card, the newest open', () => {
    const html = render([
      order({ id: 'new', payment_status: 'paid', merchant, vibrating_card: 12 }),
      order({ id: 'old', payment_status: 'paid', merchant, vibrating_card: 11 }),
    ])
    const cards = html.match(/<details[^>]*kfc-order-card[^>]*>/g) ?? []
    expect(cards).toHaveLength(2)
    expect(cards[0]).toContain('open')
    expect(cards[1]).not.toContain('open')
    expect(html).toContain('ĐÃ ĐẶT VÀO THG 11 28')
    expect(html).toContain('58.000đ')
    expect(html).toContain('2x Cà phê sữa')
    expect(html).toContain('Lớn')
    expect(html).toContain('ít đá')
    // Owner 2026-11-28: no pickup-card or payment line on the card, like KFC.
    expect(html).not.toContain('Thẻ rung số')
    expect(html).not.toContain('Đã thanh toán')
  })

  it('lists a local-queue order too', () => {
    const html = render([order({})])
    expect(html).toContain('kfc-order-card')
    expect(html).not.toContain('Đã lưu yêu cầu')
  })

  it('leaves unpaid orders out', () => {
    const html = render([order({ merchant })])
    expect(html).toContain('Chưa có đơn đã thanh toán')
    expect(html).not.toContain('kfc-order-card')
  })

  it('offers Đặt lại đơn on each card and sends that order', () => {
    const paid = order({ id: 'p', payment_status: 'paid', merchant })
    expect(render([paid])).toContain('Đặt lại đơn')
    const onReorder = vi.fn()
    const tree = DoneOrders({ orders: [paid], items, images: {}, onReorder }) as ReactElement
    const [button] = find(
      tree,
      (el) => (el.props as { className?: string }).className === 'kfc-reorder-btn',
    )
    ;(button.props as { onClick: () => void }).onClick()
    expect(onReorder).toHaveBeenCalledWith(paid)
  })
})

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}
