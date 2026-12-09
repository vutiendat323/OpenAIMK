import { Plus, Trash2 } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { api, ApiError } from '../api'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import { usePreferences } from '../usePreferences'
import {
  MAX_TIERS,
  WEEKDAYS,
  campaignError,
  emptyDraft,
  emptyTier,
  fromDraft,
  giftItemsOf,
  stockChanges,
  stockDraft,
  stockText,
  toDraft,
} from './campaigns'
import type { Campaign, CampaignDraft, GiftItems, StockDraft, TierDraft } from './campaigns'
import { presetRange } from './data'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select'
import { ToggleGroup, ToggleGroupItem } from './ui/toggle-group'

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  const { t } = usePreferences()
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-medium">{t(label)}</span>
      {children}
      {hint && <span className="text-xs text-muted-foreground">{t(hint)}</span>}
    </div>
  )
}

/** The Cài đặt tab. One Lưu saves the campaign, then any stock the manager changed. */
export function CampaignForm({
  code,
  campaign,
  onSaved,
  onForbidden,
}: {
  code: string
  campaign: Campaign | null
  onSaved: (campaign: Campaign) => void
  onForbidden: () => void
}) {
  const { t } = usePreferences()
  const id = useId()
  const [draft, setDraft] = useState<CampaignDraft>(() =>
    toDraft(campaign?.data ?? emptyDraft(presetRange('today', new Date()).from)),
  )
  // Only what the manager typed: counts change as orders are paid, so the rest is never sent.
  const [stock, setStock] = useState<Record<string, StockDraft>>({})
  const [gifts, setGifts] = useState<GiftItems | null>(null)
  const [status, setStatus] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [saving, setSaving] = useState(false)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  useEffect(() => {
    let active = true
    api
      .giftItems(code)
      .then((items) => {
        if (active) setGifts(items)
      })
      .catch((problem: Error) => {
        if (!active) return
        if (problem instanceof ApiError && problem.code === 'staff_forbidden') return onForbidden()
        setGifts({ items: [], readable: false })
      })
    return () => {
      active = false
    }
  }, [code, onForbidden])

  const readOnly = campaign?.state === 'archived'
  const live = campaign?.state === 'active' || campaign?.state === 'paused'
  const items = giftItemsOf(fromDraft(draft))
  const change = (patch: Partial<CampaignDraft>) => setDraft((old) => ({ ...old, ...patch }))
  const changeTier = (key: string, patch: Partial<TierDraft>) =>
    change({ tiers: draft.tiers.map((tier) => (tier.key === key ? { ...tier, ...patch } : tier)) })

  async function save() {
    setSaving(true)
    setStatus(null)
    try {
      const data = fromDraft(draft)
      let saved = campaign
        ? await api.saveCampaign(code, campaign.id, data)
        : await api.createCampaign(code, data)
      const changes = stockChanges(
        stock,
        saved.stock ?? {},
        giftItemsOf(saved.data).map((item) => item.product),
      )
      if (Object.keys(changes).length)
        saved = await api.setCampaignStock(code, saved.id, changes).catch((problem) => {
          // The campaign itself is saved: show it, then say what failed.
          if (alive.current) onSaved(saved)
          throw problem
        })
      if (!alive.current) return
      setDraft(toDraft(saved.data))
      setStock({})
      setStatus({ kind: 'ok', text: live ? 'Đã lưu. Áp dụng từ đơn tiếp theo.' : 'Đã lưu.' })
      onSaved(saved)
    } catch (problem) {
      if (!alive.current) return
      if (problem instanceof ApiError && problem.code === 'staff_forbidden') return onForbidden()
      setStatus({ kind: 'error', text: campaignError(problem) })
    } finally {
      if (alive.current) setSaving(false)
    }
  }

  const choices = (tier: TierDraft) => {
    const listed = gifts?.items ?? []
    const known = listed.some((item) => item.product === tier.product)
    return [
      ...listed.map((item) => ({
        product: item.product,
        name: item.name ?? item.product,
        unavailable: item.available === false,
      })),
      ...(tier.product && !known
        ? [{ product: tier.product, name: tier.name || tier.product, unavailable: false }]
        : []),
    ]
  }

  return (
    <form
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(event) => {
        event.preventDefault()
        if (!readOnly && !saving) void save()
      }}
    >
      <fieldset
        disabled={readOnly || saving}
        className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4"
      >
        <Field label="Tên chương trình">
          <Input
            aria-label={t('Tên chương trình')}
            maxLength={80}
            value={draft.name}
            onChange={(event) => change({ name: event.target.value })}
          />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Ngày bắt đầu">
            <Input
              type="date"
              aria-label={t('Ngày bắt đầu')}
              value={draft.starts_on}
              onChange={(event) => change({ starts_on: event.target.value })}
            />
          </Field>
          <Field label="Ngày kết thúc" hint="Để trống = không hạn.">
            <Input
              type="date"
              aria-label={t('Ngày kết thúc')}
              value={draft.ends_on}
              onChange={(event) => change({ ends_on: event.target.value })}
            />
          </Field>
        </div>
        <Field label="Thứ trong tuần" hint="Không chọn = mọi ngày.">
          <ToggleGroup
            type="multiple"
            variant="outline"
            spacing={0}
            aria-label={t('Thứ trong tuần')}
            value={draft.weekdays.map(String)}
            onValueChange={(days) => change({ weekdays: days.map(Number) })}
          >
            {WEEKDAYS.map(([day, label]) => (
              <ToggleGroupItem
                key={day}
                value={String(day)}
                className="data-[state=on]:bg-primary data-[state=on]:text-primary-foreground"
              >
                {t(label)}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </Field>
        <Field label="Khung giờ" hint="Để trống = cả ngày; không qua nửa đêm.">
          <div className="flex items-center gap-2">
            <Input
              type="time"
              className="w-auto"
              aria-label={t('Từ giờ')}
              value={draft.from}
              onChange={(event) => change({ from: event.target.value })}
            />
            <span aria-hidden="true">–</span>
            <Input
              type="time"
              className="w-auto"
              aria-label={t('Đến giờ')}
              value={draft.until}
              onChange={(event) => change({ until: event.target.value })}
            />
          </div>
        </Field>
        <Field label="Mức quà" hint="Đơn nhận quà của mức cao nhất mà tổng tiền đạt tới.">
          {gifts && !gifts.readable && (
            <p className="dash-error" role="status">
              {t('POS chưa đọc được: món quà đã chọn được giữ nguyên.')}
            </p>
          )}
          <ul className="flex flex-col gap-2">
            {draft.tiers.map((tier) => (
              <li key={tier.key} className="dash-campaign-tier">
                <label className="flex items-center gap-1 text-sm">
                  ≥
                  <Input
                    inputMode="numeric"
                    className="w-28"
                    aria-label={t('Tổng đơn tối thiểu')}
                    value={tier.min}
                    onChange={(event) => changeTier(tier.key, { min: event.target.value })}
                  />
                  đ
                </label>
                <Select
                  value={tier.type}
                  onValueChange={(type) =>
                    changeTier(tier.key, { type: type as TierDraft['type'] })
                  }
                >
                  <SelectTrigger aria-label={t('Loại quà')}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent position="popper">
                    <SelectItem value="item">{t('Món quà')}</SelectItem>
                    <SelectItem value="voucher">{t('Voucher')}</SelectItem>
                  </SelectContent>
                </Select>
                {tier.type === 'item' ? (
                  <Select
                    value={tier.product}
                    onValueChange={(product) => {
                      const found = choices(tier).find((item) => item.product === product)
                      changeTier(tier.key, { product, name: found?.name ?? product })
                    }}
                  >
                    <SelectTrigger aria-label={t('Món quà')} className="min-w-40">
                      <SelectValue placeholder={t(gifts ? 'Chọn món quà' : 'Đang tải…')} />
                    </SelectTrigger>
                    <SelectContent position="popper">
                      {choices(tier).map((item) => (
                        <SelectItem key={item.product} value={item.product}>
                          {item.unavailable ? `${t(item.name)} · ${t('tạm hết')}` : t(item.name)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                ) : (
                  <label className="flex items-center gap-1 text-sm">
                    <Input
                      inputMode="numeric"
                      className="w-16"
                      aria-label={t('Phần trăm voucher')}
                      value={tier.percent}
                      onChange={(event) => changeTier(tier.key, { percent: event.target.value })}
                    />
                    %
                  </label>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={t('Bỏ mức này')}
                  disabled={draft.tiers.length <= 1}
                  onClick={() => change({ tiers: draft.tiers.filter((each) => each !== tier) })}
                >
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="self-start"
            disabled={draft.tiers.length >= MAX_TIERS}
            onClick={() => change({ tiers: [...draft.tiers, emptyTier()] })}
          >
            <Plus data-icon="inline-start" />
            {t('Thêm mức')}
          </Button>
        </Field>
        <Field
          label="Voucher dự phòng (%)"
          hint={
            items.length && !draft.fallback.trim()
              ? 'Không có voucher dự phòng: khi món quà hết hoặc bị khoá trên POS, đơn đó không có quà.'
              : 'Khi món quà hết hoặc bị khoá trên POS, khách nhận voucher này. Để trống = không có.'
          }
        >
          <Input
            inputMode="numeric"
            className="w-20"
            aria-label={t('Voucher dự phòng (%)')}
            value={draft.fallback}
            onChange={(event) => change({ fallback: event.target.value })}
          />
        </Field>
        {items.length > 0 && (
          <Field
            label="Số lượng quà"
            hint="Chọn Không giới hạn nếu không đếm món này. Trừ khi đơn đã trả."
          >
            <ul className="flex flex-col gap-2">
              {items.map((item) => {
                const saved = campaign?.stock?.[item.product]
                const field = stock[item.product] ?? stockDraft(saved)
                const edit = (next: StockDraft) =>
                  setStock((old) => ({ ...old, [item.product]: next }))
                return (
                  <li key={item.product} className="flex flex-wrap items-center gap-2 text-sm">
                    <span className="min-w-40">{t(item.name)}</span>
                    <Input
                      inputMode="numeric"
                      className="w-24"
                      aria-label={`${t('Số lượng quà')}: ${t(item.name)}`}
                      value={field.text}
                      // Typing a count means the item is counted.
                      onChange={(event) => edit({ text: event.target.value, unlimited: false })}
                    />
                    <label className="flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={field.unlimited}
                        onChange={(event) => edit({ ...field, unlimited: event.target.checked })}
                      />
                      {t('Không giới hạn')}
                    </label>
                    {campaign && (
                      <span className="text-muted-foreground">{stockText(saved, t)}</span>
                    )}
                  </li>
                )
              })}
            </ul>
          </Field>
        )}
      </fieldset>
      <div className="flex flex-col gap-2 border-t p-4">
        {status && (
          <p
            className={status.kind === 'error' ? 'dash-error' : 'text-sm'}
            role={status.kind === 'error' ? 'alert' : 'status'}
          >
            {t(status.text)}
          </p>
        )}
        {readOnly ? (
          <p className="text-sm text-muted-foreground">
            {t('Chương trình đã kết thúc: chỉ xem; bấm Sao chép để chạy lại.')}
          </p>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p id={`${id}-note`} className="text-xs text-muted-foreground">
              {t(
                live
                  ? 'Thay đổi áp dụng từ đơn tiếp theo.'
                  : 'Bản nháp không tặng quà cho đến khi bấm Chạy.',
              )}
            </p>
            <Button type="submit" disabled={saving} aria-describedby={`${id}-note`}>
              {t(campaign ? 'Lưu' : 'Tạo bản nháp')}
            </Button>
          </div>
        )}
      </div>
    </form>
  )
}
