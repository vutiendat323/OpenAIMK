# Walk-in guests not asked "VietQR hay Xu?" Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A guest with no member attached hears `PLACE` ("Mình đặt đơn luôn nhé?") instead of `PAY` ("Bạn trả bằng VietQR hay Xu ạ?"); members keep `PAY`.

**Architecture:** `next_say.held_say` and `next_say.stop_say` take a keyword `member` flag; `InteractionHost._held_say` and `_stop` in `kiosk.py` pass `member=self.member is not None`. The payment method logic is unchanged (VietQR default, `method=xu` when the guest named Xu).

**Tech Stack:** Python 3.12, pytest (root `.venv`).

**Spec:** `docs/superpowers/specs/2026-12-05-kiosk-walk-in-vietqr-design.md`

## Global Constraints

- Sentences word for word: `PAY = "Bạn trả bằng VietQR hay Xu ạ?"`, `PLACE = "Mình đặt đơn luôn nhé?"` (both already in `trendcoffee/next_say.py`; no new copy).
- Unchanged: `kiosk_agents.md`, the `TOOLS` descriptions, the frontend, the "thanh toán như thế nào" answer.
- No commits: `trendcoffee/next_say.py` and `tests/test_next_say.py` are untracked and `trendcoffee/kiosk.py` holds other sessions' uncommitted hunks. Edit only the lines named here; never reformat the files.
- No API restart without the owner's word.
- Ruff, 100 columns.

## Review Focus

1. A walk-in guest who said "Xu" (`method=xu` on the hold) must hear `PLACE` and get a Xu order, not VietQR — test in Task 1 Step 1.
2. A guest who signs in as a member after a walk-in hold must be asked `PAY` on the next hold — test in Task 1 Step 1.
3. A member who signed out (`member_forget`) is a walk-in again and hears `PLACE` — covered by the same flag (`self.member is None`); no separate test.
4. The note/fulfillment questions (no fulfillment yet) are unchanged for both kinds of guest — existing `test_held_sentences_are_the_approved_ones` lines with `""` fulfillment.
5. `total_changed` / `voucher_dropped` stop sentences are unchanged — existing `test_stop_sentences_are_the_approved_ones`.

---

### Task 1: `member` flag on the sentences and the host

**Files:**
- Modify: `trendcoffee/next_say.py` (`held_say` line 35, `stop_say` line 57)
- Modify: `trendcoffee/kiosk.py` (`_held_say` call at ~1011, `_stop` at ~1024-1029)
- Test: `tests/test_next_say.py`

**Interfaces:**
- Produces: `held_say(added, fulfillment, *, note_asked, verb="thêm", voucher=None, points=0, payable=None, member=False) -> str`; `stop_say(error, *, payable, points=0, method=None, member=False) -> str`.

- [ ] **Step 1: Update and add tests in `tests/test_next_say.py`**

Add `PLACE = "Mình đặt đơn luôn nhé?"` beside `PAY`.

- `test_held_sentences_are_the_approved_ones`: the two lines with a fulfillment and `PAY` gain `member=True`; add walk-in lines:
  `held_say([("Latte", 1)], "takeaway", note_asked=False) == f"Dạ, đã thêm Latte. {PLACE}"` and
  `held_say([], "at_table", note_asked=True) == f"Dạ, tại quán ạ. {PLACE}"`.
- `test_at_most_two_drinks_are_named` and `test_a_new_voucher_and_points_come_before_the_question`: pass `member=True` (the points line is a member's).
- `test_stop_sentences_are_the_approved_ones`: the `PAY` line gains `member=True`; add
  `stop_say("points_applied", points=0, payable=93253) == "Tổng là 93.253 đồng. Mình đặt đơn luôn nhé?"`.
- Host tests with `host_for(svc)` and no member now expect `PLACE`: in `test_a_drink_already_in_the_cart_is_updated_not_added`, `test_the_note_question_is_asked_once` and `test_a_drink_codex_names_again_is_not_said_as_added`, replace `PAY` with `PLACE`.
- New `test_a_walk_in_guest_who_named_xu_hears_place_and_pays_with_xu(svc)`: `host_for(svc)`; `held = await hold(host, "coffee", fulfillment="takeaway", method="xu")`; assert `held["say"] == f"Dạ, đã thêm {name}. {PLACE}"` (name as in the existing tests); then `await host._tool("kiosk_checkout", {})`; assert `host._open_order()["payment_method"] == "xu"`.
- New `test_a_member_is_still_asked_how_to_pay(svc)`: `with_member(svc, MEMBER)`; `host = host_for(svc)`; `walk_in = await hold(host, "coffee", fulfillment="takeaway")`; assert `walk_in["say"].endswith(PLACE)`; `await act(host, type="member_phone", value=PHONE)`; `again = await host._tool("kiosk_checkout", {"hold": True})`; assert `again["say"].endswith(PAY)`.

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv/bin/python -m pytest tests/test_next_say.py -q`
Expected: FAIL — `held_say() got an unexpected keyword argument 'member'` and walk-in sentences ending with `PAY`.

- [ ] **Step 3: Implement**

- `held_say`: with a fulfillment, append `PAY if member else PLACE`; docstring adds "`member`: a member is asked how to pay; a walk-in guest is asked to place (owner, 2026-12-05)".
- `stop_say`: end with `PLACE if method or not member else PAY`.
- `InteractionHost._held_say`: pass `member=self.member is not None`. `_stop`: pass `member=self.member is not None` to `stop_say`.

- [ ] **Step 4: Run the tests to see them pass**

Run: `.venv/bin/python -m pytest tests/test_next_say.py -q`
Expected: all pass.

- [ ] **Step 5: Run the neighbouring suites and lint**

Run: `.venv/bin/python -m pytest -q tests/test_next_say.py tests/test_kiosk_loyalty.py tests/test_kiosk_points_offer.py tests/test_kiosk_vouchers.py tests/test_kiosk_checkout_steps.py tests/test_voice_checkout.py tests/test_kiosk_qr.py`
Expected: all pass. A failure whose assertion is about the pay question is this change's to fix (update the expectation for a walk-in guest); any other failure is reported, not fixed.
Run: `.venv/bin/ruff check trendcoffee/next_say.py trendcoffee/kiosk.py tests/test_next_say.py && .venv/bin/ruff format --check trendcoffee/next_say.py tests/test_next_say.py`
Expected: no errors. (`kiosk.py` format check may show other sessions' hunks; do not reformat.)

- [ ] **Step 6: Record progress**

Append a short `docs/PROGRESS.md` entry "Walk-in guests are asked to place, not VietQR or Xu — 2026-12-05": the rule, the spec path, test counts, "live only after an API restart; not committed".
