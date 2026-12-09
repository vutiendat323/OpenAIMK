# Walk-in guests are not asked "VietQR hay Xu?" — design (2026-12-05)

## Intent

Owner, 2026-12-05: for a khách lẻ (no member attached), Trend no longer asks "Bạn trả bằng VietQR hay
Xu ạ?". Unless the guest names Xu, the order is paid with VietQR, the existing default. Members keep
the question, since they may pay with Xu.

## Today

- `next_say.held_say` ends every held cart with a known fulfillment with `PAY` ("Bạn trả bằng VietQR
  hay Xu ạ?"); `stop_say` (points_applied, after a stop with no method) ends with `PAY` too.
- The payment method already defaults to `vietqr`; a plain yes places a VietQR order. A guest who says
  "Xu" makes Codex pass `method=xu`, which sets `InteractionHost.payment_method`.

## Approaches

- **A (chosen by the owner):** a walk-in guest hears the existing `PLACE` sentence: "Dạ, tại quán ạ.
  Mình đặt đơn luôn nhé?" Shortest; VietQR is not said.
- B: "Mình đặt đơn, thanh toán VietQR nhé?" names the method so a Xu user can object. Not chosen.

## Design

- `held_say(..., member=False)`: with a fulfillment, a member gets `PAY`, a walk-in guest `PLACE`.
  `stop_say(..., member=False)`: `PLACE if method or not member else PAY`.
- `InteractionHost._held_say` and `_stop` pass `member=self.member is not None`.
- A walk-in guest who named Xu keeps `method=xu` and hears `PLACE`; their yes places a Xu order.
- Unchanged: the members' question; the answer to "thanh toán như thế nào" (both methods named); the
  touch screen's method step (the guest can still tap Xu); `kiosk_agents.md` and the tool texts
  ("a plain yes with no method uses VietQR" already holds).

## Goals / non-goals

- Goal: one question fewer for walk-in guests; no order placed without a yes (unchanged).
- Non-goal: changing the screen, the member flow, or how Xu is chosen.
- Anti-goal: a guest who said Xu getting a VietQR order.

## Verification

- `tests/test_next_say.py`: approved sentences for walk-in and member, held and stop.
- A host test: walk-in hold → `say` ends with `PLACE`; with a member → `PAY`; walk-in with
  `method=xu` → `PLACE`, and the placed order is Xu.
- Live only after an API restart, which needs the owner's word first.
