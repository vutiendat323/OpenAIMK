import { Fragment } from 'react'
import { money } from '../api'
import { usePreferences } from '../usePreferences'
import { methodLabels, orderStatus, printStates } from './data'
import type { DashboardOrder } from './data'

/** Everything about one order, for the panel beside the table. */
export function OrderDetail({ order }: { order: DashboardOrder }) {
  const { t } = usePreferences()
  const method = Object.fromEntries(methodLabels)
  const fulfillment =
    order.fulfillment === 'at_table'
      ? `${t('Tại bàn')} ${order.table_label ?? ''}`
      : order.fulfillment === 'takeaway'
        ? t('Mang đi')
        : null
  const facts: [string, string | number | null][] = [
    ['Tổng', money(order.total_vnd)],
    ['Thực thu', order.charged_vnd === null ? null : money(order.charged_vnd)],
    ['Hình thức', t(method[order.method])],
    ['Thanh toán', t(orderStatus(order))],
    ['Giảm giá voucher', order.voucher_discount_vnd ? money(order.voucher_discount_vnd) : null],
    ['Điểm đã dùng', order.points_used || null],
    ['Thành viên', order.member],
    ['Nhận món', fulfillment],
    ['Hóa đơn', order.print_state ? t(printStates[order.print_state] ?? order.print_state) : null],
    ['Mã đơn của quán', order.shop_slug],
  ]

  return (
    <div className="flex flex-col gap-4 text-sm break-words">
      <ul className="flex flex-col gap-2 border-b pb-3">
        {order.lines.map((line, index) => (
          <li key={index} className="flex justify-between gap-3">
            <span className="min-w-0">
              {`${line.quantity}× ${line.name}`}
              {Object.keys(line.options).length > 0 && (
                <small className="block text-muted-foreground">
                  {Object.values(line.options).join(', ')}
                </small>
              )}
              {line.note && <small className="block text-muted-foreground">{line.note}</small>}
            </span>
            <span className="whitespace-nowrap tabular-nums">{money(line.subtotal_vnd)}</span>
          </li>
        ))}
      </ul>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1.5">
        {facts
          .filter(([, value]) => value !== null && value !== '')
          .map(([label, value]) => (
            <Fragment key={label}>
              <dt className="text-muted-foreground">{t(label)}</dt>
              <dd className="m-0 min-w-0">{value}</dd>
            </Fragment>
          ))}
      </dl>
    </div>
  )
}
