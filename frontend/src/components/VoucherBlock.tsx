import { useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'
import type { Member, Voucher } from '../types'
import { codeStep, voucherErrorText } from '../voucherCode'
import './member-loyalty.css'

const CODE_LENGTH = 50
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
  const line =
    `${t('Voucher')} ${voucher.title}` +
    (voucher.percent != null ? ` −${voucher.percent} %` : '') +
    (voucher.discountVnd != null ? ` (−${groupThousands(voucher.discountVnd)} đ)` : '')
  const others = voucher.options.filter((option) => option.title !== voucher.title)
  if (voucher.off)
    return (
      <div className="voucher-line voucher-line-off">
        <Button
          type="button"
          variant="outline"
          className="voucher-button"
          data-action="voucher_on"
          disabled={disabled}
          onClick={onOn}
        >
          {t('Dùng lại voucher')}
        </Button>
      </div>
    )
  return (
    <div className="voucher-line">
      {voucher.title && (
        <div className="voucher-line-applied">
          <span className="voucher-line-text">{line}</span>
          <Button
            type="button"
            variant="outline"
            className="voucher-button"
            data-action="voucher_off"
            disabled={disabled}
            onClick={onOff}
          >
            {t('Bỏ')}
          </Button>
        </div>
      )}
      {others.length > 0 && (
        <div className="voucher-options">
          {others.map((option) => (
            <Button
              key={option.title}
              type="button"
              variant="outline"
              className="voucher-button"
              data-option={option.title}
              disabled={disabled}
              onClick={() => onChoose(option.title)}
            >
              {`${option.title} −${option.percent} %`}
            </Button>
          ))}
        </div>
      )}
    </div>
  )
}

export function CodeEntry({
  draft,
  disabled,
  onChange,
  onApply,
}: {
  draft: string
  disabled: boolean
  onChange: (value: string) => void
  onApply: () => void
}) {
  const { t } = usePreferences()
  return (
    <div className="voucher-entry">
      <input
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
        disabled={disabled}
        onClick={onApply}
      >
        {t('Áp dụng')}
      </Button>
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
}) {
  const { t } = usePreferences()
  const [draft, setDraft] = useState('')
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
        <Button
          type="button"
          variant="outline"
          className="voucher-open"
          aria-expanded={entryOpen}
          disabled={disabled}
          onClick={() => {
            change('')
            onOpenEntry(!entryOpen)
          }}
        >
          {t('Mã giảm giá')}
        </Button>
      )}
      {entryOpen && (
        <CodeEntry draft={draft} disabled={disabled} onChange={change} onApply={apply} />
      )}
    </div>
  )
}
