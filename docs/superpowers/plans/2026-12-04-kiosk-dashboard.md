# Kiosk Staff Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A staff page at `/dashboard` with kiosk revenue, the kiosk's orders and the Kiosk settings, and a sales history that outlives the 30-day order purge.

**Architecture:** A read-only `trendcoffee/dashboard.py` totals live and kept orders for two staff-only routes. `Service.new_session` copies paid orders into `sales_history` before purging. A second Vite entry (`dashboard.html`, `src/dashboard/`) renders the page; the guest app is not changed.

**Tech Stack:** Python 3.12, FastAPI, SQLite, pytest; React 19, TypeScript, Vite 8, Tailwind, Vitest (no DOM: components are tested with `renderToString`).

**Spec:** `docs/superpowers/specs/2026-12-04-kiosk-dashboard-design.md`

## Global Constraints

- No commits unless the owner asks. The tree is shared: in files with other sessions' hunks, add only; never revert or reformat. Run Prettier/Ruff format only on new files and check existing ones.
- No new package, Python or npm.
- Money counts only for `payment_status == "paid"`. Charged amount: `payment.amount_vnd`, else `payable_vnd`, else `total_vnd`.
- Method keys: `cash`, `bank`, `card`, `xu`. Shop values: `cash`→cash, `credit-card`→card, `bank-transfer`→bank, `point`→xu. Without a shop value: `payment_method == "xu"` → xu, else bank.
- Days and hours are `Asia/Ho_Chi_Minh`.
- No cup count anywhere.
- `sales_history` holds no session, member, order note or line note.
- The dashboard never opens or links to `/`. Idle lock: 5 minutes. Auto refresh: 60 s. The staff code is held in memory only.
- UI strings are Vietnamese with English entries in `frontend/src/translations.ts`.
- The merchant API gets no new request.

## Before Task 1

- [ ] Save `git diff` of each shared file to the scratchpad as a baseline, so this work can be told apart from other sessions'. With their hunks today: `trendcoffee/api.py`, `merchant.py`, `service.py`, `frontend/src/api.ts`, `translations.ts`, `docs/PROGRESS.md`. Clean today: `trendcoffee/store.py`, `KioskTimingSettings.tsx`, `vite.config.ts`.
- [ ] Run tests that touch dates under `TZ=UTC`: this host is on Vietnam time and would hide a local-time bug.

## Review Focus

- A purge that cannot copy an order: the guest session still starts and the order is not lost (Task 2).
- Old order shapes (no `vibrating_card`, `payment_method` or `payment`): listed and counted, no crash (Task 3).
- One order both stored and kept (backfill run twice, or backfill of a live order): counted once (Tasks 3, 4).
- Orders at 23:59 and 00:00 Vietnam time: the correct day (Task 3).
- Staff switch presets quickly: an older response never replaces a newer one (Task 6).

---

### Task 1: Store the shop's payment method

**Files:**
- Modify: `trendcoffee/merchant.py` (`MerchantClient.payment`, the paid branch)
- Create: `tests/test_dashboard.py`

**Interfaces:**
- Produces: a paid payment dict has `"shop_method": str` (the shop's `paymentMethod`) when the shop sends one.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from trendcoffee.merchant import MerchantClient


def shop(monkeypatch, remote):
    client = MerchantClient()
    monkeypatch.setattr(client, "validate", lambda remote, order: None)
    monkeypatch.setattr(client, "payable", lambda remote, order: 45000)
    order = {"id": "o1", "created_at": "2026-12-04T03:00:00+00:00", "merchant": {"order_slug": "s1"}}
    return client.payment(remote, order)


@pytest.mark.parametrize("method", ["cash", "credit-card", "bank-transfer", "point"])
def test_a_paid_payment_keeps_the_shops_method(monkeypatch, method):
    remote = {"status": "paid", "payment": {"amount": 45000, "paymentMethod": method}}
    assert shop(monkeypatch, remote)["shop_method"] == method


def test_an_unpaid_payment_has_no_shop_method(monkeypatch):
    assert "shop_method" not in shop(monkeypatch, {"status": "pending", "payment": {}})
```

- [ ] **Step 2:** `.venv/bin/python -m pytest -q tests/test_dashboard.py` → 4 FAIL with `KeyError: 'shop_method'`.
- [ ] **Step 3:** In the `result["status"] = "paid"` branch, set `result["shop_method"]` only when `payment.get("paymentMethod")` is a non-empty `str`.
- [ ] **Step 4:** `.venv/bin/python -m pytest -q tests/test_dashboard.py tests/test_merchant*.py tests/test_hidden_voucher.py tests/test_service_loyalty.py tests/test_invoice_printing.py tests/test_paid_notice.py` → all pass.

### Task 2: Keep paid orders when a session is purged

**Files:**
- Create: `trendcoffee/dashboard.py`
- Modify: `trendcoffee/store.py` (schema), `trendcoffee/service.py` (`new_session`)
- Test: `tests/test_dashboard.py`

**Interfaces:**
- Consumes: Task 1 `payment["shop_method"]`.
- Produces:
  - Table `sales_history (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, data TEXT NOT NULL)`.
  - `dashboard.method_of(order: dict) -> str` (`cash|bank|card|xu`)
  - `dashboard.charged(order: dict) -> int`
  - `dashboard.sales_record(order: dict, print_state: str | None) -> dict` with keys `id, created_at, vibrating_card, lines ([{name, quantity, options, subtotal_vnd}]), total_vnd, charged_vnd, method, voucher_discount_vnd, points_used, fulfillment, table_label, print_state, shop_slug`. Missing optional values are `None` (`lines` is `[]`, `options` is `{}`); a missing `id`, `created_at` or `total_vnd` raises.

- [ ] **Step 1: Write the failing tests** (`svc` is the `tests/conftest.py` fixture)

```python
import json

from test_service import line


def paid_order(svc, paid=True):
    token = svc.new_session()
    quote = svc.quote(token, [line(quantity=2, note="ít đá")], fulfillment="takeaway")
    order = svc.submit(token, quote["id"], quote["confirmation_token"], True)
    if paid:
        svc.staff_update(order["id"], payment_status="paid")
    return order


def expire_all(svc):
    with svc.store.connect(write=True) as db:
        db.execute("UPDATE sessions SET expires=0")


def kept(svc):
    with svc.store.connect() as db:
        return [json.loads(r[0]) for r in db.execute("SELECT data FROM sales_history")]


def test_the_purge_keeps_paid_orders_without_guest_data(svc):
    order, unpaid = paid_order(svc), paid_order(svc, paid=False)
    expire_all(svc)
    svc.new_session()
    [record] = kept(svc)
    assert record["id"] == order["id"] != unpaid["id"]
    assert (record["charged_vnd"], record["method"]) == (60000, "bank")
    assert record["lines"] == [
        {"name": "Cà phê sữa", "quantity": 2, "options": {}, "subtotal_vnd": 60000}
    ]
    assert not {"session", "member", "order_note"} & set(record)
    assert "ít đá" not in json.dumps(record, ensure_ascii=False)
    with svc.store.connect() as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0


def test_an_order_that_cannot_be_copied_stays_and_a_session_still_starts(svc):
    order = paid_order(svc)
    with svc.store.connect(write=True) as db:
        db.execute("UPDATE orders SET data=? WHERE id=?", ('{"payment_status":"paid"}', order["id"]))
    expire_all(svc)
    assert svc.new_session()
    with svc.store.connect() as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 1


@pytest.mark.parametrize(
    "order, method",
    [
        ({"payment": {"shop_method": "cash"}, "payment_method": "vietqr"}, "cash"),
        ({"payment": {"shop_method": "credit-card"}}, "card"),
        ({"payment": {"shop_method": "point"}}, "xu"),
        ({"payment": {}, "payment_method": "xu"}, "xu"),
        ({}, "bank"),
    ],
)
def test_the_method_is_the_shops_when_known(order, method):
    assert method_of(order) == method


@pytest.mark.parametrize(
    "order, amount",
    [
        ({"payment": {"amount_vnd": 41000}, "payable_vnd": 42000, "total_vnd": 45000}, 41000),
        ({"payable_vnd": 42000, "total_vnd": 45000}, 42000),
        ({"payment": None, "total_vnd": 45000}, 45000),
    ],
)
def test_the_charged_amount(order, amount):
    assert charged(order) == amount
```

Import `from trendcoffee.dashboard import charged, method_of`.

- [ ] **Step 2:** run the file → new tests FAIL (`ModuleNotFoundError: trendcoffee.dashboard`).
- [ ] **Step 3:** Add the table to `Store.__init__`'s script; write the three functions in `dashboard.py` (it never writes).
- [ ] **Step 4:** In `new_session`, per expired session and inside the existing write transaction, before the deletes: read its orders `LEFT JOIN print_jobs` (the cascade removes `print_jobs` with the order), `INSERT OR IGNORE` a record for each paid one. If a record cannot be built (any exception), log it with the order id and skip purging **that whole session**; the other sessions and the new one proceed.
- [ ] **Step 5:** `.venv/bin/python -m pytest -q tests/test_dashboard.py tests/test_service.py` → pass.

### Task 3: Totals and the order list

**Files:**
- Modify: `trendcoffee/dashboard.py`
- Test: `tests/test_dashboard.py`

**Interfaces:**
- Consumes: Task 2 `sales_record`, `method_of`, `charged`, table `sales_history`; `service.normalize`.
- Produces:
  - `parse_range(start: str, end: str) -> tuple[date, date]` — `ServiceError("invalid_date_range", 400)` for a bad date, `start > end`, or more than 366 days inclusive.
  - `overview(store, start: date, end: date) -> dict`: `{"from", "to", "group": "day"|"hour", "totals": T, "unpaid_orders": int, "rows": [{"key", **T}], "generated_at"}` with `T = {"revenue_vnd", "orders", "methods": {"cash"|"bank"|"card"|"xu": {"orders", "revenue_vnd"}}}`. `key` is `"YYYY-MM-DD"`, or `"00"`–`"23"` when `start == end`. Rows run oldest first and include zero ones.
  - `list_orders(store, start, end, paid="all", method="all", q="", page=1) -> dict`: `{"orders": [Row], "total", "page", "pages"}`, newest first, 50 a page, `pages >= 1`. `Row = {id, created_at, vibrating_card, lines [{name, quantity, options, note, subtotal_vnd}], total_vnd, charged_vnd (None if unpaid), method, paid, payment_state, fulfillment, table_label, print_state, voucher_discount_vnd, points_used, member (label or None), shop_slug}`.
  - Both read live orders plus `sales_history`, one entry per id (the live one wins).

- [ ] **Step 1: Write the failing tests.** Add a helper that inserts rows directly:

```python
from datetime import date

from trendcoffee.dashboard import list_orders, overview, parse_range
from trendcoffee.service import ServiceError


def stored(svc, ident, created_at, paid=True, **extra):
    data = {"id": ident, "created_at": created_at, "total_vnd": 45000,
            "payment_status": "paid" if paid else "unverified",
            "lines": [{"name": "Trà Đào Nhãn", "quantity": 1, "subtotal_vnd": 45000}], **extra}
    with svc.store.connect(write=True) as db:
        db.execute("INSERT OR REPLACE INTO orders (id, data) VALUES (?,?)", (ident, json.dumps(data)))
    return data


DAY = date(2026, 12, 4)


def test_days_follow_vietnam_midnight(svc):
    stored(svc, "late", "2026-12-03T16:59:59+00:00")   # 03/12 23:59:59 in Vietnam
    stored(svc, "early", "2026-12-03T17:00:00+00:00")  # 04/12 00:00:00
    result = overview(svc.store, date(2026, 12, 3), DAY)
    assert [(r["key"], r["orders"]) for r in result["rows"]] == [("2026-12-03", 1), ("2026-12-04", 1)]


def test_totals_count_paid_orders_by_method_and_one_day_is_by_hour(svc):
    stored(svc, "a", "2026-12-04T02:00:00+00:00", payment={"amount_vnd": 40000})
    stored(svc, "b", "2026-12-04T02:30:00+00:00", payment_method="xu")
    stored(svc, "c", "2026-12-04T03:00:00+00:00", paid=False)
    result = overview(svc.store, DAY, DAY)
    assert (result["group"], len(result["rows"]), result["unpaid_orders"]) == ("hour", 24, 1)
    assert (result["totals"]["orders"], result["totals"]["revenue_vnd"]) == (2, 85000)
    assert result["totals"]["methods"]["bank"] == {"orders": 1, "revenue_vnd": 40000}
    assert result["totals"]["methods"]["xu"] == {"orders": 1, "revenue_vnd": 45000}
    assert result["totals"]["methods"]["cash"] == {"orders": 0, "revenue_vnd": 0}
    assert result["rows"][9]["orders"] == 2  # 02:00 UTC is 09:00 in Vietnam


def test_an_order_both_stored_and_kept_counts_once_and_kept_ones_show(svc):
    live = stored(svc, "a", "2026-12-04T02:00:00+00:00")
    old = {**live, "id": "gone"}
    with svc.store.connect(write=True) as db:
        for order in (live, old):
            db.execute("INSERT INTO sales_history VALUES (?,?,?)",
                       (order["id"], order["created_at"], json.dumps(sales_record(order, None))))
    assert overview(svc.store, DAY, DAY)["totals"]["orders"] == 2
    assert {o["id"] for o in list_orders(svc.store, DAY, DAY)["orders"]} == {"a", "gone"}


def test_filters_search_and_pages(svc):
    for n in range(55):
        stored(svc, f"o{n:02}", f"2026-12-04T02:00:{n:02}+00:00", paid=n % 5 != 0,
               vibrating_card=n % 10 + 1)
    stored(svc, "xu", "2026-12-04T03:00:00+00:00", payment_method="xu",
           member={"slug": "m-secret", "label": "Lan"}, session="s")
    first = list_orders(svc.store, DAY, DAY)
    assert (first["total"], first["pages"], len(first["orders"])) == (56, 2, 50)
    assert first["orders"][0]["id"] == "xu" and first["orders"][0]["member"] == "Lan"
    assert "m-secret" not in json.dumps(first)
    assert len(list_orders(svc.store, DAY, DAY, page=2)["orders"]) == 6
    assert list_orders(svc.store, DAY, DAY, paid="unpaid")["total"] == 11
    assert list_orders(svc.store, DAY, DAY, method="xu")["total"] == 1
    assert list_orders(svc.store, DAY, DAY, q="tra dao")["total"] == 56
    assert list_orders(svc.store, DAY, DAY, q="3")["total"] == 6  # pickup card 3
    assert list_orders(svc.store, DAY, DAY, paid="unpaid")["orders"][0]["charged_vnd"] is None


@pytest.mark.parametrize("start, end", [("2026-12-05", "2026-12-04"), ("x", "2026-12-04"),
                                        ("2025-12-03", "2026-12-04")])
def test_a_bad_range_is_refused(start, end):
    with pytest.raises(ServiceError, match="invalid_date_range"):
        parse_range(start, end)
```

Import `sales_record` too. The `stored` orders have only the fields shown, which covers old shapes.

- [ ] **Step 2:** run → FAIL on import.
- [ ] **Step 3:** Implement. Use `ZoneInfo("Asia/Ho_Chi_Minh")`; `q` matches `normalize(q)` in any normalized line name, or equals the card number. `payment_state` is `payment.status`, else `payment_status`; for kept records `"paid"`. `print_state` comes from `print_jobs`.
- [ ] **Step 4:** `TZ=UTC .venv/bin/python -m pytest -q tests/test_dashboard.py` → pass. `.venv/bin/ruff check trendcoffee tests && .venv/bin/ruff format --check trendcoffee tests`.

### Task 4: Fill the history from the 2026-12-04 backup

**Files:**
- Create: `scripts/backfill_sales_history.py`
- Test: `tests/test_dashboard.py`

**Interfaces:**
- Consumes: `dashboard.sales_record`, `Store`.
- Produces: `backfill(database: Path, backup: Path) -> int` (rows added). CLI: `.venv/bin/python scripts/backfill_sales_history.py [--database .runtime/trendcoffee.db] [--backup .runtime/backup-sales-history-2026-12-04/trendcoffee.db]` prints the count.

- [ ] **Step 1: Write the failing test**

```python
import sqlite3

from scripts.backfill_sales_history import backfill


def test_backfill_adds_only_purged_paid_orders_once(svc, tmp_path):
    gone, live, unpaid = paid_order(svc), paid_order(svc), paid_order(svc, paid=False)
    copy = tmp_path / "backup.db"
    with svc.store.connect() as db:
        target = sqlite3.connect(copy)
        db.backup(target)
        target.close()
    with svc.store.connect(write=True) as db:
        db.execute("DELETE FROM orders WHERE id IN (?,?)", (gone["id"], unpaid["id"]))
    assert backfill(svc.store.path, copy) == 1
    assert backfill(svc.store.path, copy) == 0
    assert [r["id"] for r in kept(svc)] == [gone["id"]]
    assert live["id"] != gone["id"]
```

- [ ] **Step 2:** run → FAIL on import.
- [ ] **Step 3:** Open the backup read-only (`file:…?mode=ro`); skip ids present in live `orders` or `sales_history`; insert in one `Store.connect(write=True)` transaction.
- [ ] **Step 4:** run → pass. Do **not** run it on the live database yet (Task 7).

### Task 5: Staff routes

**Files:**
- Modify: `trendcoffee/api.py`
- Test: `tests/test_dashboard.py`

**Interfaces:**
- Consumes: `parse_range`, `overview`, `list_orders`; the `staff` dependency.
- Produces: `GET /api/staff/dashboard/overview?from&to` and `GET /api/staff/dashboard/orders?from&to&paid&method&q&page`, returning the Task 3 shapes. `paid` and `method` are `Literal` query parameters, `q` at most 100 characters, `page >= 1`.

- [ ] **Step 1: Write the failing test**

```python
from fastapi.testclient import TestClient

from trendcoffee.api import create_app


def test_the_routes_need_the_staff_code(svc):
    stored(svc, "a", "2026-12-04T02:00:00+00:00")
    client = TestClient(create_app(service=svc, staff_token="s3cret"))
    query = "?from=2026-12-04&to=2026-12-04"
    for name in ("overview", "orders"):
        url = f"/api/staff/dashboard/{name}{query}"
        assert client.get(url).status_code == 403
        assert client.get(url, headers={"Authorization": "Bearer s3cret"}).status_code == 200
    headers = {"Authorization": "Bearer s3cret"}
    assert client.get("/api/staff/dashboard/overview" + query, headers=headers).json()["totals"]["orders"] == 1
    bad = client.get("/api/staff/dashboard/overview?from=2026-12-05&to=2026-12-04", headers=headers)
    assert (bad.status_code, bad.json()) == (400, {"error": "invalid_date_range"})
```

- [ ] **Step 2:** run → FAIL (404).
- [ ] **Step 3:** Add the two routes beside `/api/staff/metrics`, with `Query(alias="from")` / `Query(alias="to")`.
- [ ] **Step 4:** run `tests/test_dashboard.py tests/test_api.py` → pass except the two documented expired-bundle/greeting failures in CLAUDE.md.

### Task 6: The page

**Files:**
- Create: `frontend/src/dashboard/{data.ts,data.test.ts,DashboardApp.tsx,StaffGate.tsx,OverviewView.tsx,RevenueChart.tsx,OrdersView.tsx,main.tsx,dashboard.css,views.test.tsx}`
- Modify: `frontend/src/api.ts`, `frontend/src/translations.ts`, `frontend/src/components/KioskTimingSettings.tsx`

**Interfaces:**
- Consumes: Task 5 routes; `api.checkStaffCode`, `money`, `ApiError.code`, `PreferencesProvider`, `usePreferences`, `Button`.
- Produces:
  - `data.ts`: types `Totals`, `Overview`, `DashboardOrder`, `OrderPage` matching Task 3; `type Range = { from: string; to: string }`; `presetRange(preset: 'today'|'week'|'month', now: Date): Range`; `barHeights(values: number[], max: number): number[]` (pixels, 0 when all are 0); `IDLE_LOCK_MS = 300_000`; `REFRESH_MS = 60_000`; `latestOnly(): <T>(work: Promise<T>) => Promise<T | undefined>` (resolves `undefined` when a newer call started).
  - `api.dashboardOverview(code: string, range: Range)`, `api.dashboardOrders(code: string, query: Range & { paid, method, q, page })`; message `invalid_date_range: 'Khoảng ngày không hợp lệ (tối đa 366 ngày).'`.
  - `KioskTimingSettings(props?: { staffCode?: string; initialInfo?: KioskTimingInfo })` — with `staffCode` it uses it and renders no code field; `initialInfo` seeds the form (for tests). The popup passes neither.
  - `OverviewReport({ data }: { data: Overview })` and `OrdersTable({ page }: { page: OrderPage })` are presentational and exported.

- [ ] **Step 1: Write the failing tests**

```ts
// data.test.ts
const now = new Date('2026-12-03T17:30:00Z') // 04/12 00:30 in Vietnam
expect(presetRange('today', now)).toEqual({ from: '2026-12-04', to: '2026-12-04' })
expect(presetRange('week', now)).toEqual({ from: '2026-11-28', to: '2026-12-04' })
expect(presetRange('month', now)).toEqual({ from: '2026-12-01', to: '2026-12-04' })
expect(barHeights([0, 50, 100], 120)).toEqual([0, 60, 120])
expect(barHeights([0, 0], 120)).toEqual([0, 0])
const latest = latestOnly()
let finishFirst!: (v: string) => void
const first = latest(new Promise<string>((r) => (finishFirst = r)))
const second = latest(Promise.resolve('new'))
finishFirst('old')
expect(await second).toBe('new')
expect(await first).toBeUndefined()
```

`views.test.tsx` (mock `../usePreferences` as `HiddenVoucherField.test.tsx` does, with `language: 'vi'`):

- `renderToString(<DashboardApp />)` contains `Mã nhân viên`, not `Tổng quan` nor `Doanh thu`.
- `<OverviewReport data={twoDays}/>` contains `Doanh thu`, `Tổng đơn hàng`, `Tiền mặt`, `Chuyển khoản`, `Thẻ tín dụng`, `Xu`, `Kiosk chỉ nhận VietQR và Xu` (shown while cash and card are 0), one `<rect` per row, `money(85000)`, a `Tổng` table row, and not `Số ly`.
- `<OrdersTable page={onePaidOneUnpaid}/>` contains the card number, item names, `Đã trả`, `Chưa trả`, and `‹`/`›`.
- `<KioskTimingSettings initialInfo={info}/>` contains `id="kiosk-timing-staff"`; with `staffCode="x"` it does not, and still contains `Khoảng cách`.

- [ ] **Step 2:** `cd frontend && TZ=UTC npx vitest run src/dashboard` → FAIL (missing modules).
- [ ] **Step 3:** Implement `data.ts` and the api additions.
- [ ] **Step 4:** Add the two `KioskTimingSettings` props.
- [ ] **Step 5:** Implement the views to the spec's "The page" sketch.
  - `DashboardApp`: holds the code in state; no fetch before `checkStaffCode` succeeds; tabs `Tổng quan | Đơn hàng | Kiosk`; **Khóa** button; `pointerdown`/`keydown` reset the idle timer, checked against wall time so a sleeping tab locks on wake; any `staff_forbidden` returns to the gate.
  - `StaffGate`: the masked text input used by `StaffUnlock` (not a password field).
  - `OverviewView`: presets plus custom dates, **Làm mới**, 60 s refresh, `latestOnly`, the unpaid note and the line "Số liệu theo những gì kiosk ghi nhận; hoàn tiền tại quán không được tính.", loading, empty and error states.
  - `OrdersView`: the filters, `latestOnly`, a changed filter resets to page 1, a row opens its detail (lines with options and note, discount, points, member label, shop slug).
  - `RevenueChart`: hand-drawn SVG, one bar per row, the value in a `<title>` and shown under the chart when a bar is tapped.
  - `main.tsx`: the same nonce setup as `src/main.tsx`, imports `../index.css` then `dashboard.css`, wraps in `PreferencesProvider`.
  - `dashboard.css`: page scrolls, wide tables scroll sideways, usable at 360 px.
  - No `VirtualKeyboard`, no link to `/`.
  - Add every new string to `translations.ts`.
- [ ] **Step 6:** `npx vitest run && TZ=UTC npx vitest run src/dashboard && npm run typecheck && npm run lint && npm run format:check` → pass (a format failure in a file this task did not touch is left as is and reported).

### Task 7: Serve, build, verify, go live

**Files:**
- Create: `frontend/dashboard.html`
- Modify: `frontend/vite.config.ts`, `trendcoffee/api.py`, `docs/PROGRESS.md` (append), `trendcoffee/static/` (built)
- Test: `tests/test_dashboard.py`

**Interfaces:**
- Consumes: `src/dashboard/main.tsx`.
- Produces: `GET /dashboard` and `GET /dashboard.html`.

- [ ] **Step 1: Write the failing test**

```python
def test_the_page_gets_its_style_nonce(svc):
    client = TestClient(create_app(service=svc, staff_token="s3cret"))
    for path in ("/dashboard", "/dashboard.html"):
        page = client.get(path)
        assert page.status_code == 200 and "__CSP_NONCE__" not in page.text
        assert "'nonce-" in page.headers["Content-Security-Policy"]
        assert "kiosk-assets/dashboard-" in page.text
```

- [ ] **Step 2:** run → FAIL (404).
- [ ] **Step 3:** `dashboard.html`: `index.html`'s head without the `staff-prompt` meta, title `Trend Coffee — Dashboard`, script `/src/dashboard/main.tsx`. In `vite.config.ts` add `build.rolldownOptions.input` with `index` and `dashboard`. In `api.py` add both paths to the nonce condition and add the page route before the static mount.
- [ ] **Step 4: Stop and ask the owner before building.** Static files are served from disk, so a build changes the guest page `/` at once, without a restart. Show `git status --short frontend/src` (other sessions' uncommitted work would ship, and their unfinished code can fail `tsc -b`), and that `npm run build` deletes `kiosk-assets` first, which breaks an open guest page that later loads a chunk. Offer:
  - **A (full build):** `npm run build` when no guest session is active; ships everything.
  - **B (dashboard only):** `npx vite build` with only the `dashboard` input into a scratchpad `outDir` (no `npm run`, so no `prebuild`), then copy `dashboard.html` and its assets into `trendcoffee/static/` without removing anything. `/` is not touched.
- [ ] **Step 5:** Check `.venv/bin/python scripts/kiosk.py status`, then build the way the owner chose.
- [ ] **Step 6:** `TZ=UTC .venv/bin/python -m pytest -q tests/test_dashboard.py` → pass; then the full root command from CLAUDE.md → no failures beyond its documented baseline.
- [ ] **Step 7:** Browser check on an isolated server: copy the database **into the scratchpad, not `.runtime/`** (the Kiosk timing and voucher files sit next to the database, so a save would change the live kiosk), another port, `TREND_STAFF_TOKEN=test`, merchant and voice off. `/dashboard` at desktop and 360 px, gate, three tabs, a save on the Kiosk tab, no console or CSP errors; `/` and its Settings → Kiosk popup look as before. Stop the server and delete the copy (it holds guest data).
- [ ] **Step 8:** Compare one past day's Overview totals with a direct SQL sum of that day's paid orders.
- [ ] **Step 9:** Go live: run the restart check in CLAUDE.md (`find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>'`), **tell the owner what a restart will load**, then restart the API. Run `scripts/backfill_sales_history.py` once and report the count. Also close or restart every `trendcoffee mcp` process on the live database (it purges with the old code), and run the backfill again just before the backup is deleted (final review, 2026-12-08).
- [ ] **Step 10:** Append a `docs/PROGRESS.md` entry. Keep the backup; delete it only after the owner has seen the totals and says so.
