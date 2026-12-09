import { useEffect, useRef, useState } from 'react'
import { CircleDollarSign, LogOut, Star } from 'lucide-react'
import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'
import { QrScanDialog } from './QrScanDialog'
import { Dialog, DialogClose, DialogContent, DialogTitle, DialogTrigger } from './ui/dialog'
import type { Member } from '../types'
import { accountShortcut } from '../memberShortcutArt'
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
  dialogOpen = false,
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
  // The host's Tích điểm dialog flag (snapshot `memberDialog`): Trend opened or closed it.
  dialogOpen?: boolean
}) {
  const { t } = usePreferences()
  const [open, setOpen] = useState(defaultOpen || dialogOpen)
  const attached = member !== null
  const known = useRef(attached)
  const scan = useRef(onScan)
  useEffect(() => {
    known.current = attached
    scan.current = onScan
  })
  // Trend opens and closes the dialog through the host (kiosk_scan). Only a change counts, so a
  // tap that closed it is not undone before the host's next state. A closing that comes with a
  // member is left to the read's hold below. Adjusted while rendering, as React advises.
  const [hostOpen, setHostOpen] = useState(dialogOpen)
  if (dialogOpen !== hostOpen) {
    setHostOpen(dialogOpen)
    if (dialogOpen) setOpen(true)
    else if (!attached) setOpen(false)
  }
  // A member attached by the camera closes the dialog after the read has shown;
  // "Không phải tôi" then finds it closed.
  useEffect(() => {
    if (!attached || !open) return
    const timer = setTimeout(() => setOpen(false), READ_HOLD_MS)
    return () => clearTimeout(timer)
  }, [attached, open])
  // What the host knows of the dialog: its own flag, or the last open/close sent to it. Only a
  // change the host does not know yet is sent, so a host state is never echoed back to it
  // (final review I1: two taps in flight looped open/close). Declared before the send below,
  // so a host state is known before the dialog it opened is compared with it.
  const told = useRef(dialogOpen)
  useEffect(() => {
    told.current = dialogOpen
  }, [dialogOpen])
  // The host reads codes while the dialog is open; it stops at the close, whatever closed it.
  useEffect(() => {
    if (open === told.current || (open && known.current)) return
    told.current = open
    scan.current(open)
  }, [open])
  useEffect(
    () => () => {
      if (told.current) scan.current(false)
    },
    [],
  )
  const accountLabel = t(member ? 'Tài khoản của tôi' : 'Tôi là thành viên')
  const shortcut = (
    <button
      type="button"
      className="member-shortcut member-account-shortcut"
      aria-haspopup="dialog"
      disabled={disabled}
      onClick={member ? undefined : () => setOpen(true)}
    >
      <img src={accountShortcut} alt="" />
      <span>{accountLabel}</span>
    </button>
  )
  return (
    <>
      {member ? (
        <Dialog>
          <DialogTrigger asChild>{shortcut}</DialogTrigger>
          <DialogContent
            className="member-account-dialog"
            overlayClassName="qr-scan-overlay"
            aria-describedby={undefined}
          >
            <DialogTitle className="sr-only">{accountLabel}</DialogTitle>
            <div className="member-card">
              <div className="member-card-header">
                <img className="member-card-logo" src="/logo-trend.png" alt="Trend Coffee" />
                <div className="member-card-greeting">
                  <span>{t('Xin chào')},</span>
                  <strong>{member.label}</strong>
                </div>
              </div>
              <div className="member-card-info">
                <strong>MEMBER</strong>
                <span className="member-card-balance">
                  <Star aria-hidden="true" />
                  {`${member.points.toLocaleString('vi-VN')} ${t('điểm')}`}
                </span>
                {member.xu !== undefined && (
                  <span className="member-card-balance">
                    <CircleDollarSign aria-hidden="true" />
                    {`${member.xu.toLocaleString('vi-VN')} Xu`}
                  </span>
                )}
              </div>
              <DialogClose asChild>
                <Button
                  type="button"
                  variant="ghost"
                  className="member-card-forget"
                  disabled={disabled}
                  onClick={onForget}
                >
                  <LogOut aria-hidden="true" />
                  {t('Không phải tôi')}
                </Button>
              </DialogClose>
            </div>
          </DialogContent>
        </Dialog>
      ) : (
        shortcut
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
