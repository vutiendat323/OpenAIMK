import { usePreferences } from '../usePreferences'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { DoneOrders } from './DoneOrders'
import type { ImageMap, MenuItem, Order, Progress } from '../types'

const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'Chưa xử lý được yêu cầu.'
const statusLabels: Record<string, string> = {
  pending_acceptance: 'Chờ tiếp nhận',
  accepted: 'Đã tiếp nhận',
  preparing: 'Đang chuẩn bị',
  ready: 'Sẵn sàng',
  completed: 'Hoàn tất',
  cancelled: 'Đã hủy',
  unverified: 'Chưa xác minh',
  paid: 'Đã xác minh thanh toán',
  unpaid: 'Chưa thanh toán',
  requested: 'Chờ kiểm tra',
  acknowledged: 'Đã tiếp nhận',
  resolved: 'Đã xử lý',
}

export function ProgressPanel({
  open,
  token,
  images = {},
  items = [],
  onReorder = () => {},
}: {
  open: boolean
  token: string
  images?: ImageMap
  // The menu, to show each order's drink picture.
  items?: MenuItem[]
  // "Đặt lại đơn": puts an order's drinks back in the cart.
  onReorder?: (order: Order) => void
}) {
  const { t } = usePreferences()
  const [progress, setProgress] = useState<Progress | null>(null)
  const [error, setError] = useState('')
  const live = useRef(true)
  const lock = useRef(false)
  useEffect(
    () => () => {
      live.current = false
    },
    [],
  )
  const refresh = useCallback(async () => {
    if (lock.current) return
    lock.current = true
    try {
      const result = await api.progress(token)
      if (live.current) {
        setProgress(result)
        setError('')
        for (const ord of result.orders) {
          if (ord.merchant && !ord.payment?.qr_image) {
            void api
              .payment(token, ord.id)
              .then((pmt) => {
                if (live.current && pmt.qr_image) {
                  setProgress((prev) => {
                    if (!prev) return prev
                    return {
                      ...prev,
                      orders: prev.orders.map((o) =>
                        o.id === ord.id ? { ...o, payment: { ...o.payment, ...pmt } } : o,
                      ),
                    }
                  })
                }
              })
              .catch(() => {})
          }
        }
      }
    } catch (error) {
      if (live.current) setError(errorText(error))
    } finally {
      lock.current = false
    }
  }, [token])
  useEffect(() => {
    if (!open) return
    void Promise.resolve().then(refresh)
    const timer = window.setInterval(() => void refresh(), 15000)
    return () => window.clearInterval(timer)
  }, [open, refresh]) // token is fixed for this guest; component remounts at reset
  return (
    <section
      className="service-panel progress-panel"
      hidden={!open}
      aria-labelledby="progress-panel-title"
    >
      <header className="service-panel-header kfc-service-panel-header">
        <h2 id="progress-panel-title" className="kfc-orders-title">
          {t('CÁC ĐƠN HÀNG ĐÃ ĐẶT')}
        </h2>
      </header>
      <div className="service-body">
        {error && (
          <p role="alert" className="form-error">
            {t(error)}
          </p>
        )}
        {progress && (
          <DoneOrders
            orders={progress.orders}
            items={items}
            images={images}
            onReorder={onReorder}
          />
        )}
        {progress?.handoffs.map((handoff) => (
          <article key={handoff.id} className="progress-card kfc-handoff-card">
            <div className="progress-card-title">
              <strong>{t('Lời nhắn hỗ trợ')}</strong>
              <span className="kfc-status-pill">
                {t(statusLabels[handoff.status] || handoff.status)}
              </span>
            </div>
            <p>{handoff.reason}</p>
            <small className="muted">
              {t(handoff.delivered ? 'Nhân viên nội bộ đã nhận' : 'Chưa chuyển đến quán')}
            </small>
          </article>
        ))}
      </div>
    </section>
  )
}
