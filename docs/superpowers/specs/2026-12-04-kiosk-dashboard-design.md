# Kiosk staff dashboard at `/dashboard` — design

Date: 2026-12-04. Status: **approved by the owner 2026-12-04.**

## Intent

The owner wants a GUI page, `/dashboard`, for the kiosk with three parts: **Kiosk** (the settings
shown today in the Settings popup, tab Kiosk), **Overview** (revenue, orders, cups, cash, bank
transfer, credit card, Xu, a revenue table, a revenue chart) and **Order management**. The owner's
constraints: keep the Settings popup at `/`, and use the same stack as today.

Owner decision 2026-12-04: the numbers are for **orders of this kiosk only** ("A"), not the branch.
Owner decision 2026-12-04: the cup count (Tổng số ly) is not needed.

## Goals

1. Staff see how much the kiosk sold in a period, from the kiosk's own database.
2. Staff look up the kiosk's orders and their payment state.
3. Staff change the Kiosk settings from the same page.

## Non-goals

- Branch-wide revenue (the shop's `/revenue/branch` route). Nothing new is asked of the merchant API.
- Changing orders: no cancel, refund, status change, payment recheck or reprint.
- Accounts or roles. The existing staff code (`TREND_STAFF_TOKEN`) is the only key.
- A link to the dashboard on the guest screen. Staff type the address.
- Export to a file.
- A cup count (Tổng số ly).
- New network exposure. The server keeps the address it binds to today; another computer reaches the
  page the same way it reaches the kiosk today (SSH forward or Tailscale).

## Anti-goals

- Totals that count unpaid orders, or that differ between the tiles, the table and the chart.
- Revenue readable without the staff code.
- The guest kiosk at `/` behaving differently (layout, popup, voice, load time).

## What exists today

- `orders(id, quote, session, data)` in `.runtime/trendcoffee.db`; `data` is JSON. On 2026-12-04:
  948 orders, 140 `payment_status == "paid"`. A sample of 60 unpaid ones found 53 gone at the shop and
  7 still pending there. A sample of 20 paid ones: 15 `bank-transfer`, 5 `point`.
- Every local order has `status == "pending_acceptance"`; the kitchen lifecycle lives at the shop.
- `print_jobs(order_id, state, …)` holds the invoice print state.
- **Orders are deleted after about 30 days.** `Service.new_session` removes the orders, quotes and
  events of every expired session (a session expires 30 days after it began).
- On 2026-12-04 all 140 paid orders were compared with the shop: 111 `bank-transfer`, 29 `point`,
  each equal to the kiosk's own method. No cash or card so far.
- A merchant-confirmed paid order is checked for its amount only, not its method
  (`MerchantClient.payment`), and the shop's method is not stored.
- `api.py`: the `staff` dependency (Bearer `TREND_STAFF_TOKEN`); the CSP style nonce is set only for
  `/` and `/index.html`, and only those routes replace `__CSP_NONCE__`.
- `KioskTimingSettings` is the popup's Kiosk tab, with its own staff code field.

## Approaches

1. **A second Vite entry (`dashboard.html`) plus a FastAPI route, totals computed on the server.**
   Needs a route and a build option. The guest page's bundle and `App.tsx` stay untouched, and the
   dashboard does not load the avatar, voice or camera code. **Chosen** (builder's call under the
   owner's "same stack" rule).
2. A path check in `main.tsx` inside the same app. Less build setup, but the guest bundle grows and
   the kiosk's entry point changes.
3. HTML rendered by FastAPI. Smallest, but a second way of building UI, against "same stack".

For the numbers, computing in the browser from all orders was dropped: it sends every order (with
member names) to the page and grows with the database.

## The page

```
Trend Coffee · Dashboard                                   [Khóa]
[ Tổng quan | Đơn hàng | Kiosk ]

Tổng quan
[ Hôm nay | 7 ngày | Tháng này | Tuỳ chọn: từ __ đến __ ]            [Làm mới]
┌ Doanh thu ┐ ┌ Tổng đơn hàng ┐
┌ Tiền mặt ┐ ┌ Chuyển khoản ┐ ┌ Thẻ tín dụng ┐ ┌ Xu ┐
Biểu đồ doanh thu   (một cột mỗi ngày; chọn một ngày thì mỗi cột là một giờ)
Bảng thống kê       Ngày | Đơn | Tiền mặt | Chuyển khoản | Thẻ | Xu | Doanh thu | + dòng Tổng

Đơn hàng
[khoảng ngày] [Tất cả | Đã trả | Chưa trả] [Mọi hình thức | Tiền mặt | Chuyển khoản | Thẻ | Xu] [tìm: số thẻ, món]
Giờ | Thẻ | Món | Tổng | Thực thu | Hình thức | Thanh toán | Nhận món | Hóa đơn
bấm một dòng → chi tiết                                             ‹ trang 1/4 ›

Kiosk
đúng các mục của popup Settings → Kiosk, kèm Khôi phục mặc định / Lưu
```

## History (owner decision 2026-12-04: keep it)

- Before an expired session is purged, each of its paid orders is copied, in the same transaction,
  into a new table `sales_history` with what the dashboard needs and nothing about the guest: order
  id, time, pickup card, lines (item name, quantity, menu options, subtotal), total, charged
  amount, method, discounts, fulfillment, table, invoice print state, shop order slug. No session,
  member or note. Overview and Order management read live and kept orders together, each order once.
- Unpaid orders are not kept: the unpaid count and list cover only what is still stored.
- A copy of the database taken 2026-12-04 10:14 (948 orders, 140 paid, none purged yet from
  04/11 on) is in `.runtime/backup-sales-history-2026-12-04/`. When the change goes live, paid orders
  in that copy that are no longer stored are filled into `sales_history` once. The copy holds guest
  data and is deleted after that, once the owner has seen the totals.

## Where staff open it (owner decision 2026-12-04)

Somewhere else than the guest screen: another tab or window, or another computer. The guest page
keeps running. So the dashboard never opens `/` by itself or links to it (that could start a second
kiosk client), and the idle lock only returns to the code gate.

## Definitions

- **Day and hour:** `created_at` converted to `Asia/Ho_Chi_Minh`. The presets follow the same clock. "7 ngày" is today and the six days before; "Tháng này" is from the 1st to today.
- **Counted order:** `payment_status == "paid"`. Anything else (including a later refund state) is not
  in any total; the Overview shows the number of unpaid orders of the period as a small note.
- **Doanh thu:** the sum of `payment.amount_vnd` (what was charged, after discounts). An order staff
  marked paid by hand has none: `payable_vnd`, else `total_vnd`.
- **What the totals are:** what the kiosk saw. A refund or cancellation at the shop after payment,
  or a payment made after the kiosk stopped looking (about 45 minutes), is not in them. The Overview
  says so in one line.
- **Tổng đơn hàng:** the number of counted orders.
- **Method:** the shop's method when the order stored it: `cash` Tiền mặt, `credit-card` Thẻ tín
  dụng, `bank-transfer` Chuyển khoản, `point` Xu. Older orders: `payment_method == "xu"` is Xu,
  `"vietqr"` or missing is Chuyển khoản. To store it, the paid branch of `MerchantClient.payment`
  adds the shop's `paymentMethod` to the payment it returns (builder's call: the one change to the
  payment path; nothing else reads it). So a kiosk order paid at the counter in cash or by card, if
  the kiosk sees it, counts in the right tile; today both tiles would show 0.
- **Test orders:** nothing marks them. Paid test orders are in the totals.

## Server

- New module `trendcoffee/dashboard.py`: read-only queries and totals. No writes, no merchant calls.
  The `sales_history` copy is written where the purge happens (`Service.new_session`).
- `GET /api/staff/dashboard/overview?from=YYYY-MM-DD&to=YYYY-MM-DD` (staff). Returns `from`, `to`,
  `group` (`day`, or `hour` when `from == to`), `totals` (revenue, orders, per method orders and
  revenue for `cash`, `bank`, `card`, `xu`), `unpaid_orders`, `rows` (one per day or hour of the range,
  zero ones included, same fields) and `generated_at`.
- `GET /api/staff/dashboard/orders?from&to&paid=all|paid|unpaid&method=all|cash|bank|card|xu&q&page` (staff).
  Newest first, 50 a page, with the total count. `q` matches the pickup card number or an item name,
  without accents. Each order: time, card, lines (name, quantity, options, note, subtotal), total,
  charged amount, method, paid, payment state, fulfillment and table, invoice print state, voucher
  discount, points used, member label (a first name or a masked label, as stored), shop order slug.
  No tokens, QR images, session ids or member slugs.
- A range is inclusive, `from <= to`, at most 366 days; otherwise `invalid_date_range` (400).
- `GET /dashboard` (and `/dashboard.html`) serves the built `dashboard.html` with the CSP nonce
  filled in, like `/`.

## Frontend

- `frontend/dashboard.html` and `frontend/src/dashboard/` (entry, app, three views, CSS of its own);
  Vite builds both entries into `trendcoffee/static/`. React, TypeScript, Tailwind and the existing
  `ui/` components; **no new package**. The chart is hand-drawn SVG, with the value readable on
  hover/tap and in the table.
- It imports the existing `index.css` and `PreferencesProvider`, so it follows the kiosk's language
  (new strings go to `translations.ts`) and theme. It scrolls like a normal page.
- **Staff code gate:** nothing is shown or fetched before the code is accepted
  (`api.checkStaffCode`). The code stays in memory only; a reload asks again. A refused request goes
  back to the gate. **Khóa** locks at once; 5 minutes without a touch, click or key also locks, so an
  unattended window does not keep showing revenue. The gate is on even when `TREND_STAFF_PROMPT=off`.
- No on-screen keyboard (the computer or phone that opens it has its own). The layout works from a
  phone's width to a desktop's; wide tables scroll sideways.
- Overview refreshes on request and every 60 s while it is the open tab.
- **Kiosk tab:** reuses `KioskTimingSettings` with a new optional `staffCode` prop: when given, the
  component uses it and hides its own code field. Without the prop (the popup at `/`) nothing changes.

## Verification

- `tests/test_dashboard.py`: totals, day boundaries at Vietnam midnight, missing
  `payment_method`, zero rows, filters, paging, range errors, staff refusal, the page's nonce, the purge keeping paid
  orders without guest data, no order counted twice.
- Vitest: the gate, presets, table and chart from one response, the `staffCode` prop (and the popup
  unchanged without it).
- Frontend `typecheck`, `lint`, `format:check`, `build`; a browser look at `/dashboard` and at `/`.
- Overview totals for one real day checked by hand against the database.

## Constraints on the work

- `api.py`, `api.ts`, `translations.ts` and the built files carry other sessions' uncommitted changes:
  add to them, never revert or reformat.
- `npm run build` removes `trendcoffee/static/kiosk-assets` first, and an API restart loads every
  uncommitted change. Both happen only after checking the kiosk's status and what else changed, and
  the owner is told before the restart.

## Left to the builder

Component split, exact spacing and colours (within the kiosk's palette), the chart's axis scale, empty
and error texts.
