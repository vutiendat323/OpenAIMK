import { useState } from 'react'
import { api, ApiError } from '../api'
import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'

/** Staff code prompt that shows the staff-only controls again (after five taps). */
export function StaffUnlock({ onUnlock, onClose }: { onUnlock: () => void; onClose: () => void }) {
  const { t } = usePreferences()
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!code.trim() || busy) return
    setBusy(true)
    setError('')
    try {
      // A read-only staff endpoint: it answers only for the server's staff token.
      await api.checkStaffCode(code.trim())
      onUnlock()
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : t('Không kiểm tra được mã.'))
      setCode('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="staff-unlock-overlay">
      <form
        className="staff-unlock"
        role="dialog"
        aria-modal="true"
        aria-labelledby="staff-unlock-title"
        aria-describedby="staff-unlock-hint"
        onSubmit={submit}
      >
        <h2 id="staff-unlock-title">{t('Mã nhân viên')}</h2>
        <p id="staff-unlock-hint" className="staff-unlock-hint">
          {t('Nhập mã để mở cài đặt và micro.')}
        </p>
        {/* Input and both buttons share one row on a short screen: the prompt then sits in the
            strip under the on-screen keyboard and must stay that low (667x375). */}
        <div className="staff-unlock-row">
          <input
            aria-label={t('Mã nhân viên')}
            // A text field masked by CSS, so the browser offers no saved logins over the
            // on-screen keyboard (same as the kiosk timing settings).
            type="text"
            name="kiosk-staff-unlock"
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            data-1p-ignore
            data-lpignore="true"
            data-form-type="other"
            autoFocus
            value={code}
            onChange={(event) => setCode(event.target.value)}
          />
          {error && (
            <p className="staff-unlock-error" role="alert">
              {t(error)}
            </p>
          )}
          <div className="staff-unlock-actions">
            <Button type="button" variant="outline" onClick={onClose}>
              {t('Hủy')}
            </Button>
            <Button type="submit" disabled={busy || !code.trim()}>
              {t('Mở')}
            </Button>
          </div>
        </div>
      </form>
    </div>
  )
}
