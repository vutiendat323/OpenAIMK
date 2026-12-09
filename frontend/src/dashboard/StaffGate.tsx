import { useState } from 'react'
import { api, ApiError } from '../api'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import { usePreferences } from '../usePreferences'
import { LanguageSwitch } from './LanguageSwitch'
import { Card, CardContent, CardHeader, CardTitle } from './ui/card'

/** Nothing of the dashboard is shown or fetched before the server accepts the staff code. */
export function StaffGate({ onUnlock }: { onUnlock: (code: string) => void }) {
  const { t } = usePreferences()
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    const staff = code.trim()
    if (!staff || busy) return
    setBusy(true)
    setError('')
    try {
      await api.checkStaffCode(staff)
      onUnlock(staff)
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'Không kiểm tra được mã.')
      setCode('')
      setBusy(false)
    }
  }

  return (
    <form className="w-full max-w-sm" onSubmit={submit}>
      <Card>
        <CardHeader>
          <CardTitle>Trend Coffee · Dashboard</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <label className="text-sm font-medium" htmlFor="dash-staff-code">
            {t('Mã nhân viên')}
          </label>
          <Input
            id="dash-staff-code"
            className="dash-code h-9"
            // A text field masked by CSS, as in the kiosk's own staff prompt: no saved logins.
            type="text"
            name="dashboard-staff-code"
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
            <p className="dash-error" role="alert">
              {t(error)}
            </p>
          )}
          <Button type="submit" size="lg" disabled={busy || !code.trim()}>
            {t('Mở')}
          </Button>
          <div className="flex justify-center">
            <LanguageSwitch />
          </div>
        </CardContent>
      </Card>
    </form>
  )
}
