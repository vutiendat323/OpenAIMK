import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { money } from '../api'
import { KioskTimingSettings } from '../components/KioskTimingSettings'
import type { KioskTimingInfo } from '../kioskTiming'
import type { CampaignListing, ListedCampaign } from './campaigns'
import { SWITCH_OFF } from './campaigns'
import { CampaignForm } from './CampaignForm'
import { CampaignLog, CampaignReportTable } from './CampaignHistory'
import { DashboardApp } from './DashboardApp'
import { DashboardShell } from './DashboardShell'
import { OrderDetail } from './OrderDetail'
import { OrdersTable } from './OrdersView'
import { OverviewReport } from './OverviewView'
import { RangePicker } from './RangePicker'
import { RevenueChart } from './RevenueChart'
import { ActionConfirmText, CampaignList } from './RewardView'
import { SiteHeader } from './SiteHeader'
import type { DashboardOrder, Overview, Totals } from './data'

vi.mock('../usePreferences', () => ({
  usePreferences: () => ({ language: 'vi', t: (text: string) => text }),
}))

const totals = (orders: number, revenue_vnd: number): Totals => ({
  orders,
  revenue_vnd,
  methods: {
    cash: { orders: 0, revenue_vnd: 0 },
    bank: { orders, revenue_vnd },
    card: { orders: 0, revenue_vnd: 0 },
    xu: { orders: 0, revenue_vnd: 0 },
  },
})

const twoDays: Overview = {
  from: '2026-12-03',
  to: '2026-12-04',
  group: 'day',
  totals: totals(2, 85000),
  unpaid_orders: 1,
  rows: [
    { key: '2026-12-03', ...totals(1, 40000) },
    { key: '2026-12-04', ...totals(1, 45000) },
  ],
  generated_at: '2026-12-04T03:00:00+00:00',
}

const order = (extra: Partial<DashboardOrder>): DashboardOrder => ({
  id: 'o1',
  created_at: '2026-12-04T02:15:00+00:00',
  vibrating_card: 7,
  lines: [{ name: 'Trà Đào Nhãn', quantity: 2, options: {}, note: '', subtotal_vnd: 90000 }],
  total_vnd: 90000,
  charged_vnd: 90000,
  method: 'bank',
  paid: true,
  payment_state: 'paid',
  fulfillment: 'takeaway',
  table_label: null,
  print_state: 'completed',
  voucher_discount_vnd: null,
  points_used: 0,
  member: null,
  shop_slug: null,
  ...extra,
})

const info: KioskTimingInfo = {
  values: {
    presence_distance_m: 1.5,
    presence_stay_m: 2,
    enter_seconds: 1,
    leave_seconds: 3,
    idle_seconds: 60,
    session_limit_seconds: 600,
    warning_seconds: 30,
  },
  defaults: {
    presence_distance_m: 1.5,
    presence_stay_m: 2,
    enter_seconds: 1,
    leave_seconds: 3,
    idle_seconds: 60,
    session_limit_seconds: 600,
    warning_seconds: 30,
  },
  limits: {
    presence_distance_m: { min: 0, max: 10 },
    presence_stay_m: { min: 0, max: 10 },
    enter_seconds: { min: 0, max: 30 },
    leave_seconds: { min: 0, max: 30 },
    idle_seconds: { min: 1, max: 600 },
    session_limit_seconds: { min: 60, max: 3600 },
    warning_seconds: { min: 0, max: 300 },
  },
}

describe('DashboardApp', () => {
  it('shows nothing but the staff code before it is accepted', () => {
    const html = renderToString(<DashboardApp />)
    expect(html).toContain('Mã nhân viên')
    expect(html).not.toContain('Tổng quan')
    expect(html).not.toContain('Doanh thu')
    expect(html).not.toContain('type="password"')
    expect(html).not.toContain('href="/"')
  })
})

describe('DashboardShell', () => {
  const html = renderToString(
    <DashboardShell tab="orders" onTab={() => {}} onLock={() => {}}>
      <SiteHeader title="Đơn hàng" />
    </DashboardShell>,
  )

  it('lists the four sections, marks the open one and offers the lock', () => {
    for (const text of ['Trend Coffee', 'Tổng quan', 'Đơn hàng', 'Reward / Marketing', 'Kiosk'])
      expect(html).toContain(text)
    for (const text of ['Khóa']) expect(html).toContain(text)
    expect(html.match(/aria-current="page"/g)).toHaveLength(1)
    expect(html).not.toContain('href="/"')
  })
})

describe('OverviewReport', () => {
  const html = renderToString(<OverviewReport data={twoDays} />)

  it('shows the totals by method, with no cup count', () => {
    for (const label of ['Doanh thu', 'Tổng đơn hàng', 'Tiền mặt', 'Chuyển khoản'])
      expect(html).toContain(label)
    for (const label of ['Thẻ tín dụng', 'Xu', 'Kiosk chỉ nhận VietQR và Xu'])
      expect(html).toContain(label)
    expect(html).toContain(money(85000))
    expect(html).not.toContain('Số ly')
  })

  it('draws an area, one touch target a day, and a table with a total row', () => {
    expect(html.match(/<rect/g)).toHaveLength(2)
    expect(html).toContain('class="dash-area"')
    expect(html).toContain('04/12')
    expect(html).toMatch(/<tfoot[^>]*>.*Tổng/)
  })

  it('lists only the hours that sold, while the chart keeps all of them', () => {
    const rows = Array.from({ length: 24 }, (_, hour) => ({
      key: String(hour).padStart(2, '0'),
      ...totals(hour === 9 ? 1 : 0, hour === 9 ? 40000 : 0),
    }))
    const day = renderToString(
      <OverviewReport data={{ ...twoDays, group: 'hour', totals: totals(1, 40000), rows }} />,
    )
    expect(day.match(/data-key="/g)).toHaveLength(1)
    expect(day).toContain('data-key="09"')
    expect(day.match(/<rect/g)).toHaveLength(24)
  })

  it('says so when nothing was sold', () => {
    const empty = { ...twoDays, totals: totals(0, 0), unpaid_orders: 0, rows: [] }
    expect(renderToString(<OverviewReport data={empty} />)).toContain(
      'Chưa có đơn đã trả trong khoảng này.',
    )
  })
})

describe('RevenueChart', () => {
  it('keeps a year of days apart instead of squeezing them', () => {
    const bars = Array.from({ length: 366 }, (_, day) => ({
      key: String(day),
      label: '01/01',
      value: 1000,
      orders: 1,
    }))
    expect(renderToString(<RevenueChart bars={bars} />)).toContain('width="2196"')
  })
})

describe('RangePicker', () => {
  it('offers the four ranges', () => {
    const choice = { preset: 'today' as const, custom: { from: '', to: '' } }
    const picker = renderToString(<RangePicker choice={choice} onChange={() => {}} />)
    for (const label of ['Hôm nay', '7 ngày', 'Tháng này', 'Chọn ngày'])
      expect(picker).toContain(label)
  })
})

describe('OrdersTable', () => {
  it('lists paid and unpaid orders with a pager', () => {
    const unpaid = order({ id: 'o2', paid: false, payment_state: 'expired', charged_vnd: null })
    const html = renderToString(
      <OrdersTable page={{ orders: [order({}), unpaid], total: 2, page: 1, pages: 1 }} />,
    )
    for (const text of ['>7<', 'Trà Đào Nhãn', 'Đã trả', 'Hết hạn', 'Trang trước', 'Trang sau'])
      expect(html).toContain(text)
    expect(html).toContain('04/12 09:15')
  })

  it('has six columns, a status badge and a print alert', () => {
    const failed = order({ print_state: 'failed' })
    const html = renderToString(
      <OrdersTable page={{ orders: [failed], total: 1, page: 1, pages: 1 }} />,
    )
    expect(html.match(/<th[ >]/g)).toHaveLength(6)
    for (const text of ['Giờ', 'Thẻ', 'Món', 'Thực thu', 'Hình thức', 'Trạng thái'])
      expect(html).toContain(text)
    expect(html).toContain('Đã trả')
    expect(html).toContain('Lỗi in')
    expect(html).toContain('line-clamp-2')
  })

  it('says so when no order matches', () => {
    const html = renderToString(<OrdersTable page={{ orders: [], total: 0, page: 1, pages: 1 }} />)
    expect(html).toContain('Không có đơn nào.')
  })
})

describe('OrderDetail', () => {
  it('keeps everything else about an order', () => {
    const html = renderToString(
      <OrderDetail
        order={order({
          lines: [
            {
              name: 'Ép Cam',
              quantity: 1,
              options: { size: 'Lớn' },
              note: 'ít đá',
              subtotal_vnd: 45000,
            },
          ],
          voucher_discount_vnd: 5000,
          points_used: 10,
          member: 'Khách A',
          shop_slug: 'abc123',
          fulfillment: 'at_table',
          table_label: 'B2',
        })}
      />,
    )
    for (const text of ['Lớn', 'ít đá', money(5000), 'Khách A', 'abc123', 'Tại bàn', 'B2', 'Đã in'])
      expect(html).toContain(text)
  })

  it('names every invoice print state the kiosk stores', () => {
    const states = ['waiting', 'checking', 'submitting', 'held', 'releasing', 'submitted']
    states.push('processing', 'completed', 'failed', 'unknown', 'abandoned')
    for (const print_state of states)
      expect(renderToString(<OrderDetail order={order({ print_state })} />)).not.toContain(
        `>${print_state}<`,
      )
  })
})

describe('KioskTimingSettings', () => {
  it('keeps its staff code field in the Settings popup', () => {
    expect(renderToString(<KioskTimingSettings initialInfo={info} />)).toContain(
      'id="kiosk-timing-staff"',
    )
  })

  it('has no code field when the dashboard gives the code', () => {
    const html = renderToString(<KioskTimingSettings initialInfo={info} staffCode="x" />)
    expect(html).not.toContain('id="kiosk-timing-staff"')
    expect(html).toContain('Khoảng cách')
  })
})

const running: ListedCampaign = {
  id: 'c1',
  state: 'active',
  shown: 'running',
  data: {
    name: 'ORDER TREND AI – 100% TRÚNG QUÀ',
    starts_on: '2026-12-09',
    ends_on: '2026-12-31',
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
  },
  stock: { b28f719e0f: 34 },
  created_at: '2026-12-09T01:00:00+00:00',
  updated_at: '2026-12-09T01:00:00+00:00',
  given: 12,
}
const draft: ListedCampaign = { ...running, id: 'c2', state: 'draft', shown: 'draft', given: 0 }

describe('CampaignList', () => {
  const listing: CampaignListing = { enabled: true, campaigns: [running, draft] }
  const html = renderToString(<CampaignList listing={listing} />)

  it('shows a running campaign’s name, state, tiers, stock and gifts given', () => {
    expect(html).toContain('ORDER TREND AI – 100% TRÚNG QUÀ')
    expect(html).toContain('Đang chạy')
    // HTML writes "<" as "&lt;".
    expect(html).toContain(
      '≥200.000đ Ly TrendAI · ≥100.000đ Móc khóa TrendAI · &lt;100.000đ Voucher 15%',
    )
    expect(html).toContain('còn 34')
    expect(html).toContain('không giới hạn')
    expect(html).toMatch(/data-given="c1"[^>]*>12</)
    expect(html).toContain('09/12/2026 – 31/12/2026')
  })

  it('offers each campaign its own buttons, Chạy enabled while the switch is on', () => {
    for (const key of ['pause', 'end', 'start', 'delete'])
      expect(html).toContain(`data-action="${key}"`)
    expect(html).not.toMatch(/data-action="start"[^>]*disabled=""/)
    expect(html).not.toContain(SWITCH_OFF)
  })

  it('says the switch is off and disables Chạy', () => {
    const off = renderToString(
      <CampaignList
        listing={{ enabled: false, campaigns: [{ ...running, shown: 'switch_off' }, draft] }}
      />,
    )
    expect(off).toContain(SWITCH_OFF)
    expect(off).toContain('Tạm ngưng: chưa mở công tắc')
    expect(off).toMatch(/data-action="start"[^>]*disabled=""/)
    expect(off).not.toMatch(/data-action="pause"[^>]*disabled=""/)
  })

  it('says so when there is no campaign', () => {
    expect(renderToString(<CampaignList listing={{ enabled: true, campaigns: [] }} />)).toContain(
      'Chưa có chương trình nào.',
    )
  })
})

describe('ActionConfirmText', () => {
  it('lists the two go-live gates before Chạy, with the vouchers the shop must create', () => {
    const html = renderToString(<ActionConfirmText action="start" data={running.data} />)
    expect(html).toContain('Chưa có đơn quà nào đã trả được thử trên POS thật.')
    for (const words of [
      'Quán phải tạo sẵn',
      'giảm theo phần trăm',
      'không giới hạn số tiền giảm',
      'mọi món nước',
      'cả hai hình thức thanh toán',
      'lượt dùng',
      'ngày hiệu lực',
      'Voucher 15%',
    ])
      expect(html).toContain(words)
  })

  it('asks again before ending, without the gates', () => {
    const html = renderToString(<ActionConfirmText action="end" data={running.data} />)
    expect(html).toContain('Kết thúc')
    expect(html).not.toContain('POS thật')
  })
})

describe('CampaignReportTable', () => {
  it('counts gifts by day and reward, with a total row', () => {
    const html = renderToString(
      <CampaignReportTable
        report={{
          rewards: ['Ly TrendAI', 'Voucher 15%'],
          days: [
            { date: '2026-12-08', counts: { 'Ly TrendAI': 2 } },
            { date: '2026-12-09', counts: { 'Ly TrendAI': 1, 'Voucher 15%': 3 } },
          ],
          totals: { 'Ly TrendAI': 3, 'Voucher 15%': 3 },
          given: 6,
        }}
      />,
    )
    for (const text of ['Ly TrendAI', 'Voucher 15%', '08/12', '09/12']) expect(html).toContain(text)
    expect(html).toMatch(/<tfoot[^>]*>.*Tổng.*>3<.*>3<.*>6</)
  })

  it('says so when no gift was given', () => {
    const html = renderToString(
      <CampaignReportTable report={{ rewards: [], days: [], totals: {}, given: 0 }} />,
    )
    expect(html).toContain('Chưa tặng quà nào trong khoảng này.')
  })
})

describe('CampaignLog', () => {
  it('lists the newest change first, with what changed', () => {
    const html = renderToString(
      <CampaignLog
        entries={[
          { at: '2026-12-09T01:00:00+00:00', action: 'seeded', data: {} },
          {
            at: '2026-12-09T02:00:00+00:00',
            action: 'stock_set',
            data: { b28f719e0f: { before: null, after: 34 } },
          },
        ]}
        names={{ b28f719e0f: 'Móc khóa TrendAI' }}
      />,
    )
    expect(html.indexOf('Đặt số lượng')).toBeLessThan(html.indexOf('Tạo sẵn'))
    expect(html).toContain('Móc khóa TrendAI: không giới hạn → còn 34')
    expect(html).toContain('09/12 09:00')
  })
})

describe('CampaignForm', () => {
  const form = (campaign: ListedCampaign | null) =>
    renderToString(
      <CampaignForm code="x" campaign={campaign} onSaved={() => {}} onForbidden={() => {}} />,
    )

  it('shows every setting of a running campaign, its stock and when a save applies', () => {
    const html = form(running)
    for (const text of [
      'Tên chương trình',
      'Ngày bắt đầu',
      'Thứ trong tuần',
      'Khung giờ',
      'Mức quà',
      'Thêm mức',
      'Voucher dự phòng (%)',
      'Số lượng quà',
      'còn 34',
      'Thay đổi áp dụng từ đơn tiếp theo.',
    ])
      expect(html).toContain(text)
    expect(html.match(/class="dash-campaign-tier"/g)).toHaveLength(3)
    // The keychain has a count; the cup has none: only its Không giới hạn box says so.
    expect(html).toContain('Không giới hạn')
    expect(html.match(/type="checkbox"/g)).toHaveLength(2)
    expect(
      html.match(/type="checkbox"[^>]*checked=""|checked=""[^>]*type="checkbox"/g),
    ).toHaveLength(1)
    expect(html).toContain('value="200000"')
  })

  it('says an unavailable item means no gift when there is no fallback voucher', () => {
    const html = form({ ...running, data: { ...running.data, fallback_percent: null } })
    expect(html).toContain('đơn đó không có quà')
  })

  it('is read-only once a campaign has ended, and starts a new one as a draft', () => {
    const ended = form({ ...running, state: 'archived', shown: 'archived' })
    expect(ended).toMatch(/<fieldset[^>]*disabled=""/)
    expect(ended).toContain('bấm Sao chép để chạy lại')
    expect(ended).not.toContain('type="submit"')
    const fresh = form(null)
    expect(fresh).toContain('Tạo bản nháp')
    expect(fresh.match(/class="dash-campaign-tier"/g)).toHaveLength(1)
  })
})
