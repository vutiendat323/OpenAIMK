import { useEffect, useMemo, useState } from 'react'
import { Button } from './ui/button'
import { api, ApiError } from '../api'
import { parseTimingInput, timingErrors, timingGroups } from '../kioskTiming'
import type { KioskTimingInfo, TimingField, TimingValues } from '../kioskTiming'
import { hiddenVoucherChanged } from '../hiddenVoucher'
import type { HiddenVoucherInfo } from '../hiddenVoucher'
import { usePreferences } from '../usePreferences'
import { HiddenVoucherField } from './HiddenVoucherField'

type Drafts = Record<TimingField, string>

const asDrafts = (values: TimingValues) =>
  Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)])) as Drafts

export function KioskTimingSettings({
  staffCode: givenCode,
  initialInfo,
  onForbidden,
}: {
  /** The dashboard has already checked the code: use it and show no code field. */
  staffCode?: string
  initialInfo?: KioskTimingInfo
  onForbidden?: () => void
} = {}) {
  const { t } = usePreferences()
  const [info, setInfo] = useState<KioskTimingInfo | null>(initialInfo ?? null)
  const [drafts, setDrafts] = useState<Drafts | null>(
    initialInfo ? asDrafts(initialInfo.values) : null,
  )
  // Kept only while this dialog is open; never stored in the browser.
  const [typedCode, setStaffCode] = useState('')
  const staffCode = givenCode ?? typedCode
  const [saving, setSaving] = useState(false)
  const [status, setStatus] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  // The hidden voucher, read for the staff code typed below (never stored in the browser).
  const [voucher, setVoucher] = useState<{
    staff: string
    info?: HiddenVoucherInfo
    error?: string
  } | null>(null)
  const [voucherDraft, setVoucherDraft] = useState('')
  const [voucherStatus, setVoucherStatus] = useState<{
    kind: 'ok' | 'error'
    text: string
  } | null>(null)

  useEffect(() => {
    const staff = staffCode.trim()
    if (!staff) return
    let active = true
    // Asked once typing pauses, so a half-typed staff code does not reach the server per key.
    const timer = setTimeout(() => {
      api
        .hiddenVoucher(staff)
        .then((info) => {
          if (!active) return
          setVoucher({ staff, info })
          setVoucherDraft(info.code)
        })
        .catch((error: Error) => {
          if (!active) return
          setVoucher({ staff, error: error.message })
          if (error instanceof ApiError && error.code === 'staff_forbidden') onForbidden?.()
        })
    }, 400)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [staffCode, onForbidden])

  useEffect(() => {
    let active = true
    api
      .kioskTiming()
      .then((result) => {
        if (!active) return
        setInfo(result)
        setDrafts(asDrafts(result.values))
      })
      .catch((error: Error) => {
        if (active) setStatus({ kind: 'error', text: error.message })
      })
    return () => {
      active = false
    }
  }, [])

  const values = useMemo(
    () =>
      drafts &&
      (Object.fromEntries(
        Object.entries(drafts).map(([name, text]) => [name, parseTimingInput(text)]),
      ) as TimingValues),
    [drafts],
  )
  const errors = info && values ? timingErrors(values, info.limits) : {}
  const changed =
    !!info &&
    !!values &&
    (Object.keys(values) as TimingField[]).some((name) => values[name] !== info.values[name])
  const loaded = voucher && voucher.staff === staffCode.trim() ? voucher : null
  const voucherInfo = loaded?.info ?? null
  const voucherChanged = hiddenVoucherChanged(voucherInfo, voucherDraft)

  if (!info || !drafts || !values) {
    return (
      <p className="settings-hint" role="status">
        {status ? t(status.text) : t('Đang tải…')}
      </p>
    )
  }

  async function save() {
    if (!values || Object.keys(errors).length) return
    const staff = staffCode.trim()
    setSaving(true)
    setStatus(null)
    setVoucherStatus(null)
    try {
      if (changed) {
        try {
          const result = await api.saveKioskTiming(staff, values)
          setInfo(result)
          setDrafts(asDrafts(result.values))
          setStatus({
            kind: 'ok',
            text:
              result.applies === 'now'
                ? 'Đã lưu. Áp dụng ngay cho khách tiếp theo.'
                : 'Đã lưu. Khách hiện tại giữ thiết lập cũ; áp dụng từ khách tiếp theo.',
          })
        } catch (error) {
          setStatus({ kind: 'error', text: (error as Error).message })
          if (error instanceof ApiError && error.code === 'staff_forbidden') onForbidden?.()
        }
      }
      if (voucherChanged) {
        try {
          const saved = await api.saveHiddenVoucher(staff, voucherDraft.trim())
          setVoucher({ staff, info: saved })
          setVoucherDraft(saved.code)
          setVoucherStatus({
            kind: 'ok',
            text: saved.code
              ? 'Đã lưu mã. Áp dụng từ đơn tiếp theo.'
              : 'Đã tắt voucher ẩn từ đơn tiếp theo.',
          })
        } catch (error) {
          setVoucherStatus({ kind: 'error', text: (error as Error).message })
          if (error instanceof ApiError && error.code === 'staff_forbidden') onForbidden?.()
        }
      }
    } finally {
      setSaving(false)
    }
  }

  return (
    <form
      className="kiosk-timing"
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
    >
      {timingGroups.map((group) => (
        <fieldset key={group.title} className="kiosk-timing-group">
          <legend>{t(group.title)}</legend>
          {group.fields.map(({ name, label, unit, hint }) => {
            const limit = info.limits[name]
            const error = errors[name]
            const id = 'kiosk-timing-' + name
            return (
              <div key={name} className="settings-row kiosk-timing-row">
                <label htmlFor={id}>
                  {t(label)}
                  {hint && <small className="kiosk-timing-hint">{t(hint)}</small>}
                  <small>
                    {limit.min}–{limit.max} {unit}
                  </small>
                  {error && (
                    <small className="kiosk-timing-error" role="alert">
                      {t(
                        error === 'warning'
                          ? 'Phải nhỏ hơn thời lượng tối đa.'
                          : error === 'stay'
                            ? 'Không được nhỏ hơn khoảng cách bắt đầu phiên.'
                            : 'Ngoài giới hạn cho phép.',
                      )}
                    </small>
                  )}
                </label>
                <span className="kiosk-timing-input">
                  <input
                    id={id}
                    type="text"
                    inputMode="decimal"
                    autoComplete="off"
                    aria-invalid={!!error}
                    value={drafts[name]}
                    onChange={(event) => {
                      setStatus(null)
                      setDrafts({ ...drafts, [name]: event.target.value })
                    }}
                  />
                  <span aria-hidden="true">{unit}</span>
                </span>
              </div>
            )
          })}
        </fieldset>
      ))}
      <HiddenVoucherField
        info={voucherInfo}
        error={loaded?.error}
        draft={voucherDraft}
        onDraft={(text) => {
          setVoucherStatus(null)
          setVoucherDraft(text)
        }}
        status={voucherStatus}
      />
      {givenCode === undefined && (
        <div className="settings-row kiosk-timing-row">
          <label htmlFor="kiosk-timing-staff">{t('Mã nhân viên')}</label>
          <span className="kiosk-timing-input kiosk-timing-code">
            <input
              id="kiosk-timing-staff"
              // A text field masked by CSS: a real password field makes the browser offer saved
              // logins over the on-screen keyboard.
              type="text"
              name="kiosk-staff-code"
              autoComplete="off"
              autoCapitalize="off"
              autoCorrect="off"
              spellCheck={false}
              data-1p-ignore
              data-lpignore="true"
              data-form-type="other"
              value={staffCode}
              onChange={(event) => setStaffCode(event.target.value)}
            />
          </span>
        </div>
      )}
      <p className="settings-hint">{t('Áp dụng từ khách tiếp theo.')}</p>
      {status && (
        <p
          className={'settings-hint' + (status.kind === 'error' ? ' kiosk-timing-error' : '')}
          role={status.kind === 'error' ? 'alert' : 'status'}
        >
          {t(status.text)}
        </p>
      )}
      <div className="kiosk-timing-actions">
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            setStatus(null)
            setDrafts(asDrafts(info.defaults))
          }}
        >
          {t('Khôi phục mặc định')}
        </Button>
        <Button
          type="submit"
          disabled={
            saving ||
            !(changed || voucherChanged) ||
            !staffCode.trim() ||
            Object.keys(errors).length > 0
          }
        >
          {t(saving ? 'Đang lưu…' : 'Lưu')}
        </Button>
      </div>
    </form>
  )
}
