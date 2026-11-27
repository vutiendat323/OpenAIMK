import { useRef, useState } from 'react'
import { Tabs } from 'radix-ui'
import { usePreferences } from '../usePreferences'
import { keypadStep } from '../phoneKeypad'
import { CameraPreview } from './CameraPreview'
import { KeypadPad } from './KeypadPad'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog'
import './member-loyalty.css'

type Tab = 'qr' | 'phone'

// The dialog's content, mounted only while it is open: the digits typed and the tab chosen start
// afresh each time.
export function QrScanBody({
  qrReady,
  scanning,
  hasMember,
  disabled,
  onRescan,
  onPhone,
  onOpenChange,
}: {
  qrReady: boolean
  scanning: boolean
  hasMember: boolean
  disabled: boolean
  onRescan: () => void
  onPhone: (phone: string) => void
  onOpenChange: (open: boolean) => void
}) {
  const { t } = usePreferences()
  // The starting tab is chosen once, when the dialog opens: a guest typing digits stays on the
  // phone tab whatever the camera does later.
  const [chosen, setTab] = useState<Tab>(qrReady ? 'qr' : 'phone')
  // A QR tab that cannot work gives way to the phone tab, and stays gone.
  const tab: Tab = qrReady ? chosen : 'phone'
  if (chosen !== tab) setTab(tab)
  // The host's scan window has been open and is closed now, with no member found: time is over.
  const [seen, setSeen] = useState(false)
  if (scanning && !seen) setSeen(true)
  const expired = seen && !scanning && !hasMember
  const [digits, setDigits] = useState('')
  // The same digits, readable at once: two quick taps must not both see the old number.
  const typed = useRef('')
  function press(key: string) {
    if (disabled) return
    const step = keypadStep(typed.current, key)
    typed.current = step.digits
    setDigits(step.digits)
    if (step.send) {
      onPhone(step.send)
      onOpenChange(false)
    }
  }
  return (
    <Tabs.Root className="qr-scan-tabs" value={tab} onValueChange={(value) => setTab(value as Tab)}>
      <Tabs.List className="qr-scan-tablist" aria-label={t('Quét QR để tìm thành viên')}>
        <Tabs.Trigger className="qr-scan-tab" value="qr" disabled={!qrReady}>
          {t('Mã QR')}
        </Tabs.Trigger>
        <Tabs.Trigger className="qr-scan-tab" value="phone">
          {t('Số điện thoại')}
        </Tabs.Trigger>
      </Tabs.List>
      {!qrReady && (
        <p className="qr-scan-note">
          {t('Camera tại kiosk chưa sẵn sàng. Bạn nhập số điện thoại nhé.')}
        </p>
      )}
      <Tabs.Content className="qr-scan-panel" value="qr">
        {expired && qrReady ? (
          <div className="qr-scan-expired">
            <p>{t('Hết thời gian quét.')}</p>
            <Button
              type="button"
              variant="outline"
              className="qr-scan-rescan"
              disabled={disabled}
              onClick={onRescan}
            >
              {t('Quét lại')}
            </Button>
          </div>
        ) : (
          <>
            <CameraPreview label={t('Camera quét mã QR')} />
            <p className="qr-scan-instruction">
              {t('Mở app Trend → Mã QR của tôi, rồi đưa mã vào khung')}
            </p>
          </>
        )}
      </Tabs.Content>
      <Tabs.Content className="qr-scan-panel" value="phone">
        <KeypadPad digits={digits} onKey={press} />
      </Tabs.Content>
    </Tabs.Root>
  )
}

// The POS-like dialog of "Tích điểm": scan the member's ID QR, or type the phone number.
export function QrScanDialog({
  open,
  onOpenChange,
  qrReady,
  scanning,
  hasMember,
  disabled,
  onRescan,
  onPhone,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  qrReady: boolean
  scanning: boolean
  hasMember: boolean
  disabled: boolean
  onRescan: () => void
  onPhone: (phone: string) => void
}) {
  const { t } = usePreferences()
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="qr-scan-dialog" overlayClassName="qr-scan-overlay">
        <DialogHeader>
          <DialogTitle>{t('Quét QR để tìm thành viên')}</DialogTitle>
          <DialogDescription>
            {t('Quét mã QR định danh hoặc nhập số điện thoại để tích điểm')}
          </DialogDescription>
        </DialogHeader>
        <QrScanBody
          qrReady={qrReady}
          scanning={scanning}
          hasMember={hasMember}
          disabled={disabled}
          onRescan={onRescan}
          onPhone={onPhone}
          onOpenChange={onOpenChange}
        />
      </DialogContent>
    </Dialog>
  )
}
