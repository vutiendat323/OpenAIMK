import { useEffect, useRef, useState } from 'react'
import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'
import { QrScanDialog } from './QrScanDialog'
import type { Member } from '../types'
import './member-loyalty.css'

// A member attached while the dialog is open: the green brackets show this long, then it closes.
const READ_HOLD_MS = 600

export function MemberKeypad({
  member,
  disabled,
  qrReady,
  scanning,
  onScan,
  onPhone,
  onForget,
  defaultOpen = false,
}: {
  member: Member | null
  disabled: boolean
  // The kiosk's camera can read a member QR code and look it up (snapshot `memberQrReady`).
  qrReady: boolean
  // The host's scan window is open now (snapshot `memberScan`).
  scanning: boolean
  // Asks the host to read them (true) or stop (false): while the dialog is open.
  onScan: (open: boolean) => void
  onPhone: (phone: string) => void
  onForget: () => void
  defaultOpen?: boolean
}) {
  const { t } = usePreferences()
  const [open, setOpen] = useState(defaultOpen)
  const attached = member !== null
  const known = useRef(attached)
  const scan = useRef(onScan)
  useEffect(() => {
    known.current = attached
    scan.current = onScan
  })
  // A member attached by the camera closes the dialog after the read has shown;
  // "Không phải tôi" then finds it closed.
  useEffect(() => {
    if (!attached || !open) return
    const timer = setTimeout(() => setOpen(false), READ_HOLD_MS)
    return () => clearTimeout(timer)
  }, [attached, open])
  // The host reads codes while the dialog is open; it stops at the close, whatever closed it.
  useEffect(() => {
    if (!open || known.current) return
    scan.current(true)
    return () => scan.current(false)
  }, [open])
  return (
    <>
      {member ? (
        <div className="member-card">
          <div className="member-card-info">
            <strong>{member.label}</strong>
            <span>
              {member.points} {t('điểm')}
            </span>
          </div>
          <Button
            type="button"
            variant="outline"
            className="member-card-forget"
            disabled={disabled}
            onClick={onForget}
          >
            {t('Không phải tôi')}
          </Button>
        </div>
      ) : (
        <div className="member-keypad">
          <Button
            type="button"
            variant="outline"
            className="member-keypad-open"
            aria-haspopup="dialog"
            disabled={disabled}
            onClick={() => setOpen(true)}
          >
            {t('Tích điểm')}
          </Button>
        </div>
      )}
      <QrScanDialog
        open={open}
        onOpenChange={setOpen}
        qrReady={qrReady}
        scanning={scanning}
        hasMember={attached}
        disabled={disabled}
        onRescan={() => onScan(true)}
        onPhone={onPhone}
      />
    </>
  )
}
