# Menu knowledge: richer item facts for Codex's suggestions — design (2026-11-19)

## Intent
Codex suggests items by reasoning over the menu snapshot in its instructions
(`codex_voice.compact_catalog`). Today that snapshot holds name, category, price, the
merchant's English ingredient list and the best-seller/new marks. Requests such as "quán có
món nào có whipped cream", "món nào ít ngọt", "mát mát" or "không cà phê" therefore need
guessing. The user wants every item to have a clear, complete description built from the
shop's real data, so that Codex answers more accurately with no added latency. Codex should
also find the intended item when the guest, or the voice's hearing, gets the name wrong.
Codex always suggests real items and never ends a reply at "không có" (user, 2026-11-19;
approach A chosen).

## What the data holds today (2026-11-19, `.runtime/trendcoffee.db`, 52 items)
- **Ingredients.** Most drinks and cakes have an English ingredient list, for example Matcha
  Đá Xay: "Matcha powder, fresh milk, sugar, frappe powder, caramel sauce, whipped cream,
  ice, and matcha powder."
- **Six items have no description:** Bánh lạnh, Trà Nho Xanh Kiwi, Trà Đào Nhãn, Trà Sữa Bá
  Tước and Nước ép các loại.
- **Name-only items.** The pizzas and a few others carry only an English name, e.g. "Pizza
  Seafood" or "Matcha Kem Dừa".
- **Alcohol.** The ingredient lists show alcohol in three items:
  - Coffee Trend (Baileys)
  - Matcha Trend (Baileys)
  - Tiramisu Choco Đá Xay (rum)
- **No hot or iced field.** The only option is `size: tiêu chuẩn`.
- **Ids.** 42 of the 51 items in the 2026-10-16 snapshot keep the same `id` and
  `product_id` today; `menu_item_id` changes with every sync. A product can be renamed, and
  possibly given a new recipe, under the same id: "Trà vải đào" became "Trà Đào Nhãn", and
  "Cam tươi." became "Ép Cam". Guests may still say the old names.
- **Sync.** The menu sync deletes and rewrites the `menu` table (`service.py` ~164), so
  knowledge cannot live there.
- **What trendcoffee.net publishes (checked 2026-11-19).** The public menu API
  (`/api/latest/menu/specific/public`, the one `ingest.sync_public` reads) gives per product:
  name, an English description, category, price, `isTopSell`, `isNew`, `isLocked`, a rating
  (empty) and images. It has no Vietnamese text, no taste, no sweetness, no hot/iced and no
  allergen field, and each product has one size, "tiêu chuẩn". The site's client code and the
  catalog list hold no opening hours for the café, only the hotline hours already in
  `data/trendcoffee-public.json`. So the knowledge file is the only place these facts can
  live, and part (3) still needs the real opening hours from the shop.
- **Details from that check.**
  - The API lists 54 products, and the sync skips 2 that are locked today (Salted Egg Charcoal
    Croissant, Trà Bắc). A locked product can return, so its entry must wait, not be deleted.
  - The shop's catalog list has categories that hold no item today: "bia/ rượu vang" (beer,
    wine), "topping", "nước giải khát" and "giá tùy chỉnh". If beer or wine appears, the kiosk
    would offer it with no alcohol rule. The alcohol mark therefore also comes from the
    category "bia/ rượu vang".
- **Name matching today.** Misheard names go through `kiosk_menu(queries=[...])` →
  `menu_matching.match_menu`, which already handles sound-alikes and asks the guest when a
  name is unclear.

## Goals
- Every item has a clear Vietnamese description, its ingredients in Vietnamese, and short
  marks: coffee, tea, milk, alcohol, sweetness, served hot or iced. Codex reads them for all
  items in the snapshot it already has, with no extra tool call.
- Ingredient questions ("món nào có whipped cream / kem tươi / sữa / socola") list every
  matching item and show it.
- Misheard names, old names and the guest's own words for an item ("bạc xỉu", "cam tươi",
  "pizza hải sản") resolve to the right item.
- Codex always answers with real items. When nothing fits exactly, it says so in a few words
  and offers the one or two closest items.
- When Codex suggests or describes an alcoholic item it names the alcohol, and it never
  suggests one for a child or for a guest avoiding alcohol.
- The knowledge survives menu syncs, and it switches off when the item it describes changes.

## Non-goals
- Shop facts for the voice (opening hours, pickup place, the card). That is the next design:
  it needs the real opening hours, and any `VOICE_CONTEXT` change needs the delegation A/B
  rerun, since the last wording change took handover to 0/7.
- The kiosk screen and the `kiosk_menu` result fields. `menu_for_codex` stays slim, because
  resending descriptions there doubled the context and cost a 14.2 s turn on 2026-11-12.
- Guest data of any kind. The file holds static shop knowledge only.

## Anti-goals (a failure even if it works)
- An answer that stops at "không có" or "chưa có thông tin" without suggesting an item.
- A fact the shop's data does not support: a made-up ingredient, or "hot" for an item the
  data does not say is served hot.
- Knowledge for one recipe attached to a renamed product with a different recipe.
- Noticeably slower turns.

## Approaches
- **A: a separate knowledge file merged into the snapshot (chosen by the user).** Codex reads
  all 52 items at once, with no extra call. The cost is a longer snapshot every turn, mostly
  served from the prompt cache.
- B: a lookup tool. It adds about 1–2 s per lookup, and questions like "ít ngọt" or "món có
  whipped cream" need every item anyway.
- C: short tags in the snapshot, with details fetched through a tool. More moving parts than A
  for little gain at 52 items.

## Design
**File.** `data/menu-knowledge.json`, committed, with no guest data. Entries are keyed by
`product_id`. Each entry records the `name` and the merchant `description` it was written
from:

```json
{"schema_version": 1, "items": {
  "6c39112089": {
    "name": "Matcha Đá Xay",
    "description": "Matcha powder, fresh milk, sugar, frappe powder, caramel sauce, whipped cream, ice, and matcha powder.",
    "vi": "Matcha xay với đá, sữa tươi, sốt caramel, phủ kem tươi (whipped cream)",
    "has": ["matcha", "sữa tươi", "đường", "caramel", "kem tươi", "đá"],
    "marks": {"tea": true, "milk": true, "sweet": "ngọt", "serve": "đá xay"},
    "aliases": ["matcha xay", "matcha frappe", "trà xanh đá xay"]
  }}}
```

- `vi` is one clear Vietnamese line describing the item, and `has` lists its ingredients in
  Vietnamese. Both come from the merchant's description, translated faithfully, with nothing
  added. For an item that has only a name, `vi` describes only what the name says ("Pizza hải
  sản") and `has` is left out.
- `marks` holds the following, each only where the shop's data supports it:
  - `coffee` / `tea` / `milk`: whether the ingredients include coffee, tea or matcha, or milk
    (milk, condensed milk, yogurt, cream, cheese).
  - `alcohol`: the named spirit, e.g. `"Baileys"`.
  - `sweet`: ít / vừa / ngọt, judged from the sugar, syrup and condensed milk in the
    ingredients.
  - `serve`: nóng / đá / đá xay, only when the name or the ingredients say so ("Đá Xay",
    "ice", "Cold Brew").
  A key that is missing means the data does not say.
- `aliases` holds the spoken short forms and the English or Vietnamese form of the name that
  guests use. `old_names` holds the item's earlier names from previous menu snapshots.
  - An old name is only ever a suggestion, which the guest confirms, because the recipe may
    have changed.
  - A reviewed alias resolves to its item directly only when no other item has it, it is not
    part of another item's name ("cold brew" is part of two names), and no real item name
    equals it. Every other alias is a suggestion.
  - Real names are matched first, exactly as today. Aliases are tried only when a real name
    does not match exactly.
- **Two files (amended 2026-11-19 after review).** Claude's reviewed entries live in the
  committed `data/menu-knowledge.json`. Automatic drafts go to a git-ignored overlay,
  `.runtime/menu-knowledge-auto.json`, so the timer never rewrites a tracked file in the shared
  tree. A reviewed entry wins over a draft for the same product, and the user's read moves
  drafts into the committed file. Tests and other tools get the file paths passed in; nothing
  reads the real files by default.
- **Who writes it.** Claude drafts the first 52 entries from the merchant data, and the user
  reads the file once before it goes live. After that, the refresh below keeps the file up to
  date, and no per-item staff confirmation step is needed. The six items with no description
  get only their name and aliases until the shop supplies their ingredients.
- **Match rule.** An entry applies only when its `product_id` is on today's menu and both its
  `name` and `description` equal the current values, compared without case and surrounding
  spaces. Otherwise the whole entry is ignored. A new menu item gets no knowledge until it
  has an entry.

**Where the file is used.**
- **Codex's snapshot.** `compact_catalog(catalog, knowledge)` adds each applying entry's
  `vi`, `has` and `marks` to its row, using short keys, plus one legend line. Aliases stay out
  of the snapshot (amended 2026-11-19 after the token measurement: the budget fits `has` or the
  aliases, not both); `kiosk_menu`'s name matching reads them. The
  English description is dropped from a row whose entry applies, because `vi` and `has`
  replace it; this keeps the size down. `_create_thread` loads the file. The warm-thread check
  (`create_thread` compares the catalog JSON) includes the knowledge, so a thread prepared
  before an edit is not reused.
- **Name matching.** `Service.menu_search` passes the aliases to `match_menu` for name
  matching only. Its results, the screen and the merchant path are unchanged.
- **Ingredient lookup (user, 2026-11-19).** Questions such as "quán có món nào có whipped
  cream" need the full list, and Codex scanning 52 rows can miss one. So `kiosk_menu` gets two
  new parameters, in the way `category` and `min_price_vnd` work today: the kiosk code finds
  the items, and Codex only chooses its words.
  - `ingredient` (text): the items whose ingredients include it. Example:
    `kiosk_menu(ingredient="kem tươi")` returns Matcha Đá Xay, Dâu Kem Đá Xay and the other
    items with whipped cream, and shows them on the screen.
  - `without_ingredient` (text): the items whose ingredients are listed and do not include it.
    Items with no ingredient list are left out and returned as `unlisted_item_ids`, so Codex
    never calls them free of it.
  - Both work together with `category` and the price filters ("trà có sữa dưới 50 nghìn"), and
    not with `item_ids`, as today.
  - **Matching.** The words are matched without case and accents, against the entry's `has`,
    its `vi` and its English `description`; so an item with no knowledge entry still matches on
    its English text. A short `synonyms` table in the knowledge file ties the Vietnamese and
    English words together (kem tươi = whipped cream = whipping cream; sữa đặc = condensed
    milk; phô mai = cheese). Whole words only: "milk" does not match "milkshake".
  - **No match.** The result has no items and no filter text. Codex then suggests the closest
    real items from the snapshot, as in the "always suggest" rule.
  - **Where.** `Service.menu_search(ingredient=…, without_ingredient=…)` does the work, and the
    new module `trendcoffee/menu_knowledge.py` loads the file for both this lookup and
    `compact_catalog`. `MENU_FILTERS` in `kiosk.py` gets the two names, and
    `menu_for_codex` still returns the slim item rows.
  - **Cost.** One tool call when the guest asks about an ingredient, about 1 s. Questions
    about taste or sweetness still use the snapshot, with no call.

**Keeping it up to date (user, 2026-11-19).** The knowledge refreshes on its own whenever the
menu does.
- **When it runs:**
  - after every menu sync. The `trendcoffee-menu-sync` timer already runs at 00:00, 06:00,
    12:00 and 18:00, and catches up after a reboot (`Persistent=true`);
  - when the stack starts (`scripts/kiosk.py start`), as one sync plus refresh in the
    background, so start-up does not wait on it.
- **What it does** (`scripts/menu_knowledge.py refresh`):
  1. A renamed product (same `product_id`, new name) gets its old name added to `old_names`
     automatically. A removed product's entry stays in the file but is ignored, and applies
     again if the product returns.
  2. For a new item, or an item whose name or description changed, it asks Codex (`codex
     exec`, the kiosk's Codex home, no tools) to draft the entry from that item's merchant
     data only, and checks the draft against the schema.
  3. The `alcohol` mark always comes from a keyword scan of the merchant text, or from the
     category "bia/ rượu vang", never from the draft alone.
     - Vietnamese words are matched with their accents ("rượu", "bia"), so "xoài vàng" is
       not read as "vang".
     - English words are matched as whole words (Baileys, rum, liqueur, wine, beer, vodka,
       whisky …), and "root beer" is not alcohol.
  4. It writes the file atomically and logs what changed. If drafting fails, the item keeps
     today's snapshot row, and the next run tries again.
- **Running as a unit.** Drafting can take longer than the sync's 45 s limit, so the refresh
  is its own oneshot unit, started after a successful sync (`OnSuccess=`).
- **No restart needed.** `_create_thread` reads the file for every new guest, so new guests
  get the refreshed knowledge.
- **Check.** `scripts/menu_knowledge.py check` lists menu items without an entry, ignored
  entries, and entries drafted automatically since the user's last read.

**Codex rules** (the MENU part of `INSTRUCTIONS` in `codex_voice.py`). Codex speaks like a
friendly café staff member who knows the menu, not like a database. It suggests one or two
items with a short reason in the guest's own words, and a follow-up question when that
helps. The rules:
- **Ingredient questions** ("món nào có …", "món nào không có …"): call
  `kiosk_menu(ingredient=…)` or `kiosk_menu(without_ingredient=…)` ONCE. It returns and shows
  every matching item, so Codex does not scan the snapshot for this. Codex does not say an
  item is free of something when the item is in `unlisted_item_ids`. Example: "Dạ có Matcha Đá Xay với Dâu Kem Đá Xay phủ kem tươi
  ạ, bạn thích vị matcha hay dâu?"
- **Preferences:** choose with `sweet`, `serve`, `vi` and `has`. Example: "Dạ thích ít ngọt
  thì bạn thử Americano hoặc Cold Brew Original nhé, vị đậm mà thanh ạ."
- **Always suggest.** When nothing fits exactly, say so in a few words and offer the one or
  two closest real items. For "không có X" ("không sữa", "không cà phê"), answer from the
  listed ingredients and suggest items. Items without listed ingredients are not offered as
  free of X.
- **Allergy,** only when the guest mentions one: answer from the recipe, then add, as staff
  would, "Nếu bạn bị dị ứng thì bạn nhắn bạn nhân viên ở quầy kiểm tra lại giúp mình cho chắc
  nhé."
- **Alcohol:** when suggesting or describing an item with `alcohol`, say it naturally, e.g.
  "Coffee Trend có một chút rượu Baileys ạ." For a child, or a guest avoiding alcohol, suggest
  something else and give the reason briefly: "Cho bé thì mình gợi ý Dâu Kem Đá Xay hoặc Nước
  Dừa nhé, Coffee Trend có rượu nên không hợp với bé ạ."
- The examples set the tone. They are not fixed text, and Codex keeps its existing language
  and politeness rules.
- These rules replace the current line "ingredient, sugar and allergen details it does not
  list are unknown".

## Acceptance
- **Unit tests** (`tests/test_menu_filters.py`, a new `tests/test_menu_knowledge.py`,
  `tests/test_menu_matching.py`):
  - entries merge into the snapshot rows;
  - an entry is ignored when the name or description no longer matches, or the product is
    gone;
  - a missing or invalid file leaves the snapshot exactly as today;
  - aliases resolve names: "cam tươi" → Ép Cam, "trà vải đào" → Trà Đào Nhãn;
  - the warm-thread key changes when the knowledge changes;
  - ingredient lookup, with the real menu data: "kem tươi" and "whipped cream" return the same
    items, and every item whose English text says whipped cream is in the list; an item with
    no ingredient list never appears under `without_ingredient`, only in `unlisted_item_ids`;
    "milk" does not match "milkshake"; it combines with `category` and with a price filter, and
    is rejected with `item_ids`; the alcohol mark is set for the category "bia/ rượu vang";
  - refresh, with a fake drafter: a rename adds the old name to `aliases`; a new item gets a
    drafted entry; an `alcohol` mark missing from the draft is set from the keyword scan; a
    failed draft leaves the file unchanged; nothing is written to the file but merchant data.
- **Size.** Measure the snapshot's tokens before and after with the Codex tokenizer and record
  both. The target is under +2,000 tokens; above that, shorten `vi` or `aliases`.
- **Live check, before and after,** in the `tests/test_menu_reasoning.py` style:
  - Questions: "quán có món nào có whipped cream", "món nào không có sữa", "món nào ít ngọt", "món mát không có cà
    phê", "cho bé uống gì", "món nào có rượu", and a misheard name ("cà phê bạc sỉu").
  - Every answer names real items backed by the data.
  - No alcoholic item is suggested for a child.
  - No answer ends at "không có".
  - Answers sound like staff: one or two items, each with a short reason.
  - Median turn latency is no more than 0.5 s slower.
- **Record.** A `docs/PROGRESS.md` entry with the numbers.

## Left to the builder
The exact short key names, the `synonyms` list (start from the ingredients in today's 52
descriptions), the tokenizer, the file's validation (ids `[a-zA-Z0-9_-]`, value
lengths, list sizes), how aliases are weighted inside `match_menu` (exact name first, as
today), and where `check` prints.
