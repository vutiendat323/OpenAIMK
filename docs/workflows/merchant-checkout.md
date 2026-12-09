# Merchant checkout and multiple drinks

The kiosk launcher and project MCP configuration enable `TREND_MERCHANT_ENABLED=1`. Direct `trendcoffee serve` remains local unless that variable is set. Set it to `0` before starting the launcher for local-only operation. Environment changes require restarting the relevant service/MCP process.

## Customer flow

1. For preferences/recommendations, reason over the full catalog supplied to native sessions, or read MCP `get_menu()` without a query. Select suitable actual item IDs and display them with `kiosk_menu(item_ids=[...])` / `get_menu(item_ids=[...])`. Literal keyword overlap is unnecessary. For named drinks, queries remain a convenience: resolve all requested drinks independently. Uncertain results include the full `catalog`; review it before concluding no item fits. Ask briefly only when the intended specific drink remains unclear.
2. Add all resolved lines in one `kiosk_cart(action="add", lines=[...])`, or pass all lines to MCP `checkout_order`. Batch validation is atomic; quantities/options/notes remain attached to each item. `lines[].note` holds an optional item request (300 characters); `order_note` holds a whole-order request (1000 characters). Native voice uses `kiosk_order_note` for the latter. Distinct notes keep otherwise identical cups separate. Existing cart rows have stable keys while editing. Notes travel to merchant item `note` fields and the exact kiosk order description.
3. Once requested drinks and fulfillment are known, place the cart immediately with `kiosk_checkout` or `POST /api/checkout` (`checkout_order` for MCP). For `at_table` without a customer-specified table, select the first `status=available` table in the live merchant list. Touch selection fills the table input; native fulfillment selects it on the server; direct checkout/draft resolves it when `table_label` is omitted. Preserve explicit table choices and the durable selection on checkout retries. No available table or failed live data blocks automatic selection; offer takeaway for the customer to choose. The initial order request or the single **Thanh toán** button authorizes checkout without a second confirmation or payment-method selection. Product/table questions and browsing do not place orders or reserve tables.
4. Create one merchant order, retain its reference, retrieve its payment QR and show the original image. Customers scan using their bank app. Payment polling reads only that guest's stored merchant reference.
5. Hide QR after expiry/cancellation/payment. Expiry hides the image but allows two minutes of reconciliation polling plus manual refresh. Only merchant evidence marks the merchant payment paid.
6. When configured, the independent [invoice worker](invoice-printing.md) waits for merchant payment completion and the official PDF, then prints once. Closing the page or ending the voice session does not cancel the print job.

All customer surfaces are inline: product options, cart, order/QR and progress. There are no review, success, payment or reset dialogs/sheets. The returned payment is rendered immediately; polling starts three seconds later instead of delaying QR display with another GET. A next-guest action clears the screen directly. An idle notice does not block interaction. The text-chat shortcut and the entire support/preferences panel have been deleted, including their frontend state, API wrappers and styles.

The order rail stays on the right at desktop, tablet and phone sizes. Product rows
show centered thumbnails, names, unit prices and quantity controls; totals multiply
unit price by quantity. Click a product thumbnail/name to expand its note editor;
the removal icon stays visible beside quantity controls. The order note disclosure
is below the fulfillment caption.
The checkout action and subtotal remain at the bottom while items scroll, with
whole-rail scrolling on short screens. QR/result display expands the available
width (full row on small screens), keeping the original merchant QR readable.
The former floating mobile cart bar is replaced by this persistent rail.

Touch checkout uses one HTTP request containing cart lines, fulfillment and a stable `checkout_id`. Its session-scoped quote/order survives retries; reusing an ID with a different payload fails. Native checkout likewise retains a stable key for the current cart and returns the existing order if checkout is repeated after the cart was submitted. Server pricing and merchant QR validation still run; there is no transcript confirmation grammar or post-quote turn counter.

## Verified public contract

Read-only inspection on 2026-10-17 found these calls in the official [application bundle](https://trendcoffee.net/assets/index-DmriD68d.js) and [payment screen](https://trendcoffee.net/assets/index-DW_5KOyj.js):

- `POST /api/latest/orders/public`: `type` (`take-out`/`at-table`), branch, table slug, `orderItems` containing `variant`, `quantity`, `promotion`, `note`; response reference `result.slug`.
- `GET /api/latest/tables?branch=ba9355f797`: names map to merchant table slugs. Fresh read-only verification on 2026-10-26 confirmed names, slugs, locations and `status` values `available`/`reserved`. HTTP `/api/tables`, MCP `get_tables` and native `kiosk_tables` read this endpoint on every call; optional `table_label` filters one table. Responses include `fetched_at`, counts and `first_available`. Only `available` means free; unknown states remain unconfirmed. `reserved` does not prove someone is seated. Selection is not a reservation and can change afterward. Local-only mode returns `live_tables_unavailable` for status queries and retains manual table entry.
- `POST /api/latest/payment/initiate/public`: `{orderSlug, paymentMethod: "bank-transfer"}`.
- `GET /api/latest/orders/{slug}`: retrieve order data and `payment.qrCode`, `payment.amount`, payment/order status. A slug-only creation response is followed with this GET.

The adapter verifies the merchant reference, item IDs/quantities and subtotal before displaying payment, and checks payment amount/method. When the response includes a branch, it must match the submitted branch. The guest order response observed on 2026-10-19 omits this field; in that case it must echo the exact `Kiosk <local order UUID>` description and fulfillment type sent when creating the order. An explicitly incorrect or null branch still fails validation. It supports merchant PNG/JPEG data images or images fetched from exact merchant-owned hosts, with size/redirect restrictions. It does not generate its own bank account or QR. The 15-minute window comes from the merchant's [payment instructions](https://trendcoffee.net/payment-instructions).

## Staff sign-in (2026-11-26)

With `TREND_MERCHANT_PHONE` and `TREND_MERCHANT_PASSWORD` set (in `.runtime/kiosk.env`), the kiosk
signs in as its staff account "NV kiosk" (role WAITER). It places orders with `POST /orders`
(`owner`/`approvalBy` = the staff slug) and initiates payment with the staff `/payment/initiate`,
because the public route refuses a staff order. Reads, QR, payment polling and invoice export keep
the public routes. A failed sign-in falls back to the public routes. Details and the permission map
are in `docs/research/trendcoffee-system-api.md`.

## Member, points and Xu (2026-11-26)

Since 2026-11-30 Trend opens the Tích điểm sign-in itself (`kiosk_scan`) when the guest
mentions membership; it stays open until the guest says bỏ or closes it (no 60 s timeout).
Since 2026-12-01 a guest may sign in while a placed order waits for payment: that order keeps its
owner, points and voucher, and the member, points and voucher go to the next cart
(`applies_from_next_order`; with no new cart, points and voucher still answer `order_locked`).

Design and live results: `docs/superpowers/specs/2026-11-26-kiosk-loyalty-xu-design.md`.

- **Member.** Before ordering, the guest gives a Trend account phone by voice (`kiosk_customer`) or on
  the on-screen keypad. The staff client searches `GET /user?role=CUSTOMER&phonenumber=` (a substring
  match) and the kiosk keeps only an exact 10-digit match. The label is the given name, else
  "Thành viên ···NNN". The phone is never shown, stored or logged (rejection bodies are masked; the
  Rust monitor masks it in tool calls and spoken lines). A guest with no account orders as before; the
  kiosk never creates accounts.
- **Owner.** The order owner cannot change after `POST /orders`, so the member must be known first.
  The order is placed with `owner` = the member's slug (`approvalBy` stays the staff slug). Points are
  credited on payment: 5 % of the subtotal, for bank transfer and Xu alike.
- **Spending points**: used by default since 2026-12-03 (owner), said once before placing (`points_applied`)
  and shown on Thanh toán, never asked about; the guest refuses with `kiosk_points` cancel or
  "Bỏ đổi điểm". Fixed before any QR, never changed after:
  `POST /accumulated-point/order/{slug}/apply-points {pointsToUse}`. 1 point = 1 đ; the amount is
  capped at min(balance, total − 1,000 đ). `subtotal` falls and `originalSubtotal` stays, so the
  payable amount is `payment.amount` = `subtotal`. Since 2026-11-27 points combine with a voucher
  (see Vouchers). Cancelling the reservation after a QR exists leaves the QR amount unchanged, so the
  kiosk does not allow it. Deleting an unpaid order releases the reserved points.
- **Method** (`method` on `kiosk_checkout` / `kiosk_payment`, or the dock switch). VietQR is the
  default and resets after each placed order. Xu: `POST /payment/initiate {orderSlug,
  paymentMethod: "point", pointPaymentType: "qr"}` (staff route only; without staff sign-in the
  answer is `merchant_xu_unavailable`). The QR is a PNG data image in `payment.qrCode`, like VietQR.
  The guest scans it in the web/app Trend while signed in ("Quét QR trả bằng xu"); Xu comes off that
  account's own wallet, a balance separate from points.
- **Switching.** After a QR, only Xu to VietQR is allowed (the old Xu QR dies). Never a second VietQR,
  and never away from VietQR; a lost switch answer is rechecked and never initiates twice.
- **Vanished order.** An unpaid merchant order may disappear ("Order not found"). The kiosk marks its
  order `cancelled`, stops polling and says so. A paid order is never changed by this.
- **Suggestions.** `kiosk_menu sort=best_sellers` uses the POS top-sell of the last 7 days (cached
  10 min) and returns only the best-selling items to Codex; a member's usual items come from
  `GET /orders?owner=`. Out of scope: account creation, promotions, drink-ready status, stock.

## Vouchers (2026-11-27)

Spec: `docs/superpowers/specs/2026-11-27-kiosk-vouchers-design.md` (live facts and checks at its end).

- **One voucher per order**, chosen in this order: a code the guest typed on screen, else the
  member's group voucher from staff `POST /voucher/order/eligible` (largest %), else the hidden
  voucher (≤ 10 %). Only `percent_order`; `TREND_GROUP_VOUCHERS=0` turns the group path off.
- **Hidden voucher code** (2026-11-28): staff set it in Settings → Kiosk → Voucher ẩn; it shows
  only after the staff code is typed (`GET`/`PUT /api/kiosk/voucher`, staff token, reading
  included). Order of use: the code saved there (`.runtime/kiosk-voucher.json`, next to the
  database; empty = off), else `TREND_HIDDEN_VOUCHER_CODE` (empty = off), else the built-in
  `TestAI2611` (`merchant.py`). A save asks the POS first: an unknown code saves nothing
  (`voucher_not_found`), and the POS's own spelling is kept (its lookup ignores case, but the
  kiosk applies the offer only when the codes match exactly). It applies from the next order.
  The screen line says whether it can apply (inactive, used up, expired, above 10 %, members only).
- **Identity.** A voucher with `isVerificationIdentity: true` (VIP20%TC, NHANVIEN20PHANTRAM,
  vetaumetro) works only on an order owned by a member; the POS refuses it otherwise (`143416`),
  and the kiosk asks for the guest's phone first (`voucher_needs_member`). Not every live voucher
  verifies identity (TestAI2611 does not): since 2026-12-02 a guest without a member may type or
  scan one. The kiosk looks the code up first, then validates it on `/voucher/validate/public`
  with `user: ""` (no voucher use spent; Task 0 of the 2026-12-02 voucher QR plan); the order is
  created under the staff account with the voucher slug. Group vouchers stay member-only.
- **Voucher QR.** The "Quét mã QR voucher" dialog (scan button beside the code field, shown while
  the C920 can read a QR) makes the C920 read a voucher QR. The QR holds the voucher slug (or a
  `…/voucher/<id>` URL); the kiosk looks it up by slug, then by code
  (`/voucher/specific/public`), and applies it as a typed code. A refused QR is looked up once per
  opening. The member keypad and an awaited Xu QR take the camera first (`voucher_scan_busy`). The
  QR text, the slug and a typed code never reach Codex, events, the page or a log.
- **Money.** POS: `subtotal = originalSubtotal − originalSubtotal × % − points` (voucher first). The
  kiosk requires that exact amount (a non-whole discount is not applied; at least 1,000 đ stays to
  pay). A guest-visible voucher is re-validated (`POST /voucher/validate`, 8 s) right before create;
  a refusal places nothing (`voucher_dropped`). A hidden voucher the POS ignores on a non-member
  order is accepted at the listed price.
- **Never more than told.** The kiosk remembers the last total Trend said; a spoken yes whose
  current total is higher places nothing (`total_changed`) and Trend says the new total first.
- **Guest choice.** Off / on / another voucher, by voice (`kiosk_voucher`) or screen, before the QR;
  a declined voucher and a typed code stay for the guest's session.
- **Privacy.** Codex and the page see title and % only; codes are never logged or spoken back.
- **Uses.** A create takes one use; deleting the unpaid order gives it back (live). Whether an
  order the POS drops on its own gives it back is not yet seen.

## Reward campaigns (receipt gift) (2026-12-09, lab)

Spec: `docs/superpowers/specs/2026-12-09-kiosk-reward-campaigns-design.md` (it builds on the receipt-gift spec of the same date). Built in the lab, not live, not committed; one side effect is already live: the 3 campaign tables, the one-live index and one seeded DRAFT ("ORDER TREND AI – 100% TRÚNG QUÀ") exist in the live database since 2026-12-09 15:00, created by the hourly `trendcoffee-menu-sync` timer (`python -m trendcoffee sync-public` builds `Service()`, which calls `Campaigns.seed()`). Harmless (a draft only; old code ignores the tables). The timers `trendcoffee-menu-sync` and `trendcoffee-menu-knowledge` run whatever code is on disk, so any uncommitted schema or seed change reaches the live database within the hour. It replaces the `TREND_GIFTS` receipt gift: once `TREND_CAMPAIGNS=1` is set and the API restarted, managers run it from `/dashboard` → Reward / Marketing, with no further restart.
- **What it is.** A campaign has a name, a schedule (dates, weekdays, hours, shop time), 1 to 6 tiers (`min_vnd`, a multiple of 1,000) and an optional `fallback_percent`. A tier's reward is a gift item (a 0 đ POS staff-menu item) or a voucher of X %. Stock is kept per gift item ("còn N", "vượt N" when over, no limit when empty). Stored states are `draft`, `active`, `paused`, `archived`; the page derives Đã lên lịch / Đang chạy / ngoài khung giờ / Hết hạn / Đã kết thúc from the schedule (an `active` campaign past its end date shows "Hết hạn · bấm Kết thúc để chạy chương trình khác" and still holds the one slot). **One campaign at a time**: `active` and `paused` share one slot, held by a partial unique index in SQLite (`campaign_conflict`, 409). A draft that never gave a gift can be deleted. Once, on the first `Service()` against an empty database with no `seeded` log line (a deleted seed draft does not return), one draft is seeded ("ORDER TREND AI – 100% TRÚNG QUÀ": voucher 15 % from 0 đ, Móc khóa TrendAI from 100,000 đ, Ly TrendAI from 200,000 đ, fallback 15 %); nothing runs until a manager presses Chạy.
- **Owner's master switch:** `TREND_CAMPAIGNS` exactly `1` in `.runtime/kiosk.env` (an API restart, ask first). With it off the page still lists, edits, copies and reports, but nothing is given (even a campaign stored `active`: the order path is exactly as before) and Chạy / Chạy tiếp are refused with `campaigns_disabled` (403); the list says "Tạm ngưng: chưa mở công tắc". `GET /api/staff/campaigns` carries `enabled`.
- **Choosing** (`Service._choose_gift`, once per order, before the POS create): an order that already has `gift` keeps it; else the running campaign (the one `active` row, today inside its dates, weekday and hours) gives the highest tier with `min_vnd` ≤ `total_vnd`, none = no gift. The staff menu is read (`MerchantClient.gift_menu_items`, 3 s per phase, cached 60 s) only for an item tier; an item missing, locked, unreadable or with stock ≤ 0 gives the `fallback_percent` voucher, or no gift without one. Any campaign error means "no gift", never a failed order.
- **Saved gift, why an edit changes no placed order:** `order["gift"]` = `{kind: item|voucher, campaign, tier, product, variant, name, percent}` (+ `fallback: create_refused|unavailable`), saved before the POS create. `validate` and `order_description` re-derive from that saved gift, never from the live campaign, so a manager's save or Chạy/Tạm dừng cannot change an order already placed (pinned by a test). Old lab orders with kind `cup`/`keychain` read as `item`.
- **To the POS:** an item is one extra `orderItems` line at 0 đ (`validate` accepts the order with or without it); a voucher is the sentence `Quà Trend AI 1 voucher {percent}% cho đơn.` in the description. **Refused gift line** (`POST /orders`, not a refused table read): resent once with the fallback voucher saved first (`fallback: create_refused`); with no `fallback_percent` it is resent with no gift and no hidden voucher (ruling: the resend must not change a discount or points already saved on the order; the guest pays list price). The "Merchant checkout … took" log names the gift kind (`gift item`, `gift voucher (create_refused)`).
- **Stock** is counted once, when an order first becomes paid, in the same write transaction (`_save_order`, and `staff_update` for a hand-marked order, through `campaign_store.take_stock`); a re-save, `refund_pending` → `paid` or a create never counts again. Choosing reads the stock without reserving it, so one or two extra gifts can be promised near the end.
- **Hidden voucher** (`TestAI2611`): off exactly when the saved order has a `gift`; an order with no gift (nothing running, off hours, below the lowest tier) gets it as before. While a campaign runs, Settings → Kiosk shows `gift_campaign` ("Tạm tắt khi có chương trình quà đang chạy"). Codex is not told of the gift (`kiosk.py` `codex_result` strips it); the guest page shows it after payment (`GiftReveal`, needs a full build).
- **`TREND_GIFTS`, `TREND_GIFTS_FROM`, `TREND_GIFTS_UNTIL`, `TREND_GIFT_*_PRODUCT` are retired**: not read; the API logs one warning at start when one is set.
- **Report and log:** the report counts paid orders by `gift.campaign` per reward and day (shop time, live `orders` plus `sales_history`, which keeps `gift` since 2026-12-09; older rows have none). The log (`campaign_log`: created, saved, started, paused, resumed, ended, stock_set, seeded) holds changed fields only, never a staff code, member slug or voucher code, and not who (one shared staff code).
- **Code:** `trendcoffee/campaigns.py` (pure rules: validate, schedule, tier, choose), `campaign_store.py` (`Campaigns`, tables `campaigns`, `campaign_stock`, `campaign_log` in `store.py`), `receipt_gift.py` (`gift_menu`, `voucher_sentence`, `gift_note`), `service.py` (`_choose_gift`, `_take_stock`, `_first_paid`), `dashboard.campaign_report`, `hidden_voucher.py`, staff routes in `api.py`, and `frontend/src/dashboard/` (`RewardView.tsx`, `CampaignSheet.tsx`, `CampaignForm.tsx`, `CampaignHistory.tsx`, `campaigns.ts`). Guest side: `frontend/src/giftReveal.ts`.

| Staff route (token) | Does |
|---|---|
| `GET` / `POST /api/staff/campaigns` | list (shown state, stock, `given`, `enabled`) / create a draft |
| `PUT /api/staff/campaigns/{id}` | save (validated; a gift-item check only on Chạy / Chạy tiếp) |
| `POST /api/staff/campaigns/{id}/{action}` | `start`, `pause`, `resume`, `end`, `copy` |
| `PUT /api/staff/campaigns/{id}/stock` | `{product: n or null}` |
| `GET /api/staff/campaigns/{id}/report?from=&to=`, `.../log` | report by reward and day / change log |
| `DELETE /api/staff/campaigns/{id}` | unused drafts only (`campaign_in_use` otherwise) |
| `GET /api/staff/gift-items` | the staff menu's gift items (slug, name, available, `readable`) |

- "Unchanged when no campaign runs" rests on the existing payload pins and the tests named in PROGRESS 2026-12-09, not on a live comparison. The three source PNGs in `frontend/public/` are copied into `trendcoffee/static` by the next build unless moved or deleted first.
- **Owner gates before the first Chạy on the live kiosk (PROGRESS 2026-12-09 has the detail; the page's confirm dialog lists (a) and (b)):** (a) the paid path of a POS order with a gift line was never run live: take one real gift order of 100,000 đ or more through VietQR (and Xu if offered), check the invoice shows the gift line at 0 đ and how the chef ticket shows it; at least initiate a QR on a gift order and delete it unpaid; if `/payment/initiate` refuses after the create there is no fallback (`review_required`, no QR). (b) Every voucher the campaign prints must exist first (the 15 % one for the seed): percent type, NO cap (`payable` accepts only the exact percentage; a capped one gives `merchant_order_mismatch` / `review_required`, no QR, a use consumed), every drink variant, both payment methods, uses and dates. (c) One timed read-only `gift_menu_items()` on the live POS (the log shows "gift menu X.XX"); it times one read only, see the staff-menu note below. (d) Tell staff the hidden voucher is suspended while a campaign runs (Settings → Kiosk shows `gift_campaign`). That Settings line, like the guest pop-up, needs the full `npm run build` (owner's yes): the shipped bundle (built from HEAD) has no text for `gift_campaign`, so until then staff see a blank status line while a campaign runs and guests no on-screen reveal (the gift still prints on the POS ticket). Tell staff verbally or ship the full build before the first Chạy: the owner's call. (e) The best-seller badge can go to the gift products if they enter the weekly top 5 (`_rank_best_sellers`); owner decision.

**Go-live notes (campaigns):**
- **Rollback with gift orders in flight is unsafe.** Old code's `validate` requires the exact expected description, so after a restart on old code an unpaid or not-yet-printed gift order fails with `merchant_order_mismatch`. Procedure: press Tạm dừng / Kết thúc (or remove `TREND_CAMPAIGNS` and restart), wait until no unpaid gift order and no waiting print job remain, then roll back. Old code reading the new tables is safe.
- **Ship order.** A dashboard build before the API restart only shows an error; an API restart before the dashboard build leaves managers unable to press Chạy (safe). The guest pop-up and the Settings → Kiosk `gift_campaign` line need the full guest build.
- **An expired `active` campaign keeps the one-live slot** until a manager presses Kết thúc (another Chạy fails with `campaign_conflict`; auto-archive is the owner's call).
- **Refunds and the report.** A refunded gift order keeps its stock count but leaves the report and `given` (the report counts `payment_status == "paid"`), so "còn N" can fall one more than "đã tặng" explains.
- **Staff-menu read per checkout.** Each item-tier checkout adds one staff-menu read (cached 60 s; failures not cached): while the staff menu is slow but `POST /orders` works, a checkout of 100,000 đ or more can wait up to 3 s (`GIFT_MENU_TIMEOUT`) before the fallback voucher. Gate (c) times one read only: time it on the live POS before the first Chạy.

## Retry and recovery

The local quote has one durable order record. Creation is claimed before the network POST; repeating the same quote never creates another merchant order. If creation response is lost, `uncertain` requires staff reconciliation. Once a merchant reference exists, read-only refreshes can recover QR/status; they never create a replacement order or repeat payment initiation. Mismatched amounts/items require staff review and suppress QR. Concurrent delayed reads cannot overwrite merchant-verified paid status.

## Validation boundary

Automated HTTP and browser checks use isolated databases and `httpx.MockTransport`; they send no real merchant orders or payments. Public GETs and frontend code inspection verify the observed contract, not a completed merchant checkout. A permitted live order, actual QR decoding in a bank app, and real settlement remain field acceptance steps.
