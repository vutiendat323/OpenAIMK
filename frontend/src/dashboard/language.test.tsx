import type { ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { KioskTimingSettings } from '../components/KioskTimingSettings'
import type { KioskTimingInfo } from '../kioskTiming'
import { PreferencesProvider } from '../preferences'
import { usePreferences } from '../usePreferences'
import { DashboardShell } from './DashboardShell'
import { CampaignForm } from './CampaignForm'
import { CampaignLog, CampaignReportTable } from './CampaignHistory'
import { LOG_ACTIONS, SHOWN_LABELS } from './campaigns'
import type { ListedCampaign, LogEntry, ShownState } from './campaigns'
import { paymentStates, printStates } from './data'
import type { DashboardOrder, Overview, Totals } from './data'
import { DashboardLanguage } from './language'
import { OrderDetail } from './OrderDetail'
import { OrdersTable } from './OrdersView'
import { OverviewReport } from './OverviewView'
import { RangePicker } from './RangePicker'
import { ActionConfirmText, CampaignList } from './RewardView'
import { SiteHeader } from './SiteHeader'
import { StaffGate } from './StaffGate'

const KIOSK = 'trendcoffee.language'
const OWN = 'trendcoffee.dashboard.language'

function storage(entries: Record<string, string>) {
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => entries[key] ?? null,
    setItem: (key: string, value: string) => {
      entries[key] = value
    },
  })
  return entries
}

const page = (node: ReactNode) =>
  renderToString(
    <PreferencesProvider>
      <DashboardLanguage>{node}</DashboardLanguage>
    </PreferencesProvider>,
  )

/** What a person reads or hears: the text and the names of controls. */
const words = (html: string) =>
  [
    html.replace(/<[^>]*>/g, ' '),
    ...[...html.matchAll(/(?:aria-label|placeholder|title)="([^"]*)"/g)].map((found) => found[1]),
  ].join(' ')

// Money keeps its "đ" and Vietnamese keeps its own name in both languages.
const vietnamese = (html: string) =>
  words(html)
    .replace(/(\d)đ/g, '$1')
    // The unit beside an amount field.
    .replace(/(^|\s)đ(?=\s|$)/g, '$1')
    .replaceAll('Tiếng Việt', '')
    .match(/\S*[àáâãèéêìíòóôõùúýăđĩũơưÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝĂĐĨŨƠƯẠ-ỹ]\S*/g)

const totals: Totals = {
  orders: 1,
  revenue_vnd: 90000,
  methods: {
    cash: { orders: 0, revenue_vnd: 0 },
    bank: { orders: 1, revenue_vnd: 90000 },
    card: { orders: 0, revenue_vnd: 0 },
    xu: { orders: 0, revenue_vnd: 0 },
  },
}
const overview: Overview = {
  from: '2026-12-04',
  to: '2026-12-04',
  group: 'day',
  totals,
  unpaid_orders: 1,
  rows: [{ key: '2026-12-04', ...totals }],
  generated_at: '2026-12-04T03:00:00+00:00',
}
const order: DashboardOrder = {
  id: 'o1',
  created_at: '2026-12-04T02:15:00+00:00',
  vibrating_card: 7,
  lines: [{ name: 'Latte', quantity: 2, options: {}, note: '', subtotal_vnd: 90000 }],
  total_vnd: 90000,
  charged_vnd: 90000,
  method: 'bank',
  paid: true,
  payment_state: 'paid',
  fulfillment: 'takeaway',
  table_label: null,
  print_state: 'completed',
  voucher_discount_vnd: 5000,
  points_used: 10,
  member: 'A',
  shop_slug: 'abc123',
}
const timing = {
  presence_distance_m: 1.5,
  presence_stay_m: 2,
  enter_seconds: 1,
  leave_seconds: 3,
  idle_seconds: 60,
  session_limit_seconds: 600,
  warning_seconds: 30,
}
const info: KioskTimingInfo = {
  values: timing,
  defaults: timing,
  limits: Object.fromEntries(
    Object.keys(timing).map((key) => [key, { min: 0, max: 3600 }]),
  ) as KioskTimingInfo['limits'],
}

// ASCII names: a campaign's name is the shop's own text, not the dashboard's.
const campaign: ListedCampaign = {
  id: 'c1',
  state: 'active',
  shown: 'running',
  data: {
    name: 'Gift week',
    starts_on: '2026-12-09',
    ends_on: null,
    weekdays: [1, 7],
    hours: { from: '07:00', until: '11:00' },
    fallback_percent: 10,
    tiers: [
      { id: 'aaaaaaaa', min_vnd: 0, reward: { type: 'voucher', percent: 15 } },
      {
        id: 'bbbbbbbb',
        min_vnd: 200_000,
        reward: { type: 'item', product: 'p1', name: 'Ly TrendAI' },
      },
    ],
  },
  stock: { p1: -2 },
  created_at: '2026-12-09T01:00:00+00:00',
  updated_at: '2026-12-09T01:00:00+00:00',
  given: 3,
}
const logEntries: LogEntry[] = [
  ...Object.keys(LOG_ACTIONS).map((action) => ({ at: campaign.created_at, action, data: {} })),
  { at: campaign.created_at, action: 'created', data: { copied_from: 'c0' } },
  { at: campaign.created_at, action: 'saved', data: { name: {}, tiers: {}, hours: {} } },
  { at: campaign.created_at, action: 'stock_set', data: { p1: { before: null, after: 4 } } },
]
const campaignScreens = [
  ...(['draft', 'active', 'paused', 'archived'] as const).map((state) => (
    <CampaignList
      key={state}
      listing={{
        enabled: false,
        campaigns: [
          { ...campaign, state },
          { ...campaign, stock: {} },
        ],
      }}
    />
  )),
  ...(Object.keys(SHOWN_LABELS) as ShownState[]).map((shown) => (
    <CampaignList key={shown} listing={{ enabled: true, campaigns: [{ ...campaign, shown }] }} />
  )),
  <CampaignList key="none" listing={{ enabled: true, campaigns: [] }} />,
  ...(['start', 'resume', 'pause', 'end', 'copy', 'delete'] as const).map((action) => (
    <ActionConfirmText key={action} action={action} data={campaign.data} />
  )),
  <CampaignReportTable
    key="report"
    report={{
      rewards: ['Ly TrendAI', 'Voucher 15%'],
      days: [{ date: '2026-12-09', counts: { 'Ly TrendAI': 1, 'Voucher 15%': 2 } }],
      totals: { 'Ly TrendAI': 1, 'Voucher 15%': 2 },
      given: 3,
    }}
  />,
  <CampaignReportTable key="empty" report={{ rewards: [], days: [], totals: {}, given: 0 }} />,
  <CampaignLog key="log" entries={logEntries} names={{ p1: 'Ly TrendAI' }} />,
  <CampaignLog key="nolog" entries={[]} names={{}} />,
  ...[
    campaign,
    { ...campaign, state: 'archived' as const },
    { ...campaign, data: { ...campaign.data, fallback_percent: null } },
    null,
  ].map((each, index) => (
    <CampaignForm
      key={`form${index}`}
      code="x"
      campaign={each}
      onSaved={() => {}}
      onForbidden={() => {}}
    />
  )),
]

const shell = (
  <DashboardShell tab="orders" onTab={() => {}} onLock={() => {}}>
    <SiteHeader title="Đơn hàng" />
  </DashboardShell>
)
const gate = <StaffGate onUnlock={() => {}} />

afterEach(() => vi.unstubAllGlobals())

describe('the dashboard in English', () => {
  it('leaves no Vietnamese on any screen', () => {
    storage({ [OWN]: 'en' })
    const empty = { ...overview, totals: { ...totals, orders: 0, revenue_vnd: 0 }, rows: [] }
    const screens = [
      gate,
      shell,
      <OverviewReport key="0" data={overview} />,
      <OverviewReport key="1" data={empty} />,
      <OrdersTable key="2" page={{ orders: [order], total: 1, page: 1, pages: 1 }} />,
      <OrdersTable key="3" page={{ orders: [], total: 0, page: 1, pages: 1 }} />,
      <RangePicker key="4" choice={{ preset: 'custom', custom: overview }} onChange={() => {}} />,
      <KioskTimingSettings key="5" initialInfo={info} staffCode="x" />,
      ...campaignScreens,
      ...Object.keys(paymentStates).map((payment_state) => (
        <OrderDetail key={payment_state} order={{ ...order, paid: false, payment_state }} />
      )),
      ...Object.keys(printStates).map((print_state) => (
        <OrderDetail key={print_state} order={{ ...order, print_state, fulfillment: 'at_table' }} />
      )),
    ]
    expect(screens.flatMap((screen) => vietnamese(page(screen)) ?? [])).toEqual([])
  })

  it('reads the pause button as a verb and the paused state as a state', () => {
    storage({ [OWN]: 'en' })
    const html = page(
      <CampaignList
        listing={{
          enabled: true,
          campaigns: [campaign, { ...campaign, id: 'c2', state: 'paused', shown: 'paused' }],
        }}
      />,
    )
    expect(html).toMatch(/data-action="pause"[^>]*>Pause</)
    expect(html).toMatch(/data-slot="badge"[^>]*>Paused</)
    expect(html).not.toMatch(/data-action="pause"[^>]*>Paused</)
  })

  it('uses words for staff, not the guest cart and checkout', () => {
    storage({ [OWN]: 'en' })
    const read = words(page(shell) + page(<OrderDetail order={order} />))
    expect(read).toContain('Orders')
    expect(read).toContain('Payment')
    expect(read).not.toContain('My cart')
    expect(read).not.toContain('Checkout')
  })
})

describe('counting in English', () => {
  it('says one order, not one orders', () => {
    storage({ [OWN]: 'en' })
    const read = words(
      page(<OverviewReport data={overview} />) +
        page(<OrdersTable page={{ orders: [order], total: 1, page: 1, pages: 1 }} />),
    )
    expect(read).toContain('1 order')
    expect(read).not.toMatch(/\b1 (unpaid )?orders\b/)
  })
})

describe('the language choice', () => {
  it("follows the kiosk's language until the staff choose one here", () => {
    storage({ [KIOSK]: 'en' })
    expect(page(gate)).not.toContain('Mã nhân viên')
    storage({ [KIOSK]: 'en', [OWN]: 'vi' })
    expect(page(gate)).toContain('Mã nhân viên')
  })

  it('is kept for the dashboard alone: the guest screen does not change', () => {
    const entries = storage({})
    const seen = vi.fn()
    function Probe() {
      seen(usePreferences().setLanguage)
      return null
    }
    page(<Probe />)
    seen.mock.calls[0][0]('en')
    expect(entries).toEqual({ [OWN]: 'en' })
  })

  it('is offered on the staff code screen and in the menu, showing the chosen one', () => {
    storage({ [OWN]: 'en' })
    for (const screen of [gate, shell]) {
      const html = page(screen)
      expect(html).toContain('Tiếng Việt')
      expect(html).toMatch(/<button[^>]*data-state="on"[^>]*>English</)
    }
  })
})
