import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'
import { KEYS, PHONE_LENGTH } from '../phoneKeypad'
import './member-loyalty.css'

export function KeypadPad({ digits, onKey }: { digits: string; onKey: (key: string) => void }) {
  const { t } = usePreferences()
  return (
    <div className="member-keypad-pad">
      <output className="member-keypad-digits" aria-label={t('Số điện thoại')}>
        {digits || t('Nhập số điện thoại')}
      </output>
      <div className="member-keypad-keys">
        {KEYS.map((key) => (
          <Button
            key={key}
            type="button"
            variant="outline"
            data-key={key}
            className={key === 'Xong' ? 'member-keypad-done' : 'member-keypad-key'}
            aria-label={key === '⌫' ? t('Xóa số cuối') : undefined}
            disabled={key === 'Xong' && digits.length !== PHONE_LENGTH}
            onClick={() => onKey(key)}
          >
            {key === 'Xong' ? t(key) : key}
          </Button>
        ))}
      </div>
    </div>
  )
}
