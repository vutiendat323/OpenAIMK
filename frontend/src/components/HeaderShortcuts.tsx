import { usePreferences } from '../usePreferences'
import { accountShortcut, voucherShortcut } from '../memberShortcutArt'
import { Button } from './ui/button'
import './header-shortcuts.css'

// "Ví voucher" and "Tôi là thành viên" in the topbar, icons only (owner 2026-12-03).
export function HeaderShortcuts({
  member,
  disabled,
  onVoucher,
  onMember,
}: {
  // A member is signed in: the second icon is their account.
  member: boolean
  disabled: boolean
  onVoucher: () => void
  onMember: () => void
}) {
  const { t } = usePreferences()
  return (
    <>
      <Button
        variant="ghost"
        size="icon"
        className="header-shortcut"
        aria-label={t('Ví voucher')}
        disabled={disabled}
        onClick={onVoucher}
      >
        <img src={voucherShortcut} alt="" draggable={false} />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        className="header-shortcut"
        aria-label={t(member ? 'Tài khoản của tôi' : 'Tôi là thành viên')}
        disabled={disabled}
        onClick={onMember}
      >
        <img src={accountShortcut} alt="" draggable={false} />
      </Button>
    </>
  )
}
