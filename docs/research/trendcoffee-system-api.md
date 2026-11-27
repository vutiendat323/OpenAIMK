# Trend Coffee merchant system API — WAITER account (2026-11-26)

These findings come from a read-only discovery run at about 13:50 on 2026-11-26. The SPA at
`https://trendcoffee.net/system/` loads `/assets/index-CIhYwgmF.js` plus 181 lazy chunks. All 271
API calls below were extracted from that code. Live calls used the kiosk's WAITER account. Apart
from `POST /auth/login`, the first pass sent only GETs. A second pass, approved by the owner,
checked writes; see "Write permissions" below. One test order was created there and deleted again,
and nothing was printed.
Credentials and tokens are not stored here. The first Codex attempt had no network access (DNS
failure), so it made no live calls.

## Auth

- Base URL `https://trendcoffee.net/api/latest`. The same base serves the public routes the kiosk already uses.
- `POST /auth/login` with `{"phonenumber": "<10 digits>", "password": "..."}` returns
  `result.{accessToken, expireTime, refreshToken, expireTimeRefreshToken}`.
- Every staff call sends the header `Authorization: Bearer <accessToken>`. No cookies are used.
- The access token is a JWT that lives **1 h**. Its claim `scope` is a JSON string:
  `{"role":"WAITER","permissions":["CUSTOMER","MENU","ORDER","REPORT","TABLE","ORDER_BY_KITCHEN_AREA"]}`.
  The refresh token is a JWT that lives **9 h**.
- Refresh: `POST /auth/refresh` with `{refreshToken, accessToken}` returns a new pair. On a 401, the SPA retries once after refreshing.
- The account is **"NV kiosk"** (role WAITER, profile slug `b4fba78ee7`, branch `ba9355f797` "Chi nhánh 1").
  Role slug `723bd4b763`. The role has 14 authorities: VIEW_CUSTOMER, EDIT_CUSTOMER, ADD_CUSTOMER, VIEW_MENU,
  VIEW_ORDER, VIEW_ORDER_BY_KITCHEN_AREA, DELETE_ORDER, CHANGE_PAYMENT_METHOD, EXPORT_QR_PAYMENT,
  EXPORT_INVOICE, REPORT_REVENUE, REPORT_PRODUCT, ADD_MANY_TABLE, EDIT_STATUS_TABLE.
- Roles defined in the SPA: SUPER_ADMIN, ADMIN, MANAGER, STAFF, WAITER, CHEF, CUSTOMER. In the SPA, a
  WAITER may only take payment by CASH or CREDIT_CARD.
- Error body: `{statusCode: <app code, e.g. 143404>, message, path, method, timestamp}`. The HTTP status
  can be 400 even when the message means "not found".

## Live GET results with the WAITER token (2026-11-26)

| Result | Endpoints |
|---|---|
| **200** | `/auth/profile`, `/orders` (list), `/orders/{slug}`, `/chef-order`, `/chef-area/?branch=`, `/tables?branch=`, `/menu/specific?branch=&date=`, `/products`, `/notification`, `/printer/events`, `/revenue/branch/{branch}`, `/product-analysis/top-sell/branch/{branch}`, `/user`, `/role`, `/role/{slug}`, `/authority-group`, `/feature-flag`, `/feature-flag-system/group`, `/catalogs`, `/sizes`, `/branch`, `/card`, `/card-order`, `/gift-card`, `/balance/analysis`, `/point-transaction`, `/banner`, `/acb-connector` |
| **403** | `/system-config`, `/logger`, `/voucher`, `/promotion`, `/branch-config/branch/{b}`, `/payment/qr/point`, `/printer-connector/branch/{b}`, `/invoice-area/branch/{b}`, `/product-chef-area`, `/campaign/`, `/static-page`, `/user/statistics` |
| **500** | `/tables/locations` (server error) |
| 400 | `/voucher/specific/public?code=X` ("Voucher not found", as expected) |

## Write permissions of WAITER (2026-11-26, about 14:00, owner-approved)

**No-effect permission check.** Each write was sent with an empty body or a slug that cannot exist,
so nothing was created or changed. A 403 means forbidden. A 400/404/422 means the request got past
the role guard.

| Allowed (failed only on data) | Forbidden (403) |
|---|---|
| POST `/orders`, PATCH `/orders/{s}`, PATCH `/orders/{s}/complete`, PATCH `/orders/{s}/voucher`, POST `/orders/{s}/call-customer-to-get-order`, DELETE `/orders/{s}`, DELETE `/order-items/{s}`, PATCH `/order-items/{s}/note`, POST `/payment/initiate` (bank-transfer/cash/…), PATCH `/tables/{s}/status`, PATCH `/chef-order/{s}` (`pending/accepted/rejected/completed`), PATCH `/chef-order-item/{s}` (`in-progress/completed`), POST `/user` (new customer, phone required), POST `/accumulated-point/order/{s}/apply-points`, POST `/promotion/{s}` (guard passed; not used) | POST `/voucher`, PATCH `/user/{s}`, GET `/promotion`, GET `/voucher` (list) |

- POST `/order-items` with an empty body hung for more than 15 s (timeout). The latest orders were
  checked afterwards and nothing stray had been created.
- POST `/invoice/export` with an empty body returned a PDF (HTTP 200). It was not printed.

**Real round trip on production.** One test order was created, edited and deleted:

1. POST `/orders` → **201**, status `pending`, subtotal 7,000. Payload: `{type:"take-out", timeLeftTakeOut:0, deliveryTo:"", deliveryPhone:"", table:"", branch, owner:<customer or staff slug>, approvalBy:<staff slug>, voucher:null, description, orderItems:[{quantity, variant, promotion, note}]}`. This is the same shape as `/orders/public` plus `owner`/`approvalBy`. The test used 1 × "Trái Cây Đóng Hộp", with description "TEST AI KIOSK - XOA NGAY".
2. GET `/orders/{slug}` → `chefOrders: []`, `payment: null`, owner and approvalBy = NV kiosk.
   **An unpaid order creates no chef ticket and no printer event.** Chef orders appear only after
   payment (real order 36698: created 13:51:09, paid 13:51:12, chef order 13:51:24).
3. PATCH `/order-items/{s}/note` → 200.
4. DELETE `/orders/{slug}` → **200** "Order deleted successfully"; a GET afterwards → 400 "Order not found". No printer event.

**Vouchers for a cart.** POST `/voucher/order/eligible` (staff) and `/voucher/order/public/eligible`
both accept `{orderItems:[{quantity, variant}], branch, user, minOrderValue, page, size, hasPaging}`
and return 200 with a paged list. The list was empty for a sample cart at 14:00. POST
`/voucher/validate` needs a voucher `slug`.

**Customers.** `GET /user?role=CUSTOMER&phonenumber=` finds a customer (2,312 in total).
`GET /orders?owner=<slug>` returns their orders. `GET /accumulated-point/user/{slug}/points` returns
their points. `.../history` needs a `types` query param.

## Useful for the kiosk

| Need | Endpoint | Notes (verified live) |
|---|---|---|
| Kitchen progress of one order | `GET /orders/{slug}` (**public, no token**) | Contains `chefOrders[].{status, slug}`. Chef order status is `pending / accepted / completed / rejected` (SPA enum). The public route already returns this, so it works without a staff login. |
| Per-drink kitchen state | `GET /chef-order?chefArea=b4ca955b9d&page&size&hasPaging=true` (staff) | Items carry `status`, `order.{slug, referenceNumber, status, table}`, `chefOrderItems[].{status, orderItem.variant.product.name}` (item status `pending / in-progress / completed`), `printerChefOrders[].status`, `printerLabels[].status` (`pending / printing / printed / failed`). `GET /chef-order/specific/{slug}` returns a single chef order. Branch areas: "Quầy BAR" `b4ca955b9d` (+1 more). |
| Order list / reconcile | `GET /orders?branch=&page&size&hasPaging=true&order=DESC[&status=]` | Order status: `pending / shipping / failed / completed / paid`. Payment carries `statusCode / statusMessage` (`initiate / completed / cancelled`), plus `owner`, `approvalBy`, `table`, `invoice`. |
| Printer failures (invoice/label/chef) | `GET /printer/events?branch=&page&size&hasPaging=true` | Events such as "In hóa đơn lỗi" (`invoice-failed-printing`, `retryStatus`, `metadata.order`). There are 42,717 events in total, and the kiosk account receives them. |
| Tables | `GET /tables?branch=` | 100 tables, each `{name, location, status, slug}`. Same data as the public route. |
| Menu of the day | `GET /menu/specific?branch=&date=` | The staff version of the public `/menu/specific/public`. |
| Notifications | `GET /notification?receiver=<user slug>&page&size&hasPaging=true` | None for the kiosk account yet. Firebase device token register exists (not called). |

The public routes the kiosk already uses are `GET /tables`, `GET /orders/{slug}`,
`POST /orders/public`, `POST /payment/initiate/public`, `GET /voucher/specific/public` and
`POST /invoice/export/public`. They need no token. See `trendcoffee/merchant.py`.

## Security observations (for the shop owner, not acted on)

- WAITER can list **all 2,336 user accounts** with their contact fields (`GET /user`). It can also
  read user accounts, the ACB QR-payment connector config (`GET /acb-connector`: provider, owner
  number, beneficiary; no secret key seen) and branch revenue. This is broad access for a kiosk
  account. If the kiosk ever logs in, its token should be guarded like a staff password.
- The password follows the pattern "phone number + one letter". It was shared in chat and with Codex,
  so it should be changed.

## All endpoints in the SPA (method, path relative to the base)

The list was extracted from the JS. `${x}` stands for a slug. "Live" status is in the table above.

- auth: POST `/auth/login`, `/auth/refresh`, `/auth/change-password`, `/auth/register/{initiate,resend,complete}`, `/auth/forgot-password/{initiate,confirm,resend,change}`, verify email/phone routes; GET/PATCH `/auth/profile`; PATCH `/auth/upload`; DELETE `/auth/delete-account`
- orders: GET/POST `/orders`; GET/PATCH/DELETE `/orders/${e}`; PATCH `/orders/${e}/complete`, `/orders/${e}/voucher`, `/orders/${e}/re-print-failed-invoice-printer-jobs`; POST `/orders/${e}/call-customer-to-get-order`; GET/POST `/orders/public`; DELETE `/orders/${e}/public`; PATCH `/orders/${e}/voucher/public`; GET `/orders/delivery/{direction,distance-and-duration,location/${e},address/suggestion/${t}}`
- order items: POST `/order-items`; PATCH/DELETE `/order-items/${e}`; PATCH `/order-items/${e}/note`
- kitchen: GET/POST `/chef-order`; GET `/chef-order/specific/${e}`; PATCH `/chef-order/${e}`, `/chef-order-item/${e}`, `/chef-order/${e}/re-print-failed-{chef-order,label}-printer-jobs`; `/chef-area` CRUD and `/chef-area/${e}/printer[s]` (+ ping/toggle); `/product-chef-area` (GET, POST multi, DELETE)
- payment / invoice: POST `/payment/initiate`, `/payment/initiate/public`, `/payment/${e}/export/auto`; GET `/payment/qr/point`, POST `/payment/qr/point/pay`; POST `/invoice/export`, `/invoice/export/public`, `/invoice/export/temporary`, `/invoice/export/temporary/auto`; `/invoice-area` CRUD + printers; `/printer-connector` CRUD; GET `/printer/events`
- tables: GET/POST `/tables`, POST `/tables/bulk`, PATCH `/tables/${e}`, PATCH `/tables/${e}/status`, DELETE `/tables/${e}`, GET `/tables/locations`
- menu / products: `/menu` CRUD, `/menu/${e}/clone`, `/menu/${e}/copy-items`, GET `/menu/specific`, `/menu/specific/public`; `/menu-item` CRUD + bulk/lock; `/products` CRUD + images/upload/export/import-template/multi; `/variants`; `/sizes`; `/catalogs`
- vouchers / promotions: `/voucher` CRUD + bulk/time/payment-method; POST `/voucher/validate[/public]`, `/voucher/validate/payment-method[/public]`, `/voucher/order[/public]/eligible`; GET `/voucher/specific[/public]`; `/voucher-group`, `/voucher-product`, `/voucher-user-group/bulk`; `/promotion` CRUD; `/applicable-promotion`
- customers / loyalty: `/user` CRUD + role/reset-password/toggle-active/language/export/statistics/revenue/account, birthday trigger; `/user-group`, `/user-group-member`; `/membership-card`; `/accumulated-point/*`; `/point-transaction` (+ export, analysis); `/card`, `/card-order` (+ payment initiate, cancel, export), `/card-order-revenue`; `/gift-card` (+ use)
- reports: GET `/revenue`, `/revenue/branch/${b}` (+ export, export-pdf), PATCH `/revenue/branch/latest`, GET `/revenue/from-branch-revenue`; `/product-analysis/top-sell[/branch/${b}]` (+ export, refresh); GET `/balance/analysis`
- system: `/branch`, `/branch-config`, `/system-config`, `/feature-flag[-system]`, `/role`, `/permission/bulk`, `/authority-group`, `/banner`, `/static-page`, `/campaign`, `/acb-connector`, `/logger`, `/notification` (+ read, firebase device token), POST `/trackings`
