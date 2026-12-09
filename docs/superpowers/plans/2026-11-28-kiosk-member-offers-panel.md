# Kiosk cart KHUYẾN MÃI / ĐIỂM THÀNH VIÊN panels Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the member/offers block of Xem lại giỏ with a KFC-style KHUYẾN MÃI panel (code entry, HOẶC, voucher tiles) and a separate ĐIỂM THÀNH VIÊN panel.

**Architecture:** Markup-only change in `VoucherBlock.tsx` and `MemberOffers.tsx`, styles in `member-loyalty.css`. Props and dispatched actions stay the same, so `Cart.tsx` and the host are untouched.

**Tech Stack:** React 19, TypeScript, Vitest with `renderToString` and the element-tree `find` helper already used in the tests.

**Spec:** `docs/superpowers/specs/2026-11-28-kiosk-member-offers-panel-design.md`

## Global Constraints

- Panel background: light orange from the logo orange `#ff9900`; titles uppercase, title and accents in the kiosk green `var(--primary)`.
- Copy: "KHUYẾN MÃI", "Bạn có mã khuyến mãi?", "Nhập mã bên dưới để nhận ưu đãi giảm giá.", "Áp dụng", "HOẶC", "Dùng", "Giảm X đ", "ĐIỂM THÀNH VIÊN", "Dùng N điểm", "Đang dùng N điểm". Points and money with thousands dots (`toLocaleString('vi-VN')`, `money()`).
- No "Đổi" button, no "Mã giảm giá" open button, no "Xem thêm".
- Same actions as today: `voucher_code`, `voucher_choose`, `voucher_off`, `voucher_on`, `points` (`'all'` / `0`).
- Nothing is committed (owner: commit only when asked).

## Review Focus

- A turned-off voucher (`off: true`): its tile must offer "Dùng" that sends `voucher_on`, not `voucher_choose`.
- The applied title missing from `options`: it must still show as the first tile.
- A host error with no voucher (`title: null`, `error` set): the error shows under the code input.
- `disabled` (order being placed): every tile control and Áp dụng are disabled.
- No member, no options, `voucherEntry` false: no KHUYẾN MÃI panel at all.

---

### Task 1: KHUYẾN MÃI panel (`VoucherBlock.tsx`)

**Files:**
- Modify: `frontend/src/components/VoucherBlock.tsx`
- Test: `frontend/src/components/VoucherBlock.test.tsx`

**Interfaces:**
- Produces: `VoucherBlock(props)` with the same props as today; returns `null` when it would be empty. `voucherTiles(voucher: Voucher | null): { title: string; percent: number | null; state: 'applied' | 'off' | 'other' }[]`. Keeps `CodeEntry`, drops `VoucherLine`.

- [ ] **Step 1: Write failing tests** (replace the `VoucherLine` and open-button tests)
  - `voucherTiles(vip)` → `[{VIP, 20, 'applied'}, {Bạn mới, 10, 'other'}]`; with `off: true` → VIP `'off'`; applied title absent from options → it is first.
  - Render with `vip`: contains `KHUYẾN MÃI`, `Bạn có mã khuyến mãi?`, `HOẶC`, `−20%`, `Giảm 7.000 đ`; does not contain `voucher-open`, `Đổi`.
  - Tile controls: applied → `data-action="voucher_off"` with `aria-pressed="true"`; other → `voucher_choose` with `Bạn mới`; off → `voucher_on`.
  - Áp dụng has `disabled` while the draft is empty (render shows `disabled=""` on `voucher-apply`).
  - `voucher: null`, `entryAllowed: false` → `VoucherBlock(...)` is `null`; `entryAllowed: true`, no voucher → no `HOẶC`.
  - Error `voucher_not_found` with `title: null` → `Không tìm thấy mã này`; `disabled` → all tile buttons disabled.
- [ ] **Step 2: Run** `cd frontend && npx vitest run src/components/VoucherBlock.test.tsx` — expected FAIL.
- [ ] **Step 3: Implement.** Panel `<section className="promo-panel">` with `h3` title, one `.promo-card`: code part (when `entryAllowed`), `.promo-or` divider, tiles `.promo-tile` (square `.promo-tile-badge`, `.promo-tile-text`, button `.promo-tile-action`). When `entryOpen` turns true, focus the input (`useEffect` + ref) instead of toggling; keep `onOpenEntry(false)` after a send.
- [ ] **Step 4: Run** the same command — expected PASS.

### Task 2: Member panels (`MemberOffers.tsx`)

**Files:**
- Modify: `frontend/src/components/MemberOffers.tsx`
- Test: `frontend/src/components/MemberOffers.test.tsx`

**Interfaces:**
- Consumes: `VoucherBlock` from Task 1 (same props).
- Produces: `MemberOffers` with unchanged props; `PointsPanel({member, pointsUsed, disabled, onPoints})` replaces `PointsSwitch`.

- [ ] **Step 1: Write failing tests**
  - Member `MINH` (1200 points): contains `ĐIỂM THÀNH VIÊN`, `1.200 điểm`, `Dùng 1.200 điểm`; no `member-offers-change`, no `Đổi`.
  - Voucher block is always shown (no toggle): `render({ member: MINH, voucher: VIP })` contains `KHUYẾN MÃI`.
  - `PointsPanel` tap sends `'all'` at 0 used and `0` when used; used → `Đang dùng 1.200 điểm`, `aria-pressed="true"`; 0 points → `null`.
  - No member → only `Tôi là thành viên` and the KHUYẾN MÃI panel, no `ĐIỂM THÀNH VIÊN`.
- [ ] **Step 2: Run** `npx vitest run src/components/MemberOffers.test.tsx` — expected FAIL.
- [ ] **Step 3: Implement:** `MemberKeypad`, then `VoucherBlock`, then `PointsPanel` (same `.promo-panel` look, tile badge "1.200 điểm"). Remove `changing` state and the summary lines.
- [ ] **Step 4: Run** — expected PASS.

### Task 3: Styles, build and look

**Files:**
- Modify: `frontend/src/components/member-loyalty.css` (remove `.member-offers-change`, `.member-offers-line`, `.voucher-open`, `.voucher-line*`, `.voucher-options`, `.points-switch` rules; add `.promo-*`)

- [ ] **Step 1:** Add the `.promo-*` styles per Global Constraints; tile about 56 px badge, 8 px radius cards, divider as a pill between two lines like the KFC sample.
- [ ] **Step 2:** `npx vitest run && npm run typecheck && npm run lint && npm run format:check` — all pass.
- [ ] **Step 3:** Check the look without touching the kiosk: `npx vite build --outDir <scratch>/build-check`, render `MemberOffers` with `renderToString` into an HTML file linking the built CSS, screenshot with Playwright at the sidebar width; compare with the KFC samples.
- [ ] **Step 4:** When `scripts/kiosk_sessions.py` shows no "đang phục vụ" session, `npm run build`; confirm the new asset hash in `trendcoffee/static/index.html` and that it holds `.promo-panel`.
