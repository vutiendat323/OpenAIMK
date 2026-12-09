import { Check } from 'lucide-react'
import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'
import { money } from '../api'
import type { PaymentMethod } from '../types'

const METHODS: { value: PaymentMethod; label: string; hint: string }[] = [
  { value: 'vietqr', label: 'Chuyển khoản VietQR', hint: 'Quét bằng app ngân hàng' },
  { value: 'xu', label: 'Xu trong app Trend', hint: 'Trả bằng ví Xu của tài khoản' },
]

/**
 * Thanh toán before an order exists, laid out like a KFC kiosk checkout (owner 2026-11-28): a
 * radio list of ways to pay, the live total, and one "Đặt đơn" button that places the order.
 */
export function PayMethodStep({
  totalVnd,
  pointsUsed,
  method,
  member,
  disabled,
  sendDisabled,
  change,
  onSelect,
  onSend,
  onBackToCart,
  earlier,
  onShowEarlier,
  onDropPoints,
}: {
  totalVnd: number
  // The member's points in this total: used by default (owner 2026-12-03), said here.
  pointsUsed: number
  method: PaymentMethod
  member: boolean
  disabled: boolean
  // A method change is on its way to the host: the total on screen is not final yet.
  sendDisabled: boolean
  change: { method: PaymentMethod; from: number; to: number; droppedVoucher: string | null } | null
  onSelect: (method: PaymentMethod) => void
  onSend: () => void
  onBackToCart: () => void
  // An earlier order of this guest still waits for payment: one line here, its QR on its own.
  earlier: { card: number | null; totalVnd: number } | null
  onShowEarlier: () => void
  onDropPoints: () => void
}) {
  const { t } = usePreferences()
  return (
    <section className="pay-step" aria-labelledby="pay-step-title">
      {earlier && (
        <div className="pay-step-earlier-note" role="status">
          <span>
            {`${earlier.card ? `${t('Đơn số')} ${earlier.card} ` : `${t('Một đơn')} `}${t('chưa thanh toán')} · ${money(earlier.totalVnd)}`}
          </span>
          <Button
            type="button"
            variant="outline"
            className="pay-step-earlier-open"
            disabled={disabled}
            onClick={onShowEarlier}
          >
            {t('Xem mã QR')}
          </Button>
        </div>
      )}
      <header className="pay-step-header">
        <h2 id="pay-step-title">{t('Thanh toán')}</h2>
        <Button
          type="button"
          variant="outline"
          className="pay-step-back-cart"
          disabled={disabled}
          onClick={onBackToCart}
        >
          {t('Quay lại giỏ')}
        </Button>
      </header>
      <p className="pay-step-label" id="pay-step-label">
        {t('Chọn cách thanh toán')}
      </p>
      <div className="pay-step-options" role="radiogroup" aria-labelledby="pay-step-label">
        {METHODS.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            className="pay-step-option"
            data-method={option.value}
            aria-checked={method === option.value}
            disabled={disabled}
            onClick={() => onSelect(option.value)}
          >
            <span className="pay-step-radio" aria-hidden="true">
              {method === option.value && <Check />}
            </span>
            <span className="pay-step-option-text">
              <span className="pay-step-option-label">{t(option.label)}</span>
              <span className="pay-step-option-hint">{t(option.hint)}</span>
              {option.value === 'xu' && !member && (
                <span className="pay-step-option-hint">
                  {t('Muốn tích điểm? Quay lại Xem lại giỏ, bấm Tôi là thành viên trước.')}
                </span>
              )}
            </span>
          </button>
        ))}
      </div>
      {change && (
        <div className="pay-step-change" role="status">
          <strong>{t('Tổng tiền thay đổi')}</strong>
          <span>
            {change.droppedVoucher
              ? `Voucher ${change.droppedVoucher} ${t('không áp dụng khi trả bằng')} ${change.method === 'xu' ? 'Xu' : 'VietQR'}`
              : t('Giỏ hàng hoặc ưu đãi vừa thay đổi.')}
          </span>
          <span>{`${t('Trước')}: ${money(change.from)} → ${t('Mới')}: ${money(change.to)}`}</span>
        </div>
      )}
      {pointsUsed > 0 && (
        <div className="pay-step-points" role="status">
          <span>{`${t('Đã dùng')} ${pointsUsed.toLocaleString('vi-VN')} ${t('điểm')}`}</span>
          <Button
            type="button"
            variant="outline"
            className="pay-step-points-drop"
            disabled={disabled}
            onClick={onDropPoints}
          >
            {t('Bỏ đổi điểm')}
          </Button>
        </div>
      )}
      <p className="pay-step-total">
        <span>{t('Tổng')}</span>
        <strong>{money(totalVnd)}</strong>
      </p>
      <Button
        type="button"
        className="pay-step-send"
        disabled={disabled || sendDisabled}
        onClick={onSend}
      >
        {t('Đặt đơn')}
      </Button>
    </section>
  )
}
