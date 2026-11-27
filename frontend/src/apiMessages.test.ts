import { expect, it } from 'vitest'
import { ApiError } from './api'
import { translate } from './translations'

it('says in words why the Xu fallback was refused', () => {
  const running = 'Đang trừ Xu, bạn chờ một chút nhé.'
  const closed = 'Đơn này không còn chờ quét mã Xu.'
  expect(new ApiError('xu_attempt_running').message).toBe(running)
  expect(new ApiError('xu_scan_closed').message).toBe(closed)
  expect(translate('en', running)).not.toBe(running)
  expect(translate('en', closed)).not.toBe(closed)
})
