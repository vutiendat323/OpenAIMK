# Staff Dashboard Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the `/dashboard` screens on the shadcn `dashboard-01` layout without touching data, API or the guest page.

**Architecture:** Template primitives are copied into `frontend/src/dashboard/ui/` so only the dashboard imports them. `dashboard.css` becomes the page's single Tailwind entry (it imports `index.css`, adds sidebar colour tokens and undoes the kiosk's touch-size rules). The existing views keep their loading logic; only what they render changes.

**Tech Stack:** React 19, TypeScript, Tailwind 4, `radix-ui` and `lucide-react` (already installed), Vitest with `renderToString` (no DOM).

**Spec:** `docs/superpowers/specs/2026-12-08-kiosk-dashboard-redesign-design.md`

## Global Constraints

- No new npm packages. Do not edit `src/index.css`, `package.json`, `src/components/ui/*` or `KioskTimingSettings.tsx`; never run `npx shadcn add`.
- Do not change the API, database, staff-code handling, 5-minute idle lock or 60-second refresh.
- Do not commit: the tree is shared and the owner asks for commits. Each task ends with a ledger line instead.
- Every visible string goes through `t()`; every new one gets an English entry in `src/translations.ts`.
- The page runs under a style-nonce CSP: a component that renders `<style>` needs `nonce={getNonce()}`.
- Trend Coffee colours and font; light and dark follow the kiosk's preference.
- Never run `npm run build` (it empties the live `kiosk-assets`). Build into the scratchpad; going live needs the owner's yes (Task 4).
- Prettier (single quotes, no semicolons, 100 columns); format only files you create or already changed.
- Frontend checks, from `frontend/`: `npx vitest run src/dashboard`, `npm test`, `npm run typecheck`, `npm run lint`.

## Review Focus

- A range of one year: the chart scrolls sideways inside its card and the page itself does not (Task 2).
- A custom range with one date cleared: the page asks for both dates instead of loading forever (Task 2).
- An order with many items or a long note: the row stays two lines, the side panel scrolls (Task 3).
- The idle lock fires while the side panel or the phone menu is open: both vanish and the gate is clickable (Task 4 browser check).
- A 390 px phone: no sideways page scroll; choosing a section closes the menu (Task 4 browser check).

---

### Task 1: Template frame — sidebar, header, gate, Kiosk card

**Files:**
- Create: `frontend/src/dashboard/ui/{sidebar,card,table,badge,toggle,toggle-group,select,separator,tooltip}.tsx`, `ui/use-mobile.ts`
- Create: `frontend/src/dashboard/DashboardShell.tsx`, `frontend/src/dashboard/SiteHeader.tsx`
- Modify: `frontend/src/dashboard/{DashboardApp,StaffGate,main}.tsx`, `dashboard.css`, `frontend/src/translations.ts`
- Test: `frontend/src/dashboard/views.test.tsx`

**Interfaces:**
- Produces: `type Tab = 'overview' | 'orders' | 'kiosk'`; `DashboardShell({ tab, onTab, onLock, children })` with `onTab: (tab: Tab) => void`, `onLock: () => void`; `SiteHeader({ title, children }: { title: string; children?: ReactNode })` (`title` is the Vietnamese key; `children` are the right-hand actions; it holds the sidebar trigger, so it renders only inside the shell).

- [ ] **Step 1: Write the failing test** in `views.test.tsx` (keep the existing gate test unchanged)

```tsx
describe('DashboardShell', () => {
  const html = renderToString(
    <DashboardShell tab="orders" onTab={() => {}} onLock={() => {}}>
      <SiteHeader title="Đơn hàng" />
    </DashboardShell>,
  )
  it('lists the three sections, marks the open one and offers the lock', () => {
    for (const text of ['Trend Coffee', 'Tổng quan', 'Đơn hàng', 'Kiosk', 'Khóa'])
      expect(html).toContain(text)
    expect(html.match(/aria-current="page"/g)).toHaveLength(1)
    expect(html).not.toContain('href="/"')
  })
})
```

- [ ] **Step 2: Run** `npx vitest run src/dashboard/views.test.tsx` — expected: FAIL, `./DashboardShell` not found.

- [ ] **Step 3: Copy the primitives** from `https://ui.shadcn.com/r/styles/radix-nova/<name>.json` (already downloaded to the session scratchpad `template-ui/`; fetch again if gone) with these edits only:
  - imports `@/registry/radix-nova/ui/{button,input,sheet}` → `@/components/ui/…`; other `ui/*` and `hooks/use-mobile` → `./…`
  - each `<IconPlaceholder lucide="X" …/>` → `<X …/>` from `lucide-react`, keeping the other props
  - class `cn-font-heading` → `font-heading`; drop the other `cn-*` placeholder classes
  - `sidebar.tsx`: delete the `document.cookie` write and its two cookie constants (the page stores nothing in the browser)
  - `sidebar.tsx`: keep only what the shell uses (drop `SidebarMenuSkeleton`, so no `skeleton.tsx`, and `SidebarInput`, `SidebarRail`, the group-action and sub-menu parts); its screen-reader strings become Vietnamese ("Ẩn/hiện menu", "Menu"), like "Đóng" in `sheet.tsx`
  - `select.tsx`: pass `nonce={getNonce()}` to the Radix `Select.Viewport`
  - do not export `badgeVariants`, `toggleVariants` or `useSidebar` from a `.tsx` file if oxlint warns: move them to a `.ts` file beside it

- [ ] **Step 4: Make `dashboard.css` the Tailwind entry.** `main.tsx` imports only `./dashboard.css`; its first line is `@import '../index.css';`. Add:

```css
@theme inline {
  --color-sidebar: color-mix(in srgb, var(--background), var(--foreground) 4%);
  --color-sidebar-foreground: var(--foreground);
  --color-sidebar-accent: color-mix(in srgb, var(--background), var(--foreground) 10%);
  --color-sidebar-accent-foreground: var(--foreground);
  --color-sidebar-border: var(--line);
  --color-sidebar-ring: var(--color-ring);
}
/* The kiosk's touch sizes are unlayered and beat the template's utilities; give them back.
   Unlayered here too, and not scoped to .dash: the panels render in <body>. */
button svg { width: revert-layer; height: revert-layer; }
button[data-slot='button'] { min-height: revert-layer; border-radius: revert-layer; font-weight: revert-layer; }
button[data-size^='icon'] { min-width: revert-layer; }
input[data-slot='input'] { height: revert-layer; border-radius: revert-layer; font-size: revert-layer; }
button:focus-visible, a:focus-visible, input:focus-visible, [tabindex]:focus-visible {
  outline: 2px solid var(--color-ring);
}
```

  The `--settings-*` variables move from `.dash` to `.dash-kiosk`.

- [ ] **Step 5: Write the frame.** `DashboardShell`: `SidebarProvider` with `--header-height: calc(var(--spacing) * 12)`, `Sidebar variant="inset"` (brand "Trend Coffee"; items with `LayoutDashboard`, `ReceiptText`, `Settings` icons and `aria-current="page"` on the open one; footer item "Khóa" with `Lock`), `SidebarInset` holding `children` in the template's `@container/main` wrapper. Choosing an item or locking also calls `setOpenMobile(false)`. `SiteHeader` follows the template's `site-header.tsx`. `DashboardApp` keeps `code`, `tab` and the idle effect and renders the gate or the shell; the Kiosk tab is `SiteHeader title="Kiosk"` plus a `Card` of at most 640 px around `KioskTimingSettings`. `StaffGate` keeps its behaviour and every input attribute, laid out as a centred `Card` titled "Trend Coffee · Dashboard". `OverviewView` and `OrdersView` get a `SiteHeader` with their title now ("Tổng quan", "Đơn hàng"); Tasks 2 and 3 give it actions.

- [ ] **Step 6: Run** `npx vitest run src/dashboard && npm run typecheck && npm run lint` — expected: PASS, no type errors, no new lint warning.

- [ ] **Step 7: Measure the sizes now,** because everything after rests on `revert-layer`: build the dashboard alone into the scratchpad (Task 4 Step 1), serve it (Task 4 Step 2), open it in `/usr/bin/chromium-browser` and read the height of one sidebar item and one header button. Expected: 28–40 px each, no console errors.

---

### Task 2: Tổng quan — cards, range toggle, area chart, sold rows

**Files:**
- Modify: `frontend/src/dashboard/{OverviewView,RevenueChart,RangePicker,data}.tsx|ts`, `dashboard.css`, `translations.ts`
- Test: `frontend/src/dashboard/{views.test.tsx,data.test.ts}`

**Interfaces:**
- Consumes: `SiteHeader` from Task 1.
- Produces: in `data.ts`, `soldRows<T extends { orders: number }>(rows: T[]): T[]` and `rangeComplete(range: Range): boolean`; `Bar` gains `key: string`; `RangePicker({ choice, onChange, compact }: { …; compact?: boolean })` — a `ToggleGroup`, or a `Select` when `compact`; the fourth label becomes "Chọn ngày".

- [ ] **Step 1: Write the failing tests**

```ts
// data.test.ts
expect(soldRows([{ key: '08', orders: 0 }, { key: '09', orders: 2 }])).toEqual([{ key: '09', orders: 2 }])
expect(rangeComplete({ from: '2026-12-01', to: '' })).toBe(false)
expect(rangeComplete({ from: '2026-12-01', to: '2026-12-04' })).toBe(true)
```

```tsx
// views.test.tsx — OverviewReport; the existing label, money, "no Số ly" and empty tests stay
it('draws an area, one touch target a day, and a table with a total row', () => {
  expect(html.match(/<rect/g)).toHaveLength(2)
  expect(html).toContain('class="dash-area"')
  expect(html).toMatch(/<tfoot[^>]*>.*Tổng/)
})

it('lists only the hours that sold, while the chart keeps all of them', () => {
  const rows = Array.from({ length: 24 }, (_, hour) => ({
    key: String(hour).padStart(2, '0'),
    ...totals(hour === 9 ? 1 : 0, hour === 9 ? 40000 : 0),
  }))
  const day = renderToString(
    <OverviewReport data={{ ...twoDays, group: 'hour', totals: totals(1, 40000), rows }} />,
  )
  expect(day.match(/data-key="/g)).toHaveLength(1)
  expect(day).toContain('data-key="09"')
  expect(day.match(/<rect/g)).toHaveLength(24)
})

it('keeps a year of days apart instead of squeezing them', () => {
  const bars = Array.from({ length: 366 }, (_, day) => ({
    key: String(day), label: '01/01', value: 1000, orders: 1,
  }))
  expect(renderToString(<RevenueChart bars={bars} />)).toContain('width="2196"')
})

it('offers the four ranges', () => {
  const choice = { preset: 'today' as const, custom: { from: '', to: '' } }
  const picker = renderToString(<RangePicker choice={choice} onChange={() => {}} />)
  for (const label of ['Hôm nay', '7 ngày', 'Tháng này', 'Chọn ngày']) expect(picker).toContain(label)
})
```

- [ ] **Step 2: Run** `npx vitest run src/dashboard` — expected: FAIL (`soldRows` not exported, no `dash-area`).

- [ ] **Step 3: Implement.**
  - `RevenueChart`: same props, width logic and caption; draws a filled path `dash-area` (gradient id `dash-area-fill`) and a 2 px line `dash-line` through the column centres with straight segments, from `barHeights`; each column keeps its full-height `rect` with `<title>`, selects on click and pointer-enter, and the chosen one shows a dot. Caption hint: "Chạm vào biểu đồ để xem số tiền.". Keys use `bar.key`.
  - `OverviewReport`: template `section-cards` grid, two per row on a phone and four from `@5xl/main`: "Doanh thu" (footer: the kiosk-records/refunds note), "Tổng đơn hàng" (footer: the unpaid note when > 0), "Chuyển khoản" and "Xu" (footer: "n đơn"); then "Tiền mặt" and "Thẻ tín dụng" as a second, smaller row with "Kiosk chỉ nhận VietQR và Xu" when both are zero. Chart in a `Card`; "Bảng thống kê" in a `Card` with `Table`, body rows `soldRows(rows)` carrying `data-key={row.key}`, total in `TableFooter`.
  - `OverviewView`: header actions are "Cập nhật lúc …" and an icon button `RefreshCw` (`aria-label` "Làm mới"); the `RangePicker` sits above the report and ignores the empty value `ToggleGroup` sends when the chosen item is pressed again; when `!rangeComplete(chosenRange(choice, new Date()))` show "Chọn đủ hai ngày." instead of "Đang tải…".
  - Remove CSS rules nothing uses any more.

- [ ] **Step 4: Run** `npx vitest run src/dashboard && npm run typecheck` — expected: PASS.

---

### Task 3: Đơn hàng — toolbar, six columns, side panel

**Files:**
- Create: `frontend/src/dashboard/OrderDetail.tsx`
- Modify: `frontend/src/dashboard/{OrdersView.tsx,data.ts}`, `dashboard.css`, `translations.ts`
- Test: `frontend/src/dashboard/{views.test.tsx,data.test.ts}`

**Interfaces:**
- Consumes: `SiteHeader` (Task 1); `RangePicker compact`, `rangeComplete` (Task 2).
- Produces: in `data.ts`, `paymentStates` and `printStates` (moved from `OrdersView.tsx`), `orderStatus(order: DashboardOrder): string`, `printAlert(order: DashboardOrder): string | null`; `OrderDetail({ order }: { order: DashboardOrder })`; `OrdersTable({ page, onPage })` as before.

- [ ] **Step 1: Write the failing tests**

```ts
// data.test.ts — `o(extra)` builds a DashboardOrder
expect(orderStatus(o({ paid: true }))).toBe('Đã trả')
expect(orderStatus(o({ paid: false, payment_state: 'expired' }))).toBe('Hết hạn')
expect(orderStatus(o({ paid: false, payment_state: 'xyz' }))).toBe('Chưa trả')
expect(printAlert(o({ print_state: 'failed' }))).toBe('Lỗi in')
expect(printAlert(o({ print_state: 'unknown' }))).toBe('In không rõ')
expect(printAlert(o({ print_state: 'completed' }))).toBeNull()
```

```tsx
// views.test.tsx
it('has six columns, a status badge and a print alert', () => {
  const html = renderToString(
    <OrdersTable page={{ orders: [order({ print_state: 'failed' })], total: 1, page: 1, pages: 1 }} />,
  )
  expect(html.match(/<th[ >]/g)).toHaveLength(6)
  for (const text of ['Giờ', 'Thẻ', 'Món', 'Thực thu', 'Hình thức', 'Trạng thái', 'Đã trả', 'Lỗi in'])
    expect(html).toContain(text)
  expect(html).toContain('line-clamp-2')
})

it('keeps everything else in the order panel', () => {
  const html = renderToString(
    <OrderDetail
      order={order({
        lines: [{ name: 'Ép Cam', quantity: 1, options: { size: 'Lớn' }, note: 'ít đá', subtotal_vnd: 45000 }],
        voucher_discount_vnd: 5000, points_used: 10, member: 'Khách A', shop_slug: 'abc123',
        fulfillment: 'at_table', table_label: 'B2',
      })}
    />,
  )
  for (const text of ['Lớn', 'ít đá', money(5000), 'Khách A', 'abc123', 'Tại bàn', 'B2', 'Đã in'])
    expect(html).toContain(text)
})
```

  The existing "names every invoice print state" test renders `OrderDetail` once per state instead of the table. The pager test looks for the labels "Trang trước" and "Trang sau".

- [ ] **Step 2: Run** `npx vitest run src/dashboard` — expected: FAIL (`orderStatus`, `OrderDetail` missing).

- [ ] **Step 3: Implement.**
  - `OrdersView`: header action `RefreshCw`; toolbar with the search `Input` (magnifier) on the left and `RangePicker compact`, paid `Select`, method `Select` on the right, wrapping on a phone; same 300 ms debounce, stale and error handling; "Chọn đủ hai ngày." for an incomplete custom range.
  - `OrdersTable`: `Table` in a bordered card; "Thẻ" and "Hình thức" are `max-sm:hidden`; items in a `line-clamp-2` block; status `Badge` (paid: outline with `CircleCheck`; unpaid: destructive) plus a destructive badge for `printAlert`. The time stays a real button (`aria-haspopup="dialog"`); a row or that button opens `Sheet` (right) titled "Đơn" + time + card number, with a `SheetDescription` and a scrolling `OrderDetail`. Pager: two `Button size="icon-sm"` with chevrons around "trang a/b · n đơn".
  - `OrderDetail`: lines with options and notes, then a definition list: Tổng, Thực thu, Hình thức, Thanh toán (`orderStatus`), Giảm giá voucher, Điểm đã dùng, Thành viên, Nhận món, Hóa đơn, Mã đơn của quán; empty facts are left out.
  - Add a test in `data.test.ts` that `translate('en', key) !== key` for every string this redesign added: "Chọn ngày", "Chọn đủ hai ngày.", "Chạm vào biểu đồ để xem số tiền.", "Trạng thái", "In không rõ", "Đơn" and any other new one.

- [ ] **Step 4: Run** `npm test && npm run typecheck && npm run lint` — expected: all tests pass; no type errors; no new lint errors (the pre-existing `VoucherScanDialog.tsx` warning stays).

---

### Task 4: Real-browser check, then go live only with the owner's yes

**Files:**
- Modify: `docs/PROGRESS.md`

- [ ] **Step 1: Build only the dashboard** into `<scratchpad>/dash-new` with `vite build` through Node (`configFile: false`, `publicDir: false`, input `dashboard.html`, `assetsDir: 'kiosk-assets'`, plugins react and tailwindcss, alias `@` → `src`). Expected: `dashboard.html` plus `kiosk-assets/dashboard-*`.

- [ ] **Step 2: Serve it** from the scratch copy of the app (static folder plus these files, staff code `test`, a new database seeded with made-up orders: paid bank, paid Xu, expired, failed print, long item list, long note, one order 40 days old). No guest data.

- [ ] **Step 3: Check with `/usr/bin/chromium-browser` (venv Playwright)** at 1280×800 and 390×844, light and dark; look at every screenshot. Expected:
  - no console errors (a CSP refusal shows there)
  - sidebar items and toolbar controls 28–40 px high
  - page `scrollWidth` equals the viewport width on every screen, also for "Chọn ngày" with a one-year range
  - phone: ☰ opens the menu; choosing a section closes it
  - lock with the side panel open and with the phone menu open (fake the clock 5 minutes on): both vanish, the code field accepts typing
  - Kiosk tab: the form saves

- [ ] **Step 4: Guest page unaffected.** Expected: `sha256sum` of `src/index.css`, `package.json` and every file under `src/components/` equals the list recorded before Task 1; `npm test` passes. (The next full build adds the dashboard's unused utility classes to the guest CSS; say so in PROGRESS.)

- [ ] **Step 5: Record** a dated `docs/PROGRESS.md` entry (what changed, checks run, not live).

- [ ] **Step 6: STOP — ask the owner before going live**, with screenshots. Say that only the dashboard changes and no restart is needed.

- [ ] **Step 7: After a yes:** record `sha256sum` of every file in `trendcoffee/static/`; keep a copy of the live `dashboard.html` in `.runtime/dashboard-rollback-2026-12-08/` (it is untracked, so git cannot restore it; rollback = copy it back, old assets stay); copy the new `kiosk-assets/*` with `cp -n`, then `dashboard.html`; compare sums. Expected: exactly one changed file (`dashboard.html`), added files only `dashboard-*`. Check `http://127.0.0.1:8080/dashboard` shows the new gate with no console errors, then update the PROGRESS entry.
