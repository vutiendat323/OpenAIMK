import { describe, expect, it } from 'vitest'
import {
  barHeights,
  chosenRange,
  IDLE_LOCK_MS,
  idleExpired,
  latestOnly,
  orderStatus,
  printAlert,
  presetRange,
  shopTime,
  rangeComplete,
  soldRows,
} from './data'
import type { DashboardOrder } from './data'
import { translate } from '../translations'

describe('presetRange', () => {
  const now = new Date('2026-12-03T17:30:00Z') // 04/12 00:30 in Vietnam

  it('follows the Vietnam day, not the computer’s', () => {
    expect(presetRange('today', now)).toEqual({ from: '2026-12-04', to: '2026-12-04' })
    expect(presetRange('week', now)).toEqual({ from: '2026-11-28', to: '2026-12-04' })
    expect(presetRange('month', now)).toEqual({ from: '2026-12-01', to: '2026-12-04' })
  })
})

describe('barHeights', () => {
  it('scales to the tallest bar and keeps empty ones empty', () => {
    expect(barHeights([0, 50, 100], 120)).toEqual([0, 60, 120])
    expect(barHeights([0, 0], 120)).toEqual([0, 0])
  })

  it('keeps a very small sale visible', () => {
    expect(barHeights([1, 1_000_000], 120)).toEqual([1, 120])
  })
})

describe('idleExpired', () => {
  it('locks after five minutes, also when the tab slept through them', () => {
    expect(idleExpired(1000, 1000 + IDLE_LOCK_MS - 1)).toBe(false)
    expect(idleExpired(1000, 1000 + IDLE_LOCK_MS)).toBe(true)
    expect(IDLE_LOCK_MS).toBe(300_000)
  })
})

describe('latestOnly', () => {
  it('drops an older answer that arrives after a newer request', async () => {
    const latest = latestOnly()
    let finishFirst!: (value: string) => void
    const first = latest(new Promise<string>((resolve) => (finishFirst = resolve)))
    const second = latest(Promise.resolve('new'))
    finishFirst('old')
    expect(await second).toBe('new')
    expect(await first).toBeUndefined()
  })

  it('drops an older failure too, and reports the newest one', async () => {
    const latest = latestOnly()
    let failFirst!: (error: Error) => void
    const first = latest(new Promise<string>((_, reject) => (failFirst = reject)))
    const second = latest(Promise.reject(new Error('newest')))
    failFirst(new Error('old'))
    await expect(second).rejects.toThrow('newest')
    expect(await first).toBeUndefined()
  })
})

describe('chosenRange', () => {
  const now = new Date('2026-12-04T03:00:00Z')
  const custom = { from: '2026-11-01', to: '2026-11-30' }

  it('takes the typed dates only for a custom range', () => {
    expect(chosenRange({ preset: 'custom', custom }, now)).toEqual(custom)
    expect(chosenRange({ preset: 'today', custom }, now).from).toBe('2026-12-04')
  })
})

describe('shopTime', () => {
  it('writes the Vietnam day and time', () => {
    expect(shopTime('2026-12-03T17:05:00+00:00')).toBe('04/12 00:05')
  })
})

describe('soldRows', () => {
  it('keeps only the hours or days that sold', () => {
    expect(
      soldRows([
        { key: '08', orders: 0 },
        { key: '09', orders: 2 },
      ]),
    ).toEqual([{ key: '09', orders: 2 }])
  })
})

describe('rangeComplete', () => {
  it('needs both dates', () => {
    expect(rangeComplete({ from: '2026-12-01', to: '' })).toBe(false)
    expect(rangeComplete({ from: '2026-12-01', to: '2026-12-04' })).toBe(true)
  })
})

const o = (extra: Partial<DashboardOrder>) =>
  ({ paid: true, payment_state: 'paid', print_state: null, ...extra }) as DashboardOrder

describe('orderStatus', () => {
  it('says paid, why not, or only that it is not', () => {
    expect(orderStatus(o({ paid: true }))).toBe('Đã trả')
    expect(orderStatus(o({ paid: false, payment_state: 'expired' }))).toBe('Hết hạn')
    expect(orderStatus(o({ paid: false, payment_state: 'xyz' }))).toBe('Chưa trả')
  })
})

describe('printAlert', () => {
  it('speaks up only for an invoice that may not have printed', () => {
    expect(printAlert(o({ print_state: 'failed' }))).toBe('Lỗi in')
    expect(printAlert(o({ print_state: 'unknown' }))).toBe('In không rõ')
    expect(printAlert(o({ print_state: 'completed' }))).toBeNull()
    expect(printAlert(o({ print_state: null }))).toBeNull()
  })
})

describe('the redesign’s words', () => {
  it('all have English', () => {
    for (const key of [
      'Chọn ngày',
      'Khoảng ngày',
      'Chọn đủ hai ngày.',
      'Theo kiosk ghi nhận, chưa trừ hoàn tiền tại quán.',
      'Chạm vào biểu đồ để xem số tiền.',
      'Trạng thái',
      'In không rõ',
      'Chi tiết đơn',
    ])
      expect(translate('en', key), key).not.toBe(key)
  })
})
