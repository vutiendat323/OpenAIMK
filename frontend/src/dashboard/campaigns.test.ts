import { describe, expect, it } from 'vitest'
import { translate } from '../translations'
import {
  ACTION_LABELS,
  CAMPAIGN_ERRORS,
  CAMPAIGN_ERROR_CODES,
  LOG_ACTIONS,
  MAX_TIERS,
  SHOWN_LABELS,
  SWITCH_OFF,
  actionLabel,
  actionsFor,
  campaignError,
  CONFIRMS,
  emptyDraft,
  fromDraft,
  logDetail,
  parseAmount,
  parseCount,
  printedVouchers,
  stockChanges,
  stockText,
  tierSummary,
  toDraft,
} from './campaigns'
import type { Campaign, CampaignData, CampaignListing, ListedCampaign } from './campaigns'
import { ApiError } from '../api'

// The draft every kiosk starts with (trendcoffee/campaigns.py seed_data).
const seed: CampaignData = {
  name: 'ORDER TREND AI – 100% TRÚNG QUÀ',
  starts_on: '2026-12-09',
  ends_on: null,
  weekdays: [],
  hours: null,
  fallback_percent: 15,
  tiers: [
    { id: 'aaaaaaaa', min_vnd: 0, reward: { type: 'voucher', percent: 15 } },
    {
      id: 'bbbbbbbb',
      min_vnd: 100_000,
      reward: { type: 'item', product: 'b28f719e0f', name: 'Móc khóa TrendAI' },
    },
    {
      id: 'cccccccc',
      min_vnd: 200_000,
      reward: { type: 'item', product: '2f43d72362', name: 'Ly TrendAI' },
    },
  ],
}

describe('tierSummary', () => {
  it('reads the tiers from the highest down, the 0 đ tier as "below the next"', () => {
    expect(tierSummary(seed)).toBe(
      '≥200.000đ Ly TrendAI · ≥100.000đ Móc khóa TrendAI · <100.000đ Voucher 15%',
    )
  })

  it('keeps a lowest tier above 0 đ as "at least", and a lone 0 đ tier as every order', () => {
    const above = { ...seed, tiers: seed.tiers.slice(1) }
    expect(tierSummary(above)).toBe('≥200.000đ Ly TrendAI · ≥100.000đ Móc khóa TrendAI')
    const lone = { ...seed, tiers: seed.tiers.slice(0, 1) }
    expect(tierSummary(lone)).toBe('Mọi đơn Voucher 15%')
  })

  it('translates the reward names and does not fail on a damaged row', () => {
    const en = (text: string) => translate('en', text)
    expect(tierSummary(seed, en)).toBe(
      '≥200.000đ TrendAI cup · ≥100.000đ TrendAI keychain · <100.000đ 15% voucher',
    )
    expect(tierSummary(null as unknown as CampaignData)).toBe('—')
  })
})

describe('actionsFor', () => {
  const keys = (state: Parameters<typeof actionsFor>[0], enabled: boolean) =>
    actionsFor(state, enabled).map((action) => action.key)

  it('offers each stored state its own buttons', () => {
    expect(keys('draft', true)).toEqual(['start', 'delete'])
    expect(keys('active', true)).toEqual(['pause', 'end'])
    expect(keys('paused', true)).toEqual(['resume', 'end'])
    expect(keys('archived', true)).toEqual(['copy'])
  })

  it('disables Chạy and Chạy tiếp while the owner’s switch is off', () => {
    const start = actionsFor('draft', false).find((action) => action.key === 'start')
    expect(start?.disabled).toBe(true)
    const resume = actionsFor('paused', false).find((action) => action.key === 'resume')
    expect(resume?.disabled).toBe(true)
    expect(actionsFor('draft', true).every((action) => !action.disabled)).toBe(true)
    expect(actionsFor('active', false).every((action) => !action.disabled)).toBe(true)
  })

  it('asks before the actions that cannot be taken back or that reach guests', () => {
    const confirmed = (state: Parameters<typeof actionsFor>[0]) =>
      actionsFor(state, true)
        .filter((action) => action.confirm)
        .map((action) => action.key)
    expect(confirmed('draft')).toEqual(['start', 'delete'])
    expect(confirmed('active')).toEqual(['end'])
    expect(confirmed('paused')).toEqual(['resume', 'end'])
    expect(confirmed('archived')).toEqual([])
  })
})

describe('CAMPAIGN_ERRORS', () => {
  it('has a sentence for every error code the server sends', () => {
    expect([...CAMPAIGN_ERROR_CODES].sort()).toEqual(
      [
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
      ].sort(),
    )
    for (const code of CAMPAIGN_ERROR_CODES)
      expect(CAMPAIGN_ERRORS[code].length).toBeGreaterThan(10)
    expect(CAMPAIGN_ERRORS.campaigns_disabled).toBe(SWITCH_OFF)
  })

  it('reads a server error, and keeps the generic text for any other', () => {
    expect(campaignError(new ApiError('campaign_conflict'))).toBe(CAMPAIGN_ERRORS.campaign_conflict)
    const other = new ApiError('something_new')
    expect(campaignError(other)).toBe(other.message)
    expect(campaignError(new Error('Kết nối'))).toBe('Kết nối')
  })
})

describe('labels', () => {
  it('names the shown states as staff see them', () => {
    expect(SHOWN_LABELS).toEqual({
      draft: 'Nháp',
      scheduled: 'Đã lên lịch',
      running: 'Đang chạy',
      off_hours: 'Đang chạy · ngoài khung giờ',
      ended: 'Hết hạn · bấm Kết thúc để chạy chương trình khác',
      paused: 'Tạm dừng',
      archived: 'Đã kết thúc',
      switch_off: 'Tạm ngưng: chưa mở công tắc',
    })
  })

  it('tells an expired campaign from an archived one', () => {
    expect(SHOWN_LABELS.ended).not.toBe(SHOWN_LABELS.archived)
    expect(SHOWN_LABELS.archived).toBe('Đã kết thúc')
    expect(SHOWN_LABELS.ended).toContain('Kết thúc')
    expect(CAMPAIGN_ERRORS.campaign_conflict).toContain('hết hạn')
  })

  it('has an English line for every label, sentence and error', () => {
    const texts = [
      ...Object.values(SHOWN_LABELS),
      ...Object.values(CAMPAIGN_ERRORS),
      ...Object.values(LOG_ACTIONS),
      ...actionsFor('draft', true).flatMap((action) => action.confirm ?? []),
      ...actionsFor('paused', true).flatMap((action) => action.confirm ?? []),
    ]
    for (const text of texts) expect(translate('en', text), text).not.toBe(text)
  })
})

describe('stock and vouchers', () => {
  it('says how many are left, how many too many, or that there is no limit', () => {
    const vi = (text: string) => text
    expect(stockText(34, vi)).toBe('còn 34')
    expect(stockText(-2, vi)).toBe('vượt 2')
    expect(stockText(null, vi)).toBe('không giới hạn')
    expect(stockText(undefined, vi)).toBe('không giới hạn')
  })

  it('lists the vouchers the campaign prints, the fallback included, once each', () => {
    expect(printedVouchers(seed)).toEqual([15])
    expect(printedVouchers({ ...seed, fallback_percent: 10 })).toEqual([15, 10])
    expect(
      printedVouchers({ ...seed, tiers: seed.tiers.slice(1), fallback_percent: null }),
    ).toEqual([])
  })
})

describe('emptyDraft', () => {
  it('starts today, every day, all day, with one tier and room for more', () => {
    const draft = emptyDraft('2026-12-09')
    expect(draft).toMatchObject({
      name: '',
      starts_on: '2026-12-09',
      ends_on: null,
      weekdays: [],
      hours: null,
    })
    expect(draft.tiers).toHaveLength(1)
    expect(MAX_TIERS).toBe(6)
  })
})

describe('logDetail', () => {
  const vi = (text: string) => text
  it('says what changed without guessing at unknown data', () => {
    expect(
      logDetail({ at: 'x', action: 'saved', data: { name: { before: 'A', after: 'B' } } }, vi),
    ).toBe('Tên')
    expect(
      logDetail({ at: 'x', action: 'started', data: { from: 'draft', to: 'active' } }, vi),
    ).toBe('')
    expect(
      logDetail(
        { at: 'x', action: 'stock_set', data: { b28f719e0f: { before: null, after: 34 } } },
        vi,
        { b28f719e0f: 'Móc khóa TrendAI' },
      ),
    ).toBe('Móc khóa TrendAI: không giới hạn → còn 34')
    expect(logDetail({ at: 'x', action: 'created', data: { copied_from: 'abc' } }, vi)).toBe(
      'Sao chép từ một chương trình khác',
    )
    expect(logDetail({ at: 'x', action: 'saved', data: null }, vi)).toBe('')
  })
})

describe('the editor draft', () => {
  it('shows the highest tier first and sends back the same campaign', () => {
    const draft = toDraft(seed)
    expect(draft.tiers.map((tier) => tier.min)).toEqual(['200000', '100000', '0'])
    expect(draft.ends_on).toBe('')
    const sent = fromDraft(draft)
    expect(sent).toEqual({
      ...seed,
      tiers: [...seed.tiers].sort((a, b) => b.min_vnd - a.min_vnd),
    })
  })

  it('reads typed amounts, empty hours and an empty fallback', () => {
    const draft = toDraft(seed)
    draft.tiers[0].min = '250.000'
    draft.fallback = ' '
    draft.from = '07:00'
    draft.until = '11:00'
    draft.ends_on = '2026-12-31'
    const sent = fromDraft(draft)
    expect(sent.tiers[0].min_vnd).toBe(250_000)
    expect(sent.fallback_percent).toBeNull()
    expect(sent.hours).toEqual({ from: '07:00', until: '11:00' })
    expect(sent.ends_on).toBe('2026-12-31')
  })

  it('sends a typo as a value the server refuses, never as "none"', () => {
    const draft = toDraft(seed)
    draft.fallback = 'x'
    draft.tiers[0].min = ''
    draft.tiers[2].percent = '-5'
    const sent = fromDraft(draft)
    expect(sent.fallback_percent).toBe(-1)
    expect(sent.tiers[0].min_vnd).toBe(-1)
    expect(sent.tiers[2].reward).toEqual({ type: 'voucher', percent: -1 })
    const typed = (text: string) => ({ p: { text, unlimited: false } })
    expect(stockChanges(typed('abc'), {}, ['p'])).toEqual({ p: -1 })
    expect(stockChanges(typed('-3'), {}, ['p'])).toEqual({ p: -1 })
  })

  it('sends only the stock a manager changed, for gift items the campaign has', () => {
    const products = ['b28f719e0f', '2f43d72362']
    const saved = { b28f719e0f: 30 }
    const count = (text: string) => ({ text, unlimited: false })
    expect(stockChanges({}, saved, products)).toEqual({})
    expect(stockChanges({ b28f719e0f: count('30') }, saved, products)).toEqual({})
    expect(
      stockChanges(
        { b28f719e0f: count('12'), '2f43d72362': count('5'), other: count('1') },
        saved,
        products,
      ),
    ).toEqual({ b28f719e0f: 12, '2f43d72362': 5 })
  })

  it('sends "no limit" only from the Không giới hạn box, never from an empty field', () => {
    const saved = { p: 30 }
    expect(stockChanges({ p: { text: '', unlimited: true } }, saved, ['p'])).toEqual({ p: null })
    expect(stockChanges({ p: { text: '30', unlimited: true } }, saved, ['p'])).toEqual({
      p: null,
    })
    // A cleared field (Enter pressed on it) cannot clear the stock: the server refuses -1.
    expect(stockChanges({ p: { text: '', unlimited: false } }, saved, ['p'])).toEqual({ p: -1 })
    expect(stockChanges({ p: { text: ' ', unlimited: false } }, saved, ['p'])).toEqual({ p: -1 })
    expect(stockChanges({ p: { text: '34', unlimited: false } }, saved, ['p'])).toEqual({ p: 34 })
    expect(stockChanges({ p: { text: '', unlimited: true } }, { p: null }, ['p'])).toEqual({})
    expect(stockChanges({ p: { text: '', unlimited: true } }, {}, ['p'])).toEqual({})
  })
})

describe('number fields', () => {
  it('reads a count (percent, stock) only as plain digits', () => {
    expect(parseCount('15')).toBe(15)
    expect(parseCount(' 34 ')).toBe(34)
    for (const text of ['7.5', '2,5', '0,5', '1.5', '200.00', '1 000', '', 'x', '-3', '1e3'])
      expect(parseCount(text), text).toBe(-1)
  })

  it('reads an amount with thousands separators, and refuses decimals', () => {
    expect(parseAmount('200.000')).toBe(200_000)
    expect(parseAmount('200,000')).toBe(200_000)
    expect(parseAmount('200000')).toBe(200_000)
    expect(parseAmount('1 000 000')).toBe(1_000_000)
    expect(parseAmount('0')).toBe(0)
    for (const text of ['7.5', '2,5', '0,5', '1.5', '200.00', '20.0000', '', 'x', '-3'])
      expect(parseAmount(text), text).toBe(-1)
  })

  it('sends a decimal percent or fallback as a value the server refuses', () => {
    const draft = toDraft(seed)
    draft.fallback = '7.5'
    draft.tiers[2].percent = '2,5'
    draft.tiers[1].min = '1.5'
    const sent = fromDraft(draft)
    expect(sent.fallback_percent).toBe(-1)
    expect(sent.tiers[2].reward).toEqual({ type: 'voucher', percent: -1 })
    expect(sent.tiers[1].min_vnd).toBe(-1)
  })
})

describe('action words', () => {
  it('reads a button as a verb and a state as a state in English', () => {
    const en = (text: string) => translate('en', text)
    expect(actionLabel('pause', 'en', en)).toBe('Pause')
    expect(en(SHOWN_LABELS.paused)).toBe('Paused')
    expect(actionLabel('pause', 'vi', (text) => text)).toBe('Tạm dừng')
    for (const key of Object.keys(ACTION_LABELS) as (keyof typeof ACTION_LABELS)[])
      expect(actionLabel(key, 'en', en), key).not.toBe(ACTION_LABELS[key])
  })

  it('says gifts follow the campaign’s dates and hours, not simply the next order', () => {
    for (const key of ['start', 'resume'] as const) {
      expect(CONFIRMS[key]).toContain('trong ngày và khung giờ của chương trình')
      expect(CONFIRMS[key]).not.toContain('đơn tiếp theo')
    }
  })
})

describe('types', () => {
  it('counts gifts given on the list only', () => {
    const listed: ListedCampaign['given'] = 0
    const listing: CampaignListing['campaigns'][number]['given'] = listed
    // @ts-expect-error a created, saved or changed campaign comes back without a gift count
    const saved: Campaign['given'] = listing
    expect(saved).toBe(0)
  })
})
