import { useRef, useState } from 'react'
import { usePreferences } from '../usePreferences'
import { PHONE_LENGTH, keypadStep } from '../phoneKeypad'
import { CameraPreview } from './CameraPreview'
import { PopupLogo } from './PopupLogo'
import { KeypadPad } from './KeypadPad'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog'
import './member-loyalty.css'

// The phone pad without its own "Xong": the dialog's Xác nhận sends the number (KFC style).
const PHONE_KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0', '⌫', '']

// The dialog's content, mounted only while it is open: the digits typed start afresh each time.
// One page like KFC's ĐĂNG NHẬP (owner 2026-11-28): scan the member QR, HOẶC type the phone.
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
    <div className="qr-scan-body">
      {qrReady ? (
        <>
          <section className="qr-scan-section">
            <p className="qr-scan-lead">
              {t('Vui lòng quét mã thành viên trong app Trend vào camera của kiosk')}
            </p>
            {expired ? (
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
                <div className="qr-scan-visuals">
                  <CameraPreview label={t('Camera quét mã QR')} />
                  <div className="payment-xu-guide">
                    <img src="/kiosk_qr_smooth.webp" alt="" className="qr-scan-demo" />
                    <p className="payment-xu-guide-text qr-scan-instruction">
                      {t('Mở mã thành viên trong app Trend, đưa mã đến camera cách khoảng 20 cm.')}
                    </p>
                  </div>
                </div>
              </>
            )}
          </section>
          <p className="qr-scan-or">{t('HOẶC')}</p>
        </>
      ) : (
        <p className="qr-scan-note">
          {t('Camera tại kiosk chưa sẵn sàng. Bạn nhập số điện thoại nhé.')}
        </p>
      )}
      <section className="qr-scan-section">
        <p className="qr-scan-lead">{t('Đăng nhập bằng số điện thoại')}</p>
        <KeypadPad digits={digits} keys={PHONE_KEYS} onKey={press} />
      </section>
      <p className="qr-scan-footnote">
        {t('Tích điểm, dùng điểm và ưu đãi')}
      </p>
      <div className="qr-scan-actions">
        <Button
          type="button"
          variant="outline"
          className="qr-scan-skip"
          onClick={() => onOpenChange(false)}
        >
          {t('Trở lại')}
        </Button>
        <Button
          type="button"
          className="qr-scan-confirm"
          disabled={disabled || digits.length !== PHONE_LENGTH}
          onClick={() => press('Xong')}
        >
          {t('Xác nhận')}
        </Button>
      </div>
    </div>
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
          <PopupLogo />
          <DialogTitle className="qr-scan-title">{t('ĐĂNG NHẬP')}</DialogTitle>
          <DialogDescription className="sr-only">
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
