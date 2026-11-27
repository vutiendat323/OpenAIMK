// What the kiosk host's `qr_hint` event code says to a guest who showed a QR to the camera.
// The texts are Vietnamese source strings; translations.ts has the English.
export const QR_HINTS: Record<string, string> = {
  xu_token_refused: 'Mã đã hết hạn hoặc đã dùng. Bạn mở lại mã mới trong app nhé.',
  xu_failed: 'Chưa trả được bằng Xu. Bạn thử lại, hoặc đổi sang VietQR nhé.',
  xu_checking: 'Đang kiểm tra lần trả Xu, bạn chờ một chút nhé.',
  xu_not_payable: 'Đơn này không trả được bằng Xu. Bạn nhờ nhân viên tại quầy giúp nhé.',
  member_qr_while_xu: 'Đây là mã định danh. Bạn mở mã Thanh toán bằng Xu nhé.',
  xu_qr_while_member: 'Đây là mã thanh toán Xu. Bạn mở Mã QR của tôi trong app nhé.',
  member_not_found: 'Chưa thấy thành viên với mã này.',
  member_lookup_unavailable: 'Chưa kiểm tra được thành viên lúc này.',
  xu_not_owner:
    'Mã Xu này không phải của thành viên đã tích điểm. Bạn dùng đúng app đó, hoặc bấm Hiện mã của quán.',
}
