import type { MenuCategory, MenuItem, Order, Payment, Progress } from './types'
import type { KioskTimingInfo, TimingValues } from './kioskTiming'
import type { HiddenVoucherInfo } from './hiddenVoucher'
import type { OrderPage, OrderQuery, Overview, Range } from './dashboard/data'
import type {
  Campaign,
  CampaignData,
  CampaignListing,
  CampaignReport,
  GiftItems,
  LogEntry,
  ServerAction,
} from './dashboard/campaigns'

const messages: Record<string, string> = {
  invalid_session: 'Phiên khách đã hết hạn. Bạn tải lại trang để bắt đầu lại.',
  stale_catalog: 'Thực đơn cần được nhân viên cập nhật trước khi đặt món.',
  catalog_changed: 'Giá hoặc món đã thay đổi. Bạn kiểm tra lại giỏ để nhận bản tạm tính mới nhé.',
  quote_expired: 'Bản tạm tính đã hết hạn. Bạn kiểm tra lại món và giá nhé.',
  fulfillment_required: 'Bạn chọn dùng tại quán hay mang đi nhé.',
  table_required: 'Bạn nhập số bàn để phục vụ đúng chỗ nhé.',
  no_available_tables: 'Quán hiện chưa có bàn trống. Bạn có thể chọn mang đi nhé.',
  live_tables_unavailable: 'Chưa lấy được tình trạng bàn trực tiếp từ quán.',
  merchant_table_not_found: 'Không tìm thấy bàn này trong danh sách hiện tại của quán.',
  merchant_unreachable: 'Chưa kết nối được với quán. Bạn thử lại nhé.',
  merchant_rejected: 'Quán chưa trả được dữ liệu hiện tại. Bạn thử lại nhé.',
  sold_out: 'Món này đang hết. Bạn chọn món khác nhé.',
  invalid_options: 'Tùy chọn này chưa được hỗ trợ.',
  quantity_limit: 'Mỗi yêu cầu tối đa 100 món.',
  staff_forbidden: 'Mã nhân viên không đúng.',
  staff_disabled: 'Server chưa bật mã nhân viên (TREND_STAFF_TOKEN).',
  invalid_kiosk_timing: 'Có giá trị nằm ngoài giới hạn cho phép.',
  face_id_unsure: 'Trend chưa nhìn rõ bạn. Bạn nhìn thẳng vào màn hình rồi chạm Đồng ý lại nhé.',
  invalid_face_id_name: 'Tên cần từ 1 đến 40 ký tự.',
  face_id_unavailable: 'Chưa lưu được lúc này. Bạn thử lại ở lần sau nhé.',
  invalid_phone: 'Số điện thoại cần đủ 10 số. Bạn nhập lại nhé.',
  member_lookup_unavailable: 'Chưa tra được điểm thành viên lúc này. Bạn thử lại nhé.',
  order_locked: 'Đơn đã lên mã QR nên không đổi được điểm hay cách trả.',
  points_need_member: 'Bạn chạm Tích điểm và nhập số điện thoại trước nhé.',
  payment_method_locked: 'Đơn này đã lên mã QR nên chỉ đổi được từ Xu sang VietQR.',
  xu_unavailable: 'Lúc này chưa trả bằng Xu được. Bạn chọn VietQR nhé.',
  xu_attempt_running: 'Đang trừ Xu, bạn chờ một chút nhé.',
  xu_scan_closed: 'Đơn này không còn chờ quét mã Xu.',
  voucher_dropped: 'Voucher không còn áp dụng, bạn xem lại tổng tiền nhé',
  voucher_unverified: 'Chưa kiểm tra được voucher, bạn thử lại hoặc bỏ voucher nhé',
  voucher_not_found: 'POS không có mã voucher này. Bạn kiểm tra chữ hoa, chữ thường nhé.',
  invalid_voucher_code: 'Mã voucher không hợp lệ.',
  // Why "Quét mã QR voucher" cannot open (final review 2026-12-02 I3).
  voucher_scan_busy: 'Bạn trả Xu cho đơn đang chờ trước, rồi quét voucher nhé',
  voucher_needs_cart: 'Bạn chọn món trước rồi nhập mã nhé',
  voucher_unavailable: 'Hiện chưa kiểm tra được voucher, bạn thử lại sau nhé',
  merchant_disabled: 'Kiosk chưa bật kết nối quán nên không có voucher ẩn.',
  invalid_date_range: 'Khoảng ngày không hợp lệ (tối đa 366 ngày).',
}
export class ApiError extends Error {
  code: string
  constructor(code: string) {
    super(
      messages[code] ||
        'Chưa xử lý được yêu cầu. Bạn kiểm tra kết nối hoặc nhờ nhân viên hỗ trợ nhé.',
    )
    this.code = code
  }
}
async function request<T>(
  path: string,
  token = '',
  method = 'GET',
  data?: unknown,
  timeout = 8000,
): Promise<T> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeout)
  try {
    const response = await fetch('/api/' + path, {
      method,
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: 'Bearer ' + token } : {}),
      },
      ...(data === undefined ? {} : { body: JSON.stringify(data) }),
    })
    const body = await response.json()
    if (!response.ok) throw new ApiError(body.error || 'invalid_request')
    return body as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new Error(
      'Kết nối chưa ổn định. Nếu vừa gửi yêu cầu, hãy kiểm tra tiến độ trước khi thử lại.',
    )
  } finally {
    clearTimeout(timer)
  }
}
export const api = {
  session: () => request<{ session_token: string }>('sessions', '', 'POST'),
  menu: () =>
    request<{ items: MenuItem[]; categories: MenuCategory[]; merchant_connected: boolean }>('menu'),
  tables: () =>
    request<{
      tables: {
        id: string
        name: string
        status: string
        available: boolean
        location: string
      }[]
      first_available: { name: string } | null
      available_count: number
      live: true
      fetched_at: string
    }>('tables'),
  checkout: (token: string, data: unknown) =>
    request<Order>('checkout', token, 'POST', data, 25000),
  payment: (token: string, orderId: string) =>
    request<Payment>(
      `orders/${encodeURIComponent(orderId)}/payment`,
      token,
      'GET',
      undefined,
      12000,
    ),
  progress: (token: string) => request<Progress>('progress', token),
  kioskTiming: () => request<KioskTimingInfo>('kiosk/timing'),
  // Answers only for the server's staff token (403 wrong code, 503 staff code not set up).
  checkStaffCode: (staffCode: string) => request<unknown>('staff/metrics', staffCode),
  saveKioskTiming: (staffCode: string, values: TimingValues) =>
    request<KioskTimingInfo & { applies: 'now' | 'next_guest' }>(
      'kiosk/timing',
      staffCode,
      'PUT',
      values,
    ),
  // Staff only, reading included: the code lets anyone use the voucher in the Trend app.
  hiddenVoucher: (staffCode: string) =>
    request<HiddenVoucherInfo>('kiosk/voucher', staffCode, 'GET', undefined, 12000),
  saveHiddenVoucher: (staffCode: string, code: string) =>
    request<HiddenVoucherInfo>('kiosk/voucher', staffCode, 'PUT', { code }, 12000),
  // Staff dashboard (/dashboard).
  dashboardOverview: (staffCode: string, range: Range) =>
    request<Overview>(
      'staff/dashboard/overview?' + new URLSearchParams(range),
      staffCode,
      'GET',
      undefined,
      20000,
    ),
  dashboardOrders: (staffCode: string, query: OrderQuery) =>
    request<OrderPage>(
      'staff/dashboard/orders?' + new URLSearchParams({ ...query, page: String(query.page) }),
      staffCode,
      'GET',
      undefined,
      20000,
    ),
  // Reward / Marketing (/dashboard): staff code as the token.
  campaigns: (staffCode: string) =>
    request<CampaignListing>('staff/campaigns', staffCode, 'GET', undefined, 12000),
  createCampaign: (staffCode: string, data: CampaignData) =>
    request<Campaign>('staff/campaigns', staffCode, 'POST', data, 12000),
  saveCampaign: (staffCode: string, id: string, data: CampaignData) =>
    request<Campaign>(`staff/campaigns/${encodeURIComponent(id)}`, staffCode, 'PUT', data, 12000),
  campaignAction: (staffCode: string, id: string, action: ServerAction) =>
    request<Campaign>(
      `staff/campaigns/${encodeURIComponent(id)}/${action}`,
      staffCode,
      'POST',
      undefined,
      12000,
    ),
  deleteCampaign: (staffCode: string, id: string) =>
    request<{ deleted: true }>(
      `staff/campaigns/${encodeURIComponent(id)}`,
      staffCode,
      'DELETE',
      undefined,
      12000,
    ),
  setCampaignStock: (staffCode: string, id: string, stock: Record<string, number | null>) =>
    request<Campaign>(
      `staff/campaigns/${encodeURIComponent(id)}/stock`,
      staffCode,
      'PUT',
      stock,
      12000,
    ),
  campaignReport: (staffCode: string, id: string, range: Range) =>
    request<CampaignReport>(
      `staff/campaigns/${encodeURIComponent(id)}/report?` + new URLSearchParams(range),
      staffCode,
      'GET',
      undefined,
      12000,
    ),
  campaignLog: (staffCode: string, id: string) =>
    request<LogEntry[]>(
      `staff/campaigns/${encodeURIComponent(id)}/log`,
      staffCode,
      'GET',
      undefined,
      12000,
    ),
  giftItems: (staffCode: string) =>
    request<GiftItems>('staff/gift-items', staffCode, 'GET', undefined, 12000),
}
export const money = (value: number) => new Intl.NumberFormat('vi-VN').format(value) + 'đ'
export const folded = (value: string) =>
  value
    .toLocaleLowerCase('vi')
    .replaceAll('đ', 'd')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
