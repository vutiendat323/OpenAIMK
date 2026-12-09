# Reward / Marketing campaigns on the staff dashboard — design, 2026-12-09

Status: approved by the owner 2026-12-09. Built in the lab 2026-12-09, not live, not committed (PROGRESS 2026-12-09); the 3 tables, the index and the seeded draft already exist in the live database since 2026-12-09 15:00 (created by the hourly menu-sync timer, which builds `Service()`). Builds on the receipt gift
(`docs/superpowers/specs/2026-12-09-kiosk-receipt-gift-design.md`, built in the lab, not live, not committed); that
spec stays valid for everything this one does not change.

## Intent

The receipt gift is switched with environment variables (`TREND_GIFTS`, `TREND_GIFTS_FROM`, `TREND_GIFTS_UNTIL`)
and an API restart, and its rule (200,000 đ cup, 100,000 đ keychain, else a 15 % voucher) is fixed in code. The
owner wants the shop's managers to run it themselves from `/dashboard`, the way the big chains' (KFC, Starbucks)
admin consoles run promotions: a list of campaigns, each with a schedule, reward tiers, stock and a report, started
and paused with a button, effective at once.

## Owner decisions (2026-12-09)

| Topic | Decision |
|---|---|
| Where | A new sidebar section "Reward / Marketing" in `/dashboard`, behind the existing staff code. |
| Pattern | Like the big chains' promotion consoles: a campaign list with states, an editor, a report, a change log. |
| How many at once | **One campaign runs at a time.** Another can run only after the current one is paused or ended. |
| What a manager can change | **Everything**: name, schedule (dates, weekdays, hours), tiers (add, remove, change amounts), each tier's reward (a 0 đ gift item from the POS staff menu, or a voucher of X %), stock per gift item. |
| Storage | **SQLite in the kiosk's database** (approach A), not a JSON file. |
| Playback confirmed | The whole design played back on 2026-12-09 and confirmed ("xác nhận"). |
| Owner's master switch | **Kept** ("Có công tắc tổng"): `TREND_CAMPAIGNS=1` in `.runtime/kiosk.env` (an API restart, once) unlocks Chạy; see "Master switch". |

## Goals

1. A manager creates, edits, runs, pauses and ends a receipt-gift campaign from `/dashboard` without a restart.
2. The kiosk picks each order's gift from the running campaign at the moment it sends the order to the POS.
3. Stock per gift item: counted down when an order is paid; an empty or unavailable item falls back to the
   campaign's voucher.
4. A report per campaign: gifts given by reward and by day.
5. A change log: every save and state change, with the time and what changed.
6. Everything the receipt gift already does keeps working: the POS line or sentence, validation, the fallback on a
   refused gift line, the pop-up, Codex never told, the hidden voucher off while a gift is given.

## Non-goals

- Several campaigns at once, stacking or priority rules.
- Other promotion types (buy 1 get 1, happy-hour discounts, member-only offers).
- One code per staff member. The dashboard has one shared staff code, so the log cannot say **who** changed
  something.
- Counter redemption, kiosk-issued voucher codes, QR codes (unchanged from the receipt-gift spec).
- Creating the voucher in the POS. The shop still creates it; the kiosk only prints the sentence.

## Anti-goals (a failure even if it works)

- A campaign problem fails or delays a guest's order. A broken or empty campaign means "no gift", never an error.
- A manager's save changes a gift already chosen for a placed order (validation re-derives the description from the
  saved gift; it must keep reading the saved gift, never the live campaign).
- Two campaigns running, or stock going wrong because two orders were paid at the same moment.
- The guest page changes before the owner approves a full build.

## Approaches

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | Three new tables in the kiosk's SQLite store (`campaigns`, `campaign_stock`, `campaign_log`); stock counted down in the same transaction that marks the order paid. | New tables in the live database (added, no existing table changed). Stock and orders cannot drift. |
| B | One JSON file in `.runtime/`, like the hidden voucher. | Fastest to build from an existing pattern, but stock and orders live in two places and can drift after a crash; the whole file is rewritten on every payment; the log grows inside it. |
| C (dropped) | The POS's own promotions. | The POS has no "gift by bill total" promotion; the kiosk must choose the gift anyway. |

## Design

### Data (in `Store`, `trendcoffee/store.py`; `CREATE TABLE IF NOT EXISTS`, no change to existing tables)

- `campaigns(id TEXT PRIMARY KEY, state TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT, updated_at TEXT)`
  - `state` is the stored state: `draft`, `active`, `paused`, `archived`.
  - A partial unique index allows at most one row whose `state` is `active` or `paused`
    (`CREATE UNIQUE INDEX ... ON campaigns((1)) WHERE state IN ('active','paused')`), so "one at a time" holds in
    the database, not only in the code.
  - `data` (JSON): `name`, `starts_on`, `ends_on` (ISO dates, inclusive, shop time `Asia/Ho_Chi_Minh`; `ends_on`
    may be null = no end), `weekdays` (list of 1–7, Monday = 1; empty = every day), `hours` (`{"from": "HH:MM",
    "until": "HH:MM"}` or null = all day; `from < until`, no window across midnight), `tiers` (below),
    `fallback_percent` (int 1–100 or null).
  - A tier: `{"id", "min_vnd" (int ≥ 0, multiple of 1,000), "reward"}`. A reward is either
    `{"type": "item", "product": <POS product slug>, "name": <name shown on the ticket>}` or
    `{"type": "voucher", "percent": int 1–100}`. Tiers are unique by `min_vnd`; 1 to 6 tiers.
- `campaign_stock(campaign TEXT, product TEXT, remaining INTEGER, PRIMARY KEY(campaign, product))`
  - A missing row or `remaining IS NULL` = no limit. The editor sets "còn N" per gift item.
- `campaign_log(id INTEGER PRIMARY KEY AUTOINCREMENT, campaign TEXT, at TEXT, action TEXT, data TEXT)`
  - `action`: `created`, `saved`, `started`, `paused`, `resumed`, `ended`, `stock_set`, `seeded`. `data` holds the
    changed fields (before and after). Never a staff code, a member slug or a voucher code.

### Master switch (owner's decision)

- `TREND_CAMPAIGNS` exactly `"1"` (read from the environment; the launcher loads `.runtime/kiosk.env`) allows
  campaigns to run on this kiosk. Without it:
  - the page still lists, creates, edits, copies and reports; the **Chạy** and **Chạy tiếp** buttons are disabled
    with "Chủ quán chưa mở chương trình quà trên kiosk này.";
  - `start` and `resume` are refused with `campaigns_disabled` (403);
  - `_choose_gift` gives no gift even if a campaign is stored as `active` (for example, the switch was removed after
    one was started), so the order path is exactly as before; the list shows such a campaign as "Tạm ngưng: chưa
    mở công tắc".
- `GET /api/staff/campaigns` returns `enabled: bool` so the page can show the state.
- Turning it on or off needs an API restart (ask the owner first, as always). Managers then run and pause campaigns
  without restarts.

### States, as staff see them

| Stored state | Today vs schedule | Shown as |
|---|---|---|
| `draft` | any | Nháp |
| `active` | before `starts_on` | Đã lên lịch |
| `active` | within dates, inside weekday and hours | Đang chạy |
| `active` | within dates, outside weekday or hours | Đang chạy · ngoài khung giờ |
| `active` | after `ends_on` | Đã kết thúc (automatically; it no longer blocks another campaign once a manager ends it, see below) |
| `paused` | any | Tạm dừng |
| `archived` | any | Đã kết thúc |

- Buttons: Nháp → **Chạy** (to `active`); `active` → **Tạm dừng** (to `paused`) or **Kết thúc** (to `archived`);
  `paused` → **Chạy tiếp** or **Kết thúc**; `archived` → **Sao chép** (a new draft with the same settings and empty
  stock). A campaign whose `ends_on` has passed still holds the one `active` slot until a manager presses Kết
  thúc. *(Builder's call allowed: archive it automatically on the first read after its end.)*
- **Chạy** refuses when another campaign is `active` or `paused` (`campaign_conflict`, 409), and when the campaign
  is not valid (below).
- A campaign that has given at least one gift cannot be deleted; a draft that never ran can.

### Validation when saving (and again on Chạy)

- `name` 1–80 characters; dates valid, `ends_on ≥ starts_on`; `weekdays` subset of 1–7; `hours.from < hours.until`.
- Tiers as above. An `item` reward's product must be in today's staff menu as a gift item (`isGift` true, price 0)
  when the campaign is saved **or started**; when the POS cannot be read, a save is still allowed (a draft) but Chạy
  is refused with `campaign_items_unchecked` (503).
- Saving an `active` or `paused` campaign skips the gift-item check (a manager must be able to fix a running
  campaign, for example set its stock to 0, while the POS is unreadable or an item is locked); the check runs on
  **Chạy** and **Chạy tiếp**. "A gift item" there means present in the staff menu with `isGift` and price 0; a
  locked or out-of-stock item passes the save and simply falls back when chosen.
- A campaign with an `item` reward and no `fallback_percent` is allowed: an unavailable item then means no gift for
  that order (the editor says so).
- Errors are `ServiceError(code, 400)` with codes the dashboard translates (`campaign_name`, `campaign_dates`,
  `campaign_hours`, `campaign_tiers`, `campaign_reward`, `campaign_conflict`, `campaign_items_unchecked`).

### Choosing the gift (replaces `campaign_on`/`choose_gift` in `Service._choose_gift`)

- `_choose_gift` keeps its contract: an order that already has `gift` keeps it; otherwise it reads the running
  campaign, saves the gift before the POS create, and never fails the order.
- Running = the one `active` campaign, today within its dates, weekday and hours (shop time), checked once at that
  moment.
- Tier = the highest tier whose `min_vnd ≤ order["total_vnd"]`; none → no gift (the order has no `gift` key).
- `item` reward: available when the product is in the staff menu read by `MerchantClient.gift_items` (the variant
  slug always comes from that fresh read) **and** its stock row is missing, null or `remaining > 0`. Unavailable →
  the campaign's `fallback_percent` voucher, else no gift.
- The menu read happens only when the chosen tier is an `item` reward (the old "skip below 100,000 đ" rule becomes
  "skip when the tier is a voucher").
- The saved gift (`order["gift"]`), self-contained so a later edit of the campaign cannot change it:
  `{"kind": "item" | "voucher", "campaign": <id>, "tier": <tier id>, "product": <slug> | None,
  "variant": <slug> | None, "name": str, "percent": int | None}` (+ `"fallback": "create_refused" |
  "unavailable"` when it fell back). An item's `name` is the reward's name; a voucher's is `"Voucher {percent}%"`.

### What the POS gets (generalises the receipt gift; `merchant.py`)

- `item` gift: the same 0 đ line as today (`{"quantity": 1, "variant": <slug>, "promotion": None, "note": ""}`).
- `voucher` gift: the sentence `Quà Trend AI 1 voucher {percent}% cho đơn.` (the percent from the **saved gift**),
  in every description form, exactly where the 15 % sentence goes today.
- `validate` is unchanged: it accepts the POS order with or without the saved gift variant × 1, and re-derives the
  description from the saved gift.
- A refused gift line (the POS refused `POST /orders`, as today) is resent once with the campaign's fallback voucher
  saved first (`fallback: "create_refused"`); with no `fallback_percent`, it is resent with no gift at all (the
  `gift` key removed before the resend).
- Orders stored with the receipt-gift kinds `cup`/`keychain` (lab only) are read as `item`.

### Stock (counted when paid)

- In `Service._save_order`, inside the same write transaction, when an order first becomes paid and its `gift` is an
  `item` with a stock row: `UPDATE campaign_stock SET remaining = remaining - 1 WHERE campaign=? AND product=? AND
  remaining IS NOT NULL` (it may go below 0; the editor shows "vượt N").
- An order staff mark paid by hand (`Service.staff_update`, which writes the order directly and skips `_save_order`)
  counts down the stock the same way, through one shared helper, so stock and the report agree.
- Choosing reads the stock without reserving it, so near the end one or two extra gifts can be promised. Accepted by
  the owner.
- Setting "còn N" in the editor writes the row and a `stock_set` log line.

### Report

- Per campaign, for a date range: gifts given by reward (item name or voucher %) and by day, counting **paid**
  orders whose `gift.campaign` is that campaign (live `orders` plus `sales_history`).
- `dashboard.sales_record` keeps `gift: {"campaign", "kind", "name", "percent"}` so the count survives the purge.
  Older `sales_history` rows have no gift and are not counted.
- Shown in the campaign's panel as a small table (day rows, reward columns, totals), like the Overview tables.

### Hidden voucher

- Off for an order that has a `gift` (read from the saved order, so the two can never disagree at a boundary).
  An order with no gift (no campaign running, outside its hours, below the lowest tier) gets the hidden voucher as
  before.
  The one exception: when the POS refuses a gift line and the campaign has no fallback voucher, the order is
  resent with no gift and also no hidden voucher, so that a discount or points already saved on the order never
  change.
- Settings → Kiosk's hidden-voucher line says "Tạm tắt khi có chương trình quà đang chạy" while a campaign is
  running.

### Dashboard (`frontend/src/dashboard/`)

- Sidebar: a fourth section `reward`, label "Reward / Marketing", icon `Gift` (lucide).
- The page: a list of campaigns (name, shown state, dates, tiers in one line, stock per item, gifts given) and a
  **Chương trình mới** button. Clicking a campaign opens an editor in a right-side sheet (the template's `Sheet`)
  with three tabs: **Cài đặt** (fields above; gift items picked from a list read from the POS staff menu), **Báo
  cáo**, **Nhật ký**.
- Before **Chạy**, a confirm dialog lists the open go-live gates from the receipt-gift work: no paid gift order has
  been tried on the live POS; the shop must have created the voucher(s) the campaign prints (percent type, no cap,
  every drink, both payment methods, uses and dates). The manager confirms to continue.
- All texts through `t()`, Vietnamese source, English in `translations.ts`.
- API (staff token, like the existing `/api/staff/dashboard/*` routes):
  - `GET /api/staff/campaigns` (list with shown state, stock, gifts given), `POST /api/staff/campaigns` (create),
    `PUT /api/staff/campaigns/{id}` (save), `POST /api/staff/campaigns/{id}/{action}` (`start`, `pause`, `resume`,
    `end`, `copy`), `DELETE /api/staff/campaigns/{id}` (unused drafts only),
    `PUT /api/staff/campaigns/{id}/stock` (`{product: remaining|null}`),
    `GET /api/staff/campaigns/{id}/report?from=&to=`, `GET /api/staff/campaigns/{id}/log`,
    `GET /api/staff/gift-items` (the staff menu's gift items: product slug, name, available).

### Guest screen

- `Gift` (TS) becomes `{kind: 'item' | 'voucher'; name: string; percent?: number | null}`.
- Ticket text: `item` → title = name, line "Nhận tại quầy"; `voucher` → title "Voucher {percent}%", line "Cho đơn
  sau · nhận thẻ tại quầy". The ting ting line and the timing stay.
- Still shipped only with a full `npm run build` after the owner's yes.

### Moving from the environment switch

- `TREND_GIFTS*` and `TREND_GIFT_*_PRODUCT` are no longer read (`TREND_CAMPAIGNS` replaces `TREND_GIFTS` as the
  owner's switch). When one is set, the API logs one warning at start.
- Once, on the first `Service()` against an empty database (empty `campaigns` table and no `seeded` line in `campaign_log`, checked in the insert's own transaction), one **draft** is seeded: "ORDER TREND AI – 100% TRÚNG QUÀ",
  tiers 0 đ → voucher 15 %, 100,000 đ → Móc khóa TrendAI (`b28f719e0f`), 200,000 đ → Ly TrendAI (`2f43d72362`),
  `fallback_percent` 15, no dates set beyond today, every day, all day. Log action `seeded`; log lines survive a delete, so a deleted seed draft does not return. Any `Service()` seeds (the hourly menu-sync timer, CLI subcommands), not only `serve`: the live database got it 2026-12-09 15:00.
- Nothing runs until a manager presses Chạy.

## Verification

- Backend tests (`tests/test_campaigns.py`, plus the receipt-gift tests adapted):
  - the one-running rule holds in the database (two `start`s, the second gets `campaign_conflict`);
  - schedule edges: the day boundary in shop time (23:30 UTC = next day), weekday, `hours.until` exclusive;
  - tier choice at exact thresholds, no tier → no gift and the hidden voucher applies;
  - stock: counted once when paid (a re-save of a paid order does not count again), not on create, no row = no
    limit, two orders paid at once both counted;
  - a campaign edited after an order was placed: the order's description and validation still use the saved gift;
  - fallback: item unavailable / stock 0 / POS refused → `fallback_percent` voucher, or no gift without one;
  - report counts from live orders and `sales_history`, by day in shop time;
  - the log never holds the staff code, a member slug or a voucher code;
  - campaign off (none running): POS payload and description exactly as before, menu never read;
  - switch off (`TREND_CAMPAIGNS` unset): `start`/`resume` refused with `campaigns_disabled`, and an `active`
    campaign gives no gift.
- Frontend tests: the list's shown states, the editor's validation messages, the confirm-before-Chạy dialog, ticket
  text for `item`/`voucher`.
- Dashboard-only build per CLAUDE.md (`build.mjs` to a scratch folder), owner's yes before copying it live.

## Left to the builder

- Exact layout of the list and the editor, within the template's components.
- Whether an expired `active` campaign is archived automatically on read.
- How the report's date range defaults (campaign dates clipped to today is a good default).
- API shapes beyond the routes above, and the TS types.

## Calls made without the owner (check these)

- Stored states (`draft/active/paused/archived`) with the shown states derived from the schedule.
- No window across midnight; `hours.until` exclusive; empty weekdays = every day.
- Tiers: 1–6, amounts in multiples of 1,000 đ; a lowest tier above 0 đ is allowed (small orders get nothing).
- `fallback_percent` per campaign (null allowed = no gift when the item is unavailable).
- The menu read only for an item tier; the gift saved self-contained (`campaign`, `tier`, `percent`).
- Stock may go below 0 near the end and is shown as "vượt N".
- A refused gift line with no fallback voucher is resent with no gift.
- The one exception: when the POS refuses a gift line and the campaign has no fallback voucher, the order is resent
  with no gift and also no hidden voucher, so that a discount or points already saved on the order never change.
- Section label "Reward / Marketing" and icon `Gift`.
- Editing a running or paused campaign skips the gift-item check; the check runs on Chạy / Chạy tiếp.
- Orders marked paid by hand count down stock too.
- The report counts by `created_at` in shop time; an order in both `orders` and `sales_history` counts once.
- The seeded draft and the dropped environment variables.
