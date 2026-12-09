import { isValidElement } from 'react'
import type { ReactElement, ReactNode } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { PaymentQr, XuWaitingPanel } from './PaymentQr'
import { keepsPolling } from '../paymentStatus'
import { PreferencesProvider } from '../preferences'
import type { Payment } from '../types'

vi.mock('../usePreferences', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../usePreferences')>()),
  usePreferences: () => ({ t: (text: string) => text }),
}))

function find(node: ReactNode, match: (element: ReactElement) => boolean): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap((child) => find(child, match))
  if (!isValidElement(node)) return []
  const element = node as ReactElement<{ children?: ReactNode }>
  return [...(match(element) ? [element] : []), ...find(element.props.children, match)]
}

const pending: Payment = {
  status: 'pending',
  qr_image: 'data:image/png;base64,AAAA',
  amount_vnd: 35000,
  expires_at: Date.now() / 1000 + 600,
}
const render = (props: Partial<Parameters<typeof PaymentQr>[0]> = {}, payment = pending) =>
  renderToString(
    <PreferencesProvider>
      <PaymentQr token="t" orderId="o1" initialPayment={payment} variant="checkout" {...props} />
    </PreferencesProvider>,
  )

describe('PaymentQr payment method', () => {
  it('identifies the QR payment method on pending orders', () => {
    expect(render({ method: 'xu', onSwitchToVietQr: vi.fn() })).toContain('Quét mã QR Xu')
    expect(render({ method: 'vietqr' })).toContain('Quét mã VietQR')
    expect(render()).toContain('Quét QR thanh toán')
  })

  it('tells a Xu payer to open Trend and offers VietQR instead', () => {
    const html = render({ method: 'xu', onSwitchToVietQr: vi.fn() })
    expect(html).toContain('Mở app Trend, chọn quét QR')
    expect(html).toContain('Đổi sang VietQR')
  })

  it('shows neither for VietQR', () => {
    for (const html of [render({ method: 'vietqr', onSwitchToVietQr: vi.fn() }), render()]) {
      expect(html).not.toContain('Mở app Trend, chọn quét QR')
      expect(html).not.toContain('Đổi sang VietQR')
    }
  })

  it('offers no switch once the order is paid', () => {
    const html = render({ method: 'xu', onSwitchToVietQr: vi.fn() }, { status: 'paid' })
    expect(html).not.toContain('Đổi sang VietQR')
    expect(html).not.toContain('Mở app Trend, chọn quét QR')
  })
})

describe('PaymentQr after a failed Xu QR', () => {
  const review: Payment = { status: 'review_required', qr_image: null }

  it('offers VietQR when the merchant would not make the Xu QR', () => {
    const html = render(
      { method: 'xu', onSwitchToVietQr: vi.fn(), merchantError: 'merchant_rejected' },
      review,
    )
    expect(html).toContain('Đổi sang VietQR')
    expect(html).not.toContain('Mở app Trend, chọn quét QR')
  })

  it('never offers it for a mismatch or a VietQR order', () => {
    for (const merchantError of ['merchant_order_mismatch', 'merchant_payment_mismatch']) {
      const html = render({ method: 'xu', onSwitchToVietQr: vi.fn(), merchantError }, review)
      expect(html).not.toContain('Đổi sang VietQR')
    }
    const html = render(
      { method: 'vietqr', onSwitchToVietQr: vi.fn(), merchantError: 'merchant_rejected' },
      review,
    )
    expect(html).not.toContain('Đổi sang VietQR')
  })
})

describe('PaymentQr Xu order waiting for the scan', () => {
  const waiting: Payment = { status: 'awaiting_scan', qr_image: null, amount_vnd: 35000 }
  const xu = { method: 'xu' as const, onSwitchToVietQr: vi.fn(), onShowShopQr: vi.fn() }

  it('a Xu order waiting for the scan shows the amount and how to pay', () => {
    const html = render(xu, waiting)
    expect(html).toContain('Trả bằng Xu')
    expect(html).toContain('Mở app Trend, chọn thanh toán Xu')
    expect(html).toContain('35.000đ')
    expect(html).toContain('Đổi sang VietQR')
    expect(html).not.toContain('merchant-qr')
    expect(html).not.toContain('Quét QR thanh toán')
    // The waiting panel says it all: no generic "waiting for the shop" line, no refresh button.
    expect(html).not.toContain('Đang chờ thông tin từ quán')
    expect(html).not.toContain('Cập nhật thanh toán')
  })

  it('shows the pickup card while the order waits for the scan', () => {
    const html = render(xu, { ...waiting, vibrating_card: 7 })
    expect(html).toContain('payment-card-number')
    expect(html).toContain('aria-label="Thẻ số 7"')
  })

  it('shows the payment amount, transaction reference and fulfillment together', () => {
    const html = render(
      { ...xu, fulfillment: 'at_table', merchantOrderId: 'merchant123' },
      waiting,
    )
    expect(html).toContain('35.000đ')
    expect(html).toContain('#merchant123')
    expect(html).toContain('Tại quán')
  })

  it('shows a dash for order information that is not available', () => {
    const html = render(xu, waiting)
    expect(html).toContain('Mã giao dịch')
    expect(html).toContain('Hình thức nhận món')
    expect(html.match(/>—<\/dd>/g)).toHaveLength(2)
  })

  it('the Xu waiting panel shows the camera preview and the new text', () => {
    const html = render(xu, waiting)
    expect(html).toContain('camera-preview')
    expect(html).toContain('Mở app Trend, chọn thanh toán Xu')
    expect(html).not.toContain('rồi đưa mã QR lại gần camera')
    // The amount, the pickup card and the way back stay.
    expect(html).toContain('qr-box-amount')
    expect(html).not.toContain('payment-xu-amount')
    expect(html).toContain('Đổi sang VietQR')
  })

  it('offers the shop Xu QR as the fallback', () => {
    expect(render(xu, waiting)).toContain('Mã Xu của quán')
    expect(render({ ...xu, onShowShopQr: undefined }, waiting)).not.toContain(
      'Mã Xu của quán',
    )
  })

  it('the fallback button asks for the shop Xu QR', () => {
    const onShowShopQr = vi.fn()
    const buttons = find(XuWaitingPanel({ amount: 35000, onShowShopQr }), (el) =>
      String((el.props as { className?: string }).className).includes('payment-xu-shop-qr'),
    )
    expect(buttons).toHaveLength(1)
    ;(buttons[0].props as { onClick: () => void }).onClick()
    expect(onShowShopQr).toHaveBeenCalledTimes(1)
  })

  it('the waiting panel keeps polling until paid', () => {
    expect(keepsPolling('awaiting_scan')).toBe(true)
    for (const status of ['pending', 'creating', 'unavailable'])
      expect(keepsPolling(status)).toBe(true)
    for (const status of ['paid', 'review_required', 'cancelled', 'order_required'])
      expect(keepsPolling(status)).toBe(false)
  })

  it('shows the panel once the order is no longer a pending VietQR or Xu QR', () => {
    expect(render(xu, { status: 'paid', amount_vnd: 35000 })).not.toContain('Mở app Trend')
    expect(render(xu, pending)).not.toContain('Mở app Trend, chọn thanh toán Xu')
  })
})
