# Kiosk agent opens the member sign-in (Tích điểm) by voice — design

Date: 2026-11-30. Status: approved by the owner in conversation (2026-11-30). Part 1 of 3; parts 2
(kiosk-only Codex skills) and 3 (Codex memories, learned offline and filtered) get their own
probes and designs.

## Intent

The owner wants Trend (the kiosk's Codex agent) to serve like counter staff: when a guest says they
are a member, the agent opens the sign-in itself, tells the guest what to do, and then guides
points, voucher and payment method. Today the agent cannot open it: the "ĐĂNG NHẬP" dialog
(`QrScanDialog`, camera QR + phone keypad) opens only from local React state in `MemberKeypad`
when the guest taps "Tôi là thành viên", and `kiosk_customer` tells the agent to ask the guest to tap.

## Goals

- A guest who mentions membership by voice ("tôi là thành viên", "đăng nhập", "tích điểm",
  "dùng điểm", "có tài khoản", "app Trend") gets the ĐĂNG NHẬP dialog opened by the agent, and a
  short spoken guide.
- The dialog stays open, the camera reading member QR codes, until one of: the guest says "bỏ" /
  "thôi" / "không cần" (the agent closes it), the guest taps close, a member is attached, an order is
  placed, or the session ends. No 60 s timeout while the dialog is open (owner, 2026-11-30).
- After sign-in the existing flow carries on: label + points, voucher sentence, points offer, VietQR
  or Xu question (`points_offer`, `kiosk_checkout` descriptions).

## Non-goals and anti-goals

- Never open the dialog for a guest who did not mention membership ("never ask every guest for a
  number" stays). Not at session start, not at checkout by itself.
- No second Xu path: a member's Xu order already waits for the guest's own Xu QR (`_qr_wait`
  "xu", `awaiting_scan`); the one-attempt money-safety rules stay untouched.
- The agent never chooses the payment method, never reads a phone number back, never holds a slug
  or token.
- No growth of `trendcoffee/kiosk_agents.md` (1698 of 1700 words): guidance goes in tool
  descriptions.

## Approaches

1. **New `kiosk_scan` tool, host owns the dialog state (picked).** The host keeps one flag, the
   dialog open or not; the agent (`kiosk_scan`) and the touch screen (`member_scan`) both set it;
   the snapshot carries it and `MemberKeypad` follows it. One source of truth, so voice and touch
   cannot disagree.
2. Extend `kiosk_customer` with `action=scan`. Fewer tools, but one tool mixing lookup and screen
   control makes its already long description harder to follow.
3. Frontend-only: a host event that clicks the button. Fast, but the host could not tell the agent
   whether the dialog opened or why not.

## Design

- **Tool** `kiosk_scan`, `action` in `open` | `close`. Description (sketch): call `open` when the
  guest says they are a member / wants to sign in, earn or use points; then say 'Dạ, bạn mở app
  Trend, vào Mã QR của tôi và đưa trước camera, hoặc đọc số điện thoại cho em ạ.' Call `close` when
  the guest says bỏ / thôi / không cần while it is open. Results: `opened: true` with `camera`
  true/false (camera false: C920 down or staff not signed in; the dialog still opens for the phone
  keypad, and the agent asks the guest to say or type the phone — builder's call 2026-11-30, the
  touch dialog behaves the same), or a refusal: `already_member` (say the label and points),
  `order_locked` (the member counts from the next order).
- **Host** (`InteractionHost`): a `member_dialog` flag replaces the `member_scan_until` timeout
  window for the dialog's life; `_member_window()` is true while the flag is set, no member is
  attached and `_member_qr_ready()`. The flag clears on member attached, order placed, session end
  / new guest, `kiosk_scan close`, or touch close (`member_scan` false). Snapshot field (e.g.
  `memberDialog`) carries it.
- **Frontend** (`MemberKeypad`): the dialog's `open` follows the snapshot flag; tapping "Tôi là
  thành viên" and closing send `member_scan` true/false as today. Existing close-after-read
  (`READ_HOLD_MS`) stays.
- **`kiosk_customer` description:** replace "ask them to tap Tôi là thành viên and hold it near the
  camera" by "call kiosk_scan(action=open)".
- `kiosk_scan` belongs to the screen tools that send state; it is not a payment tool.

## Acceptance

- Backend tests (new `tests/test_kiosk_scan.py`): open/close, each refusal, flag cleared on each
  closing event, no window without the flag, touch and voice share the flag.
- Frontend tests: the dialog opens and closes from the snapshot flag; touch still works.
- The 69-check rules gate and per-turn latency rerun (baseline 69/69, 4.13 s per ordering turn).
- Live: a guest says "tôi là thành viên" → dialog opens with the camera; "bỏ" closes it; a member
  QR attaches and Trend offers points / voucher / VietQR or Xu.

## Left to the builder

The flag and snapshot field names, the exact description wording within the word budget, and
how `member_scan_until` code is retired or reused.
