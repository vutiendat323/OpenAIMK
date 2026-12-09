# Kiosk Agent `say` Implementation Plan

> **For agentic workers:** execute natively, task by task (the owner's choice on earlier plans: "tự làm"). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure Codex on kiosk ordering, then let tool results carry the next sentence and shorten Trend's replies.

**Architecture:** A text eval drives the real `InteractionHost` with real Codex turns against a fake merchant. The host then adds `say` (and `next` on a stop) to ordering results; the rules it decides leave the tool descriptions. The old and new trees run interleaved in the eval.

**Tech Stack:** Python 3.12, httpx `MockTransport`, pytest, Codex CLI app-server.

**Spec:** `docs/superpowers/specs/2026-12-03-kiosk-agent-say-design.md`

## Global Constraints

- Shared working tree: exact-string edits only; never commit, revert or reformat other sessions' hunks.
- `kiosk_agents.md` under 1,700 words; `gpt-6-luna`, `medium`, no Fast.
- The eval never uses `.runtime/codex-home`, the live database (read-only copy) or the real merchant.
- Safeguards stay: the guest's yes before an order, `_trend_said`, `_points_turn`, claim guard, takeovers.
- No API restart without the owner's word.

## Review Focus

- A guest who speaks English: `say` is Vietnamese, the reply must be English (Task 3).
- Four or more drinks added at once: `say` names at most two, then "các món" (Task 2).
- The guest gives the note before the fulfillment: the note question is not asked again (Task 2).
- A held cart after a placed order: the new order's question, not the old QR (Task 2).
- A voucher and points both new in one result: both said, once (Task 2).

### Task 1: the agent eval

**Files:** Create `scripts/kiosk_agent_eval.py`, `tests/test_kiosk_agent_eval.py`.

**Produces:** `CASES: dict[str, Case]`; `EvalShop(prices, *, points, eligible)`; CLI `--arm name=path … --repeat N --out DIR`.

- [ ] Test first: `EvalShop` gives two orders their own slug, points and total; every case has a check per turn it names.
- [ ] Implement; run one case by hand; read its transcript.
- [ ] Baseline: `--repeat 3` on a snapshot of today's tree; save under `output/agent-eval-2026-12-03/`.
- [ ] Read every failure: a wrong check is corrected before the numbers are used.

### Task 2: `say` and `next` from the host

**Files:** Create `trendcoffee/next_say.py` (pure text), modify `trendcoffee/kiosk.py`; test `tests/test_next_say.py`, `tests/test_kiosk_say.py`.

**Produces:** `next_say(added, fulfillment, note_asked, points, voucher, payable, stop=None) -> str`; host field `_note_asked: bool`.

- [ ] Failing tests with the spec's table, word for word, and the Review Focus cases.
- [ ] Implement; `say` on held carts and the stops, `next` only on the stops.
- [ ] Host suites pass.

### Task 3: shorter rules

**Files:** Modify `trendcoffee/kiosk_agents.md`, `TOOLS` in `trendcoffee/kiosk.py`; tests that quote the moved sentences.

- [ ] Add the `say` rule and the 15/25-word limits; remove what the host now decides.
- [ ] Word cap test and host suites pass.

### Task 4: compare and decide

- [ ] `--arm old=<snapshot> --arm new=. --repeat 3`; apply the spec's decision gate.
- [ ] PROGRESS entry; report; ask before any restart. If the gate fails: say so, keep the old behaviour.
