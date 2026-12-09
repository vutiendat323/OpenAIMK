import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, Ref } from 'react'
import { ScanLine } from 'lucide-react'
import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'
import type { Member, Voucher } from '../types'
import { CODE_LENGTH, codeStep, voucherErrorText } from '../voucherCode'
import { VoucherScanDialog } from './VoucherScanDialog'
import './member-loyalty.css'
import voucherArt from '../../Category/Restaurant kiosk price tag-11.png'

const groupThousands = (value: number) => String(Math.round(value)).replace(/\B(?=(\d{3})+$)/g, '.')

export function VoucherLine({
  voucher,
  disabled,
  onOff,
  onOn,
  onChoose,
}: {
  voucher: Voucher
  disabled: boolean
  onOff: () => void
  onOn: () => void
  onChoose: (title: string) => void
}) {
  const { t } = usePreferences()
  const options = voucher.options.filter((option) => option.title !== voucher.title)
  const current = voucher.title ?? (voucher.off ? t('Không dùng voucher') : null)
  const tiles = current ? [{ title: current, percent: voucher.percent }, ...options] : options
  if (!tiles.length) return null

  return (
    <div className="voucher-line">
      {tiles.map(({ title, percent }) => {
        const isCurrent = title === current
        const applied = isCurrent && !voucher.off
        const discount = applied ? voucher.discountVnd : null
        return (
          <div key={title} className="loyalty-tile" data-applied={applied}>
            <div className="loyalty-tile-art">
              <img src={voucherArt} alt="" />
            </div>
            <div className="loyalty-tile-copy">
              <strong>{title}</strong>
              {percent ? (
                <span>{t('Giảm {percent}%').replace('{percent}', String(percent))}</span>
              ) : null}
              {isCurrent && voucher.off && voucher.title && <span>{t('Không dùng voucher')}</span>}
              {applied && (
                <span className="loyalty-tile-status">
                  {t('Đang áp dụng')}
                  {discount ? ` · −${groupThousands(discount)} đ` : ''}
                </span>
              )}
            </div>
            <Button
              type="button"
              variant="outline"
              className="voucher-button"
              data-action={isCurrent ? (applied ? 'voucher_off' : 'voucher_on') : undefined}
              data-option={isCurrent ? undefined : title}
              disabled={disabled}
              onClick={isCurrent ? (applied ? onOff : onOn) : () => onChoose(title)}
            >
              {t(isCurrent ? (applied ? 'Bỏ' : 'Dùng lại voucher') : 'Dùng ngay')}
            </Button>
          </div>
        )
      })}
    </div>
  )
}

export function CodeEntry({
  draft,
  disabled,
  onChange,
  onApply,
  inputRef,
  scanReady = false,
  onScan,
}: {
  draft: string
  disabled: boolean
  onChange: (value: string) => void
  onApply: () => void
  inputRef?: Ref<HTMLInputElement>
  // The kiosk camera can read a voucher QR now (snapshot memberQrReady).
  scanReady?: boolean
  onScan?: () => void
}) {
  const { t } = usePreferences()
  return (
    <div className="voucher-entry">
      <input
        ref={inputRef}
        type="text"
        className="voucher-input"
        aria-label={t('Mã giảm giá')}
        placeholder={t('Nhập mã giảm giá')}
        maxLength={CODE_LENGTH}
        autoComplete="off"
        autoCorrect="off"
        autoCapitalize="off"
        spellCheck={false}
        value={draft}
        disabled={disabled}
        onChange={(event: ChangeEvent<HTMLInputElement>) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') onApply()
        }}
      />
      <Button
        type="button"
        className="voucher-apply"
        data-action="voucher_code"
        disabled={disabled || !draft.trim()}
        onClick={onApply}
      >
        {t('Áp dụng')}
      </Button>
      {scanReady && onScan && (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="voucher-scan"
          data-action="voucher_scan"
          aria-label={t('Quét mã QR voucher')}
          disabled={disabled}
          onClick={onScan}
        >
          <ScanLine aria-hidden="true" />
        </Button>
      )}
    </div>
  )
}

export function VoucherBlock({
  voucher,
  member,
  entryAllowed,
  entryOpen,
  disabled,
  onCode,
  onOff,
  onOn,
  onChoose,
  onOpenEntry,
  scanReady = false,
  dialogOpen = false,
  checking = false,
  onScan,
}: {
  voucher: Voucher | null
  member: Member | null
  // Whether the host accepts a typed code now (snapshot `voucherEntry`).
  entryAllowed: boolean
  entryOpen: boolean
  disabled: boolean
  onCode: (code: string) => void
  onOff: () => void
  onOn: () => void
  onChoose: (title: string) => void
  onOpenEntry: (open: boolean) => void
  // The voucher QR scan (spec 2026-12-02): the camera can read, the host's dialog flags.
  scanReady?: boolean
  dialogOpen?: boolean
  checking?: boolean
  onScan?: (open: boolean) => void
}) {
  const { t } = usePreferences()
  const [draft, setDraft] = useState('')
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    // Only brought into view: the on-screen keyboard waits for a tap (owner 2026-12-03).
    if (entryOpen && !disabled) input.current?.scrollIntoView({ block: 'nearest' })
  }, [entryOpen, entryAllowed, disabled])
  // The same text, readable at once: two quick presses must not both see the old code.
  const typed = useRef('')
  function change(next: string) {
    typed.current = next
    setDraft(next)
  }
  function apply() {
    if (disabled) return
    const step = codeStep(typed.current)
    change(step.draft)
    if (step.send === undefined) return
    onOpenEntry(false)
    onCode(step.send)
  }
  // A member who has just signed in no longer needs to be told to.
  const error =
    voucher?.error && !(member && voucher.error === 'voucher_needs_member')
      ? voucherErrorText(voucher.error)
      : ''
  if (!voucher?.title && !voucher?.options.length && !voucher?.off && !entryAllowed && !error) {
    return null
  }
  return (
    <div className="voucher-block">
      {voucher && (
        <VoucherLine
          voucher={voucher}
          disabled={disabled}
          onOff={onOff}
          onOn={onOn}
          onChoose={onChoose}
        />
      )}
      {error && (
        <p className="voucher-error" role="alert">
          {t(error)}
        </p>
      )}
      {entryAllowed && (
        <CodeEntry
          draft={draft}
          disabled={disabled}
          onChange={change}
          onApply={apply}
          inputRef={input}
          scanReady={scanReady}
          onScan={onScan ? () => onScan(true) : undefined}
        />
      )}
      {onScan && (
        <VoucherScanDialog
          open={dialogOpen}
          checking={checking}
          error={error ? t(error) : ''}
          disabled={disabled}
          hasMember={member !== null}
          onCode={onCode}
          onOpenChange={onScan}
        />
      )}
    </div>
  )
}
