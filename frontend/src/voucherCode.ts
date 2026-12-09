const NEEDS_MEMBER = 'Mã này cần tài khoản Trend — bạn nhập số điện thoại trước nhé'

// The POS refuses a code in English; the guest reads Vietnamese (spec §2), never the raw reason.
// Matched on key words, in this order: "use voucher" in the identity and group reasons is not a
// "no uses left" reason.
const POS_REASONS: [RegExp, string][] = [
  [/verify identity/i, NEEDS_MEMBER],
  [/user group/i, 'Mã này không dành cho nhóm của bạn'],
  [/min(imum)?\.? ?order|order value/i, 'Đơn chưa đủ giá trị tối thiểu của mã'],
  [/remaining usage|out of uses?|no uses?\b|usage limit|used up/i, 'Mã đã hết lượt dùng'],
  [/expire|inactive|not active/i, 'Mã đã hết hạn'],
  [/product|applicable|not apply/i, 'Mã không áp dụng cho món trong giỏ'],
]

function posReasonText(reason: string): string {
  const found = POS_REASONS.find(([words]) => words.test(reason))
  return found ? found[1] : 'Mã không dùng được cho đơn này'
}

// The text for a voucher error code from the kiosk host (a typed code, or a voucher that stopped
// applying). `voucher_rejected:<reason>` carries the POS reason after the colon.
export function voucherErrorText(code: string): string {
  if (code === 'voucher_rejected' || code.startsWith('voucher_rejected:'))
    return posReasonText(code.slice('voucher_rejected:'.length))
  switch (code) {
    case 'voucher_needs_member':
      return NEEDS_MEMBER
    case 'voucher_not_found':
      return 'Không tìm thấy mã này'
    case 'voucher_not_applicable':
      return 'Mã này không dùng được cho đơn này'
    case 'voucher_type_unsupported':
      return 'Kiosk chưa hỗ trợ loại voucher này, mời bạn ra quầy'
    case 'voucher_no_longer_applies':
      return 'Voucher không còn áp dụng cho giỏ hàng này'
    case 'voucher_unavailable':
      return 'Hiện chưa kiểm tra được voucher, bạn thử lại sau nhé'
    case 'voucher_needs_cart':
      return 'Bạn chọn món trước rồi nhập mã nhé'
    case 'voucher_not_listed':
      return 'Voucher này không có cho giỏ hàng này'
    // The "Quét mã QR voucher" dialog (spec 2026-12-02).
    case 'voucher_qr_invalid':
      return 'Mã QR này không phải voucher. Bạn thử phiếu khác nhé'
    case 'voucher_scan_busy':
      return 'Bạn trả Xu cho đơn đang chờ trước, rồi quét voucher nhé'
    default:
      return 'Voucher không dùng được'
  }
}

// One press on "Áp dụng". The code leaves with the press and the field is emptied at once, so a
// second press finds nothing typed and the code never stays on screen.
// The longest code the POS takes (its own input's maxLength).
export const CODE_LENGTH = 50

export function codeStep(draft: string): { draft: string; send?: string } {
  const code = draft.trim()
  return code ? { draft: '', send: code } : { draft: '' }
}
