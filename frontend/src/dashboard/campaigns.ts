/** Reward / Marketing campaigns: what the server sends (trendcoffee/campaigns.py,
 * campaign_store.py, api.py) and the small rules the page follows. */
import { ApiError, money } from '../api'

export type StoredState = 'draft' | 'active' | 'paused' | 'archived'
export type ShownState =
  'draft' | 'scheduled' | 'running' | 'off_hours' | 'ended' | 'paused' | 'archived' | 'switch_off'
export type Reward =
  { type: 'item'; product: string; name: string } | { type: 'voucher'; percent: number }
/** The server gives every tier an `id`; a tier added in the editor has none until it is saved. */
export type Tier = { id?: string; min_vnd: number; reward: Reward }
export type CampaignData = {
  name: string
  starts_on: string
  ends_on: string | null
  /** 1–7, Monday = 1; empty = every day. */
  weekdays: number[]
  /** `until` excluded; null = all day. */
  hours: { from: string; until: string } | null
  tiers: Tier[]
  fallback_percent: number | null
}
export type Campaign = {
  id: string
  state: StoredState
  shown: ShownState
  data: CampaignData
  /** Remaining per gift item; a missing product or null = no limit. */
  stock: Record<string, number | null>
  created_at: string
  updated_at: string
}
/** Only the list counts the gifts given; create, save, actions and stock answer a `Campaign`. */
export type ListedCampaign = Campaign & { given: number }
export type CampaignListing = { enabled: boolean; campaigns: ListedCampaign[] }
export type GiftItem = { product: string; name: string | null; available: boolean | null }
export type GiftItems = { items: GiftItem[]; readable: boolean }
export type CampaignReport = {
  rewards: string[]
  days: { date: string; counts: Record<string, number> }[]
  totals: Record<string, number>
  given: number
}
export type LogAction =
  'created' | 'saved' | 'started' | 'paused' | 'resumed' | 'ended' | 'stock_set' | 'seeded'
export type LogEntry = { at: string; action: LogAction | string; data: unknown }
export type ServerAction = 'start' | 'pause' | 'resume' | 'end' | 'copy'
export type ActionKey = ServerAction | 'delete'
export type Action = {
  key: ActionKey
  label: string
  disabled: boolean
  /** Asked before the action is sent; null when it is sent at once. */
  confirm: string | null
  destructive: boolean
}

export const MAX_TIERS = 6

export const SWITCH_OFF = 'Chủ quán chưa mở chương trình quà trên kiosk này.'

export const SHOWN_LABELS: Record<ShownState, string> = {
  draft: 'Nháp',
  scheduled: 'Đã lên lịch',
  running: 'Đang chạy',
  off_hours: 'Đang chạy · ngoài khung giờ',
  ended: 'Hết hạn · bấm Kết thúc để chạy chương trình khác',
  paused: 'Tạm dừng',
  archived: 'Đã kết thúc',
  switch_off: 'Tạm ngưng: chưa mở công tắc',
}

export const CAMPAIGN_ERROR_CODES = [
  'campaign_name',
  'campaign_dates',
  'campaign_hours',
  'campaign_tiers',
  'campaign_reward',
  'campaign_not_found',
  'campaign_conflict',
  'campaign_in_use',
  'invalid_transition',
  'campaigns_disabled',
  'campaign_items_unchecked',
] as const
export type CampaignErrorCode = (typeof CAMPAIGN_ERROR_CODES)[number]

export const CAMPAIGN_ERRORS: Record<CampaignErrorCode, string> = {
  campaign_name: 'Tên chương trình cần từ 1 đến 80 ký tự.',
  campaign_dates:
    'Ngày chưa hợp lệ: ngày kết thúc không được trước ngày bắt đầu, thứ trong tuần từ T2 đến CN.',
  campaign_hours:
    'Khung giờ chưa hợp lệ: giờ bắt đầu phải trước giờ kết thúc, trong cùng một ngày.',
  campaign_tiers:
    'Mức quà chưa hợp lệ: từ 1 đến 6 mức, mỗi mức một số tiền khác nhau, chia hết cho 1.000đ.',
  campaign_reward:
    'Quà chưa hợp lệ: chọn một món quà có trong menu POS hoặc voucher từ 1 đến 100%; số lượng từ 0 trở lên.',
  campaign_not_found: 'Không tìm thấy chương trình này. Bạn tải lại danh sách nhé.',
  campaign_conflict:
    'Đang có một chương trình chạy, tạm dừng hoặc đã hết hạn nhưng chưa kết thúc. Kết thúc nó trước.',
  campaign_in_use: 'Chương trình đã tặng quà nên không xoá được.',
  invalid_transition: 'Chương trình vừa đổi trạng thái. Bạn tải lại danh sách nhé.',
  campaigns_disabled: SWITCH_OFF,
  campaign_items_unchecked:
    'Chưa đọc được menu POS để kiểm tra món quà nên chưa chạy được. Bạn thử lại sau nhé.',
}

/** The sentence to show for a failed request: the campaign's own, else the API's. */
export function campaignError(problem: unknown): string {
  if (problem instanceof ApiError && problem.code in CAMPAIGN_ERRORS)
    return CAMPAIGN_ERRORS[problem.code as CampaignErrorCode]
  return problem instanceof Error ? problem.message : String(problem)
}

export const ACTION_LABELS: Record<ActionKey, string> = {
  start: 'Chạy',
  pause: 'Tạm dừng',
  resume: 'Chạy tiếp',
  end: 'Kết thúc',
  copy: 'Sao chép',
  delete: 'Xoá',
}

/** A button in English is a verb ("Pause"); the same Vietnamese word as a state is "Paused",
 * which the shared table gives. So the buttons' English is kept here. */
export const ACTION_ENGLISH: Record<ActionKey, string> = {
  start: 'Run',
  pause: 'Pause',
  resume: 'Resume',
  end: 'End',
  copy: 'Copy',
  delete: 'Delete',
}

export function actionLabel(
  key: ActionKey,
  language: 'vi' | 'en',
  t: (text: string) => string,
): string {
  return language === 'en' ? ACTION_ENGLISH[key] : t(ACTION_LABELS[key])
}

/** Asked before these actions are sent. */
export const CONFIRMS: Partial<Record<ActionKey, string>> = {
  start: 'Chạy chương trình này? Kiosk tặng quà cho đơn trong ngày và khung giờ của chương trình.',
  resume:
    'Chạy tiếp chương trình này? Kiosk tặng quà lại cho đơn trong ngày và khung giờ của chương trình.',
  end: 'Kết thúc chương trình này? Kiosk ngừng tặng quà ngay và chương trình không chạy lại được (chỉ sao chép được).',
  delete: 'Xoá bản nháp này? Không hoàn tác được.',
}

/** The two go-live gates of the receipt gift, shown before Chạy and Chạy tiếp. */
export const START_GATES = [
  'Chưa có đơn quà nào đã trả được thử trên POS thật.',
  'Quán phải tạo sẵn trên POS voucher mà chương trình in: loại giảm theo phần trăm, không giới hạn số tiền giảm, áp dụng cho mọi món nước, cả hai hình thức thanh toán, đủ lượt dùng và ngày hiệu lực.',
]

const BUTTONS: Record<StoredState, ActionKey[]> = {
  draft: ['start', 'delete'],
  active: ['pause', 'end'],
  paused: ['resume', 'end'],
  archived: ['copy'],
}

/** The buttons of a campaign in its stored state; Chạy and Chạy tiếp need the owner's switch. */
export function actionsFor(state: StoredState, enabled: boolean): Action[] {
  return (BUTTONS[state] ?? []).map((key) => ({
    key,
    label: ACTION_LABELS[key],
    disabled: !enabled && (key === 'start' || key === 'resume'),
    confirm: CONFIRMS[key] ?? null,
    destructive: key === 'end' || key === 'delete',
  }))
}

const identity = (text: string) => text

/** What a guest gets, in the words of the ticket. */
export function rewardLabel(reward: Reward, t: (text: string) => string = identity) {
  return reward.type === 'item'
    ? t(reward.name)
    : t('Voucher {percent}%').replace('{percent}', String(reward.percent))
}

/** Tiers from the highest down, e.g. "≥200.000đ Ly TrendAI · <100.000đ Voucher 15%". */
export function tierSummary(data: CampaignData, t: (text: string) => string = identity): string {
  const tiers = Array.isArray(data?.tiers) ? [...data.tiers] : []
  if (!tiers.length) return '—'
  tiers.sort((a, b) => b.min_vnd - a.min_vnd)
  return tiers
    .map((tier, index) => {
      const above = tiers[index - 1]
      const bound =
        tier.min_vnd > 0
          ? `≥${money(tier.min_vnd)}`
          : above
            ? `<${money(above.min_vnd)}`
            : t('Mọi đơn')
      return `${bound} ${tier.reward ? rewardLabel(tier.reward, t) : '?'}`
    })
    .join(' · ')
}

/** The gift items of a campaign's tiers, each once, by product. */
export function giftItemsOf(data: CampaignData): { product: string; name: string }[] {
  const seen = new Map<string, string>()
  for (const tier of Array.isArray(data?.tiers) ? data.tiers : [])
    if (tier.reward?.type === 'item' && !seen.has(tier.reward.product))
      seen.set(tier.reward.product, tier.reward.name)
  return [...seen].map(([product, name]) => ({ product, name }))
}

/** The voucher percents the campaign prints on a ticket, the fallback included. */
export function printedVouchers(data: CampaignData): number[] {
  const percents = (Array.isArray(data?.tiers) ? data.tiers : []).flatMap((tier) =>
    tier.reward?.type === 'voucher' ? [tier.reward.percent] : [],
  )
  if (data?.fallback_percent != null) percents.push(data.fallback_percent)
  return [...new Set(percents)]
}

/** "còn 34", "vượt 2" (more given than set), or no limit. */
export function stockText(remaining: number | null | undefined, t: (text: string) => string) {
  if (remaining == null) return t('không giới hạn')
  return remaining < 0
    ? t('vượt {n}').replace('{n}', String(-remaining))
    : t('còn {n}').replace('{n}', String(remaining))
}

/** "09/12/2026" from "2026-12-09". */
export const dayMonthYear = (iso: string) =>
  `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`

export const WEEKDAYS: [number, string][] = [
  [1, 'T2'],
  [2, 'T3'],
  [3, 'T4'],
  [4, 'T5'],
  [5, 'T6'],
  [6, 'T7'],
  [7, 'CN'],
]

/** "09/12/2026 – 31/12/2026", then the weekdays and hours when they are limited. */
export function scheduleText(data: CampaignData, t: (text: string) => string = identity) {
  if (!data?.starts_on) return '—'
  const dates = `${dayMonthYear(data.starts_on)} – ${
    data.ends_on ? dayMonthYear(data.ends_on) : t('không hạn')
  }`
  const days = Object.fromEntries(WEEKDAYS)
  const parts = [dates]
  if (data.weekdays?.length) parts.push(data.weekdays.map((day) => t(days[day] ?? '?')).join(', '))
  if (data.hours) parts.push(`${data.hours.from}–${data.hours.until}`)
  return parts.join(' · ')
}

export function emptyDraft(today: string): CampaignData {
  return {
    name: '',
    starts_on: today,
    ends_on: null,
    weekdays: [],
    hours: null,
    tiers: [{ min_vnd: 0, reward: { type: 'voucher', percent: 10 } }],
    fallback_percent: null,
  }
}

export const LOG_ACTIONS: Record<LogAction, string> = {
  created: 'Tạo',
  saved: 'Lưu thay đổi',
  started: 'Chạy',
  paused: 'Tạm dừng',
  resumed: 'Chạy tiếp',
  ended: 'Kết thúc',
  stock_set: 'Đặt số lượng',
  seeded: 'Tạo sẵn',
}

export const FIELD_LABELS: Record<keyof CampaignData, string> = {
  name: 'Tên',
  starts_on: 'Ngày bắt đầu',
  ends_on: 'Ngày kết thúc',
  weekdays: 'Thứ trong tuần',
  hours: 'Khung giờ',
  tiers: 'Mức quà',
  fallback_percent: 'Voucher dự phòng',
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

/** One line on what a log entry changed (the server keeps no staff code or voucher code). */
export function logDetail(
  entry: LogEntry,
  t: (text: string) => string,
  names: Record<string, string> = {},
): string {
  const data = entry.data
  if (!isRecord(data)) return ''
  if (entry.action === 'created')
    return 'copied_from' in data ? t('Sao chép từ một chương trình khác') : ''
  if (entry.action === 'saved')
    return Object.keys(data)
      .map((key) => t(FIELD_LABELS[key as keyof CampaignData] ?? key))
      .join(', ')
  if (entry.action === 'stock_set')
    return Object.entries(data)
      .map(([product, change]) => {
        const values = isRecord(change) ? change : {}
        const count = (value: unknown) => stockText(typeof value === 'number' ? value : null, t)
        return `${t(names[product] ?? product)}: ${count(values.before)} → ${count(values.after)}`
      })
      .join('; ')
  return ''
}

/** The editor's fields as typed; numbers stay text until they are sent. */
export type TierDraft = {
  key: string
  id?: string
  min: string
  type: 'item' | 'voucher'
  product: string
  name: string
  percent: string
}
export type CampaignDraft = {
  name: string
  starts_on: string
  ends_on: string
  weekdays: number[]
  from: string
  until: string
  tiers: TierDraft[]
  fallback: string
}

let nextKey = 0
const tierKey = () => `tier-${++nextKey}`

export const emptyTier = (): TierDraft => ({
  key: tierKey(),
  min: '',
  type: 'voucher',
  product: '',
  name: '',
  percent: '10',
})

/** Shown highest tier first; a tier keeps its place while it is being edited. */
export function toDraft(data: CampaignData): CampaignDraft {
  const tiers = [...(Array.isArray(data?.tiers) ? data.tiers : [])].sort(
    (a, b) => b.min_vnd - a.min_vnd,
  )
  return {
    name: data?.name ?? '',
    starts_on: data?.starts_on ?? '',
    ends_on: data?.ends_on ?? '',
    weekdays: [...(data?.weekdays ?? [])],
    from: data?.hours?.from ?? '',
    until: data?.hours?.until ?? '',
    tiers: tiers.map((tier) => ({
      key: tierKey(),
      id: tier.id,
      min: String(tier.min_vnd),
      type: tier.reward?.type === 'item' ? 'item' : 'voucher',
      product: tier.reward?.type === 'item' ? tier.reward.product : '',
      name: tier.reward?.type === 'item' ? tier.reward.name : '',
      percent: tier.reward?.type === 'voucher' ? String(tier.reward.percent) : '10',
    })),
    fallback: data?.fallback_percent == null ? '' : String(data.fallback_percent),
  }
}

/** A count (percent, stock): plain digits only. Anything else is -1, which the server refuses
 * with its own code, so "7.5" never becomes 75 and a typo never becomes "none". */
export function parseCount(text: string): number {
  const trimmed = text.trim()
  return /^\d+$/.test(trimmed) ? Number(trimmed) : -1
}

/** An amount in đồng: plain digits, or groups of exactly three digits after "." "," or a space
 * ("200.000", "1 000 000"). Decimals such as "1.5" or "200.00" are -1. */
export function parseAmount(text: string): number {
  const trimmed = text.trim()
  return /^\d{1,3}([.,\s]\d{3})*$|^\d+$/.test(trimmed) ? Number(trimmed.replace(/\D/g, '')) : -1
}

/** What the editor sends; the server checks every rule and answers with a campaign code. */
export function fromDraft(draft: CampaignDraft): CampaignData {
  return {
    name: draft.name.trim(),
    starts_on: draft.starts_on,
    ends_on: draft.ends_on || null,
    weekdays: [...draft.weekdays].sort((a, b) => a - b),
    hours: draft.from || draft.until ? { from: draft.from, until: draft.until } : null,
    tiers: draft.tiers.map((tier) => ({
      ...(tier.id ? { id: tier.id } : {}),
      min_vnd: parseAmount(tier.min),
      reward:
        tier.type === 'item'
          ? { type: 'item', product: tier.product, name: tier.name }
          : { type: 'voucher', percent: parseCount(tier.percent) },
    })),
    fallback_percent: draft.fallback.trim() ? parseCount(draft.fallback) : null,
  }
}

/** A gift item's stock field: the count typed, and the Không giới hạn box. */
export type StockDraft = { text: string; unlimited: boolean }

/** The field as it opens: a saved count, or the box checked when the item is not tracked. */
export const stockDraft = (saved: number | null | undefined): StockDraft =>
  saved == null ? { text: '', unlimited: true } : { text: String(saved), unlimited: false }

/** The stock the manager changed, for gift items the campaign has. Only the box sends null (not
 * tracked); an empty or unreadable field sends -1, which the server refuses, so a cleared field
 * never lifts a limit. */
export function stockChanges(
  typed: Record<string, StockDraft>,
  saved: Record<string, number | null>,
  products: string[],
): Record<string, number | null> {
  const changes: Record<string, number | null> = {}
  for (const product of products) {
    const field = typed[product]
    if (!field) continue
    const value = field.unlimited ? null : parseCount(field.text)
    if (value !== (saved[product] ?? null)) changes[product] = value
  }
  return changes
}
