import { usePreferences } from '../usePreferences'
import { useEffect, useRef, useState } from 'react'
import { api, money } from '../api'
import { orderPlace } from '../orderPlace'
import { becamePaid, keepsPolling } from '../paymentStatus'
import type { Fulfillment, Payment, PaymentMethod } from '../types'
import { shownCard } from '../vibratingCard'
import { Button } from './ui/button'
import { CameraPreview } from './CameraPreview'
import './member-loyalty.css'

const labels: Record<string, string> = {
  paid: 'Quán đã xác nhận thanh toán thành công.',
  expired: 'QR đã hết hạn. Vui lòng nhờ nhân viên kiểm tra đơn trước khi thanh toán.',
  cancelled: 'Giao dịch đã hủy. Vui lòng liên hệ nhân viên.',
  not_connected: 'Đơn này đang lưu nội bộ, chưa có QR từ hệ thống quán.',
  uncertain: 'Chưa rõ quán đã nhận đơn hay chưa. Nhờ nhân viên kiểm tra trước khi đặt lại.',
  creating: 'Đang chờ hệ thống quán trả thông tin đơn và QR…',
  rejected: 'Hệ thống quán chưa tiếp nhận đơn. Vui lòng nhờ nhân viên kiểm tra.',
  review_required: 'Thông tin đơn hoặc thanh toán cần nhân viên kiểm tra. Chưa thể hiển thị QR.',
  unavailable: 'Chưa cập nhật được thanh toán. Nếu đã chuyển tiền, vui lòng giữ biên lai.',
  order_required: 'Chưa có đơn hàng để hiển thị QR thanh toán.',
}

// A member's Xu order before any QR exists: the guest shows the app's Xu QR to the camera.
export function XuWaitingPanel({
  amount,
  onShowShopQr,
  onSwitchToVietQr,
}: {
  amount?: number
  onShowShopQr?: () => void
  onSwitchToVietQr?: () => void
}) {
  const { t } = usePreferences()
  return (
    <div className="payment-xu-waiting">
      <div className="qr-scan-visuals">
        <CameraPreview label={t('Camera quét mã QR')} />
        <div className="payment-xu-guide">
          <img src="/kiosk_qr_smooth.webp" alt="" className="qr-scan-demo" />
          <p className="payment-xu-guide-text">
            {t('Mở app Trend, chọn thanh toán Xu và đưa mã QR đến camera, cách khoảng 20 cm.')}
          </p>
        </div>
      </div>
      {amount != null && <strong className="payment-xu-amount">{money(amount)}</strong>}
      {(onShowShopQr || onSwitchToVietQr) && (
        <>
          <span className="payment-xu-or">{t('HOẶC')}</span>
          <div className="payment-xu-options" aria-label={t('Các cách thanh toán khác')}>
            {onShowShopQr && (
              <Button
                variant="outline"
                className="payment-xu-shop-qr"
                onClick={onShowShopQr}
                aria-label={t('Mã Xu của quán')}
              >
                <img src="/coin.png" alt="" />
                {t('Mã Xu')}
              </Button>
            )}
            {onSwitchToVietQr && (
              <Button
                className="payment-switch-vietqr"
                onClick={onSwitchToVietQr}
                aria-label={t('Đổi sang VietQR')}
              >
                <img src="/vietQR.png" alt="" />
                VietQR
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  )
}

export function PaymentQr({
  token,
  orderId,
  merchantOrderId: orderMerchantId,
  initialPayment,
  variant = 'default',
  card,
  fulfillment,
  method,
  merchantError,
  onSwitchToVietQr,
  onShowShopQr,
  onPaid,
}: {
  token: string
  orderId?: string
  merchantOrderId?: string
  initialPayment?: Payment
  variant?: 'default' | 'checkout'
  card?: number
  fulfillment?: Fulfillment
  // How the guest pays this order; only a Xu order shows the hint and the way back to VietQR.
  method?: PaymentMethod
  // The merchant's error on the order: a failed Xu QR may still switch, a mismatch never.
  merchantError?: string
  onSwitchToVietQr?: () => void
  // The guest cannot scan: the host shows the shop's Xu QR for the order instead.
  onShowShopQr?: () => void
  // The shop confirmed the payment: called once, when the shown status first becomes paid.
  onPaid?: () => void
}) {
  const { t } = usePreferences()
  const [payment, setPayment] = useState<Payment | null>(initialPayment || null)
  // A switched order arrives with its new payment: show its QR at once, not after the next poll.
  const [shownInitial, setShownInitial] = useState(initialPayment)
  if (initialPayment !== shownInitial) {
    setShownInitial(initialPayment)
    setPayment(initialPayment || null)
  }
  const [now, setNow] = useState(() => Date.now())
  const [refreshKey, setRefreshKey] = useState(0)
  useEffect(() => {
    let active = true
    let timer = 0
    let id = orderId
    async function refresh() {
      try {
        if (!id) id = (await api.progress(token)).orders[0]?.id
        const result = id ? await api.payment(token, id) : { status: 'order_required' }
        if (!active) return
        setPayment(result)
        if (
          keepsPolling(result.status) ||
          (result.status === 'expired' &&
            result.expires_at &&
            Date.now() / 1000 < result.expires_at + 120)
        ) {
          timer = window.setTimeout(() => void refresh(), 3000)
        }
      } catch {
        if (active) {
          setPayment({ status: 'unavailable' })
          timer = window.setTimeout(() => void refresh(), 5000)
        }
      }
    }
    if (initialPayment && refreshKey === 0) {
      if (keepsPolling(initialPayment.status) || initialPayment.status === 'expired') {
        timer = window.setTimeout(() => void refresh(), 3000)
      }
    } else {
      void refresh()
    }
    const clock = window.setInterval(() => setNow(Date.now()), 1000)
    return () => {
      active = false
      clearTimeout(timer)
      clearInterval(clock)
    }
  }, [token, orderId, refreshKey, initialPayment])
  const remaining = payment?.expires_at
    ? Math.max(0, Math.ceil(payment.expires_at - now / 1000))
    : null
  const status = payment?.status === 'pending' && remaining === 0 ? 'expired' : payment?.status
  const lastStatus = useRef<string | undefined>(undefined)
  const paidCallback = useRef(onPaid)
  useEffect(() => {
    paidCallback.current = onPaid
  })
  useEffect(() => {
    if (becamePaid(lastStatus.current, status)) paidCallback.current?.()
    lastStatus.current = status
  }, [status])
  const cardFirst = variant === 'checkout' && status === 'pending'
  // The order waits for the guest's own Xu QR; the host says so with "awaiting_scan".
  const xuWaiting = status === 'awaiting_scan'
  const heading = (
    <h3>
      {t(
        status === 'paid'
          ? 'Đã thanh toán'
          : xuWaiting
            ? 'Trả bằng Xu'
            : status === 'pending' && method === 'xu'
              ? 'Quét mã QR Xu'
              : status === 'pending' && method === 'vietqr'
                ? 'Quét mã VietQR'
                : 'Quét QR thanh toán',
      )}
    </h3>
  )
  const pickupCard = shownCard(card, payment, status ?? '')
  const cardNumber =
    pickupCard === null ? null : (
      <span className="payment-card-number" aria-label={t('Thẻ số') + ' ' + pickupCard}>
        {pickupCard}
      </span>
    )
  const place = orderPlace(fulfillment, t)
  const payWithXu = method === 'xu' && status === 'pending'
  // A Xu QR the merchant would not make leaves the order for staff; VietQR still pays it.
  const canSwitch =
    payWithXu ||
    xuWaiting ||
    (method === 'xu' &&
      status === 'review_required' &&
      !['merchant_order_mismatch', 'merchant_payment_mismatch'].includes(merchantError ?? ''))
  const qrImage = status === 'pending' ? payment?.qr_image : null
  const qr = qrImage ? (
    <img
      className="merchant-qr"
      src={qrImage}
      alt={t('Mã QR thanh toán do Trend Coffee cung cấp')}
    />
  ) : null
  const amount = qrImage || xuWaiting ? payment?.amount_vnd : undefined
  const merchantOrderId = payment?.merchant_order_id || initialPayment?.merchant_order_id || orderMerchantId
  const minutes = remaining === null ? null : String(Math.floor(remaining / 60)).padStart(2, '0')
  const seconds = remaining === null ? null : String(remaining % 60).padStart(2, '0')
  return (
    <section
      className={`payment-qr${status === 'order_required' ? ' payment-qr-empty' : ''}`}
      data-status={status}
      aria-label={t('Thanh toán đơn hàng')}
      aria-live="polite"
    >
      {!cardFirst && heading}
      {cardNumber &&
        (variant === 'checkout' ? (
          <figure className="payment-card-pickup">
            <div className="payment-card-dock">
              <img src="/CardDock.png" alt="" />
            </div>
            <div className="payment-card-signal">
              <img src="/Animated%20green%20card%20signal%20indicator.gif" alt="" />
              {cardNumber}
            </div>
            <div className="payment-card-bill">
              <img src="/Receipt.png" alt="" />
            </div>
            {status === 'paid' && <figcaption>{t('Lấy thẻ tại đế và bill')}</figcaption>}
          </figure>
        ) : (
          cardNumber
        ))}
      {cardFirst && heading}
      {qr && (variant === 'checkout' ? <div className="merchant-qr-frame">{qr}</div> : qr)}
      {xuWaiting && (
        <XuWaitingPanel
          amount={variant === 'checkout' ? undefined : payment?.amount_vnd}
          onShowShopQr={onShowShopQr}
          onSwitchToVietQr={onSwitchToVietQr}
        />
      )}
      {payWithXu && (
        <div className="payment-xu-guide payment-qr-shop-guide">
          <img src="/SmartphoneQRCodeIcon.png" alt="" />
          <p className="payment-xu-guide-text">
            {t('Mở app Trend, chọn quét QR và hướng camera điện thoại vào mã trên màn hình.')}
          </p>
        </div>
      )}
      {!xuWaiting && canSwitch && onSwitchToVietQr && (
        <div className="payment-qr-alternative">
          {status === 'pending' && <span className="payment-xu-or">{t('HOẶC')}</span>}
          <Button
            variant="outline"
            className="payment-switch-vietqr"
            onClick={onSwitchToVietQr}
            aria-label={t('Đổi sang VietQR')}
          >
            {status === 'pending' && <img src="/vietQR.png" alt="" />}
            {status === 'pending' ? 'VietQR' : t('Đổi sang VietQR')}
          </Button>
        </div>
      )}
      {variant === 'checkout' ? (
        (amount != null || merchantOrderId || place || (qrImage && remaining !== null)) && (
          <div className="qr-box-content">
            <h4>{t('Thông tin đơn hàng')}</h4>
            {(amount != null || merchantOrderId || place) && (
              <dl>
                {amount != null && (
                  <div>
                    <dt>{t('Số tiền thanh toán')}</dt>
                    <dd className="qr-box-amount">{money(amount)}</dd>
                  </div>
                )}
                <div>
                  <dt>{t('Mã giao dịch')}</dt>
                  <dd className="payment-order-id">{merchantOrderId ? `#${merchantOrderId}` : '—'}</dd>
                </div>
                <div>
                  <dt>{t('Hình thức nhận món')}</dt>
                  <dd className="payment-order-place">{place || '—'}</dd>
                </div>
              </dl>
            )}
            {qrImage && minutes !== null && (
              <p className="payment-expiry">
                <span>{t('Hiệu lực còn')}</span>
                <span className="qr-box-timer" role="timer" aria-live="off">
                  <span>{minutes}</span>:<span>{seconds}</span>
                </span>
              </p>
            )}
          </div>
        )
      ) : (
        <>
          {qrImage && <strong>{money(amount ?? 0)}</strong>}
          {qrImage && remaining !== null && (
            <p className="payment-expiry">
              {t('Hiệu lực còn')} {Math.floor(remaining / 60)}:{seconds}
            </p>
          )}
          {merchantOrderId && (
            <small className="payment-order-id">
              {t('Mã giao dịch')}: {merchantOrderId}
            </small>
          )}
          {place && <small className="payment-order-place">{place}</small>}
        </>
      )}
      {status !== 'pending' && !xuWaiting && (
        <p>{t(status ? labels[status] || 'Đang chờ thông tin từ quán.' : 'Đang lấy QR…')}</p>
      )}
      {status &&
        ![
          'paid',
          'awaiting_scan',
          'creating',
          'order_required',
          'not_connected',
          'uncertain',
          'rejected',
          'pending',
        ].includes(status) && (
          <Button variant="outline" onClick={() => setRefreshKey((value) => value + 1)}>
            {t('Cập nhật thanh toán')}
          </Button>
        )}
    </section>
  )
}
