import { Plus, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../api'
import { Button } from '../components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../components/ui/dialog'
import { usePreferences } from '../usePreferences'
import { CampaignSheet } from './CampaignSheet'
import {
  CONFIRMS,
  SHOWN_LABELS,
  START_GATES,
  SWITCH_OFF,
  actionLabel,
  actionsFor,
  campaignError,
  giftItemsOf,
  printedVouchers,
  rewardLabel,
  scheduleText,
  stockText,
  tierSummary,
} from './campaigns'
import type {
  Action,
  ActionKey,
  Campaign,
  CampaignData,
  CampaignListing,
  ListedCampaign,
} from './campaigns'
import { latestOnly } from './data'
import { SiteHeader } from './SiteHeader'
import { Badge } from './ui/badge'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './ui/table'

const badgeVariant = (campaign: Campaign) =>
  campaign.shown === 'running'
    ? 'default'
    : campaign.shown === 'switch_off'
      ? 'destructive'
      : campaign.state === 'archived'
        ? 'secondary'
        : 'outline'

/** The campaigns, each with its state, schedule, tiers, stock, gifts given and buttons. */
export function CampaignList({
  listing,
  busy = false,
  onOpen,
  onAction,
}: {
  listing: CampaignListing
  busy?: boolean
  onOpen?: (campaign: ListedCampaign, opener: HTMLElement | null) => void
  onAction?: (campaign: ListedCampaign, action: Action) => void
}) {
  const { language, t } = usePreferences()

  return (
    <>
      {!listing.enabled && (
        <p className="dash-campaign-note" role="status">
          {t(SWITCH_OFF)}
        </p>
      )}
      {listing.campaigns.length === 0 ? (
        <p className="dash-empty">{t('Chưa có chương trình nào.')}</p>
      ) : (
        <div className="overflow-hidden rounded-lg border bg-card">
          <Table>
            <TableHeader className="bg-muted">
              <TableRow>
                <TableHead>{t('Chương trình')}</TableHead>
                <TableHead className="@max-3xl/main:hidden">{t('Thời gian')}</TableHead>
                <TableHead>{t('Mức quà')}</TableHead>
                <TableHead className="@max-3xl/main:hidden">{t('Kho quà')}</TableHead>
                <TableHead className="text-right">{t('Đã tặng')}</TableHead>
                <TableHead>
                  <span className="sr-only">{t('Thao tác')}</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {listing.campaigns.map((campaign) => {
                const items = giftItemsOf(campaign.data)
                return (
                  <TableRow
                    key={campaign.id}
                    className="cursor-pointer align-top"
                    onClick={(event) =>
                      onOpen?.(campaign, event.currentTarget.querySelector('button'))
                    }
                  >
                    <TableCell className="whitespace-normal">
                      <div className="flex min-w-40 flex-col items-start gap-1">
                        <button
                          type="button"
                          className="text-left font-medium underline underline-offset-4"
                          aria-haspopup="dialog"
                        >
                          {campaign.data?.name || '—'}
                        </button>
                        <Badge variant={badgeVariant(campaign)}>
                          {t(SHOWN_LABELS[campaign.shown] ?? campaign.shown)}
                        </Badge>
                      </div>
                    </TableCell>
                    <TableCell className="whitespace-normal @max-3xl/main:hidden">
                      {scheduleText(campaign.data, t)}
                    </TableCell>
                    <TableCell className="whitespace-normal">
                      {tierSummary(campaign.data, t)}
                    </TableCell>
                    <TableCell className="whitespace-normal @max-3xl/main:hidden">
                      {items.length === 0
                        ? '—'
                        : items.map((item) => (
                            <div key={item.product}>
                              {`${t(item.name)}: ${stockText(campaign.stock?.[item.product], t)}`}
                            </div>
                          ))}
                    </TableCell>
                    <TableCell data-given={campaign.id} className="text-right tabular-nums">
                      {campaign.given}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap justify-end gap-1">
                        {actionsFor(campaign.state, listing.enabled).map((action) => (
                          <Button
                            key={action.key}
                            data-action={action.key}
                            disabled={action.disabled || busy}
                            title={action.disabled ? t(SWITCH_OFF) : undefined}
                            size="sm"
                            variant={action.destructive ? 'destructive' : 'outline'}
                            onClick={(event) => {
                              event.stopPropagation()
                              onAction?.(campaign, action)
                            }}
                          >
                            {actionLabel(action.key, language, t)}
                          </Button>
                        ))}
                      </div>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  )
}

/** What the manager reads before an action is sent; Chạy and Chạy tiếp list the go-live gates. */
export function ActionConfirmText({ action, data }: { action: ActionKey; data: CampaignData }) {
  const { t } = usePreferences()
  const confirm = CONFIRMS[action]
  const vouchers = printedVouchers(data)

  return (
    <div className="flex flex-col gap-2 text-sm">
      {confirm && <p>{t(confirm)}</p>}
      {(action === 'start' || action === 'resume') && (
        <>
          <p className="font-medium">{t('Trước khi chạy, quán cần biết:')}</p>
          <ul className="dash-campaign-gates">
            {START_GATES.map((gate) => (
              <li key={gate}>{t(gate)}</li>
            ))}
          </ul>
          {vouchers.length > 0 && (
            <p>
              {`${t('Voucher cần có trên POS:')} ${vouchers
                .map((percent) => rewardLabel({ type: 'voucher', percent }, t))
                .join(', ')}`}
            </p>
          )}
        </>
      )}
    </div>
  )
}

type Pending = { campaign: ListedCampaign; action: Action }

export function RewardView({ code, onForbidden }: { code: string; onForbidden: () => void }) {
  const { language, t } = usePreferences()
  const [result, setResult] = useState<{ data?: CampaignListing; error?: string } | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  // The sheet keeps its campaign while it closes; `session` starts a fresh editor per opening.
  const [sheet, setSheet] = useState<{ id: string; open: boolean; session: number } | null>(null)
  // The campaign last created or copied, shown until the list has it.
  const [fresh, setFresh] = useState<Campaign | null>(null)
  const [pending, setPending] = useState<Pending | null>(null)
  const [busy, setBusy] = useState(false)
  const [latest] = useState(latestOnly)
  const opener = useRef<HTMLElement | null>(null)
  // Answers that arrive after the page was left are dropped.
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const load = useCallback(async () => {
    try {
      const data = await latest(api.campaigns(code))
      if (data && alive.current) setResult({ data })
    } catch (problem) {
      if (!alive.current) return
      if (problem instanceof ApiError && problem.code === 'staff_forbidden') return onForbidden()
      setResult((previous) => ({ data: previous?.data, error: campaignError(problem) }))
    }
  }, [code, latest, onForbidden])

  useEffect(() => {
    const first = setTimeout(() => void load(), 0)
    return () => clearTimeout(first)
  }, [load])

  async function run({ campaign, action }: Pending) {
    setBusy(true)
    setNotice(null)
    try {
      if (action.key === 'delete') {
        await api.deleteCampaign(code, campaign.id)
        if (alive.current) setSheet((now) => (now?.id === campaign.id ? null : now))
      } else {
        const changed = await api.campaignAction(code, campaign.id, action.key)
        // A copy opens at once, so the manager can change its dates.
        if (action.key === 'copy' && alive.current) {
          setFresh(changed)
          show(changed.id)
        }
      }
    } catch (problem) {
      if (!alive.current) return
      if (problem instanceof ApiError && problem.code === 'staff_forbidden') return onForbidden()
      setNotice(campaignError(problem))
    } finally {
      if (alive.current) {
        setBusy(false)
        setPending(null)
      }
    }
    if (alive.current) void load()
  }

  function show(id: string) {
    setSheet((now) => ({ id, open: true, session: (now?.session ?? 0) + 1 }))
  }

  const choose = (campaign: ListedCampaign, action: Action) => {
    if (action.confirm) setPending({ campaign, action })
    else void run({ campaign, action })
  }

  const listing = result?.data
  const editing =
    sheet && sheet.id !== 'new'
      ? (listing?.campaigns.find((each) => each.id === sheet.id) ??
        (fresh?.id === sheet.id ? fresh : undefined))
      : undefined

  return (
    <>
      <SiteHeader title="Reward / Marketing">
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t('Làm mới')}
          onClick={() => void load()}
        >
          <RefreshCw />
        </Button>
      </SiteHeader>
      <div className="flex flex-col gap-4 p-4 lg:p-6">
        <div className="flex items-center justify-between gap-2">
          <p className="text-sm text-muted-foreground">
            {t('Mỗi lúc chỉ một chương trình chạy hoặc tạm dừng.')}
          </p>
          <Button
            onClick={(event) => {
              opener.current = event.currentTarget
              show('new')
            }}
            disabled={!listing}
          >
            <Plus data-icon="inline-start" />
            {t('Chương trình mới')}
          </Button>
        </div>
        {notice && (
          <p className="dash-error" role="alert">
            {t(notice)}
          </p>
        )}
        {result?.error && (
          <p className="dash-error" role="alert">
            {t(result.error)}
          </p>
        )}
        {listing ? (
          <CampaignList
            listing={listing}
            busy={busy}
            onOpen={(campaign, from) => {
              opener.current = from
              show(campaign.id)
            }}
            onAction={choose}
          />
        ) : (
          !result?.error && (
            <p className="dash-empty" role="status">
              {t('Đang tải…')}
            </p>
          )
        )}
      </div>
      <Dialog open={pending !== null} onOpenChange={(next) => !next && !busy && setPending(null)}>
        <DialogContent className="dash sm:max-w-md" showCloseButton={false}>
          {pending && (
            <>
              <DialogHeader>
                <DialogTitle>{`${actionLabel(pending.action.key, language, t)}: ${pending.campaign.data?.name ?? ''}`}</DialogTitle>
                <DialogDescription className="sr-only">
                  {t('Xác nhận thao tác với chương trình.')}
                </DialogDescription>
              </DialogHeader>
              <ActionConfirmText action={pending.action.key} data={pending.campaign.data} />
              <DialogFooter>
                <Button variant="outline" disabled={busy} onClick={() => setPending(null)}>
                  {t('Hủy')}
                </Button>
                <Button
                  variant={pending.action.destructive ? 'destructive' : 'default'}
                  disabled={busy}
                  onClick={() => void run(pending)}
                >
                  {actionLabel(pending.action.key, language, t)}
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
      {listing && sheet && (
        <CampaignSheet
          key={sheet.session}
          code={code}
          open={sheet.open && (sheet.id === 'new' || !!editing)}
          campaign={editing ?? null}
          onClose={() => setSheet((now) => now && { ...now, open: false })}
          onCloseFocus={() => opener.current?.focus()}
          onSaved={(saved) => {
            if (!alive.current) return
            // A new draft stays in the same editor, now with its Báo cáo and Nhật ký.
            setFresh(saved)
            setSheet((now) => now && { ...now, id: saved.id })
            void load()
          }}
          onForbidden={onForbidden}
        />
      )}
    </>
  )
}
