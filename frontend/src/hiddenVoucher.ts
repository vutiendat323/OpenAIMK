// The shop's hidden voucher (server: trendcoffee/hidden_voucher.py). Staff read and change it in
// Settings → Kiosk with the staff code; the code is never kept in the browser.

export type HiddenVoucherProblem =
  | 'off'
  | 'not_found'
  | 'unreachable'
  | 'spelling'
  | 'inactive'
  | 'not_percent'
  | 'above_limit'
  | 'used_up'
  | 'not_started'
  | 'expired'
  | 'members_only'
  | 'unreadable'
  | 'gift_campaign'

export type HiddenVoucherInfo = {
  code: string
  voucher: {
    title: string
    percent: number | null
    remaining: number | null
    ends: string | null
  } | null
  problem: HiddenVoucherProblem | null
}

export const HIDDEN_VOUCHER_PROBLEMS: Record<HiddenVoucherProblem, string> = {
  off: 'Đang tắt: đơn của kiosk không có voucher ẩn.',
  not_found: 'POS không có mã này nên không đơn nào được giảm.',
  unreachable: 'Chưa hỏi được POS về mã này. Bạn thử lại sau nhé.',
  spelling: 'Mã khác chữ hoa, chữ thường so với POS nên không áp dụng. Bạn lưu lại mã nhé.',
  inactive: 'Mã đang tắt trên POS nên không đơn nào được giảm.',
  not_percent: 'Kiosk chỉ dùng voucher giảm theo phần trăm đơn.',
  above_limit: 'Kiosk không tự giảm quá 10 % nên không áp dụng mã này.',
  used_up: 'Mã đã hết lượt dùng nên không đơn nào được giảm.',
  not_started: 'Mã chưa đến ngày dùng.',
  expired: 'Mã đã hết hạn nên không đơn nào được giảm.',
  members_only: 'Mã cần xác minh danh tính nên chỉ giảm cho đơn của thành viên.',
  unreadable: 'POS trả về voucher không đọc được.',
  // The receipt gift and the hidden voucher never apply to the same order.
  gift_campaign: 'Tạm tắt khi có chương trình quà đang chạy.',
}

export const APPLYING = 'Đang áp dụng: giảm {percent} %, còn {remaining} lượt, đến {ends}.'

const shopDate = new Intl.DateTimeFormat('vi-VN', {
  timeZone: 'Asia/Ho_Chi_Minh',
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
})

/** One line for staff: whether the hidden voucher applies now, or why not. */
export function hiddenVoucherStatus(info: HiddenVoucherInfo, t: (text: string) => string) {
  if (info.problem) return t(HIDDEN_VOUCHER_PROBLEMS[info.problem])
  const voucher = info.voucher
  const ends = voucher?.ends ? new Date(voucher.ends) : null
  return t(APPLYING)
    .replace('{percent}', String(voucher?.percent ?? '?'))
    .replace('{remaining}', String(voucher?.remaining ?? '?'))
    .replace('{ends}', ends && !Number.isNaN(ends.getTime()) ? shopDate.format(ends) : '?')
}

/** Whether the typed code differs from the one in use ("" turns the voucher off). */
export function hiddenVoucherChanged(info: HiddenVoucherInfo | null, draft: string) {
  return !!info && draft.trim() !== info.code
}
