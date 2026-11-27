# Kiosk vouchers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The kiosk applies the shop's vouchers like the counter: a member's group voucher automatically, a code the guest types, points together with a voucher, and the configurable hidden voucher; the guest can turn a voucher off or pick another.

**Architecture:** `MerchantClient` (trendcoffee/merchant.py) gains voucher reads (by code, eligible for a member's cart, validate) and an exact money check for voucher + points. `Service` (trendcoffee/service.py) chooses nothing itself: it prices a quote with the voucher the kiosk host passes, re-validates it before placing, and sends it at create. `InteractionHost` (trendcoffee/kiosk.py) owns the guest's voucher state, the `kiosk_voucher` tool and the page actions; the React cart shows the voucher line and the code entry.

**Tech Stack:** Python 3.12, FastAPI, httpx, SQLite; React 19/TypeScript/Vite, Vitest; pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-11-27-kiosk-vouchers-design.md` (approved 2026-11-27; live facts and results at its end). Builds on `docs/superpowers/specs/2026-11-26-kiosk-loyalty-xu-design.md`.

## Global Constraints

- One voucher per order. Order of choice: typed code, else the member's group voucher (largest `percent`), else the hidden voucher. Typed and group both valid: the larger `percent` wins.
- Only `type == "percent_order"`; any other type is refused with reason `voucher_type_unsupported`.
- A voucher with `isVerificationIdentity: true` needs a member: never sent on an order with no member (POS 400 `143416` "Must verify identity to use voucher").
- POS money rule (live): `subtotal = originalSubtotal − originalSubtotal × percent / 100 − points`. Exact match only; a voucher whose discount on this total is not a whole number of đồng is not applied.
- Points clamp: `points ≤ (total − discount) − 1000` (`MIN_PAID_VND`).
- The guest decides: a voucher can be turned off, turned back on, or another chosen, before placing; once the order has its QR it is locked (as today).
- The QR never asks more than the amount the guest was told: if the voucher no longer validates at placing, nothing is placed (`voucher_dropped`, 409).
- `POST /voucher/validate` and `DELETE /orders/{slug}` answer 2xx with no `result`: that is success.
- Codex and the page never get a voucher slug or a typed code; codes are never logged or spoken back. Tool results carry `{title, percent, discount_vnd}` only.
- `TREND_HIDDEN_VOUCHER_CODE`: unset = `TestAI` (today), empty = off. The hidden voucher keeps its 10 % ceiling (`MAX_VOUCHER_PERCENT`).
- Rules file `trendcoffee/kiosk_agents.md` stays < 1700 words (tests own the cap); guidance goes into tool descriptions.
- No account creation. No promotions. Spoken codes are not accepted.
- Project rules: work in the main tree, **no commits** (the owner commits on request); never revert or reformat other sessions' hunks; before an API restart, `find trendcoffee Audio/src Visual -name '*.py' -newermt '<API start>'` lists only this work's files. Ruff 100 columns; Prettier single quotes, no semicolons.

## Review Focus

1. A drink outside the voucher's products is added after the voucher was shown → the voucher is dropped, the screen and Trend say so, the amount is recomputed (Task 3 test `test_cart_change_drops_a_voucher_that_no_longer_applies`).
2. The member is forgotten while a typed or group voucher is applied → the voucher is cleared (it needs a member) (Task 3 test `test_forgetting_the_member_clears_member_vouchers`).
3. A typed code with spaces around it → trimmed before the lookup; an empty or > 50-character code is refused without a POS call (Task 1 test `test_voucher_by_code_trims_and_bounds_the_code`).
4. The POS is slow or down during the eligible lookup → no group voucher, the hidden voucher still applies, the sale goes on (Task 2 test `test_eligible_failure_keeps_the_sale_with_the_hidden_voucher`).
5. A placed Xu order whose voucher does not list `bank-transfer` → the Xu → VietQR switch is refused (`voucher_method_locked`) instead of a QR the POS may reject (Task 2 test `test_switch_refused_when_the_voucher_excludes_vietqr`).

---

### Task 0: Live gate — group voucher on a staff order (owner action first)

The owner adds the test account to the VIP group on the admin page (NV kiosk cannot). Not code; it gates shipping the group path (Task 2/3 code is built against mocks meanwhile).

- [ ] **Step 1:** With the account in the VIP group, run a scratchpad script (never in the repo, phone from an env var, output filtered of long numbers): `eligible` for one cheap drink and the member returns `VIP20%TC`; `POST /orders` (owner = member, approvalBy = NV kiosk, `voucher` = its slug, description "TEST AI KIOSK - XOA NGAY") → `originalSubtotal` = price, `subtotal` = price × 0.8; `apply-points 1000` → − 1000 more; `cancel-reservation`; `DELETE /orders/{slug}`; GET → "Order not found".
- [ ] **Step 2:** Append the result to the spec's "Live verification results". If create refuses the group voucher or the amounts differ, write a ledger `Ruling:` that drops the group path (Task 2 `group_vouchers` stays unused, Task 3 skips it) and continue with typed code + hidden voucher.

### Task 1: Merchant voucher reads and the exact money check

**Files:**
- Modify: `trendcoffee/merchant.py` (`from_environment`, `_request`, `hidden_voucher`, `payable`, new methods)
- Test: create `tests/test_merchant_vouchers.py`; update `tests/test_hidden_voucher.py` only where the new env var or method rule changes an expectation

**Interfaces:**
- Produces:
  - `voucher_discount(total: int, percent: int) -> int | None` — `total * percent // 100` when `total * percent % 100 == 0`, else `None`.
  - `MerchantClient.voucher_record(raw: dict, *, total: int, item_ids: set[str], payment_method: str) -> dict | None` — `{"slug", "code", "title", "percent", "identity": bool, "methods": set[str]}` when `isActive is True`, `type == "percent_order"`, `0 < value ≤ 100`, `remainingUsage > 0`, now within `startDate..endDate`, `minOrderValue ≤ total`, the method (`"bank-transfer"` for vietqr, `"point"` for xu) is in `voucherPaymentMethods`, every item id is a variant slug of `voucherProducts`, slug matches `SLUG_PATTERN`, and `voucher_discount(total, value)` is not None; else `None`. A wrong type returns `None` and sets nothing else; callers map type mismatch via `raw.get("type")`.
  - `MerchantClient.voucher_by_code(code: str) -> dict | None` — raw public `GET /voucher/specific/public?code=<urlquoted>` after `code.strip()`; `ServiceError("invalid_voucher_code")` when empty or > 50 chars; `None` on 400 "Voucher not found".
  - `MerchantClient.group_vouchers(lines: list[dict], member_slug: str, total: int) -> list[dict]` — staff `POST /voucher/order/eligible` with `{orderItems:[{quantity, variant}], branch: BRANCH, user: member_slug, minOrderValue: total, page: 1, size: 20, hasPaging: true}`; raw rows (`_rows`). `merchant_staff_required` when not signed in.
  - `MerchantClient.validate_voucher(slug: str, member_slug: str, lines: list[dict]) -> None` — staff `POST /voucher/validate {voucher, user, orderItems}`; raises `MerchantError("voucher_rejected", http_status=…, reason=<POS message>)` on 4xx.
  - `_request(..., empty_ok=False)`: with `empty_ok=True` a 2xx body without `result` returns `None` instead of `merchant_invalid_response`.
  - `payable(remote, order)`: when `order["merchant"]` has `voucher` and `voucher_percent`, expected = `total − voucher_discount(total, pct) − points` with `total = order["total_vnd"]`; requires `remote.voucher.slug == voucher`, `originalSubtotal == total`, `accumulatedPointsToUse == points`, `subtotal == expected`, else `merchant_order_mismatch`. Without `voucher_percent` the current rule stays (orders stored before this change).
  - `hidden_voucher(order)`: method from `order["payment_method"]` (bank-transfer or point), allowed with points, `None` when the offer has `isVerificationIdentity` and the order has no `member`; returns `{"slug", "percent"}` instead of a bare slug.
  - `from_environment()`: `voucher_code = os.environ.get("TREND_HIDDEN_VOUCHER_CODE", HIDDEN_VOUCHER_CODE).strip() or None`.

- [ ] **Step 1: Write the failing tests** (httpx `MockTransport`, as in `tests/test_merchant_loyalty.py`):
  - `test_voucher_discount_is_exact_or_none`: `voucher_discount(35000, 10) == 3500`, `(40000, 20) == 8000`, `(35050, 10) is None`.
  - `test_payable_voucher_then_points_matches_the_pos`: order total 35000, `points_used` 1000, merchant `{voucher: "v1", voucher_percent: 10}`, remote `{subtotal: 30500, originalSubtotal: 35000, accumulatedPointsToUse: 1000, voucher: {slug: "v1"}}` → `30500`; subtotal 30400 → `merchant_order_mismatch`; 20 % with 40000 and 28663 points → `3337`.
  - `test_voucher_record_rules`: a VIP-like raw voucher (`percent_order`, 20, active, uses 5, dates around now, min 4000, methods bank-transfer+point, products incl. the item) → record with `percent == 20`, `identity is True`; each single broken rule → `None`; `type: "fixed_order"` → `None`.
  - `test_voucher_by_code_trims_and_bounds_the_code`: `"  vetaumetro "` requests `code=vetaumetro`; `""` and 51 chars raise `invalid_voucher_code` with no request; a 400 "Voucher not found" → `None`.
  - `test_validate_voucher_accepts_an_empty_200_and_reports_the_reason`: 200 `{"message": "Voucher has been validated successfully"}` → `None`; 400 `{"message": "User not in user group that can use voucher"}` → `MerchantError` code `voucher_rejected`, `reason` that message.
  - `test_hidden_voucher_needs_a_member_when_identity_is_required` and `test_hidden_voucher_follows_the_payment_method_and_allows_points`.
  - `test_hidden_voucher_code_comes_from_the_environment`: unset → `TestAI`; `"NEW1"` → `NEW1`; `""` → `voucher_code is None`.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q tests/test_merchant_vouchers.py` — FAIL (names missing).
- [ ] **Step 3:** Implement the interfaces above in `trendcoffee/merchant.py`. `create(..., voucher=None)` keeps taking a slug.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q tests/test_merchant_vouchers.py tests/test_hidden_voucher.py tests/test_merchant.py tests/test_merchant_loyalty.py tests/test_merchant_staff.py` — PASS; `.venv/bin/ruff check trendcoffee tests` and `ruff format --check` on the touched files clean.
- [ ] **Step 5:** Snapshot for review (no commit).

### Task 2: Service — quote, re-validate and send the chosen voucher

**Files:**
- Modify: `trendcoffee/service.py` (`quote`, `checkout`, `_send_merchant_steps`, `switch_payment`, new `voucher_options`)
- Test: create `tests/test_service_vouchers.py`

**Interfaces:**
- Consumes: Task 1 (`voucher_record`, `voucher_by_code`, `group_vouchers`, `validate_voucher`, `hidden_voucher` → dict, `payable`).
- Produces:
  - `Service.voucher_options(lines: list[dict], *, member: dict | None, code: str | None, payment_method: str) -> dict` → `{"options": [{"slug","title","percent","source": "typed"|"group","methods"}...], "code_error": str | None}`, sorted by `percent` desc. Typed code with no member → `code_error="voucher_needs_member"` and no POS call; not found → `voucher_not_found`; record `None` → `voucher_not_applicable` (`voucher_type_unsupported` when `type != "percent_order"`); `validate_voucher` rejection → `voucher_rejected:<POS reason>`. Group lookup only with a member and the staff sign-in; any `MerchantError` there → no group options (sale goes on). Without a merchant or staff sign-in → `{"options": [], "code_error": "voucher_unavailable" if code else None}`.
  - `quote(..., voucher: dict | None = None)` where `voucher = {"slug","title","percent","source","methods"}`; the quote stores `voucher` (with those keys), `voucher_discount_vnd`, `payable_vnd = total − discount − points_used`, and clamps points with `_clamped(points, total − discount)`. The idempotent comparison also compares `voucher` slug.
  - `checkout(..., voucher=None)`: before `submit`, a voucher with `source` typed/group is re-checked with `validate_voucher(slug, member["slug"], lines)`; rejection → `ServiceError("voucher_dropped", 409)`, uncertain → `ServiceError("voucher_unverified", 503)`; nothing is placed in both.
  - `_send_merchant_steps`: voucher = the quote's voucher, else `hidden_voucher(order)` (now also with points); saves `merchant.voucher = slug`, `merchant.voucher_percent = percent`, `merchant.voucher_methods = sorted(methods)` before create; removes the 2026-11-26 "no hidden voucher with points" branch and its comment.
  - `switch_payment`: refuses `ServiceError("voucher_method_locked", 409)` when the order's `merchant.voucher_methods` exists and lacks `bank-transfer`.
- [ ] **Step 1: Write the failing tests** (fake merchant like `tests/test_service_loyalty.py`):
  - `test_quote_prices_voucher_then_points`: total 35000, voucher 10 %, points 1000 → `voucher_discount_vnd == 3500`, `payable_vnd == 30500`, `points_used == 1000`; points "all" on 35000 with 10 % → `30500` cap (31500 − 1000).
  - `test_checkout_revalidates_and_places_nothing_when_dropped`: `validate_voucher` raises `voucher_rejected` → `ServiceError` `voucher_dropped`, no `create` call, no order row.
  - `test_member_order_sends_the_voucher_and_validates_the_amount`: create gets `voucher="v1"`, saved order has `voucher_percent` 10, QR flow proceeds with payable 30500.
  - `test_typed_code_without_member_needs_a_member`: `voucher_options(..., member=None, code="vetaumetro")` → `code_error == "voucher_needs_member"`, no merchant call.
  - `test_larger_group_or_typed_voucher_comes_first`: typed 10 % and group 20 % → options `[20, 10]`.
  - `test_eligible_failure_keeps_the_sale_with_the_hidden_voucher` (Review Focus 4).
  - `test_switch_refused_when_the_voucher_excludes_vietqr` (Review Focus 5).
  - `test_hidden_voucher_now_applies_with_points`.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q tests/test_service_vouchers.py` — FAIL.
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q tests/test_service_vouchers.py tests/test_service_loyalty.py tests/test_merchant.py tests/test_hidden_voucher.py tests/test_invoice_printing.py tests/test_vibrating_card.py` — PASS; ruff clean.
- [ ] **Step 5:** Snapshot for review.

### Task 3: Kiosk host — voucher state, `kiosk_voucher` tool, page actions

**Files:**
- Modify: `trendcoffee/kiosk.py` (host fields, `snapshot`, `TOOLS`, `_tool`, page actions, checkout call, resets, `public_order`), `trendcoffee/kiosk_agents.md` (one line)
- Test: create `tests/test_kiosk_vouchers.py`; update `tests/test_kiosk_loyalty.py` only for the rules-line wording

**Interfaces:**
- Consumes: Task 2 (`voucher_options`, `quote/checkout(voucher=…)`, error codes).
- Produces:
  - Host fields reset for a new guest and after a placed order: `self.voucher_code_record` (typed option or None; never the code text), `self.voucher_off: bool`, `self.voucher_choice: str | None` (a slug), `self.voucher_options: list`, `self.voucher_error: str | None`.
  - `async _refresh_vouchers()` — `asyncio.to_thread(self.service.voucher_options, …)` after any cart, member, method or code change; the chosen voucher is `voucher_choice` if still listed, else the first option; a previously shown voucher that disappears sets `voucher_error = "voucher_no_longer_applies"`.
  - `snapshot()["voucher"]` = `None` or `{"title", "percent", "discountVnd", "off", "options": [{"title","percent"}], "error"}`; `snapshot()["payableVnd"]`; `snapshot()["voucherEntry"]` = whether a code can be typed now (merchant staff sign-in, via `asyncio.to_thread(merchant.staff_signed_in)` cached per refresh).
  - Tool `kiosk_voucher` schema `{"action": {"enum": ["enter","off","on","choose"]}, "title": {"type":"string","maxLength":100}}`, flat (no `anyOf`). `enter` emits `command(type="action", name="voucher_entry")` and returns `{"entry_open": true}` (or `{"error": "voucher_needs_member"}` with no member); `off`/`on` toggle `voucher_off`; `choose` picks by title. All refuse `order_locked` (409) when an order with a QR is open.
  - Page actions: `voucher_code` (value = typed code → `voucher_options(code=…)`; the value never reaches Codex, results or logs), `voucher_off`, `voucher_on`, `voucher_choose` (value = title).
  - `kiosk_checkout` passes the chosen voucher unless `voucher_off`; on `voucher_dropped` it refreshes and returns `{"error": "voucher_dropped", **snapshot}`.
  - Descriptions: `kiosk_voucher` — "Trend never reads or spells a code; when the guest mentions a voucher, code or discount call action=enter and say 'Bạn gõ mã giảm giá trên màn hình nhé'; a code needs the guest's phone first: on voucher_needs_member say 'Mã này cần tài khoản Trend, bạn đọc hoặc gõ số điện thoại giúp mình nhé.'; say the discount only from results ('Bạn được giảm <percent> % theo ưu đãi <title>, còn <payable> đồng'); the guest may say 'không dùng voucher' (off), 'dùng lại voucher' (on) or pick another (choose)". `kiosk_checkout` adds: "on voucher_dropped say the voucher no longer applies and the new total, then ask again".
  - Rules: `MEMBERS AND XU: follow the kiosk_customer, kiosk_points and method descriptions.` → `MEMBERS, VOUCHERS AND XU: follow the kiosk_customer, kiosk_points, kiosk_voucher and method descriptions.`
- [ ] **Step 1: Write the failing tests** (host with fake service, as `tests/test_kiosk_loyalty.py`):
  - `test_member_gets_the_group_voucher_on_screen_without_its_slug`: after `kiosk_customer find`, snapshot voucher `{"title": "VIP20%TC", "percent": 20, ...}` and no slug anywhere in the emitted state or tool result.
  - `test_typed_code_never_reaches_codex_or_results`: page action `voucher_code` "vetaumetro"; the string does not appear in any `_tool` result, `snapshot()`, or emitted event.
  - `test_guest_can_turn_the_voucher_off_and_on_and_choose`.
  - `test_checkout_without_the_voucher_when_off`.
  - `test_cart_change_drops_a_voucher_that_no_longer_applies` (Review Focus 1).
  - `test_forgetting_the_member_clears_member_vouchers` (Review Focus 2).
  - `test_voucher_actions_are_locked_after_the_qr`.
  - `test_voucher_dropped_at_checkout_returns_the_new_total`.
  - `test_kiosk_voucher_schema_is_flat_and_rules_stay_under_the_cap` (`len(INSTRUCTIONS.split()) < 1700`).
- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q tests/test_kiosk_vouchers.py` — FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q tests/test_kiosk_vouchers.py tests/test_kiosk_loyalty.py tests/test_voice_checkout.py tests/test_kiosk_runtime.py tests/test_kiosk_sessions.py` — PASS; ruff clean.
- [ ] **Step 5:** Snapshot for review.

### Task 4: Screen — voucher line, choice and code entry

**Files:**
- Create: `frontend/src/components/VoucherBlock.tsx`, `frontend/src/components/VoucherBlock.test.tsx`
- Modify: `frontend/src/types.ts` (`Voucher`), `frontend/src/state.ts` (snapshot fields, action types `voucher_code|voucher_off|voucher_on|voucher_choose`, passthrough list), `frontend/src/App.tsx` (action whitelist, `voucher_entry` command opens the entry), `frontend/src/components/Cart.tsx` (render inside `kfc-cart-loyalty`, after `MemberKeypad`), `frontend/src/translations.ts`, `frontend/src/components/member-loyalty.css`

**Interfaces:**
- Consumes: Task 3 snapshot `voucher`, `payableVnd`; command `voucher_entry`.
- Produces: `VoucherBlock({voucher, member, entryOpen, onCode, onOff, onOn, onChoose, onOpenEntry})`.
  - Shows "Voucher <title> −<percent> % (−<discountVnd> đ)" with a "Bỏ" button (`voucher_off`); when off, "Dùng lại voucher" (`voucher_on`); options beyond the first as buttons (`voucher_choose` title); a "Mã giảm giá" button (hidden when `voucherEntry` is false) opening a text `<input maxLength={50} autoComplete="off" autoCapitalize="off">` that uses the existing global `VirtualKeyboard`; "Áp dụng" sends `voucher_code` and clears the field at once (no second send, the code never stays on screen); error text from `voucher.error` in Vietnamese (`voucher_needs_member` → "Mã này cần tài khoản Trend — bạn nhập số điện thoại trước nhé", `voucher_not_found`, `voucher_not_applicable`, `voucher_type_unsupported` → "Kiosk chưa hỗ trợ loại voucher này, mời bạn ra quầy", `voucher_rejected:<reason>` → the POS reason, `voucher_no_longer_applies`).
  - Cart total shows `payableVnd` when present.
- [ ] **Step 1: Write the failing tests** in `VoucherBlock.test.tsx`: renders the line and "Bỏ" sends `voucher_off`; typed code sent once then field empty; `voucher_needs_member` text; a second option sends `voucher_choose` with its title.
- [ ] **Step 2:** `npm test -- VoucherBlock` in `frontend/` — FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** In `frontend/`: `npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check` — all PASS.
- [ ] **Step 5:** Snapshot for review.

### Task 5: Deploy, live acceptance, docs

**Files:**
- Modify: `docs/PROGRESS.md` (new dated section), `docs/workflows/merchant-checkout.md` (voucher section; drop "no hidden voucher with points"), `GLOSSARY.md` (term **Voucher**: "Mã giảm giá do quán tạo trên POS, giảm một phần trăm giá trị đơn; một đơn có một voucher; voucher yêu cầu xác minh chỉ dùng cho đơn của thành viên. _Tránh_: Điểm tích lũy, Xu"), `.runtime/kiosk.env` comment line for `TREND_HIDDEN_VOUCHER_CODE` (git-ignored).

- [ ] **Step 1:** Root suite `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'` — only the known 4 failures / 13 collection errors; ruff check + format check clean.
- [ ] **Step 2:** `npm run build` in `frontend/`; `find trendcoffee Audio/src Visual -name '*.py' -newermt '<API start>'` lists only this work's files; `scripts/kiosk.py stop/start --service api`; `/health` ok.
- [ ] **Step 3 (owner, live):** (a) no phone, VietQR order → hidden voucher only (or none while inactive), QR correct; (b) test account in VIP: phone → screen shows VIP20%TC, "Bỏ" then "Dùng lại", 1000 points, owner pays (VietQR or Xu) → POS subtotal = price × 0.8 − 1000, invoice prints; (c) type `vetaumetro` with no phone → "cần tài khoản" message; with phone → 10 %; walk away → order dropped, `remainingUsage` back; (d) Trend never reads the code back.
- [ ] **Step 4:** Record results in PROGRESS and the spec; ledger final entry.
