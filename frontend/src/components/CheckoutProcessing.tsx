import { usePreferences } from '../usePreferences'

export function CheckoutProcessing() {
  const { t } = usePreferences()
  return (
    <section className="checkout-processing" role="status" aria-live="polite" aria-atomic="true">
      <h2>{t('Vui lòng giữ nguyên trang này cho tới khi có thông báo hoàn tất đặt hàng.')}</h2>
      <span className="checkout-processing-spinner" aria-hidden="true" />
      <h3>{t('Xin vui lòng chờ!')}</h3>
      <p>{t('Chúng tôi đang xử lý đơn đặt hàng của bạn.')}</p>
    </section>
  )
}
