import { hiddenVoucherStatus } from '../hiddenVoucher'
import type { HiddenVoucherInfo } from '../hiddenVoucher'
import { usePreferences } from '../usePreferences'

/** The hidden voucher code in Settings → Kiosk. Shown only once the staff code below has been
 * accepted: anyone who knows the code can use the voucher in the Trend app (user, 2026-11-28). */
export function HiddenVoucherField({
  info,
  error,
  draft,
  onDraft,
  status,
}: {
  info: HiddenVoucherInfo | null
  error?: string
  draft: string
  onDraft: (text: string) => void
  status: { kind: 'ok' | 'error'; text: string } | null
}) {
  const { t } = usePreferences()
  const line = info
    ? hiddenVoucherStatus(info, t)
    : t(error || 'Nhập mã nhân viên bên dưới để xem và đổi mã.')
  return (
    <fieldset className="kiosk-timing-group">
      <legend>{t('Voucher ẩn')}</legend>
      <div className="settings-row kiosk-timing-row">
        <label htmlFor="kiosk-hidden-voucher">
          {t('Mã voucher')}
          <small className="kiosk-timing-hint">
            {t('Kiosk tự giảm cho đơn mà không báo khách. Để trống để tắt.')}
          </small>
          <small className={info?.problem && info.problem !== 'off' ? 'kiosk-timing-error' : ''}>
            {line}
          </small>
          {status && (
            <small
              className={status.kind === 'error' ? 'kiosk-timing-error' : ''}
              role={status.kind === 'error' ? 'alert' : 'status'}
            >
              {t(status.text)}
            </small>
          )}
        </label>
        <span className="kiosk-timing-input kiosk-voucher-code">
          <input
            id="kiosk-hidden-voucher"
            // Readable, unlike the staff code: staff check the spelling (codes are case-sensitive).
            type="text"
            name="kiosk-hidden-voucher"
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            data-1p-ignore
            data-lpignore="true"
            data-form-type="other"
            maxLength={50}
            disabled={!info}
            placeholder={info ? t('Đang tắt') : ''}
            value={info ? draft : ''}
            onChange={(event) => onDraft(event.target.value)}
          />
        </span>
      </div>
    </fieldset>
  )
}
