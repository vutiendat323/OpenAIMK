import { useState } from 'react'
import { Tabs } from 'radix-ui'
import { usePreferences } from '../usePreferences'
import { Button } from './ui/button'
import { MemberKeypad } from './MemberKeypad'
import { VoucherBlock } from './VoucherBlock'
import { voucherShortcut } from '../memberShortcutArt'
import type { Member, Voucher } from '../types'
import pointsArt from '../../Category/Evergreen three-star sparkle icon-4.png'

const pointsShortcut = '/ChatGPT Image Nov 30, 2026, 10_47_30 AM-3.png'

// Points are the member's: the switch starts off and the guest turns it on (design 2026-11-28).
export function PointsSwitch({
  member,
  pointsUsed,
  disabled,
  onPoints,
}: {
  member: Member
  pointsUsed: number
  disabled: boolean
  onPoints: (value: number | 'all') => void
}) {
  const { t } = usePreferences()
  if (member.points <= 0) return null
  return (
    <Button
      type="button"
      variant="outline"
      className="points-switch"
      aria-pressed={pointsUsed > 0}
      disabled={disabled}
      onClick={() => onPoints(pointsUsed > 0 ? 0 : 'all')}
    >
      {t(pointsUsed > 0 ? 'Bỏ đổi điểm' : 'Đổi điểm')}
    </Button>
  )
}

export function MemberOffers({
  member,
  voucher,
  pointsUsed,
  disabled,
  qrReady,
  scanning,
  dialogOpen = false,
  entryAllowed,
  entryOpen,
  onScan,
  onPhone,
  onForget,
  onCode,
  onOff,
  onOn,
  onChoose,
  onOpenEntry,
  onPoints,
  voucherScanReady = false,
  voucherDialog = false,
  voucherChecking = false,
  onVoucherScan,
}: {
  member: Member | null
  voucher: Voucher | null
  pointsUsed: number
  disabled: boolean
  qrReady: boolean
  scanning: boolean
  // The host's Tích điểm dialog flag (snapshot `memberDialog`).
  dialogOpen?: boolean
  entryAllowed: boolean
  entryOpen: boolean
  onScan: (open: boolean) => void
  onPhone: (phone: string) => void
  onForget: () => void
  onCode: (code: string) => void
  onOff: () => void
  onOn: () => void
  onChoose: (title: string) => void
  onOpenEntry: (open: boolean) => void
  // The voucher QR scan (spec 2026-12-02): the camera can read, the host's dialog flags.
  voucherScanReady?: boolean
  voucherDialog?: boolean
  voucherChecking?: boolean
  onVoucherScan?: (open: boolean) => void
  onPoints: (value: number | 'all') => void
}) {
  const { t } = usePreferences()
  const voucherError = voucher?.error
  const [tab, setTab] = useState({ value: 'vouchers', entryOpen, voucherError, voucherDialog })
  // A fresh request opens vouchers for a member. Signing out resets the selected section.
  if (
    (!member && tab.value !== 'vouchers') ||
    tab.entryOpen !== entryOpen ||
    tab.voucherError !== voucherError ||
    tab.voucherDialog !== voucherDialog
  ) {
    // The scan popup lives in the vouchers tab, also when it opens a second time.
    setTab({
      value: !member || entryOpen || voucherDialog || voucherError ? 'vouchers' : tab.value,
      entryOpen,
      voucherError,
      voucherDialog,
    })
  }

  const hasPoints = member !== null && member.points > 0
  const shownPoints = (pointsUsed || member?.points || 0).toLocaleString('vi-VN')
  const hasVoucher = Boolean(voucher?.title || voucher?.options.length || voucher?.off)
  // Owner B, 2026-12-02: a guest with no member may use a voucher that verifies no identity.
  const guestVouchers = !member && (entryAllowed || Boolean(voucher?.title || voucherError))
  return (
    <Tabs.Root
      value={tab.value}
      onValueChange={(value) => setTab({ value, entryOpen, voucherError, voucherDialog })}
      className="member-offers"
    >
      <div className="member-shortcuts" data-member={member !== null} data-vouchers={guestVouchers}>
        {/* Owner, 2026-12-03: a guest sees "Ví voucher" too (never "Tích điểm"). Their wallet is
            already open below, so this is a heading picture and not a tab. */}
        {guestVouchers && (
          <span className="member-shortcut member-guest-vouchers">
            <img src={voucherShortcut} alt="" />
            <span>{t('Ví voucher')}</span>
          </span>
        )}
        {member && (
          <Tabs.List className="member-shortcut-tabs" aria-label={t('Thành viên & ưu đãi')}>
            <Tabs.Trigger className="member-shortcut" value="vouchers">
              <img src={voucherShortcut} alt="" />
              <span>{t('Ví voucher')}</span>
            </Tabs.Trigger>
            <Tabs.Trigger className="member-shortcut" value="points">
              <img src={pointsShortcut} alt="" />
              <span>{t('Tích điểm')}</span>
            </Tabs.Trigger>
          </Tabs.List>
        )}
        <MemberKeypad
          member={member}
          disabled={disabled}
          qrReady={qrReady}
          scanning={scanning}
          dialogOpen={dialogOpen}
          onScan={onScan}
          onPhone={onPhone}
          onForget={onForget}
        />
      </div>
      {/* A voucher that verifies identity says to sign in first (voucher_needs_member). */}
      {guestVouchers && (
        <section className="member-offers-panel guest-vouchers">
          <h3 className="member-offers-heading">{t('Ví voucher')}</h3>
          <VoucherBlock
            voucher={voucher}
            member={member}
            entryAllowed={entryAllowed}
            entryOpen={entryOpen}
            disabled={disabled}
            onCode={onCode}
            onOff={onOff}
            onOn={onOn}
            onChoose={onChoose}
            onOpenEntry={onOpenEntry}
            scanReady={voucherScanReady}
            dialogOpen={voucherDialog}
            checking={voucherChecking}
            onScan={onVoucherScan}
          />
        </section>
      )}
      {member && (
        <>
          <Tabs.Content className="member-offers-panel" value="vouchers">
            <h3 className="member-offers-heading">{t('Ví voucher')}</h3>
            {!hasVoucher && !voucherError && (
              <p className="member-offers-empty">{t('Chưa có voucher cho giỏ hàng này')}</p>
            )}
            <VoucherBlock
              voucher={voucher}
              member={member}
              entryAllowed={entryAllowed}
              entryOpen={entryOpen}
              disabled={disabled}
              onCode={onCode}
              onOff={onOff}
              onOn={onOn}
              onChoose={onChoose}
              onOpenEntry={onOpenEntry}
              scanReady={voucherScanReady}
              dialogOpen={voucherDialog}
              checking={voucherChecking}
              onScan={onVoucherScan}
            />
          </Tabs.Content>
          <Tabs.Content className="member-offers-panel" value="points">
            <h3 className="member-offers-heading">{t('Tích điểm')}</h3>
            {hasPoints ? (
              <div className="loyalty-tile" data-applied={pointsUsed > 0}>
                <div className="loyalty-tile-art">
                  <img src={pointsArt} alt="" />
                </div>
                <div className="loyalty-tile-copy">
                  <strong>{t('Giảm tiền bằng điểm')}</strong>
                  <span>
                    {pointsUsed > 0
                      ? `${t('Đang dùng')} ${shownPoints} ${t('điểm')}`
                      : `${shownPoints} ${t('điểm có thể dùng')}`}
                  </span>
                </div>
                <PointsSwitch
                  member={member}
                  pointsUsed={pointsUsed}
                  disabled={disabled}
                  onPoints={onPoints}
                />
              </div>
            ) : (
              <p className="member-offers-empty">{t('Bạn chưa có điểm để đổi')}</p>
            )}
          </Tabs.Content>
        </>
      )}
    </Tabs.Root>
  )
}
