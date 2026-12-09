# Kiosk receipt gift ("100% trúng quà trên bill"), lab build — design, 2026-12-09

Status: approved by the owner 2026-12-09. Built in the lab, not live. Not committed.
Source brief: `output/TREND_AI_REWARD_CONTEXT.md` (from the shop's plan v3). The owner's decisions below
replace that brief wherever they differ; in particular there is **no random draw**.

## Intent

The shop replaces the blanket 10 % off every kiosk order (the hidden voucher, `TestAI2611`) with a gift on
every paid kiosk order. The aim is more kiosk orders and more repeat visits within 14 days, at a cost the
shop controls. The kiosk only decides the gift and puts it on the shop's (POS) order. The shop prints it,
staff hand it over, and the voucher is created and limited in the POS.

This round is a **lab build**: built and tested, switched off on the live kiosk.

## Owner decisions (2026-12-09)

| Topic | Decision |
|---|---|
| Gift rule | By the items' total (`total_vnd`, before voucher and points): **≥ 200,000 đ** a cup "Ly TrendAI"; **≥ 100,000 đ** a keychain "Móc khóa TrendAI"; **< 100,000 đ** a 15 % voucher. Exactly 100,000 đ is a keychain, exactly 200,000 đ a cup. |
| Out of stock | Cup or keychain not available → the 15 % voucher, automatically. |
| Cup and keychain | Added by the kiosk to the POS order as items (0 đ), like "Thêm vào giỏ". They already exist in the POS menu (below). |
| When added | **Only when the kiosk sends the order to the POS** (approach C). The cart and the Thanh toán screen do not change. |
| Gift pop-up | After the payment is confirmed, a "mở quà" pop-up uses the owner's three pictures: the closed box, the opened box, then the ticket. The ticket **names the gift** (owner, 2026-12-09). |
| 15 % voucher | Created in the POS by the shop; its cap is the POS's. The kiosk only writes "Quà Trend AI 1 voucher 15% cho đơn" in the order description, which the POS prints on its invoice. Staff hand out the physical voucher card; the next time, the guest uses it with the existing voucher scan or the voucher code box. |
| QR / kiosk codes | None. The kiosk issues no code and keeps no "used/expired" state. |
| Counter redemption | Not in scope ("not do, not care"). |
| Hidden 10 % voucher | Off while the gift campaign is on. |
| Order paid with the 15 % voucher | Gets a gift again (normal rule). |
| Start/end dates | Lab only; set in the lab. |

## Facts this rests on (checked 2026-12-09)

- **Gift items.** Both items are in the branch's **staff** menu (`GET /menu/specific?branch=ba9355f797&date=`, staff
  token; 92 items). They are not in the public menu (83 items), which is the only menu the kiosk imports, and
  `ingest.py:39` drops `isGift` items anyway.

  | Item | Product slug | Variant slug (today) | Price | Flags |
  |---|---|---|---|---|
  | Ly TrendAI | `2f43d72362` | `e4a512239f` | 0 | `isGift: true`, catalog topping, `isActive`, menu item not locked |
  | Móc khóa TrendAI | `b28f719e0f` | `54257c6745` | 0 | same |

  Stock is not tracked on them (`isLimit: false`, `currentStock: null`). "Out of stock" therefore means the menu
  item is locked or missing today, unless the shop turns stock tracking on.
- **Order path.** `Service._send_merchant_steps` → `MerchantClient.create` (`merchant.py:881`) builds `orderItems`
  from `order["lines"]` and `description` from `order_description(order)`. `MerchantClient.validate` (`merchant.py:932`)
  requires the POS order's items to equal the local lines exactly, and for a public order (no `branch` in the
  answer) the description to equal `order_description(order)`. Every later step (payment poll, invoice worker)
  re-validates.
- **The description** is printed by the POS on its invoice as one paragraph (newlines dropped, each word
  capitalised; `merchant.py:34-40`).
- **Hidden voucher.** Applied only at creation, never shown to the guest (`Service._hidden_voucher`,
  `service.py:1113`).
- **Voucher math.** The kiosk computes a voucher's discount as exactly percent × total and requires the POS to
  agree (`voucher_discount`, `MerchantClient.payable`). It has no notion of a cap (maximum discount).
- **Kiosk account rights.** It may create orders (`POST /orders`) and read the staff menu; it may not create
  vouchers (`POST /voucher` 403, `docs/research/trendcoffee-system-api.md`).

## Goals

1. Every paid kiosk order that reaches the POS carries exactly one gift: a cup, a keychain or the voucher
   sentence, chosen by the rule above.
2. After the payment of an order with a gift, the guest sees the gift pop-up once, with the gift's name.
3. Switched off, the kiosk behaves exactly as today. That covers the payload sent to the POS, the description
   and the hidden voucher.
4. A gift problem never blocks, delays noticeably or fails a guest's order. When the gift items cannot be read,
   the order gets the voucher sentence.

## Non-goals

- A random draw, odds, the other six gifts of the brief, admin odds editing.
- Kiosk-made reward codes, QR on the receipt, expiry or single-use tracking, counter redemption.
- Stock counting on the kiosk (the POS menu is the stock).
- Any change to the cart or the Thanh toán screen, the voice/Codex rules or `/dashboard` (KPI reports are
  later work). The only screen change is the gift pop-up after payment.
- Going live. Live use is a separate decision after the live check below.

## Anti-goals

- Changing what the guest pays, apart from the hidden voucher being off.
- Putting the gift into `order["lines"]`. The lines are the guest's cart: quotes, totals, voucher eligibility,
  the screen, the dashboard and Codex all read them.

## Approaches (owner picked C)

- **A. Server adds the gift at quote time**, shown to the guest as a locked "Quà tặng" line. Visible before
  paying and the same for touch and voice, but it touches quoting and the guest screen.
- **B. The screen puts the gift in the cart** like a tapped item. Least server work, but voice orders get no
  gift, the guest can remove it and the frontend decides a business rule.
- **C. Add it only in the POS order at creation** (chosen). Smallest change, guest screen untouched, one place
  for touch and voice. The guest sees the gift only on the invoice.

## Design

### Switch

- `TREND_GIFTS=1` turns the campaign on; anything else, or unset, is off. The launcher does not set it.
- Optional `TREND_GIFTS_FROM` / `TREND_GIFTS_UNTIL` (ISO dates, shop time `Asia/Ho_Chi_Minh`, inclusive) bound it.
- "On" is evaluated when the order is sent to the POS.
- Changing these needs an API restart. That is the owner's call, and the lab uses its own process.

### Choosing the gift (in `_send_merchant_steps`, before the `create` step)

1. If the order already has `gift`, reuse it. This is only an idempotence guard: today nothing sends an
   existing order to the POS twice (`Service.submit` returns the stored order). The one exception is the
   fallback under "Sending it".
2. If the campaign is off, no gift: the order is unchanged and today's path runs.
3. Choose the gift from `total = order["total_vnd"]`:
   - **`total ≥ 200,000`:** the cup if available, else the voucher.
   - **`total ≥ 100,000`:** the keychain if available, else the voucher.
   - **Otherwise:** the voucher.

   An item is **available** when all of these hold:
   - today's staff menu has a menu item whose product slug matches;
   - `isLocked` is not true and `product.isActive` is true;
   - stock is untracked, or `currentStock > 0`.

   Read failure, no staff sign-in or a malformed answer all mean "not available", so the order gets the voucher.
4. Save `order["gift"]` **before** the POST, the same way the voucher is recorded before the POST today:
   `{"kind": "cup"|"keychain"|"voucher", "variant": "<slug>"|None, "name": "Ly TrendAI"|...}`.
   Validation must know exactly what was sent.

`MerchantClient.gift_items()` reads the staff menu. It takes the item names from the menu itself and keeps the
answer for a short time (builder: about 60 s, so a locked item counts soon).

Product slugs default to the two above and can be overridden by `TREND_GIFT_CUP_PRODUCT` and
`TREND_GIFT_KEYCHAIN_PRODUCT`. The variant is always taken from the fresh menu, never hard-coded.

### Sending it (`MerchantClient.create`)

- **Cup or keychain:** append `{"quantity": 1, "variant": gift.variant, "promotion": null, "note": ""}` to
  `orderItems`. The catalog/options check skips this line, because the item is not in the kiosk's catalog.
- **Voucher:** `order_description(order)` appends the sentence `Quà Trend AI 1 voucher 15% cho đơn.`
  - Paragraph (card) form: after the guest's note, before ` (AI ORDER)`.
  - Older line form: on its own line.
- **Same function for both:** the description is produced by `order_description`, and `validate` compares
  against it, so the two stay in step.
- **The gift gives way (my call, from goal 3 and the owner's "out of stock → voucher").** Suppose the POS
  refuses the create of an order that carries a cup or keychain: a definite refusal, not an `uncertain`
  answer, so no POS order exists. Then the kiosk saves `gift` as the voucher (with
  `"fallback": "create_refused"`) and sends the order **once** more without the item, with the voucher
  sentence. If that second create also fails, the order fails as it does today.

  This covers four cases:
  - the POS does not take a gift line;
  - the guest's voucher is refused because of the extra item;
  - the item was locked after the menu read;
  - the staff sign-in lapsed and the order went to the public route.

### Checking it (`MerchantClient.validate`)

- Expected items = the guest's lines plus, for a cup or keychain, the gift variant × 1.
- Expected description = `order_description(order)`, now including the gift sentence. Orders without `gift`
  (all existing ones) validate exactly as today.
- **The guest's lines must match exactly, as today.** For the gift line *(my call, goal 3)*, the POS order may
  carry the saved gift × 1 or may lack it. Staff removing the gift at the counter, or the POS stripping gift
  lines, must not stop the payment from being recognised or the invoice from printing on an order the guest
  has paid. Any other extra item, including a different gift, is still a mismatch.

### Hidden voucher

While the campaign is on (and within its dates), `Service._hidden_voucher` returns `None`.

### Guest screen: the gift pop-up

**Trigger.**
- The pop-up opens when an order of this guest first becomes paid on the page. That is the moment
  "Hoàn tất" opens today: `becamePaid` in `PaymentQr`, or the host's paid notice, a `progress` view with an
  `order_id`.
- The order must have `gift`. The saved order already carries it to the page through `/api/progress`; the
  builder reads it there or from the order the page holds.
- It opens once per order id. With the campaign off there is no `gift`, so there is no pop-up.
- It follows the existing rule that a paid notice never pulls a guest off a new cart (`acceptsView`). If the
  guest already builds a new cart, the pop-up does not show.

**Look** (owner's pictures):

```
 ┌──────────────────────────────┐
 │  [box closed, small shake]   │  ~1 s   "Festive Red and White Gift Box.png"
 │  [box opens, sparkles]       │  ~1 s   "Open Gift Box Celebration.png"
 │  [ticket slides out]         │  to ~5 s "ChatGPT Image Dec 9, 2026, 11_39_34 AM.png"
 │  ┌─🎁─┬──────────────────┐   │
 │  │    │ Ly TrendAI       │   │  ← the gift's name on the ticket's white part
 │  └────┴──────────────────┘   │
 │  Ting ting! …giữ lại hóa đơn │
 └──────────────────────────────┘
```

**Ticket text** *(my call; the owner decided only that the ticket names the gift):*

| `gift.kind` | Large line | Small line |
|---|---|---|
| cup | Ly TrendAI | Nhận tại quầy |
| keychain | Móc khóa TrendAI | Nhận tại quầy |
| voucher | Voucher 15% | Cho đơn sau · nhận thẻ tại quầy |

Under the ticket: "Ting ting! Trend AI vừa tặng bạn 1 món quà. Nhớ giữ lại hóa đơn nhé!"

**Behaviour.**
- The pop-up closes by itself after about 5 s, or when the guest touches it. It never blocks ordering.
- The texts go through the page's translation (`t()`), like the other guest texts.
- Trend says nothing more. The paid turn of the voice is unchanged.

**Pictures** *(my call)*: move the three files to `frontend/public/gift/` with plain names (`box-closed`,
`box-open`, `ticket`) and convert them to WebP, as the other kiosk pictures. The originals are 0.13 to 0.6 MB
PNGs with spaces in their names.

**Going live:** the pop-up is part of the guest page, so a full `npm run build` ships it. That also replaces
the live guest assets, and it needs the owner's yes. The lab build runs only the frontend tests.

### Everything else

- No change to quotes, payable amounts, points, Xu switching, the screen, Codex or the dashboard.
- The gift is 0 đ, so the POS subtotal is unchanged.
- `sales_record` keeps reading `order["lines"]`, so dashboard totals do not change.

### The 15 % voucher the shop creates

- The guest uses the voucher through the existing code box and voucher QR scan (`merchant-checkout.md`,
  "Vouchers"). The kiosk applies only `percent_order` vouchers.
- **Gap:** if the shop gives it a cap (e.g. 30,000 đ), the kiosk's exact-percent check (`payable`) refuses
  every order whose 15 % exceeds the cap, so the order cannot be placed.
- Supporting the cap means reading the cap field from the voucher's POS record. Its name is unknown until the
  voucher exists, so this is **part 2**, built only after the shop has created the voucher and its raw record
  has been read (`GET /voucher/specific/public?code=`).
- Until then, a capped voucher stays unsupported. That is acceptable in the lab.

## Verification

**"Lab" means tests only** *(my call)*. There is no separate kiosk process. A process with `TREND_GIFTS=1`
signed in to the real shop would create real POS orders, which is the live check below.

**Shape of a gift line in the POS: checked live 2026-12-09 11:54 (owner's yes).** Two staff-route orders were
created with the kiosk account, read back and deleted unpaid; both then answered "Order not found". Each was
1 × Khúc Bạch (7,000 đ) plus a gift item, with description "TEST AI KIOSK - XOA NGAY".
- **Order 1, Ly TrendAI, no voucher.** Accepted. The gift is its own `orderItems` line: `variant.slug`
  `e4a512239f`, `quantity` 1, `subtotal` 0, `promotion` null. Order `subtotal` = `originalSubtotal` = 7,000.
  No chef order, no payment.
- **Order 2, Móc khóa TrendAI and the hidden voucher.** Accepted, even though the voucher's product list (148
  variants) holds neither gift item:
  - the gift line is `54257c6745` × 1 at 0;
  - the drink line is 6,300;
  - order `subtotal` 6,300, `originalSubtotal` 7,000.

  The voucher's remaining uses were 928 again after the delete.
- Two earlier attempts were refused with 400 "Custom price is required for this product". The script had picked
  "Món tùy chỉnh" (a custom-price item), not the gift, and nothing was created.

So the POS takes the gift as a plain extra line that changes no amount, and a voucher still applies. The fake
merchant in the tests uses this shape. The fallback under "Sending it" stays, for a locked item or a lapsed
sign-in.

**Tests:** with a fake merchant (`httpx.MockTransport`, as in `tests/test_merchant*.py`),
new file `tests/test_receipt_gift.py`. They cover:
- the rule at 99,999 / 100,000 / 199,999 / 200,000 đ;
- a locked or missing item, a failed menu read and no staff sign-in each give the voucher;
- switched off, the POS payload and description are byte-identical to today's;
- outside the dates the gift is off;
- a saved gift is reused;
- a refused create with a gift is resent once with the voucher sentence instead, and a second refusal fails as
  today;
- `validate` accepts the POS order with or without the saved gift line, and refuses one with another extra
  item;
- the hidden voucher is off while the campaign is on;
- points and a guest voucher still work beside a gift.

Frontend tests (`*.test.tsx`) for the pop-up:
- it shows once when an order with `gift` becomes paid;
- it shows the right ticket text for each kind;
- it does not show without `gift` or during a new cart;
- it closes after about 5 s or on a touch.

Then the root suite and Ruff, and in `frontend/` `npm test`, `npm run typecheck`, `npm run lint` and
`npm run format:check`. `npm run build` is excluded: it changes the live guest page.

**Live check (done 2026-12-09, see "Shape of a gift line" above):** mirror the 2026-11-26 check. With the kiosk
account, create one real order of ≥ 100,000 đ with the gift line, read it back, then delete it unpaid. An unpaid
order prints nothing. Repeat once with a guest voucher on it. It answers:
- whether the POS accepts a gift item in a kiosk order;
- whether a voucher is still accepted when the order holds a gift item that is not in the voucher's product list.

## Left to the builder

The cache time, module placement, the names of the new functions and fields, and log wording. No log line
may contain a member slug or a voucher code (existing rule).

## Calls made without the owner (check these)

- The gift gives way when the POS refuses it: one resend with the voucher sentence instead.
- Validation accepts a paid order whose gift line staff or the POS removed.
- For a cup or keychain, the description gets no "Quà Trend AI…" sentence; the invoice's item line
  "Ly TrendAI 0đ" / "Móc khóa TrendAI 0đ" shows it.
- The voucher sentence ends with a full stop and goes before "(AI ORDER)".
- "Lab" = automated tests only.
- Switch by environment (`TREND_GIFTS`, optional dates); the gift items are found by product slug and read
  from the staff menu, cached about 60 s.
- Codex is not told of the gift; Trend's speech does not change.
- The pop-up's ticket texts and its timing (about 1 + 1 + 3 s).
- The three pictures move to `frontend/public/gift/` as WebP.
