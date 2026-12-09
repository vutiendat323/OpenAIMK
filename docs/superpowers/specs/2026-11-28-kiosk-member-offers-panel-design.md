# Kiosk cart: KHUYẾN MÃI and ĐIỂM THÀNH VIÊN panels (2026-11-28)

## Why

The owner called the member/offers block in Xem lại giỏ bad UI/UX (screenshot 2026-11-28): a
full-width "Dùng 5229 điểm" box that does not read as a switch, a lone "Đổi" pill whose target is
unclear, and a "MÃ GIẢM GIÁ" button above an entry that is already open. The owner sent the KFC
"KHUYẾN MÃI" panel and the KFC e-gift card tile as the target.

## Decided by the owner

- One panel "KHUYẾN MÃI" like KFC: title, one white card holding the code entry ("Bạn có mã khuyến
  mãi?", input, "Áp dụng" grey until a code is typed), a HOẶC divider, then the vouchers.
- The panel background is a light orange that fits the Trend logo (logo orange `#ff9900`), not KFC beige.
- Vouchers are shown as a list at once (no "Chọn khuyến mãi" link, no "Đổi"), as small tiles in the
  style of the KFC e-gift card, sized to fit the sidebar.
- "Điểm thành viên" is its own panel, separate from KHUYẾN MÃI.

## Design (builder's calls marked)

- Member row stays as today above the panels (name, "điểm · Xu", "Không phải tôi" / "Tôi là thành viên").
- KHUYẾN MÃI panel: light orange background, title in the kiosk green (`--primary`), uppercase.
  - Code card: shown when the host accepts a typed code (`voucherEntry`). "Áp dụng" is disabled while
    the input is empty. A host error shows under the input. When Trend asks for a code by voice
    (`entryOpen`), the input gets focus (call: replaces the old open/close toggle).
  - HOẶC divider: a pill label between two lines, as in the KFC sample (call: new CSS, not `.qr-scan-or`).
  - Voucher tiles, one per `voucher.options` (the applied title first if missing from options):
    a green square (about 56 px) with "−N%", the title, "Giảm X đ" when it is the applied one with
    a known discount, and a control on the right: "Dùng" for another voucher (`voucher_choose`),
    a filled check for the applied one (tap = `voucher_off`), "Dùng" on the turned-off one (`voucher_on`).
    One voucher per order, so no − 0 + stepper and no "Xem thêm" (calls).
  - HOẶC and the tiles are hidden when there are no vouchers; the panel is hidden when it would be empty.
- ĐIỂM THÀNH VIÊN panel: same look, only for a member with points: a tile "5.229 điểm",
  "Dùng 5.229 điểm" / "Đang dùng N điểm", and the same Dùng / check control (`points` all / 0).
- Accents stay the kiosk main green (owner: "still main green"): titles, badges, check, Dùng, applied border.
- Points are written with thousands dots everywhere.

## Non-goals

- No change to the host: actions, voucher rules, points rules and totals stay as they are.
- No voucher detail page.

## Approaches

1. Restyle the existing blocks with CSS only: cannot list vouchers or drop "Đổi"/"Mã giảm giá"; rejected.
2. Rewrite `MemberOffers`/`VoucherBlock` markup into the two panels, same props and actions: picked.
