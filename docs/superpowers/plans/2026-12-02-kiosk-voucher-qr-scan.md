# Kiosk Voucher QR Scan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A guest holds a voucher QR to the C920 from a "Quét mã QR voucher" dialog, and the voucher
applies to the cart as a typed code would. A guest without a member can use a voucher that does not
verify identity, typed or scanned.

**Architecture:** A third camera purpose, `voucher`, joins `member` and `xu` in the kiosk host
(`kiosk.py`). The scanned text is parsed as the POS does. It is looked up by slug, then by code, on
`GET /voucher/specific/public`, and then goes through the typed-code checks in `service.py`. Guests
with no member are validated on `POST /voucher/validate/public` with `user: ""`. The page gets a
scan button in `CodeEntry`, a new `VoucherScanDialog` driven by host snapshot flags, and a voucher
block for guests with no member.

**Tech Stack:** Python 3.12, FastAPI, httpx, pytest. React 19, TypeScript, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-02-kiosk-voucher-qr-scan-design.md`

## Task 0: done (live, 2026-12-02 14:15)

The controller ran this probe before the plan was written:
`scratchpad/probe_validate.py`, which is not in the repo.

| Call | Answer |
| --- | --- |
| `POST /voucher/validate/public` `{voucher:"ffc6043e7a", user:"", orderItems:[1 listed variant]}` (TestAI2611, identity false) | 2xx, no `result` |
| The same call without `user` | 2xx |
| The same route, VIP20%TC (identity true), `user:""` | **400, `statusCode` 143416, "Must verify identity to use voucher"** |
| TestAI2611 `remainingUsage` before and after | 974 and 974: validation uses no voucher use |

The public route therefore serves guests with no member. The spec's local-check fallback is not
needed.

## Global Constraints

- **Shared working tree.** Other sessions have uncommitted hunks in `kiosk.py`, `service.py`,
  `VoucherBlock.tsx`, `MemberOffers.tsx`, `App.tsx`, `state.ts`, `translations.ts` and the tests.
  Edit around them. **Do not commit, revert, stash or reformat.** The owner decides on commits.
  Each task ends with its files listed, uncommitted.
- **The QR text, the voucher slug and a typed code are secrets.** They must not reach Codex, a tool
  result, an emitted event, the page, a log line or an exception text. Pass them to the merchant
  client as `secret`.
- **Only while the dialog is open.** The C920 reads a voucher QR only while `voucher_dialog` is
  open, there is a session, and the C920 is ready.
- **Priority.** `xu` beats `member`, and `member` beats `voucher`.
- **Identity.** A voucher whose `isVerificationIdentity` is true needs a member
  (`voucher_needs_member`). A voucher whose flag is false needs none.
- **The guest's voucher always replaces the hidden one**, even when it is smaller (owner,
  2026-12-02). This is unchanged code; do not add a comparison.
- **No new Codex tool.** Do not edit `trendcoffee/kiosk_agents.md`; it has 2 words left under the
  1700-word cap.
- **Copy (Vietnamese source strings, exact):**
  - Dialog title: `Quét mã QR voucher`.
  - Lead: `Đưa mã QR trên phiếu giảm giá vào camera của kiosk`.
  - Waiting status: `Đang chờ quét mã QR…`.
  - Checking status: `Đang kiểm tra mã…`.
  - Close button: `Đóng`.
  - Scan button label: `Quét mã QR voucher`.
  - `voucher_qr_invalid`: `Mã QR này không phải voucher. Bạn thử phiếu khác nhé`.
  - `voucher_scan_busy`: `Bạn trả Xu cho đơn đang chờ trước, rồi quét voucher nhé`.
- **Checks.**
  - Ruff: `.venv/bin/ruff check trendcoffee tests` and `.venv/bin/ruff format --check` on the
    changed files only.
  - Frontend: `npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check`.
  - Python tests run with `.venv/bin/python -m pytest -q <file>` from the repo root (`tests/` is on
    `sys.path` through the existing `conftest.py`).

## Review Focus

1. **Guest closes the dialog during a lookup.** Expected: the voucher found is not applied.
   Task 5 test: `test_a_voucher_found_after_the_dialog_closed_is_not_applied`.
2. **The same refused QR held up for 20 s.** Visual resends the same text every 3 s. Expected: one
   merchant lookup per dialog opening, and the same error repeated. Task 5 test:
   `test_a_refused_qr_is_looked_up_once_per_opening`.
3. **Cart emptied, or a Xu wait starting, while the dialog is open.** Expected: the host closes the
   dialog and scanning stops. Task 5 test: `test_the_dialog_closes_when_the_cart_empties_or_xu_waits`.
4. **A guest with no member applies TestAI2611, then signs in.** Expected: the voucher stays,
   rechecked on the staff route with the member's slug. Task 4 test:
   `test_a_guest_voucher_stays_after_the_guest_signs_in`.
5. **Session ends while the lookup runs.** Expected: nothing reaches the next guest. Task 5 test:
   `test_a_lookup_finishing_after_the_session_ended_is_dropped`.

---

### Task 1: Parse a voucher QR text

**Files:**
- Create: `trendcoffee/voucher_qr.py`
- Test: `tests/test_voucher_qr.py`

**Interfaces:**
- Produces: `voucher_qr_id(text: object) -> str | None` and `VOUCHER_QR_CHARS = 128`.
  `trendcoffee.voucher_qr` imports nothing from the kiosk.

- [ ] **Step 1: Write the failing tests.** Each case below gets its own test function:

```python
from trendcoffee.voucher_qr import VOUCHER_QR_CHARS, voucher_qr_id

def test_a_plain_id_is_the_id():
    assert voucher_qr_id("ffc6043e7a") == "ffc6043e7a"
    assert voucher_qr_id("  ffc6043e7a\n") == "ffc6043e7a"

def test_a_voucher_url_gives_its_decoded_last_segment():
    assert voucher_qr_id("https://trendcoffee.net/voucher/ffc6043e7a") == "ffc6043e7a"
    assert voucher_qr_id("https://x.vn/voucher/VIP20%25TC") == "VIP20%TC"

def test_other_urls_and_texts_are_not_vouchers():
    for text in ("https://trendcoffee.net/menu/ffc6043e7a", "https://x.vn/voucher",
                 "https://x.vn/voucher/a/b", "two words", "", "   ", None, 7):
        assert voucher_qr_id(text) is None

def test_an_id_longer_than_128_is_not_a_voucher():
    assert voucher_qr_id("a" * VOUCHER_QR_CHARS) == "a" * 128
    assert voucher_qr_id("a" * (VOUCHER_QR_CHARS + 1)) is None
```

- [ ] **Step 2: Confirm that the tests fail.** Run `.venv/bin/python -m pytest -q tests/test_voucher_qr.py`.
  Expected: an ImportError.
- [ ] **Step 3: Implement `voucher_qr_id`.** Mirror the POS function `Z_e`:
  - Trim the text.
  - Text that parses as a URL with a scheme and a netloc (`urllib.parse.urlsplit`) is a voucher
    only when its path splits, with empty parts removed, into exactly `["voucher", id]`. Return
    `unquote(id)`.
  - Any other text containing whitespace gives `None`.
  - Give `None` when the result is empty or longer than 128 characters.
  - Docstring: the source is "merchant web bundle `Z_e`, 2026-12-02".
- [ ] **Step 4: Confirm that the tests pass.** Run the same command. Expected: all pass.
- [ ] **Step 5: Run Ruff on the two files. Leave them uncommitted.**

### Task 2: Merchant lookup by QR and public validation

**Files:**
- Modify: `trendcoffee/merchant.py` (`voucher_by_code` at about line 552, `validate_voucher` at
  about line 596)
- Modify: `tests/test_service_vouchers.py` (the `VoucherShop` fake, lines 47-96)
- Test: `tests/test_merchant_vouchers.py`

**Interfaces:**
- Consumes: `VOUCHER_QR_CHARS` from Task 1.
- Produces:
  - `MerchantClient.voucher_by_qr(identifier: str) -> dict | None`, which returns the raw voucher,
    or `None` when neither the slug nor the code finds one.
  - `MerchantClient.validate_voucher(slug, member_slug: str | None, lines, secret=None)`. When
    `member_slug is None` it calls `POST /voucher/validate/public` with `user: ""` and no staff
    token. Its refusals map exactly as they do today.
  - Fake `VoucherShop(..., slugs=None)`: a `slugs` dict maps a slug to a raw voucher or an HTTP
    status, answered on `/voucher/specific/public?slug=`. `/voucher/validate/public` is answered
    from `self.refusals`, and a raw whose `isVerificationIdentity` is true is refused with
    `(400, "Must verify identity to use voucher")`. Both routes append to `self.calls`.

- [ ] **Step 1: Write the failing tests** in `tests/test_merchant_vouchers.py`:
  - `test_a_qr_is_looked_up_by_slug_first`: `voucher_by_qr("ffc6043e7a")` with `slugs` holding it.
    The result's `code` is the raw's code. The calls show exactly one
    `/voucher/specific/public` request, and it has the `slug` parameter.
  - `test_a_qr_not_found_by_slug_is_tried_as_a_code`: the slug is missing and `codes` has it. The
    raw is returned after two calls, slug then code.
  - `test_a_qr_found_by_neither_is_none`: the result is `None`.
  - `test_a_qr_longer_than_a_code_is_not_tried_as_a_code`: a 60-character id is missing as a slug.
    The result is `None`, and there is no `code=` call.
  - `test_a_qr_lookup_hides_the_identifier_from_the_log`: when the slug route answers 500,
    `MerchantError` is raised, and neither `caplog.text` nor the error's `reason` contains the
    identifier.
  - `test_validate_without_a_member_uses_the_public_route`: the body is
    `{"voucher": "ffc6043e7a", "user": "", "orderItems": [...]}` on `/voucher/validate/public`, and
    no `Authorization` header is sent.
  - `test_validate_without_a_member_maps_a_refusal`: an identity voucher gives
    `MerchantError("voucher_rejected")` whose reason contains `verify identity`.
- [ ] **Step 2: Confirm that they fail.** Run `.venv/bin/python -m pytest -q tests/test_merchant_vouchers.py`.
- [ ] **Step 3: Implement.**
  - **`voucher_by_qr`.** Use the same `_request` and `secret=identifier` handling as
    `voucher_by_code`, with `quote(identifier, safe="")`. A 400 "not found" is a miss.
    - Try `?slug=` first.
    - Then try `?code=`, only if `len(identifier) <= VOUCHER_CODE_CHARS`.
    - An invalid identifier (not a string, empty, or longer than `VOUCHER_QR_CHARS`) raises
      `ServiceError("invalid_voucher_code")`.
  - **`validate_voucher`.** When `member_slug is None`, still check the voucher slug against
    `SLUG_PATTERN`, then call `self._request` on the public route with `secret=(secret,)`.
    Otherwise the code is unchanged.
  - **Fake.** Extend `VoucherShop` as the Interfaces block says.
- [ ] **Step 4: Confirm that they pass.** Run the merchant voucher tests,
  `tests/test_service_vouchers.py` and `tests/test_hidden_voucher.py`. Expected: all pass, with
  no change to existing tests.
- [ ] **Step 5: Run Ruff. Leave the files uncommitted.**

### Task 3: Service vouchers for guests with no member, and scanned identifiers

**Files:**
- Modify: `trendcoffee/service.py`:
  - `_voucher_option` (about line 156) and `_chosen_voucher` (about line 168);
  - `quote` (about line 585);
  - `_recheck_voucher` (about line 768);
  - `voucher_options` (about line 1546), `_typed_voucher` (about line 1593) and
    `recheck_voucher` (about line 1628).
- Test: `tests/test_service_vouchers.py`

**Interfaces:**
- Consumes: `voucher_by_qr` and `validate_voucher(..., None, ...)` from Task 2.
- Produces:
  - A voucher option gains `"identity": bool`. In `_voucher_option` it is `found.get("identity")
    is not False`, so it is True unless the merchant said false. `_chosen_voucher` accepts an
    optional `identity`, which must be a bool, and defaults it to True.
  - `Service.voucher_options(lines, *, member, code, payment_method, scanned=None)`. It takes
    `code` (typed) or `scanned` (a QR identifier from `voucher_qr_id`), never both, and returns
    the same dict as today.
  - With `member is None`, it returns no group vouchers. A typed or scanned voucher whose
    `identity` is True gives `code_error="voucher_needs_member"`.
  - `recheck_voucher(option, lines, *, member, payment_method)` accepts `member=None` when
    `option["identity"]` is False.

- [ ] **Step 1: Write the failing tests:**
  - `test_a_code_without_a_member_applies_when_the_voucher_needs_no_identity`: a raw with
    `isVerificationIdentity: False` and `member=None` gives one `typed` option with
    `identity: False`, validated on `/voucher/validate/public`.
  - `test_a_code_without_a_member_needs_one_when_the_voucher_verifies_identity`: the identity
    voucher gives `code_error == "voucher_needs_member"`, no option, and no validate call.
  - `test_a_scanned_slug_applies_like_a_typed_code`: `scanned="ffc6043e7a"`, found by slug.
  - `test_a_scanned_voucher_whose_title_holds_its_code_is_shown_as_ma_giam_gia`: a raw with
    `code == title == "TestAI2611"` gives the title `"Mã giảm giá"`. The masking now also
    compares the merchant's `code` with the title.
  - `test_a_quote_without_a_member_takes_a_voucher_that_needs_no_identity`.
  - `test_a_quote_without_a_member_refuses_an_identity_voucher` (`voucher_needs_member`).
  - `test_checkout_without_a_member_validates_publicly_and_places_the_voucher`:
    `place(svc, voucher=option)` with `member=None`. The `/voucher/validate/public` call happens
    before `/orders`, and the shop's `applied` is the slug.
  - `test_recheck_keeps_a_guest_voucher_without_a_member`.
  - `test_recheck_drops_an_identity_voucher_without_a_member` (returns None).
- [ ] **Step 2: Confirm that they fail.** Run `.venv/bin/python -m pytest -q tests/test_service_vouchers.py`.
- [ ] **Step 3: Implement the interface above.**
  - Replace each member-only refusal with the identity rule. Keep the comment "Every live voucher
    verifies identity" only where it is still true, or reword it.
  - `_recheck_voucher` uses `(quote.get("member") or {}).get("slug")`.
  - Typed codes keep `secret=code.strip()`. Scanned identifiers pass `secret=scanned`, and the
    reason masking hides both.
- [ ] **Step 4: Confirm that they pass.** Then run `tests/test_kiosk_vouchers.py`,
  `tests/test_hidden_voucher.py`, `tests/test_vibrating_card.py`, and
  `tests/test_merchant.py`. Expected: all pass. Fix only the assertions that encoded "no voucher
  without a member" for a voucher whose `identity` is false, and list them.
- [ ] **Step 5: Run Ruff. Leave the files uncommitted.**

### Task 4: Kiosk typed codes for guests with no member

**Files:**
- Modify: `trendcoffee/kiosk.py`:
  - `_refresh_vouchers` (about line 988) and `_voucher_code` (about line 1085);
  - the `kiosk_voucher` `enter` branch (about line 2735);
  - the `kiosk_voucher` description in `TOOLS` (about line 576).
- Modify: `frontend/src/components/MemberOffers.tsx`, to show the voucher block to a guest with
  no member.
- Test: `tests/test_kiosk_vouchers.py`, `frontend/src/components/MemberOffers.test.tsx` (create
  it if it does not exist)

**Interfaces:**
- Consumes: Task 3's `voucher_options`, `recheck_voucher`, and the option's `identity`.
- Produces: `InteractionHost._apply_guest_voucher(*, code: str | None = None, scanned: str |
  None = None) -> str | None`. This is the shared body of `_voucher_code`, which Task 5 calls
  with `scanned`. It returns the voucher error code it set, or None when the voucher applied. It
  runs under the caller's lock.

- [ ] **Step 1: Write the failing tests:**
  - `test_a_guest_without_a_member_applies_a_code_that_needs_no_identity`: the cart, then the
    `voucher_code` action. The snapshot shows `voucher.title == "Mã giảm giá"`, `percent 10`,
    and `payableVnd` 31500.
  - `test_a_guest_without_a_member_is_asked_to_sign_in_for_an_identity_code`
    (`voucher.error == "voucher_needs_member"`).
  - `test_a_guest_voucher_stays_after_the_guest_signs_in`: Review Focus 4. The voucher stays,
    and the last validate call is the staff route with `MEMBER_SLUG`.
  - `test_kiosk_voucher_enter_opens_without_a_member`: it returns `{"entry_open": True}`.
  - `test_the_voucher_tool_says_some_codes_need_the_phone`: the `kiosk_voucher` description no
    longer says "a code needs the guest's phone first". It contains "some codes need the guest's
    phone first", and still contains `voucher_needs_member`.
- [ ] **Step 2: Confirm that they fail.**
- [ ] **Step 3: Implement.**
  - **`_voucher_code`.** Refuse only an empty cart before asking. Pass `member=None` through.
  - **`_refresh_vouchers`, with no member.** Keep a typed record whose `identity` is False and
    recheck it with `member=None`. Clear records whose `identity` is True. Skip the group lookup.
  - **`enter`.** Drop the member refusal.
  - **Description.** Replace "a code needs the guest's phone first: on voucher_needs_member say"
    with "some codes need the guest's phone first: on voucher_needs_member say".
  - **`MemberOffers`.** When `member` is null and (`entryAllowed`, or a voucher title or error
    exists), render under the keypad:
    - `<section className="member-offers-panel guest-vouchers">`;
    - the heading `Ví voucher`;
    - the same `VoucherBlock` props.
- [ ] **Step 4: Confirm that they pass.** Then run the whole of `tests/test_kiosk_vouchers.py`,
  `tests/test_kiosk_loyalty.py`, `tests/test_kiosk_scan.py`, `tests/test_member_after_order.py`,
  `tests/test_voice_checkout.py` (the word cap), and `npm test -- MemberOffers VoucherBlock`.
- [ ] **Step 5: Run Ruff and Prettier on the changed files. Leave them uncommitted.**

### Task 5: The host's voucher scan dialog

**Files:**
- Modify: `trendcoffee/kiosk.py`:
  - `__init__` / `_reset_qr` (about line 2887) for the new state;
  - `snapshot` (about line 854);
  - `_qr_wait` (about line 2947) and `_on_qr` (about line 3037);
  - `state` (about line 1365);
  - the page action handler (about line 3330).
- Test: `tests/test_kiosk_voucher_scan.py` (new). Reuse `qr_host`, `FakeVision`, `CAMERA_UP` and
  `Clock` from `tests/test_kiosk_qr.py`, and `VoucherShop` from `tests/test_service_vouchers.py`.

**Interfaces:**
- Consumes:
  - `voucher_qr_id` (Task 1);
  - `_apply_guest_voucher(scanned=...)` (Task 4);
  - the existing `_waits_for_xu`, `_open_order`, `_c920_ready`, `_spawn`, `_touch_lock`,
    `_flash_qr_read` and `voucher_entry`.
- Produces:
  - Snapshot keys `voucherDialog: bool` and `voucherChecking: bool`.
  - Page action `{"name": "voucher_scan", "value": bool}`, which returns the snapshot.
  - Refusals:
    - `KioskError("invalid_voucher_scan")` when the value is not a bool;
    - `order_locked` (through `_voucher_unlocked`);
    - `KioskError("voucher_needs_cart", 409)`;
    - `KioskError("voucher_scan_busy", 409)` while `_waits_for_xu(self._open_order())`;
    - `KioskError("voucher_unavailable", 503)` while `voucher_entry` is False.
  - Host state, reset in `_reset_qr`:
    - `voucher_dialog = False` and `voucher_checking = False`;
    - `voucher_dialog_serial = 0`;
    - `_voucher_misses: dict[str, str] = {}`, mapping the sha256 of a QR text to its error, for
      one opening;
    - `_voucher_lookup = None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_opening_the_dialog_starts_scanning_and_closing_stops_it`: `FakeVision.scans()` gives
    `[True, False]`, and `voucherDialog` follows.
  - `test_a_scanned_voucher_applies_and_closes_the_dialog`: TestAI-like raw, slug `ffc6043e7a`,
    identity false, no member. `host._on_qr("ffc6043e7a")` is awaited until `_voucher_lookup` is
    done. Then `voucherDialog` is False and `voucher.percent` is 10. `events` holds one
    `qr_read`. Neither `json.dumps(events)` nor `caplog.text` contains `"ffc6043e7a"`.
  - `test_a_non_voucher_qr_keeps_the_dialog_open_with_an_error`: `"two words"` gives
    `voucher.error == "voucher_qr_invalid"`, the dialog stays open, and there is no merchant
    call.
  - `test_a_refused_qr_is_looked_up_once_per_opening`: Review Focus 2. The same unknown slug is
    sent 3 times, giving one slug call and one code call, and the error is the same each time.
    After close and reopen, it is looked up again.
  - `test_a_voucher_found_after_the_dialog_closed_is_not_applied`: Review Focus 1. Close the
    dialog while the lookup is blocked on a `threading.Event`.
  - `test_a_lookup_finishing_after_the_session_ended_is_dropped`: Review Focus 5. The generation
    has changed and nothing is applied.
  - `test_the_dialog_closes_when_the_cart_empties_or_xu_waits`: Review Focus 3.
  - `test_the_dialog_cannot_open_while_a_xu_qr_is_awaited`: `voucher_scan_busy`. Then
    `_on_qr` with a voucher slug goes to the Xu attempt path only, as today.
  - `test_member_keypad_wins_over_the_voucher_dialog`: with both open, `_qr_purpose()` is
    `"member"`.
  - `test_voucher_checking_is_true_only_while_a_lookup_runs`.
- [ ] **Step 2: Confirm that they fail.** Run `.venv/bin/python -m pytest -q tests/test_kiosk_voucher_scan.py`.
- [ ] **Step 3: Implement.**
  - **`_qr_wait`.** After the member check, return `("voucher", None)` when `voucher_dialog` and
    `self.voucher_entry` are true.
  - **`_on_qr`.** With purpose `voucher` and no `_voucher_lookup` running, spawn
    `_find_scanned_voucher(text)` and flash `qr_read`.
  - **`_find_scanned_voucher(text)`.** Modelled on `_find_scanned_member`:
    - Take the generation, the session token and `voucher_dialog_serial`.
    - Under `_touch_lock`, return if any of them changed or the purpose is not `voucher`.
    - On a cached miss, set `voucher_error` to it and emit `state`.
    - Otherwise set `voucher_checking=True` and emit `state`. Then:
      `id = voucher_qr_id(text)`; `voucher_qr_invalid` if the id is None; else
      `error = await self._apply_guest_voucher(scanned=id)`.
    - If no error: set `voucher_dialog = False`. Otherwise cache the error under the text's
      sha256, unless it is `voucher_unavailable`.
    - Finally set `voucher_checking = False` and call `await self.state()`.
    - Never raise. Log only the exception type name.
  - **`state()`.** Before `_refresh_vouchers`, close an open dialog when the cart is empty, a Xu
    QR is awaited, `voucher_entry` is False, or an order lock applies.
  - **Action `voucher_scan`.** True runs the refusals above, sets `voucher_dialog=True`,
    increments `voucher_dialog_serial`, clears `_voucher_misses` and `voucher_error`, and calls
    `state()`. False closes the dialog.
- [ ] **Step 4: Confirm that they pass.** Then run `tests/test_kiosk_qr.py`,
  `tests/test_presence_scan.py`, `tests/test_kiosk_scan.py` and `tests/test_kiosk_vouchers.py`.
- [ ] **Step 5: Run Ruff. Leave the files uncommitted.**

### Task 6: The scan button and the dialog on the page

**Files:**
- Modify:
  - `frontend/src/types.ts` (no change unless `Voucher` needs one; it does not);
  - `frontend/src/state.ts` (`KioskState`, `initialState`, `Action`, `HOST_ACTIONS`);
  - `frontend/src/App.tsx` (both hydrate blocks, at about lines 225 and 260, and the dispatch list
    at about line 333);
  - `frontend/src/components/Cart.tsx` (the `MemberOffers` props, at about line 343);
  - `frontend/src/components/MemberOffers.tsx`;
  - `frontend/src/components/VoucherBlock.tsx`;
  - `frontend/src/voucherCode.ts`;
  - `frontend/src/translations.ts`.
- Create: `frontend/src/components/VoucherScanDialog.tsx`
- Test: `frontend/src/components/VoucherScanDialog.test.tsx`,
  `frontend/src/components/VoucherBlock.test.tsx`, `frontend/src/voucherCode.test.ts` (extend
  whichever exists)

**Interfaces:**
- Consumes: the snapshot keys `voucherDialog` and `voucherChecking`, and the action
  `voucher_scan` (Task 5).
- Produces:
  - `KioskState.voucherDialog: boolean` and `KioskState.voucherChecking: boolean`, both false in
    `initialState`.
  - `Action | { type: 'voucher_scan'; value: boolean }`, listed in `HOST_ACTIONS` and in the
    `App.tsx` voice dispatch list.
  - `CodeEntry` gains `scanReady: boolean` and `onScan?: () => void`, and renders the icon button
    (`data-action="voucher_scan"`, aria-label `Quét mã QR voucher`) only when both are set.
  - `VoucherBlock` gains `scanReady`, `dialogOpen`, `checking` and `onScan(open: boolean)`, and
    renders `VoucherScanDialog`.
  - `VoucherScanDialog({ open, checking, error, onOpenChange })`, where `error` is the text from
    `voucherErrorText`, or `''`.
  - `MemberOffers` and `Cart` pass `scanReady={state.memberQrReady}` (the C920 works and staff is signed in; `qrCamera` also depends on Xu SELF and is wrong here), `voucherDialog`,
    `voucherChecking` and `onVoucherScan`.

- [ ] **Step 1: Write the failing tests:**
  - **`VoucherBlock`:**
    - the scan button shows only when `entryAllowed && scanReady`;
    - a click calls `onScan(true)`;
    - it is disabled while `disabled`.
  - **`VoucherScanDialog`:**
    - the title, lead, `Đang chờ quét mã QR…` and `Đóng` show while open;
    - `checking` shows `Đang kiểm tra mã…`;
    - the error text renders with `role="alert"`;
    - `Đóng` calls `onOpenChange(false)`;
    - it renders `CameraPreview`.
  - **`voucherCode`:** `voucherErrorText('voucher_qr_invalid')` and `('voucher_scan_busy')` give
    the Global Constraints copy.
  - **`state`:** the reducer returns the state unchanged for `voucher_scan`.
- [ ] **Step 2: Confirm that they fail.** In `frontend/`, run `npm test -- VoucherBlock VoucherScanDialog voucherCode state`.
- [ ] **Step 3: Implement.**
  - The dialog reuses the `qr-scan-dialog` and `qr-scan-overlay` classes and the `Dialog` parts
    from `QrScanDialog.tsx`.
  - The scan icon is lucide `ScanLine`.
  - Add English for every new string in `translations.ts`.
- [ ] **Step 4: Confirm that they pass.** Then run `npm test`, `npm run typecheck`, `npm run lint`
  and `npm run format:check`.
- [ ] **Step 5: Leave the files uncommitted.**

### Task 7: Docs, glossary and build

**Files:**
- Modify:
  - `docs/PROGRESS.md` (a new entry at the end);
  - `docs/workflows/merchant-checkout.md` (Vouchers, the Identity bullet);
  - `GLOSSARY.md` (the **Voucher** entry, and a new **Mã QR voucher** entry);
  - `trendcoffee/static/` (by the build).

- [ ] **Step 1: GLOSSARY.**
  - **Mã QR voucher**: "Mã QR in trên phiếu giảm giá hoặc trên màn hình, chứa mã định danh của
    một voucher; kiosk chỉ đọc nó khi khách mở hộp 'Quét mã QR voucher'." _Tránh_: Mã QR
    thanh toán, Mã QR định danh.
  - In **Voucher**, keep "voucher yêu cầu xác minh chỉ dùng cho đơn của thành viên" and add
    "voucher không yêu cầu xác minh dùng được cho mọi khách".
- [ ] **Step 2: Workflow.** In `merchant-checkout.md`, the Identity bullet now says: not all live
  vouchers verify identity (TestAI2611 does not). Guests without a member validate on
  `/voucher/validate/public` (`user: ""`, Task 0 evidence). The voucher QR holds the slug, which is
  looked up by slug and then by code.
- [ ] **Step 3: PROGRESS entry.** Title: "Voucher QR scan on the C920; vouchers for guests
  without a member — 2026-12-02". Include:
  - the owner decisions (C920; B; guest voucher always wins);
  - the Task 0 evidence;
  - the tests added;
  - the full-suite result;
  - "API restart needed; not deployed".
- [ ] **Step 4: Build and run the full checks.**
  - In `frontend/`, run `npm run build`. It removes `trendcoffee/static/kiosk-assets` and
    rebuilds it, so an open kiosk page keeps working until it reloads.
  - Run the root suite as `CLAUDE.md` gives it. Expected: 1460 passed plus the new tests, the 4
    known failures and 13 collection errors. Name any other failure.
  - Run Ruff on the changed Python files.
- [ ] **Step 5: Ask the owner before deploying.**
  - Do not restart the API. Report the changed files.
  - Ask whether the after-deploy check should use another voucher with no identity check, or
    have staff turn off the hidden voucher (spec, Verification).
