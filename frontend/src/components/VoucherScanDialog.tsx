import { useState } from 'react'
import type { ChangeEvent } from 'react'
import { usePreferences } from '../usePreferences'
import { CODE_LENGTH, codeStep } from '../voucherCode'
import { CameraPreview } from './CameraPreview'
import { PopupLogo } from './PopupLogo'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog'
import './member-loyalty.css'

// The on-screen keyboard lives outside the dialog (App root): touching it must not close the
// dialog (owner 2026-12-02, as SettingsDialog).
export function keepKeyboard(event: Event) {
  const target = event.target as Element | null
  if (target?.closest?.('.kiosk-keyboard-wrapper')) event.preventDefault()
}

// Touching Trở lại or Xác nhận must not blur the code field first: the blur would end the
// typing layout and move the button away from under the finger before the click.
function keepFocus(event: { preventDefault: () => void }) {
  event.preventDefault()
}

// Open without the keyboard (owner 2026-12-03): Radix would focus the first field, which
// brings up the on-screen keyboard. The popup takes the focus; a tap on the field types.
function focusPopup(event: Event) {
  event.preventDefault()
  ;(event.currentTarget as HTMLElement | null)?.focus()
}

// Closing gives no field behind the popup the focus back (that would reopen the keyboard).
function leaveFocus(event: Event) {
  event.preventDefault()
}

// The corner X, as Trở lại: touching it must not blur the code field first (keepFocus).
function keepFocusOnClose(event: { target: EventTarget; preventDefault: () => void }) {
  if ((event.target as Element).closest?.('[data-slot="dialog-close"]')) event.preventDefault()
}

type Shared = {
  // A scanned voucher is being checked (snapshot voucherChecking).
  checking: boolean
  // Why the last voucher did not work, in the guest's words, or ''.
  error: string
  // The order is being placed: no code is sent.
  disabled: boolean
  // A member is signed in: no "sign in first" note.
  hasMember: boolean
}

// The dialog's page, without state: laid out like ĐĂNG NHẬP (owner 2026-12-02) — scan the
// coupon's QR, HOẶC type the code; Trở lại / Xác nhận.
export function VoucherScanPanel({
  checking,
  error,
  disabled,
  hasMember,
  draft,
  onDraft,
  onConfirm,
  onClose,
  onTyping,
}: Shared & {
  draft: string
  onDraft: (value: string) => void
  onConfirm: () => void
  onClose: () => void
  // The code field has focus (the on-screen keyboard is up), or lost it.
  onTyping: (typing: boolean) => void
}) {
  const { t } = usePreferences()
  // "20 cm" stands out, as in the owner's reference picture (2026-12-03).
  const [guide, guideEnd] = t('Đưa mã QR trên phiếu giảm giá đến camera, cách khoảng 20 cm.').split(
    '20 cm',
  )
  return (
    <div className="qr-scan-body">
      <section className="qr-scan-section voucher-scan-camera">
        <p className="qr-scan-lead">
          {t('Vui lòng quét mã QR trên phiếu giảm giá vào camera của kiosk')}
        </p>
        <div className="qr-scan-visuals">
          <CameraPreview label={t('Camera quét mã QR')} />
          <div className="payment-xu-guide">
            <img src="/kiosk_qr_smooth.webp" alt="" className="qr-scan-demo" />
            <p className="payment-xu-guide-text qr-scan-instruction">
              {guide}
              <strong>20 cm</strong>
              {guideEnd}
            </p>
          </div>
        </div>
        {checking && (
          <p className="voucher-scan-status" aria-live="polite">
            {t('Đang kiểm tra mã…')}
          </p>
        )}
      </section>
      <p className="qr-scan-or">{t('HOẶC')}</p>
      <section className="qr-scan-section voucher-scan-code">
        <p className="qr-scan-lead">{t('Nhập mã giảm giá')}</p>
        <input
          type="text"
          className="voucher-input voucher-scan-input"
          aria-label={t('Mã giảm giá')}
          placeholder={t('Nhập mã giảm giá tại đây')}
          maxLength={CODE_LENGTH}
          autoComplete="off"
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
          value={draft}
          disabled={disabled}
          onChange={(event: ChangeEvent<HTMLInputElement>) => onDraft(event.target.value)}
          onFocus={() => onTyping(true)}
          onBlur={() => onTyping(false)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && draft.trim() && !disabled) onConfirm()
          }}
        />
      </section>
      {/* Under the field, so the reason stays in sight in the typing layout too. */}
      {error && (
        <p className="voucher-error voucher-scan-error" role="alert">
          {error}
        </p>
      )}
      {!hasMember && (
        <p className="qr-scan-footnote">{t('Một số mã cần đăng nhập trước khi dùng')}</p>
      )}
      <div className="qr-scan-actions">
        <Button
          type="button"
          variant="outline"
          className="qr-scan-skip"
          data-action="voucher_scan_close"
          onPointerDown={keepFocus}
          onClick={onClose}
        >
          {t('Trở lại')}
        </Button>
        <Button
          type="button"
          className="qr-scan-confirm"
          data-action="voucher_code"
          disabled={disabled || !draft.trim()}
          onPointerDown={keepFocus}
          onClick={onConfirm}
        >
          {t('Xác nhận')}
        </Button>
      </div>
    </div>
  )
}

// Mounted only while the dialog is open: a typed code starts afresh each time.
function VoucherScanBody({
  onCode,
  onOpenChange,
  onTyping,
  ...shared
}: Shared & {
  onCode: (code: string) => void
  onOpenChange: (open: boolean) => void
  onTyping: (typing: boolean) => void
}) {
  const [draft, setDraft] = useState('')
  function confirm() {
    const step = codeStep(draft)
    setDraft(step.draft)
    if (step.send && !shared.disabled) {
      // Like Xác nhận in ĐĂNG NHẬP: the code goes to the host and the dialog closes; a
      // refusal shows in the voucher block.
      onCode(step.send)
      onOpenChange(false)
    }
  }
  return (
    <VoucherScanPanel
      {...shared}
      draft={draft}
      onDraft={setDraft}
      onConfirm={confirm}
      onClose={() => onOpenChange(false)}
      onTyping={onTyping}
    />
  )
}

// "Quét mã QR voucher" (spec 2026-12-02): the host owns whether it is open (snapshot
// voucherDialog); while it is, the kiosk camera reads the voucher QR on a guest's coupon.
export function VoucherScanDialog({
  open,
  onOpenChange,
  onCode,
  ...shared
}: Shared & {
  open: boolean
  onCode: (code: string) => void
  onOpenChange: (open: boolean) => void
}) {
  const { t } = usePreferences()
  // While the guest types (owner 2026-12-02), the dialog sits at the top above the on-screen
  // keyboard; the QR scan part stays in sight.
  const [typing, setTyping] = useState(false)
  if (!open && typing) setTyping(false)
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="qr-scan-dialog voucher-scan-dialog"
        overlayClassName="qr-scan-overlay"
        data-typing={typing}
        onInteractOutside={keepKeyboard}
        onOpenAutoFocus={focusPopup}
        onCloseAutoFocus={leaveFocus}
        onPointerDownCapture={keepFocusOnClose}
      >
        <DialogHeader>
          <PopupLogo />
          <DialogTitle className="qr-scan-title">{t('QUÉT MÃ QR VOUCHER')}</DialogTitle>
          <DialogDescription className="sr-only">
            {t('Quét mã QR voucher hoặc nhập mã giảm giá')}
          </DialogDescription>
        </DialogHeader>
        {open && (
          <VoucherScanBody
            {...shared}
            onCode={onCode}
            onOpenChange={onOpenChange}
            onTyping={setTyping}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}
