# Kiosk agent: results that say the next sentence, shorter replies, and an agent eval — design

Date: 2026-12-03. Status: **approved by the owner 2026-12-03.**

## Intent

The owner: the workflow has become complex; Trend should be smarter and faster. Measured on 407 guest
turns (25/11–03/12, median): Codex 4.6 s, answer ready → Trend finished speaking 7.3 s, whole turn
12.6 s. 65 % of the answers have 20 words or more. `kiosk_checkout`'s description holds about 3,700
characters of rules for rare cases that Codex must keep in mind on every turn.

The current rules also cause the long speech: `kiosk_agents.md` SPEECH asks for "about 25 words" after
a tool and "about 40 words" in conversation.

## Goals

1. An agent eval that says whether a change made Codex better or worse.
2. The kiosk decides the next step and gives the sentence; Codex says it.
3. Ordering replies of about 15 words, with one question.

**Non-goals:** merging tools and trimming results (steps 3 and 4, later); a new layer around the
realtime voice; another reasoning effort; Codex Fast (stays off, owner 2026-12-03); more agents; hearing (the voice gate, menu names).
**Anti-goals:** Trend that sounds like a machine in free conversation; an order placed without the
guest's yes; fewer safeguards than today.

## Approaches

| | What | Trade-off |
|---|---|---|
| **A. `say` in tool results** (picked) | The host fills the sentence; the rare rules leave the tool descriptions | Host work and tests; wording is more uniform in ordering |
| B. Only shorter texts | Edit `kiosk_agents.md` and descriptions | Cheapest, but Codex still has to pick the right rule itself |
| C. The host runs the whole dialog | Codex only understands the words | Most predictable, least smart; a home-made layer the owner wants removed |

The owner agreed to the order 5 → 1 + 2 → measure → 3 + 4 (2026-12-03). A uses a plain tool result, as
`qr_reply` already does.

## Part 1 — the eval (built first)

- `scripts/kiosk_agent_eval.py`, from `output/agents-md-gate-2026-11-23/gate.py`: the real
  `InteractionHost` tools and rules, a copy of the database, a mock merchant and a scratch `CODEX_HOME`.
  No real order, printer or guest.
- About 20 cases, 1–5 text turns each, checked on tool calls, cart and order state, never on style:
  - drink without a fulfillment ("Cho mình một latte"); fulfillment and note given at once; two drinks;
    quantity changed; a drink swapped; pay said before anything is known; a question how to pay;
  - member with points: said before placing, refused, an amount named; voucher asked; voucher gone;
    total raised by a touch; Xu asked; "thanh toán chưa";
  - from the 16:28 session, expected to fail today: a new drink after a placed order ("cho tôi món
    pudding chuối" was refused instead of held); "xài xu để thanh toán" with a new cart waiting (the old
    order's QR was given); the note question asked twice; "cold brew" right after Trend offered
    Cold Brew Cherry (asked again).
- Per case: pass or fail, seconds, tool calls, words of the answer. 3 repeats, the two versions
  interleaved. No Codex Fast arm (owner, 2026-12-03).
- Cost: about 360 text turns, roughly 16 credits at Luna's standard rate (my estimate).

## Part 2 — `say`

- A tool result may carry `say`: the finished sentence in Vietnamese, numbers filled in by the host, and
  on a stop also `next`, one short English line ("wait for the answer; then kiosk_checkout without hold").
- Rule for Codex: when a result has `say`, reply with it and add nothing, unless the guest asked
  something else in the same turn; translate it for an English-speaking guest. `qr_reply` keeps its name
  and its "exactly" rule.
- The host owes at most one question on a held cart, in this order:

| Situation | `say` (my wording, for the owner to correct) |
|---|---|
| held, no fulfillment yet | `Dạ, đã thêm <món>. Bạn dùng tại quán hay mang đi, có ghi chú gì không ạ?` |
| held, fulfillment known | `Dạ, đã thêm <món>. Bạn trả bằng VietQR hay Xu ạ?` |
| `points_applied` | `Đã dùng <N> điểm, còn <tổng> đồng. Bạn trả bằng VietQR hay Xu ạ?` |
| `total_changed` | `Tổng giờ là <tổng> đồng. Mình đặt luôn nhé?` |
| `voucher_dropped` | `Voucher không còn dùng được, tổng là <tổng> đồng. Mình đặt luôn nhé?` |
| voucher popup opened | `Bạn đưa mã QR voucher vào camera, hoặc chạm ô để gõ mã nhé.` |
| member sign-in opened | `Bạn đưa Mã QR của tôi trước camera, hoặc đọc số điện thoại ạ.` |

- `<món>` is only what this call added, at most two names, then "các món". A voucher or points not told
  yet come first in the same sentence. The host remembers that the note question was asked (once).
- A `say` that names the points marks nothing as told by itself: the 2026-12-03 safeguards stay
  (`_trend_said`, `_points_turn`). Every other guard stays too (claim guard, promise takeover, the
  guest's yes before an order).
- The rules the host now decides leave the descriptions and `kiosk_agents.md`; the 1,700-word cap and
  its test stay.

## Part 3 — shorter replies

- SPEECH: about 15 words after a tool, one question; about 25 words (was 40) for conversation and
  suggestions. The paid reply keeps its two sentences. The screen's drinks are not read again.

## Decision gate

Adopt when the total passes are at least today's, no case loses more than one of its 3 runs, every
"order without a yes" check passes, and the median answer in ordering turns is 15 words or less.
Expected, not promised: about 1.5–2 s less speech per turn. The eval is text only: speech time is
checked afterwards on real sessions with the same script that gave the 7.3 s.

## Left to the builder

File layout of the eval, helper names, the exact check per case. Tests first. No commit; the API is
restarted only after the owner says so.

## Seen on the way, not in this design

- With a new cart waiting, the quiet-guest notice still speaks of the older unpaid order (16:34:52).
- "Trà lộ nhãn" (heard for Trà Lựu Nhãn) found no item twice: a menu alias.
- Merchant `initiate` took its full 8 s limit once (16:31:13), so that order took 12.4 s.
