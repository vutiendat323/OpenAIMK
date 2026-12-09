import { ChevronDown } from 'lucide-react'
import { usePreferences } from '../usePreferences'
import { money } from '../api'
import { doneOrders } from '../checkoutSteps'
import { ProductImage } from './ProductImage'
import type { ImageMap, MenuItem, Order } from '../types'

function formatOrderDate(isoString: string, lang: string): string {
  const d = new Date(isoString)
  if (isNaN(d.getTime())) return ''
  if (lang === 'vi') return `ĐÃ ĐẶT VÀO THG ${d.getMonth() + 1} ${d.getDate()}`
  const months = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split(' ')
  return `ORDERED ON ${months[d.getMonth()]} ${d.getDate()}`
}

/**
 * Hoàn tất: the kiosk's KFC order cards (owner 2026-11-28), one per paid or local-queue order,
 * newest open: the date and total, then the drink's picture beside its lines, and Đặt lại đơn.
 */
export function DoneOrders({
  orders,
  items,
  images,
  onReorder,
}: {
  orders: Order[]
  items: MenuItem[]
  images: ImageMap
  // Puts this order's drinks back in the cart ("Đặt lại đơn").
  onReorder: (order: Order) => void
}) {
  const { t, language = 'vi' } = usePreferences()
  const { latest, earlier } = doneOrders(orders)
  if (!latest)
    return (
      <div className="progress-empty">
        <h3>{t('Chưa có đơn đã thanh toán')}</h3>
      </div>
    )
  return (
    <>
      {[latest, ...earlier].map((order, index) => {
        const first = order.lines[0]
        const item =
          items.find((candidate) => candidate.id === first?.item_id) ??
          ({ id: first?.item_id ?? '', name: first?.name ?? '' } as MenuItem)
        return (
          <details className="kfc-order-card progress-card" key={order.id} open={index === 0}>
            <summary className="kfc-order-summary">
              <span className="kfc-order-summary-title">
                {formatOrderDate(order.created_at, language) ||
                  `${t('ĐÃ ĐẶT VÀO')} #${order.id.slice(0, 8).toUpperCase()}`}
              </span>
              <div className="kfc-order-summary-meta">
                <strong className="kfc-order-total-vnd">{money(order.total_vnd)}</strong>
                <ChevronDown className="kfc-chevron" size={18} />
              </div>
            </summary>
            <div className="kfc-order-content">
              <div className="kfc-order-body">
                <div className="kfc-order-photo">
                  <ProductImage item={item} images={images} />
                </div>
                <div className="kfc-order-items">
                  {order.lines.map((line, lineIndex) => {
                    const options = Object.values(line.options ?? {}).filter(Boolean)
                    return (
                      <div className="kfc-order-line progress-line" key={lineIndex}>
                        <div className="kfc-order-line-info">
                          <h4 className="kfc-order-line-title">
                            {`${line.quantity}x ${line.name} ${money(line.subtotal_vnd)}`}
                          </h4>
                          {options.length > 0 && (
                            <div className="kfc-order-line-options">
                              {options.map((option, optionIndex) => (
                                <p key={optionIndex} className="kfc-order-option-item">
                                  {option}
                                </p>
                              ))}
                            </div>
                          )}
                          {line.note && <p className="kfc-order-line-note">{line.note}</p>}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
              <div className="kfc-order-footer">
                <div className="kfc-order-actions">
                  <button
                    type="button"
                    className="kfc-reorder-btn"
                    onClick={() => onReorder(order)}
                  >
                    {t('Đặt lại đơn')}
                  </button>
                </div>
              </div>
            </div>
          </details>
        )
      })}
    </>
  )
}
