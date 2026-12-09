import { X } from 'lucide-react'
import { Tabs } from 'radix-ui'
import { Button } from '../components/ui/button'
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '../components/ui/sheet'
import { usePreferences } from '../usePreferences'
import { CampaignForm } from './CampaignForm'
import { CampaignLogTab, CampaignReportTab } from './CampaignHistory'
import { SHOWN_LABELS, giftItemsOf } from './campaigns'
import type { Campaign } from './campaigns'
import { Badge } from './ui/badge'

const tabs = [
  ['settings', 'Cài đặt'],
  ['report', 'Báo cáo'],
  ['log', 'Nhật ký'],
] as const

/** A campaign's editor beside the list: Cài đặt, Báo cáo, Nhật ký (a new one has only the first). */
export function CampaignSheet({
  code,
  open,
  campaign,
  onClose,
  onCloseFocus,
  onSaved,
  onForbidden,
}: {
  code: string
  open: boolean
  /** null: a new campaign. */
  campaign: Campaign | null
  onClose: () => void
  onCloseFocus: () => void
  onSaved: (campaign: Campaign) => void
  onForbidden: () => void
}) {
  const { t } = usePreferences()
  const names = Object.fromEntries(
    campaign ? giftItemsOf(campaign.data).map((item) => [item.product, item.name]) : [],
  )

  return (
    <Sheet open={open} onOpenChange={(next) => !next && onClose()}>
      <SheetContent
        className="dash gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-2xl"
        // The sheet's own close button is named in Vietnamese only.
        showCloseButton={false}
        onCloseAutoFocus={(event) => {
          event.preventDefault()
          onCloseFocus()
        }}
      >
        <SheetClose asChild>
          <Button variant="ghost" size="icon-sm" className="absolute top-3 right-3">
            <X />
            <span className="sr-only">{t('Đóng')}</span>
          </Button>
        </SheetClose>
        <SheetHeader className="pr-12">
          <SheetTitle>{campaign ? campaign.data?.name || '—' : t('Chương trình mới')}</SheetTitle>
          <SheetDescription asChild>
            <div>
              {campaign ? (
                <Badge variant="outline">{t(SHOWN_LABELS[campaign.shown] ?? campaign.shown)}</Badge>
              ) : (
                t('Lưu để tạo bản nháp; chưa chạy cho đến khi bấm Chạy.')
              )}
            </div>
          </SheetDescription>
        </SheetHeader>
        <Tabs.Root defaultValue="settings" className="flex min-h-0 flex-1 flex-col">
          <Tabs.List className="dash-campaign-tabs" aria-label={t('Chương trình')}>
            {tabs.map(([value, label]) => (
              <Tabs.Trigger key={value} value={value} disabled={!campaign && value !== 'settings'}>
                {t(label)}
              </Tabs.Trigger>
            ))}
          </Tabs.List>
          {/* Kept mounted: unsaved changes survive a look at Báo cáo or Nhật ký. */}
          <Tabs.Content
            forceMount
            value="settings"
            className="flex min-h-0 flex-1 flex-col data-[state=inactive]:hidden"
          >
            <CampaignForm
              code={code}
              campaign={campaign}
              onSaved={onSaved}
              onForbidden={onForbidden}
            />
          </Tabs.Content>
          {campaign && (
            <>
              <Tabs.Content value="report" className="min-h-0 flex-1 overflow-y-auto p-4">
                <CampaignReportTab code={code} id={campaign.id} onForbidden={onForbidden} />
              </Tabs.Content>
              <Tabs.Content value="log" className="min-h-0 flex-1 overflow-y-auto p-4">
                <CampaignLogTab
                  code={code}
                  id={campaign.id}
                  onForbidden={onForbidden}
                  names={names}
                  version={campaign.updated_at}
                />
              </Tabs.Content>
            </>
          )}
        </Tabs.Root>
      </SheetContent>
    </Sheet>
  )
}
