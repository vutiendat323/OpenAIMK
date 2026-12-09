# Staff dashboard redesign on the shadcn `dashboard-01` template — 2026-12-08

Status: approved by the owner 2026-12-08; built, not live. Not committed.

## Intent

The owner finds the `/dashboard` GUI/UX bad and requires it to be based on a template. Staff should read
today's sales at a glance and find an order quickly. Data, API and access rules stay as in
`2026-12-04-kiosk-dashboard-design.md`.

Observed in the current page: buttons inherit the kiosk's 48 px touch style; tabs, filters, tiles and
notes stack as loose rows with no navigation frame; the nine-column orders table is hard to scan and
scrolls sideways on a phone; "today" lists 24 hourly rows, mostly zero.

## Approaches

| Approach | Trade-off | |
|---|---|---|
| **A. shadcn `dashboard-01` layout** | Same component kit as the kiosk (`components.json`, `radix-nova`); template is public and known | **Picked by the owner** |
| B. A template the owner supplies | Exactly their taste; none was supplied | Not picked |
| Restyle the current page | Cheapest; fails "must base template" | Ruled out |

## Screens

Gate (nothing else is shown or fetched before the code is accepted):

```
            ┌───────────────────────────┐
            │ Trend Coffee · Dashboard  │
            │ Mã nhân viên              │
            │ [••••••••••••]            │
            │ [          Mở           ] │
            └───────────────────────────┘
```

Tổng quan:

```
┌──────────────┬────────────────────────────────────────────────────┐
│ Trend Coffee │ ☰ │ Tổng quan              Cập nhật 14:05  ⟳     │
│              │ [Hôm nay][7 ngày][Tháng này][Chọn ngày]            │
│ ▸ Tổng quan  │ ┌Doanh thu─┐┌Tổng đơn──┐┌Chuyển khoản┐┌Xu──────┐   │
│   Đơn hàng   │ │ 650.000đ ││ 12       ││ 600.000đ   ││50.000đ │   │
│   Kiosk      │ └──────────┘└──────────┘└─ 10 đơn ───┘└─ 2 đơn ┘   │
│              │ ┌Tiền mặt 0đ┐┌Thẻ tín dụng 0đ┐ Kiosk chỉ nhận …    │
│              │ ┌Biểu đồ doanh thu───────────────────────────────┐ │
│              │ │        ╱╲        ╱╲___                         │ │
│              │ └────────────────────────────────────────────────┘ │
│              │ ┌Bảng thống kê (only hours/days with sales)──────┐ │
│ [🔒 Khóa]    │ └──────────────────────────────────────── Tổng ──┘ │
└──────────────┴────────────────────────────────────────────────────┘
```

Đơn hàng:

```
│ [🔍 Tìm: số thẻ, món   ]  [Hôm nay ▾] [Tất cả ▾] [Mọi hình thức ▾] │
│ ┌Giờ────────┬Thẻ┬Món───────────────┬Thực thu┬Hình thức┬Trạng thái┐ │
│ │ 14:02     │ 7 │ 2× Trà Đào Nhãn  │90.000đ │ CK      │ (Đã trả) │ │
│ │ 13:40     │ 3 │ 1× Ép Cam        │ —      │ CK      │ (Hết hạn)│ │
│ └───────────┴───┴──────────────────┴────────┴─────────┴──────────┘ │
│                      ‹  trang 1/3 · 120 đơn  ›                     │
```

A row opens a panel from the right with everything else: lines, options, notes, total before discounts,
voucher, points, member, takeaway or table, invoice print state, shop order code. A failed or unknown
print also shows as a second badge in the row.

Kiosk: the same settings form, inside a template card. The form itself is unchanged.

On a phone the sidebar becomes a drawer behind ☰, cards go two per row, and the orders table keeps
time, items, amount and status (the rest is in the panel).

## Decisions made for the owner (correct any)

- **Layout and look of the template, no new npm packages.** Left out: the template's row dragging,
  column hiding and its chart and table libraries. The chart stays our own SVG, drawn as the
  template's area chart with straight segments, so it never dips below zero.
- **No "+12.5 %" trend badges.** History starts 2026-11-04 and includes test orders, so a percentage
  would mislead. It can be added later by asking the same API for the previous period.
- **Trend Coffee colours and font**, not the template's black and white. Light and dark follow the
  kiosk's setting as today.
- Notes (unpaid count, VietQR and Xu only, refunds not counted) move into card footers.

## Not changing

API, database, staff code, 5-minute idle lock, 60-second refresh, `/` and its Settings popup.

## Constraints for the builder

- Do not edit `src/index.css`, `package.json`, the existing `components/ui/*` or `KioskTimingSettings`:
  the guest page uses them. Copy each template primitive's source by hand (`npx shadcn add` rewrites
  `index.css`). New CSS variables and the override of the kiosk's 48 px controls live in
  `dashboard.css`, scoped to the dashboard.
- The page runs under a style-nonce CSP: any component that renders a `<style>` element needs
  `getNonce()`.
- Rewrite `views.test.tsx` test-first; keep what it asserts about behaviour.
- Going live is frontend only (no API restart): `dashboard-*` files and `dashboard.html` built alone,
  as on 2026-12-08, and only `dashboard.html` may change among existing static files. Ask the owner
  before copying into `trendcoffee/static/`.
