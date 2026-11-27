import { expect, it } from 'vitest'
import { QR_HINTS } from './qrHints'
import { translate } from './translations'

it('says a Xu payment being checked and an order Xu cannot pay in words', () => {
  expect(QR_HINTS.xu_checking).toBe('Đang kiểm tra lần trả Xu, bạn chờ một chút nhé.')
  expect(QR_HINTS.xu_not_payable).toBe(
    'Đơn này không trả được bằng Xu. Bạn nhờ nhân viên tại quầy giúp nhé.',
  )
})

it('has English for every QR hint', () => {
  for (const text of Object.values(QR_HINTS)) {
    expect(translate('en', text)).not.toBe(text)
  }
})
