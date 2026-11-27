import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'
import type { PaymentMethod } from '../types'

const METHODS: { value: PaymentMethod; label: string }[] = [
  { value: 'vietqr', label: 'VietQR' },
  { value: 'xu', label: 'Xu' },
]

export function PayMethodSwitch({
  value,
  disabled = false,
  member = false,
  qrCamera = false,
  onChange,
}: {
  value: PaymentMethod
  disabled?: boolean
  // A member is attached, and the C920 can read the Xu QR: without one, Xu starts with Tích điểm.
  member?: boolean
  qrCamera?: boolean
  onChange: (method: PaymentMethod) => void
}) {
  const { t } = usePreferences()
  return (
    <div className="pay-method-switch" role="radiogroup" aria-label={t('Hình thức thanh toán')}>
      {METHODS.map((method) => (
        <Button
          key={method.value}
          type="button"
          role="radio"
          variant="outline"
          data-method={method.value}
          className="pay-method-option"
          aria-checked={value === method.value}
          disabled={disabled}
          onClick={() => {
            if (value !== method.value) onChange(method.value)
          }}
        >
          {method.label}
        </Button>
      ))}
      {value === 'xu' && !member && qrCamera && (
        <p className="pay-method-line">{t('Bấm Tích điểm trước để trả Xu bằng camera')}</p>
      )}
    </div>
  )
}
