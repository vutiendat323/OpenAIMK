# Reward / Marketing Campaigns Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Managers create, edit, run, pause and end receipt-gift campaigns from `/dashboard` (Reward / Marketing),
with tiers, schedule, stock, a report and a change log; the kiosk picks each order's gift from the one running
campaign, behind the owner's `TREND_CAMPAIGNS` switch.

**Architecture:** A pure module `trendcoffee/campaigns.py` holds the rules (validation, schedule, tier, gift). A
repository `trendcoffee/campaign_store.py` owns three new SQLite tables and the state machine. `Service._choose_gift`
asks the repository for the running campaign instead of the environment; stock is counted in the transaction that
marks an order paid. Staff routes in `api.py` feed a new dashboard section. The receipt-gift POS path (line or
sentence, validate, fallback, Codex strip, pop-up) stays, generalised from cup/keychain to any gift item.

**Tech Stack:** Python 3.12, FastAPI, SQLite, pytest, httpx `MockTransport`; React 19, TypeScript, Vitest
(`renderToString` tests), shadcn template components in `frontend/src/dashboard/ui` and `frontend/src/components/ui`.

**Spec:** `docs/superpowers/specs/2026-12-09-kiosk-reward-campaigns-design.md` (approved 2026-12-09). Read it first;
it builds on `docs/superpowers/specs/2026-12-09-kiosk-receipt-gift-design.md` (built in the lab, uncommitted).

## Global Constraints

- One campaign at a time: at most one row with `state IN ('active','paused')`, enforced by a partial unique index.
- Stored states `draft | active | paused | archived`; shown states derived (spec table). Actions `start`
  (draft→active), `pause` (active→paused), `resume` (paused→active), `end` (active|paused→archived), `copy` (any →
  new draft, empty stock).
- Owner's switch: `TREND_CAMPAIGNS` exactly `"1"`. Off: `start`/`resume` → `ServiceError("campaigns_disabled", 403)`,
  and `_choose_gift` gives no gift even for an `active` row.
- Schedule in shop time `Asia/Ho_Chi_Minh`: `starts_on`/`ends_on` inclusive (`ends_on` may be null), `weekdays` 1–7
  Monday = 1 (empty = every day), `hours` `{"from","until"}` `HH:MM`, `from < until`, `until` exclusive, or null.
- Tiers: 1–6, unique `min_vnd`, int ≥ 0 and a multiple of 1,000; reward `{"type":"item","product","name"}` or
  `{"type":"voucher","percent"}` (int 1–100). `fallback_percent` int 1–100 or null. `name` 1–80 characters.
- Error codes (exact): `campaign_name`, `campaign_dates`, `campaign_hours`, `campaign_tiers`, `campaign_reward`
  (400); `campaign_not_found` (404); `campaign_conflict`, `campaign_in_use`, `invalid_transition` (409);
  `campaigns_disabled` (403); `campaign_items_unchecked` (503).
- Saved gift (`order["gift"]`): `{"kind": "item"|"voucher", "campaign", "tier", "product", "variant", "name",
  "percent", "fallback_percent"}` (+ `"fallback": "create_refused"|"unavailable"`). Voucher name
  `f"Voucher {percent}%"`. Orders with the lab kinds `cup`/`keychain` are read as `item`.
- POS sentence: exactly `f"Quà Trend AI 1 voucher {percent}% cho đơn."`, percent from the saved gift.
- No running campaign (or switch off): POS payload, description and hidden voucher exactly as before, staff menu
  never read. Hidden voucher off exactly when the order has a `gift`.
- The log (`campaign_log.data`) and every log line: never a staff code, member slug or voucher code.
- `TREND_GIFTS*` / `TREND_GIFT_*_PRODUCT` are no longer read; one warning at API start when any is set.
- Seeded draft (only when `campaigns` is empty): name `ORDER TREND AI – 100% TRÚNG QUÀ`; tiers 0 → voucher 15,
  100,000 → item `b28f719e0f` "Móc khóa TrendAI", 200,000 → item `2f43d72362` "Ly TrendAI"; `fallback_percent` 15;
  `starts_on` today, `ends_on` null, weekdays `[]`, hours null; log action `seeded`.
- Dashboard texts through `t()` with Vietnamese source and English in `translations.ts`. Section label
  `Reward / Marketing`, icon lucide `Gift`. Switch-off text: `Chủ quán chưa mở chương trình quà trên kiosk này.`
- Python: Ruff, 100 columns, `ServiceError(code, status)`. TS: Prettier single quotes, no semicolons, 100 columns.
- **Do not run `npm run build`. Do not commit.** Shared tree: `service.py`, `merchant.py`, `api.py`, `dashboard.py`,
  `store.py`, `App.tsx`, `api.ts`, `types.ts`, `translations.ts`, `DashboardApp.tsx`, `DashboardShell.tsx` may hold
  other sessions' hunks; edit around them, never revert or reformat them (no `ruff format`/Prettier `--write` on
  those files; fix your own lines by hand).

## Review Focus

1. **A paid order saved again** (payment poll, invoice worker, staff marking) counts its gift's stock once only.
   Test in Task 4.
2. **A campaign edited after an order was placed**: the order's description, validation and pop-up use the saved
   gift. Test in Task 4.
3. **The switch removed while a campaign is `active`**: orders go exactly as without campaigns. Test in Task 4.
4. **Two managers press Chạy on two campaigns at once**: the database refuses the second. Test in Task 2.
5. **Shop-time edges**: 23:30 UTC is the next shop day; `hours.until` exclusive; weekday of the shop day. Test in
   Task 1.

---

### Task 1: Campaign rules (pure)

**Files:**
- Create: `trendcoffee/campaigns.py`
- Test: `tests/test_campaigns.py`

**Interfaces:**
- Produces:
  - `switch_on(environ: Mapping[str, str] = os.environ) -> bool`
  - `validate(data: dict) -> dict`: the normalised data (weekdays sorted unique; tiers sorted by `min_vnd`, each
    with an `id` (8 hex chars, kept when given)); raises the 400 codes above.
  - `in_schedule(data: dict, now: datetime) -> bool`
  - `shown_state(state: str, data: dict, now: datetime, enabled: bool) -> str`, one of `draft`, `scheduled`,
    `running`, `off_hours`, `ended`, `paused`, `archived`, `switch_off` (`switch_off` for `active` when not enabled).
  - `pick_tier(data: dict, total_vnd: int) -> dict | None`
  - `choose(campaign_id: str, data: dict, tier: dict, available: dict[str, dict], stock: dict[str, int | None])
    -> dict | None`: the saved-gift dict; `available` maps a product slug to `{"variant", "name", "available"}`.
  - `voucher_gift(campaign_id, tier_id, percent, fallback_percent, fallback=None) -> dict`
  - `seed_data(today: date) -> dict`, `SEED_NAME`, `MAX_TIERS = 6`

- [ ] **Step 1: Write the failing tests** in `tests/test_campaigns.py`:

```python
from datetime import UTC, date, datetime

import pytest

from trendcoffee import campaigns as c
from trendcoffee.service import ServiceError

CUP, KEY = "2f43d72362", "b28f719e0f"


def data(**changes):
    base = {"name": "Tết", "starts_on": "2026-12-10", "ends_on": "2026-12-20", "weekdays": [],
            "hours": None, "fallback_percent": 15,
            "tiers": [{"min_vnd": 0, "reward": {"type": "voucher", "percent": 15}},
                      {"min_vnd": 100_000, "reward": {"type": "item", "product": KEY, "name": "Móc khóa"}},
                      {"min_vnd": 200_000, "reward": {"type": "item", "product": CUP, "name": "Ly"}}]}
    return c.validate({**base, **changes})


AVAILABLE = {CUP: {"variant": "e4a5", "name": "Ly TrendAI", "available": True},
             KEY: {"variant": "5425", "name": "Móc khóa TrendAI", "available": True}}


def test_the_switch_is_exactly_one():
    assert c.switch_on({"TREND_CAMPAIGNS": "1"}) is True
    assert c.switch_on({"TREND_CAMPAIGNS": "true"}) is False
    assert c.switch_on({}) is False


@pytest.mark.parametrize("change,code", [
    ({"name": ""}, "campaign_name"), ({"name": "x" * 81}, "campaign_name"),
    ({"ends_on": "2026-12-09"}, "campaign_dates"), ({"starts_on": "soon"}, "campaign_dates"),
    ({"hours": {"from": "17:00", "until": "14:00"}}, "campaign_hours"),
    ({"weekdays": [0]}, "campaign_dates"),
    ({"tiers": []}, "campaign_tiers"),
    ({"tiers": [{"min_vnd": 1500, "reward": {"type": "voucher", "percent": 15}}]}, "campaign_tiers"),
    ({"tiers": [{"min_vnd": 0, "reward": {"type": "voucher", "percent": 0}}]}, "campaign_reward"),
    ({"tiers": [{"min_vnd": 0, "reward": {"type": "item", "product": "", "name": "Ly"}}]},
     "campaign_reward"),
    ({"fallback_percent": 101}, "campaign_reward"),
])
def test_validation_codes(change, code):
    with pytest.raises(ServiceError) as caught:
        data(**change)
    assert caught.value.code == code and caught.value.status == 400


def test_tiers_are_sorted_and_get_ids():
    tiers = data()["tiers"]
    assert [t["min_vnd"] for t in tiers] == [0, 100_000, 200_000]
    assert all(len(t["id"]) == 8 for t in tiers)


def test_schedule_in_shop_time():
    d = data(weekdays=[4], hours={"from": "14:00", "until": "17:00"})  # Thursday, 14-17
    # 2026-12-10 is a Thursday; 07:00 UTC = 14:00 shop time.
    assert c.in_schedule(d, datetime(2026, 12, 10, 7, 0, tzinfo=UTC)) is True
    assert c.in_schedule(d, datetime(2026, 12, 10, 10, 0, tzinfo=UTC)) is False  # 17:00 excluded
    assert c.in_schedule(d, datetime(2026, 12, 11, 7, 0, tzinfo=UTC)) is False  # Friday
    every = data()
    assert c.in_schedule(every, datetime(2026, 12, 9, 23, 30, tzinfo=UTC)) is True  # 10th in Vietnam
    assert c.in_schedule(every, datetime(2026, 12, 20, 17, 0, tzinfo=UTC)) is False  # 21st


def test_shown_states():
    d, before = data(), datetime(2026, 12, 1, tzinfo=UTC)
    assert c.shown_state("active", d, before, True) == "scheduled"
    assert c.shown_state("active", d, datetime(2026, 12, 12, 5, tzinfo=UTC), True) == "running"
    assert c.shown_state("active", d, datetime(2026, 12, 25, tzinfo=UTC), True) == "ended"
    assert c.shown_state("active", d, datetime(2026, 12, 12, 5, tzinfo=UTC), False) == "switch_off"
    assert c.shown_state("paused", d, before, True) == "paused"


def test_the_tier_and_the_gift():
    d = data()
    assert c.pick_tier(d, 99_999)["min_vnd"] == 0
    tier = c.pick_tier(d, 200_000)
    gift = c.choose("k1", d, tier, AVAILABLE, {})
    assert gift == {"kind": "item", "campaign": "k1", "tier": tier["id"], "product": CUP,
                    "variant": "e4a5", "name": "Ly", "percent": None, "fallback_percent": 15}
    small = c.choose("k1", d, c.pick_tier(d, 50_000), {}, {})
    assert small["kind"] == "voucher" and small["percent"] == 15 and small["name"] == "Voucher 15%"
    assert c.pick_tier(data(tiers=[{"min_vnd": 50_000, "reward": {"type": "voucher", "percent": 10}}]),
                       49_000) is None


def test_an_empty_or_unavailable_item_falls_back_or_gives_nothing():
    d = data()
    tier = c.pick_tier(d, 250_000)
    empty = c.choose("k1", d, tier, AVAILABLE, {CUP: 0})
    assert empty["kind"] == "voucher" and empty["percent"] == 15 and empty["fallback"] == "unavailable"
    locked = {**AVAILABLE, CUP: {**AVAILABLE[CUP], "available": False}}
    assert c.choose("k1", d, tier, locked, {CUP: None})["fallback"] == "unavailable"
    assert c.choose("k1", data(fallback_percent=None), tier, {}, {}) is None


def test_the_seed():
    seed = c.validate(c.seed_data(date(2026, 12, 9)))
    assert seed["name"] == c.SEED_NAME == "ORDER TREND AI – 100% TRÚNG QUÀ"
    assert [(t["min_vnd"], t["reward"].get("product") or t["reward"]["percent"])
            for t in seed["tiers"]] == [(0, 15), (100_000, KEY), (200_000, CUP)]
    assert seed["starts_on"] == "2026-12-09" and seed["ends_on"] is None
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_campaigns.py -q`. Expected: FAIL, `ModuleNotFoundError`.
- [ ] **Step 3: Implement** the Interfaces in `trendcoffee/campaigns.py` (import `SHOP_TZ` from `receipt_gift`;
  `ServiceError` from `service` lazily or at module level if no import cycle). `choose` on an item tier: the item is
  used when `available[product]["available"]` and the stock is missing/None/`> 0`; its `variant` comes from
  `available`, its `name` from the reward. Otherwise `voucher_gift(..., fallback="unavailable")` with
  `fallback_percent`, or None when that is null. A voucher tier needs no `available`.
- [ ] **Step 4: Run** the same command. Expected: all pass.

### Task 2: Tables and the campaign repository

**Files:**
- Modify: `trendcoffee/store.py` (add the three tables and the partial unique index in the `executescript`)
- Create: `trendcoffee/campaign_store.py`
- Test: `tests/test_campaign_store.py`

**Interfaces:**
- Consumes: Task 1.
- Produces `class Campaigns`:
  - `__init__(self, store, gift_items: Callable[[], dict] | None = None, environ=os.environ)`
  - `enabled() -> bool`; `seed(today: date | None = None) -> None` (only when the table is empty)
  - `list(now=None) -> {"enabled": bool, "campaigns": [view]}`; `get(id, now=None) -> view` where view =
    `{"id", "state", "shown", "data", "stock": {product: remaining|None}, "created_at", "updated_at"}`
  - `create(data) -> view`, `save(id, data) -> view`, `act(id, action) -> view` (`copy` returns the new draft),
    `delete(id) -> None`, `set_stock(id, values: dict[str, int | None]) -> view`, `log(id) -> list[dict]`
  - `running(now=None) -> tuple[str, dict] | None` (None when the switch is off or nothing is in schedule)
  - `stock(id) -> dict[str, int | None]`
  - module function `take_stock(db, order) -> None`: inside the caller's transaction, `remaining - 1` for an `item`
    gift's `(campaign, product)` row when `remaining IS NOT NULL`
- Tables: `campaigns(id TEXT PRIMARY KEY, state TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL)`; `CREATE UNIQUE INDEX IF NOT EXISTS one_live_campaign ON campaigns((1)) WHERE state IN
  ('active','paused')`; `campaign_stock(campaign TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE, product
  TEXT NOT NULL, remaining INTEGER, PRIMARY KEY(campaign, product))`; `campaign_log(id INTEGER PRIMARY KEY
  AUTOINCREMENT, campaign TEXT NOT NULL, at TEXT NOT NULL, action TEXT NOT NULL, data TEXT NOT NULL)`.

- [ ] **Step 1: Write the failing tests** (a `Campaigns(Store(tmp_path / "k.db"), gift_items=lambda: AVAILABLE,
  environ={"TREND_CAMPAIGNS": "1"})` fixture; `data()`/`AVAILABLE` as in Task 1):
  - `test_seed_once`: `seed()` twice → one draft named `SEED_NAME`, one `seeded` log line.
  - `test_start_pause_resume_end_and_copy`: the stored states follow the action table; `copy` of an archived one is
    a new draft with the same data and no stock rows; an unknown action → `invalid_transition` 409.
  - `test_only_one_live_campaign`: start A, start B → `campaign_conflict` 409; also with A paused; after `end` of A,
    B starts.
  - `test_the_database_refuses_a_second_live_row`: a raw `UPDATE campaigns SET state='active'` on B while A is active
    raises `sqlite3.IntegrityError` (the index, not only the code).
  - `test_switch_off_refuses_start_and_resume`: `environ={}` → `campaigns_disabled` 403; `running()` is None even
    with a row stored `active`.
  - `test_start_checks_the_gift_items`: an item product missing from `gift_items()` → `campaign_reward` 400 on start;
    `gift_items=lambda: None` (the POS cannot be read) → `campaign_items_unchecked` 503; saving an `active` campaign
    whose item has since gone missing succeeds.
  - `test_delete_only_an_unused_draft`: delete a draft → gone; delete an active one → `invalid_transition`; a
    campaign referenced by any order's `gift.campaign` (insert a stored order) → `campaign_in_use` 409.
  - `test_stock_and_take_stock`: `set_stock(id, {CUP: 2, KEY: None})`; `take_stock` with a cup gift twice → 0, a third
    → -1; a keychain gift leaves None; a voucher gift changes nothing; a `stock_set` log line.
  - `test_the_log_records_changes_and_no_secrets`: save changes `name` → a `saved` line with before/after of `name`
    only; the serialized log contains no `"code"` key and no staff-like token.
  - `test_running_follows_the_schedule`: an active campaign outside its hours → `running(now)` None; inside → `(id,
    data)`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_campaign_store.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Every write in one `store.connect(write=True)` transaction with its log line. `start`
  and `resume` check the switch, then `validate`, then the gift items: `gift_items()` returning `None` means the POS
  could not be read (`campaign_items_unchecked`); a product not in the result → `campaign_reward`. `create` and
  `save` validate but never check gift items (drafts may be saved while the POS is unreadable; active and paused
  campaigns skip the check so a manager can always fix them). Catch `sqlite3.IntegrityError` from the index → `campaign_conflict`.
  IDs: `uuid4().hex[:12]`. Times: `now_iso()` from `service`.
- [ ] **Step 4: Run** the same command, then `.venv/bin/python -m pytest tests/test_dashboard.py tests/test_service.py -q`
  (the new tables must not disturb the store). Expected: all pass.

### Task 3: Gift items by product and the voucher sentence by percent

**Files:**
- Modify: `trendcoffee/receipt_gift.py`, `trendcoffee/merchant.py` (`gift_items`, `order_description`, import line)
- Modify: `tests/test_receipt_gift.py` (adapt the Task 1–3 receipt-gift tests to the new shapes; keep their intent)

**Interfaces:**
- Produces:
  - `receipt_gift.gift_menu(menu_items: list) -> dict[str, dict]`: every staff-menu item whose product has
    `isGift is True` and a first variant priced 0, keyed by product slug: `{"variant", "name", "available": bool}`
    (`available` by the existing `_gift_from_item` rules: not locked, active, stock not tracked or `> 0`). Malformed
    entries skipped.
  - `receipt_gift.voucher_sentence(percent: int) -> str` = `f"Quà Trend AI 1 voucher {percent}% cho đơn."`
  - `receipt_gift.gift_note(gift)` accepts kinds `item`, `voucher`, `cup`, `keychain`.
  - `MerchantClient.gift_items() -> dict[str, dict] | None`: `gift_menu(...)` of today's staff menu; **None** (not
    `{}`) when not signed in or the read fails, so callers can tell "unreadable" from "no gift items". Cache as today.
  - `order_description`: the sentence for `gift.kind == "voucher"` uses `gift.get("percent") or 15`.
- Removed: `campaign_on`, `choose_gift`, `gift_products`, `available_gifts`, `CUP_MIN_VND`, `KEYCHAIN_MIN_VND`,
  `VOUCHER_SENTENCE`, `VOUCHER_GIFT` (their callers move in Task 4; until then keep `campaign_on`/`choose_gift`
  importable so the suite stays green, and delete them in Task 4).

- [ ] **Step 1: Write the failing tests** in `tests/test_receipt_gift.py`:
  - `test_gift_menu_lists_every_gift_item_by_product`: a menu with the cup (available), the keychain (locked), a
    drink (`isGift` false) and a malformed entry → exactly `{CUP: {..., "available": True}, KEY: {..., "available":
    False}}`.
  - `test_gift_items_is_none_when_the_menu_cannot_be_read` (login 401, menu 500, `ReadTimeout`).
  - `test_the_voucher_sentence_follows_the_saved_percent`: a voucher gift with `percent: 20` → the paragraph form
    ends `"Quà Trend AI 1 voucher 20% cho đơn. (AI ORDER)"`; without `percent` → `15%`.
  - Adapt the existing `available_gifts`/`gift_items` tests to `gift_menu` and the product-keyed shape.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the Interfaces.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py tests/test_merchant.py tests/test_vibrating_card.py tests/test_merchant_staff.py -q`.
  Expected: all pass.

### Task 4: The Service picks from the running campaign

**Files:**
- Modify: `trendcoffee/service.py` (`__init__`, `_choose_gift`, the `create` helper in `_send_merchant_steps`,
  `_hidden_voucher`, `_save_order`, `staff_update`), `trendcoffee/dashboard.py` (`sales_record`),
  `trendcoffee/receipt_gift.py` (delete what Task 3 kept)
- Test: `tests/test_receipt_gift.py` (the service tests move from `TREND_GIFTS` to a stored campaign)

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces:
  - `Service.campaigns: Campaigns`, built in `__init__` with `gift_items=getattr(merchant, "gift_items", None)`
    wrapped so a missing merchant gives `None`; `seed()` called once there; one warning when any of
    `TREND_GIFTS`, `TREND_GIFTS_FROM`, `TREND_GIFTS_UNTIL`, `TREND_GIFT_CUP_PRODUCT`, `TREND_GIFT_KEYCHAIN_PRODUCT`
    is set: `"TREND_GIFTS* is no longer read; run campaigns from the dashboard (TREND_CAMPAIGNS=1 allows them)"`.
  - `dashboard.sales_record` keeps `"gift": {"campaign", "kind", "name", "percent"}` or None.

- [ ] **Step 1: Write the failing tests** (replace the `gifts(monkeypatch, on)` helper with
  `run_campaign(svc, data, monkeypatch)` that sets `TREND_CAMPAIGNS=1`, creates and starts a campaign through
  `svc.campaigns`; the `GiftShop` fake keeps serving both items with `isGift: true`):
  - Keep and adapt every existing service test (small order → voucher sentence, 100k keychain / 200k cup lines,
    locked item → fallback voucher, refused gift line resent once, second refusal fails, uncertain never resent, retry
    neither chooses nor sends again, points + guest voucher amount, paid stays paid with or without the line, hidden
    voucher off while a gift is given, gift reaches checkout/store/page, Codex strip, checkout log line, invoice
    worker).
  - `test_no_running_campaign_sends_exactly_todays_order`: none stored-active, or the switch off with a row stored
    `active` → POS body without gift line, description literal as today, no `gift` key, no staff-menu read, hidden
    voucher sent.
  - `test_a_voucher_tier_never_reads_the_menu`.
  - `test_below_the_lowest_tier_there_is_no_gift_and_the_hidden_voucher_applies`.
  - `test_an_edit_after_placing_does_not_change_the_placed_order`: place a voucher-15 order, save the campaign with
    voucher 20, then `svc.payment(...)` → still valid, description has `15%`.
  - `test_a_refused_line_without_a_fallback_voucher_is_resent_with_no_gift` (`fallback_percent: None`): second POST
    has no gift line and no sentence; the saved order has no `gift`.
  - `test_stock_is_taken_once_when_paid`: stock cup 5; checkout (no change); paid → 4; the payment poll and the
    invoice worker re-save it paid → still 4; `staff_update(order_id, payment_status="paid")` on another unpaid cup
    order → 3.
  - `test_sales_history_keeps_the_gift`: an expired session's paid gift order → its `sales_history` record has
    `gift.campaign`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
  - `_choose_gift`: keep its early return when `"gift" in order`; `self.campaigns.running()` → None: return order
    unchanged. Else `pick_tier`; None → unchanged. An item tier reads `step("gift menu", gift_items)` (None or an
    exception → `{}`); `choose(...)` with `self.campaigns.stock(id)`; None → unchanged; else save it.
  - `create` helper: on the refused POST of an order with an item gift, save
    `voucher_gift(campaign, tier, fallback_percent, fallback_percent, fallback="create_refused")` when
    `fallback_percent` is set, else remove `gift` from the order before the resend. `_save_order` only merges, so
    give it a keyword-only `drop: tuple[str, ...] = ()` whose keys are deleted from the stored order before the
    updates apply; call `self._save_order(order, drop=("gift",))`.
  - `_hidden_voucher`: return None when `order.get("gift")`; drop the `campaign_on()` call.
  - `HiddenVoucherSetting.describe` (`trendcoffee/hidden_voucher.py`) gets an optional `campaign_running: Callable[[],
    bool]` (wired in `api.py` to `lambda: svc.campaigns.running() is not None`); while it is true and a code is set,
    `problem` is `"gift_campaign"`. Test it in `tests/test_hidden_voucher_setting.py`.
  - `_save_order` and `staff_update`: call `campaign_store.take_stock(db, current)` inside the transaction when the
    order goes from not paid to paid.
  - Delete the removed `receipt_gift` names; fix imports (`kiosk.py` keeps `codex_result`).
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/test_receipt_gift.py tests/test_campaigns.py tests/test_campaign_store.py tests/test_service_vouchers.py tests/test_service_loyalty.py tests/test_hidden_voucher.py tests/test_invoice_printing.py tests/test_dashboard.py -q`.
  Expected: all pass.

### Task 5: Report and staff routes

**Files:**
- Modify: `trendcoffee/dashboard.py` (add `campaign_report`), `trendcoffee/api.py` (routes)
- Test: `tests/test_campaign_api.py`

**Interfaces:**
- Consumes: Tasks 2 and 4.
- Produces:
  - `dashboard.campaign_report(store, campaign_id, first: date | None, last: date | None) -> {"rewards":
    [label], "days": [{"date", "counts": {label: int}}], "totals": {label: int}, "given": int}`; label = the gift's
    `name`; paid orders only; live orders and `sales_history`, each id once; days by `created_at` in shop time.
  - Routes (all `Depends(staff)`): `GET /api/staff/campaigns` (list; each view adds `given` from
    `campaign_report(..., None, None)["given"]`), `POST /api/staff/campaigns`, `PUT /api/staff/campaigns/{id}`,
    `POST /api/staff/campaigns/{id}/{action}`, `DELETE /api/staff/campaigns/{id}`,
    `PUT /api/staff/campaigns/{id}/stock`, `GET /api/staff/campaigns/{id}/report?from=&to=`,
    `GET /api/staff/campaigns/{id}/log`, `GET /api/staff/gift-items` (`{"items": [{"product", "name",
    "available"}], "readable": bool}`). Bodies are plain dicts validated by `campaigns.validate` (no Pydantic model
    beyond `dict`).
- [ ] **Step 1: Write the failing tests** with `TestClient(create_app(svc, staff_token="s"))` as `tests/test_dashboard.py`
  and the hidden-voucher route tests do:
  - every route answers 403 without the staff token;
  - create → save → start → pause → resume → end round trip through HTTP, with the error codes passed through
    (`campaign_conflict`, `campaigns_disabled` without `TREND_CAMPAIGNS`);
  - `test_the_report_counts_paid_gift_orders_by_day_once`: stored orders (one paid cup on day 1, one paid voucher on
    day 2, one unpaid cup, one paid cup both in `orders` and `sales_history`) → totals `{"Ly": 2, "Voucher 15%": 1}`;
  - `gift-items` with an unreadable POS → `readable: false`, `items: []`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_campaign_api.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same command plus `tests/test_api.py -q` (known failure:
  `test_real_faq_routing_…`). Expected: no new failure.

### Task 6: Guest pop-up reads the generalised gift

**Files:**
- Modify: `frontend/src/types.ts` (`Gift`), `frontend/src/giftReveal.ts` (`ticketText`), `frontend/src/giftReveal.test.ts`

**Interfaces:**
- Produces: `type Gift = { kind: 'item' | 'voucher' | 'cup' | 'keychain'; name: string; percent?: number | null }`;
  `ticketText`: voucher → `{ title: 'Voucher {percent}%' (percent ?? 15), detail: 'Cho đơn sau · nhận thẻ tại quầy' }`,
  anything else → `{ title: gift.name, detail: 'Nhận tại quầy' }`.
- [ ] **Step 1: Write the failing tests**: voucher 20 → `Voucher 20%`; voucher without percent → `Voucher 15%`;
  `item` "Bình giữ nhiệt" → that title. Translation of `Voucher {percent}%` stays a pattern (`t('Voucher {percent}%')`
  then replace), with the English entry added.
- [ ] **Step 2: Run** `npx vitest run src/giftReveal.test.ts` (in `frontend/`). Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npx vitest run src/giftReveal.test.ts src/components/GiftReveal.test.tsx`. Expected: pass.

### Task 7: The Reward / Marketing section

**Files:**
- Create: `frontend/src/dashboard/campaigns.ts` (types and pure helpers), `frontend/src/dashboard/RewardView.tsx`,
  `frontend/src/dashboard/CampaignSheet.tsx`, `frontend/src/dashboard/campaigns.test.ts`
- Modify: `frontend/src/dashboard/DashboardShell.tsx` (`Tab` gains `'reward'`, a section after `orders`),
  `frontend/src/dashboard/DashboardApp.tsx` (render `RewardView`), `frontend/src/api.ts` (the routes of Task 5,
  staff code as the token, 12 s timeout), `frontend/src/translations.ts`, `frontend/src/dashboard/views.test.tsx`,
  `frontend/src/hiddenVoucher.ts` (problem `gift_campaign`: `Tạm tắt khi có chương trình quà đang chạy.`, with a
  test in `hiddenVoucher.test.ts`)

**Interfaces:**
- Consumes: Task 5 routes.
- Produces (in `campaigns.ts`): `Campaign`, `CampaignData`, `Tier`, `Reward`, `ShownState` types matching the API;
  `SHOWN_LABELS: Record<ShownState, string>` (Vietnamese: Nháp, Đã lên lịch, Đang chạy, Đang chạy · ngoài khung
  giờ, Đã kết thúc, Tạm dừng, Đã kết thúc, Tạm ngưng: chưa mở công tắc); `CAMPAIGN_ERRORS: Record<code, string>`
  (a Vietnamese sentence per error code above); `tierSummary(data): string` (e.g. `≥200.000đ Ly TrendAI ·
  ≥100.000đ Móc khóa TrendAI · <100.000đ Voucher 15%`); `actionsFor(state, enabled): Action[]`; `emptyDraft(today)`.
- [ ] **Step 1: Write the failing tests**:
  - `campaigns.test.ts`: `tierSummary` of the seed; `actionsFor('draft', false)` has `start` disabled,
    `actionsFor('active', true)` = pause/end, `actionsFor('archived', true)` = copy; every error code has a message.
  - `views.test.tsx` (`renderToString`): the shell lists "Reward / Marketing"; `RewardView`'s list renders a running
    campaign's name, shown label, tier summary, stock "còn 34" and given count; with `enabled: false` the switch-off
    sentence shows and Chạy is disabled; the start confirm lists the two gates (no paid gift order tried live; the
    shop must create the voucher(s): percent type, no cap, every drink, both payment methods, uses and dates).
- [ ] **Step 2: Run** `npx vitest run src/dashboard` (in `frontend/`). Expected: FAIL.
- [ ] **Step 3: Implement.** List page as the spec's sketch; the editor in a right `Sheet` with three tabs (Cài đặt,
  Báo cáo, Nhật ký); gift items for an item reward come from `GET /api/staff/gift-items` (show "POS chưa đọc được"
  when `readable` is false); server errors shown through `CAMPAIGN_ERRORS`; a 403 calls `onForbidden` (lock) as the
  other views do. Keep CSS inside `frontend/src/dashboard/dashboard.css`.
- [ ] **Step 4: Run** in `frontend/`: `npm test`, `npm run typecheck`, `npm run lint`, `npm run format:check`.
  Expected: no new failure in files this task touched (other sessions' known findings listed, not fixed).

### Task 8: Docs and the whole-suite check

**Files:**
- Modify: `docs/workflows/merchant-checkout.md` (rewrite the "Gift on the receipt" section: campaigns from the
  dashboard, `TREND_CAMPAIGNS`, the go-live gates kept), `docs/PROGRESS.md` (new entry), `CLAUDE.md` (one line in the
  dashboard bullet: Reward / Marketing section, `TREND_CAMPAIGNS`), the spec's status line ("built in the lab, not
  live").

- [ ] **Step 1: Run** `.venv/bin/ruff check trendcoffee tests` and `.venv/bin/ruff format --check trendcoffee tests`.
  Expected: no findings in this plan's files; list other sessions' findings.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`.
  Expected: only the known failures from `CLAUDE.md`; record the counts.
- [ ] **Step 3: Write the doc changes** with those counts, and what the owner must still do: set `TREND_CAMPAIGNS=1`
  (restart, ask first), ship the dashboard with the dashboard-only build (owner's yes), the full build for the
  pop-up (owner's yes), and the receipt-gift go-live gates.
