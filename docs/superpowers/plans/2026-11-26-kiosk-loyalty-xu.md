# Kiosk member points, Xu payment and best sellers — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trend serves a guest like the counter employee "NV kiosk". A member gives a phone number
(voice or on-screen keypad) before ordering, and the order is placed under the member so they earn
points; the member may spend points on it. Any guest may pay by VietQR or by Xu. Trend suggests this
week's best sellers and a member's usual drinks.

**Architecture:** `MerchantClient` (`trendcoffee/merchant.py`) gets member, points, best-seller and Xu
calls on the staff token from phase 1 (`StaffLogin`). `Service` (`trendcoffee/service.py`) carries
`member`, `points_used` and `payment_method` from the quote to the order and through
`_send_merchant_steps`: create → apply points → fetch → initiate. `InteractionHost`
(`trendcoffee/kiosk.py`) holds the guest's member, points choice and method next to the cart, as it
already holds the cart. It exposes the new Codex tools and the page commands, and the frontend shows
the keypad, the points switch and the VietQR | Xu switch.

**Tech Stack:** Python 3.12, httpx (`MockTransport` in tests), FastAPI, pytest; React 19/TypeScript,
Vitest.

**Spec:** `docs/superpowers/specs/2026-11-26-kiosk-loyalty-xu-design.md`. Read it fully, including
"Live verification results" at its end; those results fix the rules below.

## Global Constraints

- Never call the real shop in tests: `httpx.MockTransport` only (`tests/test_merchant_staff.py` shows
  the staff fake).
- The phone number, token and password are never logged, never sent to the screen, never in a tool
  result. Codex sees a phone number only when the guest speaks it (tool argument). The monitor masks
  it: `scripts/kiosk_sessions.py` shows `···` + the last 3 digits.
- A phone number is valid only as 10 digits matching `^0[35789]\d{8}$`, after removing spaces, dots
  and dashes and turning a leading `+84` or `84` into `0`. A member matches only when the merchant's
  `phonenumber` equals it exactly (the merchant search matches substrings).
- Member label: the last word of `firstName` when present (the Vietnamese given name), else
  `"Thành viên ···" + last 3 digits`. Never the surname or the number.
- 1 point = 1 đ. `points_used` ≤ member points and ≤ the order's listed total. `"all"` means
  `min(points, total)`.
- Points and payment method are fixed when the QR appears. After that, the only change allowed is Xu →
  VietQR (a replaced Xu QR is refused when scanned; a replaced VietQR cannot be).
- `payment_method` values on the kiosk side are `"vietqr"` and `"xu"`. On the merchant they map to
  `"bank-transfer"` and `{"paymentMethod":"point","pointPaymentType":"qr"}`.
- No account creation (`POST /user` is never used). No vouchers, promotions, chef status or stock.
- Commit only when the owner asks (CLAUDE.md). Never commit other sessions' hunks: the shared tree has
  uncommitted work in `kiosk.py`, `service.py`, `kiosk_agents.md`, frontend files and others.
- Style: Ruff (100 columns), Prettier (single quotes, no semicolons, 100 columns). Domain failures use
  `ServiceError(code, status)`.

## Review Focus

1. **Spoken numbers in other forms** ("không chín sáu…" transcribed with spaces, "+84 912 000 185",
   "0912.000.185") are normalised to one number before the lookup. Test in Task 1:
   `test_phone_forms_are_normalised`.
2. **Points larger than the cart, or a cart change after points were set.** The points are clamped to
   the new total at checkout, never sent above it. Test in Task 2:
   `test_points_are_clamped_to_the_total_at_checkout`.
3. **A new guest after a member.** The member, the points and the method are gone (privacy). Test in
   Task 3: `test_a_new_guest_never_inherits_the_member`.
4. **The merchant deletes an unpaid order** ("Order not found", seen live 2026-11-26). Polling stops and
   the order reads `cancelled`, not `unavailable` forever. Test in Task 2:
   `test_a_vanished_merchant_order_is_cancelled_once`.
5. **Staff sign-in down while a member is set.** The order is placed on the public route, the member
   is not attached, and the result says so: `member_attached: false`. It never claims points. Test in
   Task 2: `test_a_member_order_without_staff_sign_in_says_no_points`.

---

### Task 1: Merchant member, points, best sellers and Xu calls

**Files:**
- Modify: `trendcoffee/merchant.py`. Edit `MerchantError`, `MerchantClient._request` (keep the
  merchant `message`), `create`, `initiate`, `payable` and `payment`, and add the new methods.
- Test: `tests/test_merchant_loyalty.py` (new). Reuse `Shop`-style fakes from
  `tests/test_merchant_staff.py`.

**Interfaces:**
- Consumes: `StaffLogin`, `MerchantClient._staff_request` (phase 1).
- Produces:
  - `normalize_phone(text: str) -> str`: module function; raises `ServiceError("invalid_phone")`.
  - `MerchantClient.find_member(phone: str) -> dict | None`: returns `{"slug": str, "label": str, "points": int}`.
    Raises `MerchantError("merchant_staff_required")` when not signed in.
  - `MerchantClient.usual_items(slug: str, catalog_ids: set[str], limit: int = 3) -> list[str]`.
  - `MerchantClient.best_sellers(days: int = 7) -> list[str]`: product ids, most sold first, cached
    600 s.
  - `MerchantClient.apply_points(order: dict, points: int) -> None`.
  - `MerchantError.reason: str`: the merchant's `message`, "" when unknown.
  - `create(order, catalog, voucher=None)` sends `owner = order["member"]["slug"]` when the order has
    a member and staff is signed in.
  - `initiate(order)` follows `order.get("payment_method", "vietqr")`.
  - `payable(remote, order)` and `payment(remote, order)` accept points and Xu.

- [ ] **Step 1: Write the failing tests** in `tests/test_merchant_loyalty.py`:
  - `test_phone_forms_are_normalised`: `"0912 000 185"`, `"0912.000.185"`, `"+84 912 000 185"`,
    `"84912000185"` → `"0912000185"`; `"12345"` and `"0169000185"` raise `ServiceError("invalid_phone")`.
  - `test_a_member_matches_only_the_exact_number`: the fake `/user` returns two users,
    `0912000185` and `0912000189`. `find_member("0912000185")` returns the first; `"0912000180"`
    returns `None`. The request had `role=CUSTOMER` and the Bearer token.
  - `test_the_member_label_is_the_given_name_or_masked`: `firstName "Nguyễn Văn An"` → `"An"`;
    empty `firstName` → `"Thành viên ···185"`; `points` comes from `accumulatedPoint.totalPoints`
    (missing → 0).
  - `test_usual_items_are_the_most_ordered_drinks_still_on_the_menu`: the `/orders?owner=` fake has
    20 orders. The returned ids are the 3 variant slugs with the highest summed quantity that are in
    `catalog_ids`, most first.
  - `test_best_sellers_sum_the_daily_rows_by_product`: rows `(productA, 5, day1)`,
    `(productB, 4, day1)` and `(productB, 3, day2)` give `["productB", "productA"]`. A second call
    within 600 s makes no request. The query has `startDate` 6 days before today, `endDate` today and
    `type=day`.
  - `test_points_are_applied_with_the_staff_token`: `apply_points(order, 1000)` posts
    `{"pointsToUse": 1000}` to `/accumulated-point/order/<slug>/apply-points` with Bearer.
  - `test_xu_is_initiated_as_point_qr`: with `order["payment_method"] == "xu"`, `initiate` posts
    `{"orderSlug": slug, "paymentMethod": "point", "pointPaymentType": "qr"}` to `/payment/initiate`.
    Without staff it raises `MerchantError("merchant_xu_unavailable")`.
  - `test_payment_checks_the_method_and_the_amount_after_points`:
    - VietQR expects `paymentMethod == "bank-transfer"`; Xu expects `"point"`. The other value raises
      `merchant_payment_mismatch`.
    - With `points_used=1000` on a 7,000 order, `payable` is 6,000 when the remote has `subtotal`
      6,000 and `accumulatedPointsToUse` 1,000.
    - A remote `subtotal` of 7,000 with `points_used=1000` raises `merchant_order_mismatch`. This is
      the live case where the QR still asks 6,000 after a cancel.
  - `test_the_member_is_the_owner_of_a_staff_order`: `create` posts `owner == member slug` and
    `approvalBy == staff slug`.
  - `test_a_rejection_keeps_the_merchant_reason`: a 400 `{"message": "Order not found"}` raises a
    `MerchantError` with `http_status == 400` and `reason == "Order not found"`.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_merchant_loyalty.py`. Expected: FAIL
  (missing names).

- [ ] **Step 3: Implement the interfaces above** in `trendcoffee/merchant.py`.
  - Member and points calls go through `_staff_request`. `(False, None)` becomes
    `MerchantError("merchant_staff_required")`.
  - Best sellers: `GET /product-analysis/top-sell/branch/{BRANCH}` with
    `type=day&startDate&endDate&page=1&size=100&hasPaging=true`, summed by `product.slug`.
  - Usual items: `GET /orders?owner={slug}&page=1&size=20&hasPaging=true&order=DESC`, summing
    `orderItems[].quantity` by `variant.slug`.
  - `payable`: `listed = order["total_vnd"] - order.get("points_used", 0)`. Require
    `remote.get("accumulatedPointsToUse", 0) == order.get("points_used", 0)`. The hidden-voucher rule
    stays, applied to `listed`.

- [ ] **Step 4: Run** the new file plus `tests/test_merchant.py tests/test_merchant_staff.py
  tests/test_hidden_voucher.py tests/test_voice_checkout.py`. Expected: all PASS.

### Task 2: Service: member, points and method through checkout; switch; vanished orders

**Files:**
- Modify: `trendcoffee/service.py`: `quote`, `checkout`, `_send_merchant_steps`, `_payment`, new
  `find_member`, `switch_payment`, and `menu_search` (sort `best_sellers`).
- Test: `tests/test_service_loyalty.py` (new). Use the `svc` fixture with a `MerchantClient` on a
  fake shop, as `tests/test_merchant_staff.py` does.

**Interfaces:**
- Consumes: everything Task 1 produces.
- Produces:
  - `Service.find_member(phone: str) -> dict`: returns `{"found": True, "slug", "label", "points",
    "usual_items": [{"id", "name"}]}` or `{"found": False}`. Raises
    `ServiceError("member_lookup_unavailable", 503)` when there is no merchant or no staff sign-in.
  - `Service.checkout(token, lines, fulfillment=None, table_label=None, *, checkout_id,
    order_note="", member=None, points_used=0, payment_method="vietqr")`. `member` is
    `{"slug", "label"}` or `None`. `quote` takes the same three keyword arguments and stores them.
    A retry with different values raises `checkout_changed` (409), as the other fields do.
  - Order fields: `member` (`{"slug","label"}` | absent), `points_used: int`,
    `payment_method: "vietqr"|"xu"`, `merchant.member_attached: bool`, `merchant.points_error: str`
    (only on failure).
  - `Service.switch_payment(token, order_id, method: str) -> dict` (the payment). Allowed only from
    `"xu"` to `"vietqr"` on an unpaid order. Everything else raises
    `ServiceError("payment_method_locked", 409)`.
  - `Service.menu_search(..., sort="best_sellers")` orders items by the merchant's product ranking
    (`item["product_id"]`). Unranked items keep their order after the ranked ones. The top 5 products'
    items get `best_seller: True`. When best sellers fail, items stay unsorted and the result has
    `best_sellers_unavailable: True`.

- [ ] **Step 1: Write the failing tests** in `tests/test_service_loyalty.py`:
  - `test_a_member_order_is_created_under_the_member_then_points_then_qr`: the fake records the call
    order `/orders`, `/accumulated-point/order/<slug>/apply-points`, `GET /orders/<slug>`,
    `/payment/initiate`. The order has `member_attached is True`, `points_used == 1000` and
    `payment.amount_vnd == total - 1000`.
  - `test_points_are_clamped_to_the_total_at_checkout`: with `points_used=50000` on a 35,000 cart, the
    merchant receives `pointsToUse == 35000`, and the stored `points_used` is 35,000.
  - `test_points_without_a_member_are_refused`: raises `ServiceError("points_need_member")`.
  - `test_a_failed_points_call_keeps_the_sale_at_full_price`: the apply call returns 400. The order
    gets a QR for the full total, `points_used == 0` and `merchant.points_error == "merchant_rejected"`.
  - `test_a_member_order_without_staff_sign_in_says_no_points`: login returns 401, so the order goes
    to `/orders/public` and `member_attached is False`.
  - `test_xu_checkout_shows_the_xu_qr`: `payment_method="xu"` initiates `point/qr`, and the payment
    validates with `paymentMethod "point"`.
  - `test_xu_can_switch_to_vietqr_but_not_back`: after a Xu checkout,
    `switch_payment(..., "vietqr")` initiates `bank-transfer` and returns the new QR.
    `switch_payment(..., "xu")` then raises `payment_method_locked`. So does a switch on a paid order.
  - `test_a_failed_xu_initiation_can_still_pay_by_vietqr`: the Xu initiate returns 400. The order has
    no QR and is not paid. `switch_payment(..., "vietqr")` then initiates `bank-transfer` and returns
    a QR. (Spec: "A failed Xu initiation falls back to offering VietQR".)
  - `test_a_vanished_merchant_order_is_cancelled_once`: `GET /orders/<slug>` returns 400
    `"Order not found"`. `payment()` returns `status == "cancelled"` and saves
    `merchant.state == "vanished"`. The next `payment()` makes no merchant request.
  - `test_find_member_returns_usual_items_from_the_menu`: `usual_items` are `{"id","name"}` of
    catalog items. A lookup for an unknown number returns `{"found": False}`.
  - `test_best_seller_sort_ranks_by_product`.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_service_loyalty.py`. Expected: FAIL.

- [ ] **Step 3: Implement.**
  - `_send_merchant_steps`:
    - After the `created` save, set `member_attached` from `remote["owner"]["slug"] == member slug`.
    - If `points_used` and attached: save `merchant.points_applying=True` before the call, then
      `apply_points`. On a `MerchantError` that is not uncertain, reset `points_used` to 0 and record
      `points_error`.
    - Then always fetch before `payment()` when points were applied.
  - `_payment`: a `MerchantError` with `http_status == 400` and `"Order not found"` in `reason` saves
    `merchant.state = "vanished"` and `payment = {"status": "cancelled", "qr_image": None, ...}`. Check
    `vanished` before fetching, so later calls make no request.

- [ ] **Step 4: Run** the new file and the merchant/checkout suite from Task 1 Step 4, plus
  `tests/test_service.py tests/test_invoice_printing.py`. Expected: PASS.

### Task 3: Kiosk host: state, Codex tools, page commands, rules

**Files:**
- Modify: `trendcoffee/kiosk.py`:
  - add fields to `InteractionHost.__init__`;
  - reset them where a new guest resets `self.cart` / `self.order_note`;
  - add them to `snapshot`;
  - add `TOOLS` entries `kiosk_customer` and `kiosk_points`;
  - add `method` to `kiosk_checkout` / `kiosk_payment`;
  - add `best_sellers` to the `kiosk_menu` sort enum;
  - add `"best_seller"` to `MENU_ITEM_MARKS`;
  - add `SCREEN_TOOLS += {"kiosk_customer", "kiosk_points"}`;
  - add branches in `_tool` and the new page actions in `command`;
  - change `public_order` so it drops `member.slug`.
- Modify: the module that defines `qr_sentence` (find it with CodeGraph). Add
  `xu_qr_sentence(card)`; `_qr_reply` picks it for Xu payments.
- Modify: `trendcoffee/kiosk_agents.md`: rules (below).
- Modify: `scripts/kiosk_sessions.py`: mask `phone` in `kiosk_customer` arguments.
- Test: `tests/test_kiosk_loyalty.py` (new). Follow the host-driving pattern of
  `tests/test_kiosk_checkout_flow.py`. Also `tests/test_kiosk_sessions.py` (one new test).

**Interfaces:**
- Consumes: `Service.find_member`, `Service.checkout(..., member, points_used, payment_method)`,
  `Service.switch_payment`, `menu_search(sort="best_sellers")`.
- Produces:
  - Host fields `member` (the `find_member` result or `None`), `points_used: int` and
    `payment_method: str`.
  - `snapshot()` adds:
    - `"member"`: `{"label", "points", "usualItems"}` or `None`, never the slug or the phone;
    - `"pointsUsed"`;
    - `"paymentMethod"`.
  - Tool `kiosk_customer({phone?: string ≤ 20, action: "find"|"forget"})`: the result is
    `{found, label, points, usual_items}` / `{found:false}` / `{forgotten:true}`.
    `KioskError("order_locked")` when this guest has a placed unpaid order: the member counts from the
    next order.
  - Tool `kiosk_points({action:"use"|"cancel", points?: integer ≥ 1 | "all"})`: the result is the
    snapshot. Raises `points_need_member`, or `order_locked` once a QR exists.
  - `kiosk_checkout` gains `method: "vietqr"|"xu"`, which sets `payment_method` before placing.
    `kiosk_payment` gains `method`; on a placed order it calls `switch_payment`.
  - Page actions in `command(type="action")`:
    - `{type:"member_phone", value}` → `kiosk_customer find`. The page result carries no phone.
    - `{type:"member_forget"}`.
    - `{type:"points", value: int|"all"|0}`, where 0 means cancel.
    - `{type:"pay_method", value}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_kiosk_loyalty.py`:
  - `test_a_spoken_number_finds_the_member_and_the_snapshot_hides_it`: neither the phone nor the slug
    is in `json.dumps(snapshot())`; the label and points are there.
  - `test_checkout_passes_member_points_and_method_to_the_service`.
  - `test_a_new_guest_never_inherits_the_member`: after `end("next_guest")` and a new `begin`, the
    snapshot has `member is None`, `pointsUsed == 0` and `paymentMethod == "vietqr"`.
  - `test_points_and_member_lock_once_the_qr_exists`.
  - `test_the_xu_qr_reply_tells_how_to_scan`: `qr_reply == xu_qr_sentence(card)`.
  - `test_public_order_never_shows_the_member_slug`.
  - In `tests/test_kiosk_sessions.py`: `test_a_spoken_phone_is_masked_in_the_monitor`. A rollout
    tool call `kiosk_customer({"phone":"0912000185"})` prints `···185` and never the full number.

- [ ] **Step 2: Run** them. Expected: FAIL.

- [ ] **Step 3: Implement.** Exact Trend sentence for Xu:
  `xu_qr_sentence(card)` = `"Bạn mở web hoặc app Trend, chọn Quét QR trả bằng xu rồi quét mã trên
  màn hình nhé, thẻ của bạn là số {card}."` Without a card, drop `", thẻ của bạn là số {card}"`, as
  `qr_sentence` does.

  Rules to add to `kiosk_agents.md`, in the file's own terse style:
  - When the guest mentions points, an account, the app or a phone number, call `kiosk_customer`
    before placing. Never read the number back. Say only the tool's label and points.
  - Do not ask every guest for a number.
  - A member with points: the one ask-before-paying question may add "Bạn có N điểm, có muốn dùng
    không ạ?". `kiosk_points` follows the answer.
  - Offer Xu when the guest asks how to pay or mentions Xu or the app. Use `method="xu"`. After the
    QR, a switch is only Xu → VietQR.
  - Suggest at most 2 drinks per turn, from `best_seller` items (`kiosk_menu sort=best_sellers`) or
    the member's `usual_items`. "Bán chạy" only for items marked so.

- [ ] **Step 4: Run** the new tests plus `tests/test_kiosk_checkout_flow.py tests/test_voice_checkout.py
  tests/test_kiosk_runtime.py tests/test_hidden_voucher.py tests/test_kiosk_sessions.py`. Expected:
  PASS, except the known `test_greeting_waits_…` failure listed in CLAUDE.md.

### Task 4: Frontend: keypad, points switch, VietQR | Xu

**Files:**
- Modify: `frontend/src/state.ts`: `KioskState` gains `member: Member | null`, `pointsUsed: number`
  and `paymentMethod: 'vietqr' | 'xu'`; `initialState`; `Action` gains `member_phone`,
  `member_forget`, `points` and `pay_method`.
- Modify: `frontend/src/types.ts`: `Member { label: string; points: number; usualItems: {id: string;
  name: string}[] }`.
- Create: `frontend/src/components/MemberKeypad.tsx`. The "Tích điểm" button opens a 10-digit keypad
  with ⌫ and "Xong". It sends `{type:'member_phone', value}` and then shows the label, the points and
  "Không phải tôi" (`member_forget`).
- Create: `frontend/src/components/PayMethodSwitch.tsx`: the VietQR | Xu segmented switch
  (`pay_method`).
- Modify: `frontend/src/components/Cart.tsx`. Mount `MemberKeypad`, the "Dùng N điểm" switch (only
  when `member.points > 0`, value `points` "all" or 0) and `PayMethodSwitch` in the checkout dock,
  above the checkout button.
- Modify: `frontend/src/components/PaymentQr.tsx`. For a Xu payment, show the line "Mở web/app Trend →
  Quét QR trả bằng xu" and a "Đổi sang VietQR" button (`pay_method` 'vietqr'). For VietQR, show no
  switch.
- Modify: `frontend/src/translations.ts` for the new strings (vi and en, as existing strings do).
- Test: `MemberKeypad.test.tsx`, `PayMethodSwitch.test.tsx`; extend `PaymentQr` tests if present.

**Interfaces:**
- Consumes: the snapshot fields and page actions from Task 3, through the existing
  `voice.action(action)` path (`useKioskVoice.ts`, `command({type:'action', action})`).

- [ ] **Step 1: Write the failing tests:**
  - the keypad accepts only digits, enables "Xong" only at 10 digits, sends `member_phone` once, and
    clears the typed digits after sending (the number never stays on screen);
  - the switch sends `pay_method`;
  - `PaymentQr` shows the Xu hint and the switch-to-VietQR button only for Xu.
- [ ] **Step 2: Run** `npm test` in `frontend/`. Expected: FAIL.
- [ ] **Step 3: Implement.** Follow the checkout dock's existing look. Its size and colours are left
  to the implementer.
- [ ] **Step 4: Run** `npm test && npm run typecheck && npm run lint && npm run format:check`.
  Expected: PASS.

### Task 5: Docs, build, deploy, live acceptance with the owner

**Files:**
- Modify: `docs/PROGRESS.md` (new dated section), `docs/workflows/merchant-checkout.md` ("Member,
  points and Xu" section) and `GLOSSARY.md` (add **Thành viên**, **Điểm tích lũy** and **Xu**, each in
  the file's format with a "_Tránh_" line).
- Modify: `docs/workflows/kiosk-project-rules.md`: one bullet pointing to the spec.

- [ ] **Step 1: Run the root suite**: `.venv/bin/python -m pytest -q --continue-on-collection-errors
  --ignore-glob='tests/*_browser.py'`. Expected: only the 4 known failures and 13 collection errors
  from CLAUDE.md. Then run `ruff check` and `ruff format --check` on `trendcoffee tests`.
- [ ] **Step 2: Build** the frontend with `npm run build` in `frontend/`. The build clears
  `trendcoffee/static/kiosk-assets`, and the kiosk page needs a reload.
- [ ] **Step 3: Restart the API only.**
  - Check that `find trendcoffee Audio/src Visual -name '*.py' -newermt "<api start>" -not -path
    '*/.venv/*'` lists only this plan's files. Use an ISO date; the `ps lstart` form silently matches
    nothing.
  - Then run `.venv/bin/python scripts/kiosk.py stop --service api` and `start --service api`.
- [ ] **Step 4: Live acceptance with the owner** (owner's test account, slug `a1b2c3d4e5`; the owner
  scans):
  1. Voice: say the number, then order 1 cheap drink using 1,000 points and Xu. Check:
     - the screen shows the masked label and points;
     - Trend says the Xu sentence;
     - the merchant order owner is the member and `subtotal` = total − 1,000;
     - after the owner scans, the order is paid and the points change by −1,000 + 5 %.
  2. Touch: use the keypad, choose VietQR, check the QR amount, then walk away. The order vanishes or
     expires, and the kiosk stops polling (`Order not found` handled).
  3. A guest who gives no number: the order is as today; Xu works.
  4. Ask "món nào bán chạy?": Trend names items from `kiosk_menu sort=best_sellers`.
  Record the results in `docs/PROGRESS.md`.
