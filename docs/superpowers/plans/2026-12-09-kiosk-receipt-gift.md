# Kiosk Receipt Gift Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When the gift campaign is on, every kiosk order sent to the shop's POS carries one gift chosen by its items'
total: a cup, a keychain or a 15 % voucher sentence. After payment, the guest screen shows a "mở quà" pop-up that
names the gift.

**Architecture:** A new pure module `trendcoffee/receipt_gift.py` holds the switch, the rule and the staff-menu
parsing. `MerchantClient` reads the staff menu, sends the gift line or sentence, and accepts it back in `validate`.
`Service._send_merchant_steps` chooses and saves the gift before the create, resends once without the item on a
definite refusal, and the hidden voucher is off while the campaign is on. The page reads `order.gift` and shows
`GiftReveal` once per paid order.

**Tech Stack:** Python 3.12, FastAPI, httpx (`MockTransport` in tests), pytest; React 19, TypeScript, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-09-kiosk-receipt-gift-design.md` (approved 2026-12-09). Read it first.

## Global Constraints

- The campaign is on only when `TREND_GIFTS` is exactly `"1"`. `TREND_GIFTS_FROM` / `TREND_GIFTS_UNTIL` are
  optional ISO dates, inclusive, in shop time `Asia/Ho_Chi_Minh`. An unreadable date means off.
- Rule on `order["total_vnd"]` (before voucher and points):
  - `>= 200_000` → cup, else voucher;
  - `>= 100_000` → keychain, else voucher;
  - otherwise voucher.
- Gift products by product slug: cup `2f43d72362`, keychain `b28f719e0f`. They can be overridden by
  `TREND_GIFT_CUP_PRODUCT` / `TREND_GIFT_KEYCHAIN_PRODUCT`. The variant slug always comes from the fresh staff menu.
- An item is available only when all of these hold:
  - it is in today's staff menu;
  - `menuItem.isLocked` is not true and `product.isActive` is true;
  - stock is not tracked (`isLimit` not true on the menu item and the product), or `currentStock > 0`.
- The description sentence is exactly `Quà Trend AI 1 voucher 15% cho đơn.`
- `order["gift"]` = `{"kind": "cup" | "keychain" | "voucher", "variant": str | None, "name": str}`. A fallback
  adds `"fallback": "create_refused"`.
- Names: `"Ly TrendAI"` and `"Móc khóa TrendAI"`, taken from the menu when present; the voucher's name is
  `"Voucher 15%"`.
- Switched off, the POS payload, the description and the hidden voucher are exactly as today.
- Never put the gift into `order["lines"]`.
- Never log a member slug or a voucher code (existing rule).
- Ticket text:

  | kind | large line | small line |
  |---|---|---|
  | cup | Ly TrendAI | Nhận tại quầy |
  | keychain | Móc khóa TrendAI | Nhận tại quầy |
  | voucher | Voucher 15% | Cho đơn sau · nhận thẻ tại quầy |

  Under the ticket: `Ting ting! Trend AI vừa tặng bạn 1 món quà. Nhớ giữ lại hóa đơn nhé!`
- Pop-up timing: closed box about 1 s, open box about 1 s, then the ticket until about 5 s in total. It closes on a
  touch.
- Python: Ruff, 100 columns, `ServiceError(code, status)`. TS: Prettier, single quotes, no semicolons, 100 columns.
- **Do not run `npm run build`.** It replaces the live guest page. **Do not edit** `src/index.css` or
  `package.json`.
- **Do not commit.** The owner commits on request. The tree is shared: `service.py`, `api.ts`, `translations.ts`
  and `App.tsx` may hold other sessions' uncommitted hunks. Edit around them, never revert or reformat them.

## Review Focus

1. **The staff menu read is slow or failing.** The order must still go out quickly with the voucher sentence. The
   read uses a 3 s timeout, and the read is cached. The test is in Task 2.
2. **The shop changed a gift's variant.** A new variant under the same product slug is used, not a stale slug.
   The test is in Task 1.
3. **Points, a guest voucher and a gift on one order.** The payable amount and the QR are unchanged by the gift.
   The test is in Task 4.
4. **Later reads of a paid gift order.** The payment poll and the invoice worker re-validate the order with and
   without the gift line, and it stays paid. The test is in Task 4.
5. **The day boundary.** At 23:30 UTC on the day before `TREND_GIFTS_FROM`, it is already that day in Vietnam, so the
   campaign is on. The test is in Task 1.

---

### Task 1: Gift rule, switch and staff-menu parsing

**Files:**
- Create: `trendcoffee/receipt_gift.py`
- Test: `tests/test_receipt_gift.py`

**Interfaces:**
- Produces:
  - `SHOP_TZ = ZoneInfo("Asia/Ho_Chi_Minh")`, `CUP_MIN_VND = 200_000`, `KEYCHAIN_MIN_VND = 100_000`
  - `VOUCHER_SENTENCE = "Quà Trend AI 1 voucher 15% cho đơn."`
  - `VOUCHER_GIFT = {"kind": "voucher", "variant": None, "name": "Voucher 15%"}`
  - `campaign_on(now: datetime | None = None, environ: Mapping[str, str] = os.environ) -> bool`
  - `gift_products(environ: Mapping[str, str] = os.environ) -> dict[str, str]`, which maps a kind to a
    product slug, for example `{"cup": "2f43d72362", "keychain": "b28f719e0f"}`
  - `available_gifts(menu_items: list[dict], products: dict[str, str]) -> dict[str, dict]`, which maps a kind
    to `{"variant": str, "name": str}` and holds only the available kinds
  - `choose_gift(total_vnd: int, available: dict[str, dict]) -> dict`, which returns an `order["gift"]` value

- [ ] **Step 1: Write the failing tests** in `tests/test_receipt_gift.py`:

```python
from datetime import UTC, datetime

from trendcoffee import receipt_gift as g

CUP = {"variant": "e4a512239f", "name": "Ly TrendAI"}
KEY = {"variant": "54257c6745", "name": "Móc khóa TrendAI"}
BOTH = {"cup": CUP, "keychain": KEY}


def menu_item(product_slug, variant, name, **flags):
    product = {"slug": product_slug, "name": name, "isActive": True, "isLimit": False,
               "variants": [{"slug": variant, "price": 0}]}
    product.update(flags.pop("product", {}))
    return {"slug": "m-" + variant, "isLocked": False, "currentStock": None, "isLimit": None,
            "product": product, **flags}


def test_the_rule_by_items_total():
    assert g.choose_gift(99_999, BOTH)["kind"] == "voucher"
    assert g.choose_gift(100_000, BOTH) == {"kind": "keychain", **KEY}
    assert g.choose_gift(199_999, BOTH)["kind"] == "keychain"
    assert g.choose_gift(200_000, BOTH) == {"kind": "cup", **CUP}


def test_a_missing_gift_falls_back_to_the_voucher_never_to_the_other_item():
    assert g.choose_gift(250_000, {"keychain": KEY}) == g.VOUCHER_GIFT
    assert g.choose_gift(150_000, {"cup": CUP}) == g.VOUCHER_GIFT


def test_available_gifts_reads_the_staff_menu():
    products = {"cup": "2f43d72362", "keychain": "b28f719e0f"}
    items = [menu_item("2f43d72362", "new-cup-variant", "Ly TrendAI"),
             menu_item("b28f719e0f", "54257c6745", "Móc khóa TrendAI", isLocked=True)]
    assert g.available_gifts(items, products) == {
        "cup": {"variant": "new-cup-variant", "name": "Ly TrendAI"}}


def test_tracked_stock_at_zero_or_an_inactive_product_is_not_available():
    products = {"cup": "2f43d72362", "keychain": "b28f719e0f"}
    items = [menu_item("2f43d72362", "c", "Ly TrendAI", isLimit=True, currentStock=0),
             menu_item("b28f719e0f", "k", "Móc khóa TrendAI", product={"isActive": False})]
    assert g.available_gifts(items, products) == {}
    items[0]["currentStock"] = 3
    assert g.available_gifts(items, products)["cup"]["variant"] == "c"


def test_the_switch_and_its_dates_in_shop_time():
    on = {"TREND_GIFTS": "1"}
    assert g.campaign_on(environ={}) is False
    assert g.campaign_on(environ={"TREND_GIFTS": "true"}) is False
    assert g.campaign_on(environ=on) is True
    dated = {**on, "TREND_GIFTS_FROM": "2026-12-10", "TREND_GIFTS_UNTIL": "2026-12-20"}
    # 23:30 UTC on the 9th is 06:30 on the 10th in Vietnam.
    assert g.campaign_on(datetime(2026, 12, 9, 23, 30, tzinfo=UTC), dated) is True
    assert g.campaign_on(datetime(2026, 12, 9, 16, 0, tzinfo=UTC), dated) is False
    assert g.campaign_on(datetime(2026, 12, 20, 16, 59, tzinfo=UTC), dated) is True
    assert g.campaign_on(datetime(2026, 12, 20, 17, 0, tzinfo=UTC), dated) is False
    assert g.campaign_on(environ={**on, "TREND_GIFTS_FROM": "soon"}) is False


def test_product_slugs_can_be_overridden():
    assert g.gift_products({}) == {"cup": "2f43d72362", "keychain": "b28f719e0f"}
    assert g.gift_products({"TREND_GIFT_CUP_PRODUCT": "x"})["cup"] == "x"
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py -q`. Expected: FAIL with a
  `ModuleNotFoundError` for `trendcoffee.receipt_gift`.
- [ ] **Step 3: Implement** the Interfaces above in `trendcoffee/receipt_gift.py`. `available_gifts`:
  - matches `item["product"]["slug"]`;
  - takes the product's first variant;
  - takes the name from `product["name"]`;
  - skips any malformed entry instead of raising.

  `choose_gift` returns a fresh dict each time.
- [ ] **Step 4: Run** the same command. Expected: 6 passed.

### Task 2: `MerchantClient.gift_items()` reads the staff menu

**Files:**
- Modify: `trendcoffee/merchant.py`. Add `GIFT_MENU_CACHE_SECONDS = 60` and `GIFT_MENU_TIMEOUT = 3` next to the
  other constants, and a cache tuple in `MerchantClient.__init__`.
- Test: `tests/test_receipt_gift.py`

**Interfaces:**
- Consumes: `receipt_gift.available_gifts`, `receipt_gift.gift_products`, `receipt_gift.SHOP_TZ`.
- Produces: `MerchantClient.gift_items(self) -> dict[str, dict]`, the same shape as `available_gifts`. It never
  raises, and returns `{}` when it is not signed in or the read fails.

- [ ] **Step 1: Write the failing tests.**
  - A fake handler answers the staff login (reuse `PHONE`, `PASSWORD`, `SLUG` and `jwt` from
    `test_merchant_staff`, as `test_service_loyalty.Shop` does).
  - It answers `GET /menu/specific` (query `branch=ba9355f797` and today's shop date) with the paged form
    `{"items": [{"menuItems": [...]}]}`.
  - Tests:
    - `test_gift_items_reads_todays_staff_menu`: asserts both kinds come back and the request's `date` param
      equals today in `SHOP_TZ`.
    - `test_gift_items_also_reads_an_unpaged_menu`: the answer is `{"menuItems": [...]}`.
    - `test_gift_items_is_cached_for_a_minute`: two calls make one request.
    - `test_gift_items_is_empty_without_sign_in_or_on_failure`: login 401, a menu 500, and `httpx.ReadTimeout` raised
      by the handler each give `{}`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py -q -k gift_items`. Expected: FAIL with
  an `AttributeError` for `gift_items`.
- [ ] **Step 3: Implement** `gift_items`:
  - read with `self._staff_only("GET", f"/menu/specific?branch={BRANCH}&date={day}", timeout=GIFT_MENU_TIMEOUT)`;
  - accept the paged and the unpaged form;
  - catch `ServiceError` (which includes `MerchantError`) and return `{}`;
  - cache by (day, time) for `GIFT_MENU_CACHE_SECONDS` using `time.monotonic()`.
- [ ] **Step 4: Run** the same command. Expected: 4 passed.

### Task 3: Send the gift and accept it back (`create`, `order_description`, `validate`)

**Files:**
- Modify: `trendcoffee/merchant.py` (`order_description` at about line 59, `create` at about 881, `validate` at
  about 932)
- Test: `tests/test_receipt_gift.py`

**Interfaces:**
- Consumes: `order["gift"]` (Global Constraints), `receipt_gift.VOUCHER_SENTENCE`.
- Produces: unchanged signatures. `create` sends the gift line; `order_description` includes the sentence;
  `validate` accepts the gift line.

- [ ] **Step 1: Write the failing tests.** Build orders the same way `tests/test_vibrating_card.py` does, and remote
  orders with `test_merchant.remote_order`.

```python
def test_a_voucher_gift_adds_the_sentence_before_the_ai_order_tag(): ...
    # vibrating_card=5, takeaway, order_note "ít đá":
    # description ends with "Ghi chú của khách: ít đá. Quà Trend AI 1 voucher 15% cho đơn. (AI ORDER)"
def test_a_voucher_gift_without_a_card_ends_the_description_on_its_own_line(): ...
    # endswith("\nQuà Trend AI 1 voucher 15% cho đơn.")
def test_no_gift_leaves_every_description_form_unchanged(): ...
    # order_description(order) for orders without "gift" equals today's strings in test_vibrating_card
def test_create_sends_a_cup_as_its_own_zero_line(): ...
    # orderItems[-1] == {"quantity": 1, "variant": "e4a512239f", "promotion": None, "note": ""}
    # and the guest lines come first, unchanged; no catalog lookup for the gift line
def test_create_sends_no_extra_line_for_a_voucher_gift(): ...
def test_validate_accepts_the_order_with_or_without_the_gift_line(): ...
    # remote orderItems = guest lines + {"variant": {"slug": "e4a512239f"}, "quantity": 1} -> no error
    # remote orderItems = guest lines only -> no error
def test_validate_refuses_another_extra_item_or_a_second_gift(): ...
    # + {"variant": {"slug": "54257c6745"}, "quantity": 1} on a cup order -> MerchantError merchant_order_mismatch
    # + the cup with quantity 2 -> merchant_order_mismatch
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
  - `order_description`: when `(order.get("gift") or {}).get("kind") == "voucher"`, add the sentence.
    - Paragraph form: `" " + VOUCHER_SENTENCE` before the closing ` (AI ORDER…)` tag.
    - Line forms: `"\n" + VOUCHER_SENTENCE` at the end.
    - Apply this in every form, so the forms `validate` lists stay comparable.
  - `create`: append the gift line after the guest lines when `gift["variant"]` is set. The catalog/options loop
    stays over `order["lines"]` only.
  - `validate`: compute `actual` as today. Let `gift_variant = (order.get("gift") or {}).get("variant")`. Accept
    when `actual == expected`, or when `gift_variant` is set and `actual == expected + Counter({gift_variant: 1})`.
- [ ] **Step 4: Run** the new tests, then `.venv/bin/python -m pytest tests/test_merchant.py tests/test_vibrating_card.py tests/test_merchant_vouchers.py tests/test_merchant_loyalty.py tests/test_merchant_staff.py -q`.
  Expected: all pass, with no change to existing tests.

### Task 4: Choose, save and fall back in the Service; hidden voucher off

**Files:**
- Modify: `trendcoffee/service.py`: `_send_merchant_steps` (about line 1007), `_hidden_voucher` (about 1113), and a
  new private `_choose_gift(self, order, step) -> dict` beside them.
- Test: `tests/test_receipt_gift.py`

**Interfaces:**
- Consumes:
  - `receipt_gift.campaign_on`, `choose_gift` and `VOUCHER_GIFT` (Task 1);
  - `MerchantClient.gift_items` (Task 2);
  - `create` and `validate` with the gift (Task 3).
- Produces: `order["gift"]` on the saved order that `Service.checkout`, `/api/progress` and `/api/kiosk` return.
  It is absent when the campaign is off.

- [ ] **Step 1: Write the failing tests.**
  - Add a `GiftShop(VoucherShop)` fake (import from `test_service_vouchers`) with these behaviours:
    - it serves the staff menu with both gift items;
    - its POST `/orders` gives gift variants price 0 (override the price lookup so unknown gift variants cost 0);
    - `refuse_gift=True` answers 400 `{"message": "Product not found"}` when `orderItems` holds a gift variant.
  - Use `monkeypatch.setenv("TREND_GIFTS", "1")`, and `connect(svc, shop)` from `test_service_loyalty`.
  - `MENU` prices: coffee 35,000 and tea 20,000.

```python
def test_campaign_off_sends_exactly_todays_order(shop_svc, monkeypatch): ...
    # TREND_GIFTS unset: POST body has no gift line, description equals order_description without gift,
    # saved order has no "gift", and the menu route was never called
def test_a_small_order_gets_the_voucher_sentence(shop_svc, monkeypatch): ...
    # 1 coffee (35,000): order["gift"] == VOUCHER_GIFT; POST description contains VOUCHER_SENTENCE
def test_100k_gets_the_keychain_and_200k_the_cup(shop_svc, monkeypatch): ...
    # 5 tea = 100,000 -> keychain line sent; 10 tea = 200,000 -> cup line sent
def test_a_locked_cup_or_a_failed_menu_read_gives_the_voucher(shop_svc, monkeypatch): ...
def test_a_refused_gift_is_resent_once_as_the_voucher_sentence(shop_svc, monkeypatch): ...
    # refuse_gift=True, 6 coffee: two POST /orders; the second has no gift line and has the sentence;
    # order["gift"] == {**VOUCHER_GIFT, "fallback": "create_refused"}; a QR is shown (status pending)
def test_a_second_refusal_fails_the_order_as_today(shop_svc, monkeypatch): ...
    # shop refuses every create: merchant state "rejected", exactly two POST /orders
def test_a_checkout_retry_neither_chooses_nor_sends_again(shop_svc, monkeypatch): ...
    # same checkout_id twice: one POST /orders, one menu read
def test_points_and_a_guest_voucher_beside_a_gift_keep_the_amount(shop_svc, monkeypatch): ...
    # member with points + typed voucher (reuse metro()/V10 helpers), 6 coffee: payment amount equals the
    # amount without the campaign
def test_a_paid_gift_order_stays_paid_with_or_without_the_gift_line(shop_svc, monkeypatch): ...
    # after checkout, shop.paid = True; svc.payment(...) -> "paid"; then drop the gift line from shop.items and
    # read again -> still "paid"
def test_the_hidden_voucher_is_off_while_the_campaign_is_on(shop_svc, monkeypatch): ...
    # with_hidden(svc, shop): campaign on -> POST body "voucher" is None and no hidden lookup call;
    # campaign off -> hidden voucher sent as today
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
  - **`_choose_gift`:**
    - return `order` unchanged when it already has `"gift"` or the campaign is off;
    - otherwise run `step("gift menu", self.merchant.gift_items)` and `choose_gift(order["total_vnd"], ...)`;
    - save it with `self._save_order(order, gift=...)` and return the saved order.
  - **`_send_merchant_steps`:**
    - call `_choose_gift` first;
    - replace the two `step("create", …)` calls with one local `create(voucher)` helper.
  - **The `create(voucher)` helper:**
    - on a `MerchantError` that is not `uncertain`, while `order["gift"]["variant"]` is set, save
      `gift={**VOUCHER_GIFT, "fallback": "create_refused"}`;
    - log one line at warning level: `"Gift item refused by the POS at %s (%s); resent with the voucher sentence"`,
      with the time and `exc.code`;
    - call `step("create", …)` once more.
  - **`_hidden_voucher`:** return `None` first when `campaign_on()`.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py tests/test_service_vouchers.py tests/test_service_loyalty.py tests/test_hidden_voucher.py tests/test_invoice_printing.py -q`.
  Expected: all pass.

### Task 5: The gift pop-up on the guest screen

**Files:**
- Move and convert (from `frontend/`):

  ```bash
  mkdir -p public/gift
  magick "public/Festive Red and White Gift Box.png" -resize 640x640 -quality 85 public/gift/box-closed.webp
  magick "public/Open Gift Box Celebration.png" -resize 640x640 -quality 85 public/gift/box-open.webp
  magick "public/ChatGPT Image Dec 9, 2026, 11_39_34 AM.png" -quality 85 public/gift/ticket.webp
  ```

  Delete the three source PNGs only after the WebP files open correctly. Check them with the Read tool.
- Create: `frontend/src/giftReveal.ts`, `frontend/src/components/GiftReveal.tsx`,
  `frontend/src/components/gift-reveal.css`
- Modify:
  - `frontend/src/types.ts`: in `Order`, add `gift?: Gift`, and export
    `type Gift = { kind: 'cup' | 'keychain' | 'voucher'; name: string }`;
  - `frontend/src/translations.ts`: add the English for the five ticket strings;
  - `frontend/src/App.tsx`.
- Test: `frontend/src/giftReveal.test.ts`, `frontend/src/components/GiftReveal.test.tsx`

**Interfaces:**
- Consumes: `order.gift` from Task 4, which arrives with the order on `/api/checkout`, `/api/progress` and the
  host's events.
- Produces:
  - `ticketText(gift: Gift): { title: string; detail: string }`
  - `pickGiftOrder(orderId: string, shown: Order | null, fetched: Order[]): Gift | null`
  - `GIFT_REVEAL_MS = 5000`, `BOX_OPEN_MS = 1000`, `TICKET_MS = 2000`
  - `<GiftReveal gift={Gift} onClose={() => void} />`

- [ ] **Step 1: Write the failing tests.**
  - `giftReveal.test.ts`: `ticketText` returns the Global Constraints table for each kind. The cup and the keychain
    use `gift.name` as the title.
  - `GiftReveal.test.tsx`, with fake timers and the existing `usePreferences` test setup used by
    `OrderDialogs.test.tsx`:
    - `shows the closed box, then the open box, then the ticket with the gift's name`: at 0, at 1000 and at
      2000 ms;
    - `shows the ting ting line under the ticket`;
    - `closes itself after 5 s`: `onClose` is called once at 5000 ms;
    - `closes on a touch`: a click on the overlay calls `onClose`.
- [ ] **Step 2: Run** `npx vitest run src/giftReveal.test.ts src/components/GiftReveal.test.tsx` (in `frontend/`).
  Expected: FAIL, the modules are not found.
- [ ] **Step 3: Implement** `giftReveal.ts` and `GiftReveal.tsx`.
  - The overlay is a full-screen button-like layer with `role="dialog"` and `aria-label` = the ting ting line.
  - Its images are `/gift/box-closed.webp`, `/gift/box-open.webp` and `/gift/ticket.webp`. The ticket text sits on
    the ticket's white part.
  - Texts go through `t()`. The styles live in `gift-reveal.css`, imported by the component as `PopupLogo`
    imports its CSS.
  - Clear the timers on unmount.
- [ ] **Step 4: Wire it in `App.tsx`.**
  - Add `const [giftShown, setGiftShown] = useState<Gift | null>(null)` and a ref `revealed = useRef(new Set<string>())`.
  - Add `function revealGift(orderId: string)`:
    - return if `revealed.current.has(orderId)` or `stateRef.current.cart.length > 0`;
    - find the gift with `pickGiftOrder(orderId, success, …)`. Pass `[]` first; only when that gives `null`, call
      again with `(await api.progress(token)).orders`, and ignore a failed fetch;
    - when a gift is found, add the id to `revealed` and call `setGiftShown(gift)`.
  - Call it in the three paid places: the `progress` view with `order_id` (about line 288) and the two `onPaid`
    handlers (about lines 1229 and 1281).
  - Clear `giftShown` and `revealed` in `clearGuestState`.
  - Render `{giftShown && <GiftReveal gift={giftShown} onClose={() => setGiftShown(null)} />}` beside the other
    dialogs.
  - Put the find-the-order logic in `giftReveal.ts` as
    `pickGiftOrder(orderId: string, shown: Order | null, fetched: Order[]): Gift | null`. Test it in
    `giftReveal.test.ts`, because there is no `App` test file to extend:
    - it uses `shown` when the ids match;
    - it falls back to `fetched`;
    - it returns `null` for an order without `gift`.
- [ ] **Step 5: Run** in `frontend/`: `npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check`.
  Expected: all pass. The one known lint warning is in `VoucherScanDialog.tsx`.

### Task 6: Docs and the whole-suite check

**Files:**
- Modify: `docs/workflows/merchant-checkout.md`. Add a "Gift on the receipt (2026-12-09, lab)" section of at most
  8 lines: the switch, the rule, the POS line or sentence, the fallback, the hidden voucher off, and a link to the
  spec.
- Modify: `docs/PROGRESS.md`. Add a new entry at the end: what was built, the tests run with their counts, the live
  check of 2026-12-09 11:54, and "not live, not committed".
- Modify: `docs/superpowers/specs/2026-12-09-kiosk-receipt-gift-design.md`, status line: "built in the lab, not
  live".

- [ ] **Step 1: Run** `.venv/bin/ruff check trendcoffee tests` and `.venv/bin/ruff format --check trendcoffee tests`.
  Expected: no findings in the files this plan touched. Findings in other files belong to other sessions: list
  them, do not fix them.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`.
  Expected: no new failures beyond the known ones in `CLAUDE.md`, and the new tests pass. Record the counts.
- [ ] **Step 3: Write the two doc changes above** with the counts from Step 2.
