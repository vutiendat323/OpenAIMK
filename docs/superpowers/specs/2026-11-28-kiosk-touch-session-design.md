# Kiosk touch session: members, points, Xu and vouchers without voice — design

Date: 2026-11-28. Status: **draft, waiting for the owner's approval.** Not committed.

Terms follow `GLOSSARY.md`: Phiên phục vụ (service session), Khách hiện tại, Giỏ hàng, Đặt đơn,
Đơn đã đặt, Thành viên, Điểm tích lũy, Xu, Mã QR định danh, Mã QR Xu của khách, Voucher.

## Intent

The member functions (the "Tích điểm" keypad and the camera QR scan, Điểm tích lũy, the VietQR/Xu
switch, the guest's own Xu QR, Voucher) work today **only while a voice session runs**. A guest who
only touches the screen does not get them. The owner tests from the **Katana** laptop, a remote
browser **far from the kiosk** (SSH forward / Tailscale; all services run on the kiosk host). On
Katana the voice is off, so none of these functions show.

The owner wants them **always available, also without voice**: for every guest who only touches,
at the real kiosk and on Katana.

## How it works today

1. The page connects to the kiosk host (`/api/kiosk` socket) only in `arm()`
   (`frontend/src/useKioskVoice.ts:426`), which first asks for the microphone (`getUserMedia`). It
   arms by itself only when the microphone permission is already `granted`. Katana: no socket.
2. The host opens a Phiên phục vụ only with voice: `begin()` = `_initialize_guest` +
   `_start_recognition` + `_connect_voice` (`trendcoffee/kiosk.py:1317`). The socket attach sets
   `require_microphone=True` (`api.py:291`), and voice waits up to 30 s for microphone packets.
3. All member, points, Xu and voucher logic lives in the host (loyalty spec 2026-11-26, approach A:
   "the touch screen uses the same server functions as the voice"). The page reaches it with
   `voice.action(...)`. Without a session the page hides the block (`App.tsx:651`
   `loyalty={voice.active}`, `Cart.tsx:343`) and the reducer ignores those actions (`state.ts`).
4. Without a session the Giỏ hàng lives in the page and Đặt đơn calls `POST /api/checkout`, which
   knows no member, points, voucher or Xu.
5. A session ends: camera leave (nothing near for `leave_seconds`, also for a manual start with
   nobody near), 10 min (`session_limit_seconds`), "Hủy" (`end` command), socket loss
   (`disconnected`). A quiet voice guest is only nudged, never sent away (owner, 2026-11-05).
   A touch-only guest (no session) is reset by the page after `idle_seconds` (120 s, staff
   setting) without a touch (`App.tsx:432-448`), or by "Hủy".
6. One controller at a time: a second socket gets `kiosk_busy` (`kiosk.py:775`).

The gap is not an owner decision: the 2026-11-26 spec's "voice and touch both work" meant touch
inside a voice session; a touch-only guest was not considered.

## Decisions made by the owner (2026-11-28)

- **Scope:** the member functions work without voice, for every guest who only touches.
- **Camera:** QR codes are read by the **C920 at the kiosk** (standard kiosk pattern: the reader is
  on the kiosk the guest faces). Katana's own camera does not read QR codes. Consequence accepted:
  from Katana (far away) the Mã QR định danh and the Mã QR Xu của khách cannot be tested; phone,
  points, vouchers, the VietQR/Xu switch and the shop Xu QR can.
- **Approach A** (below): an always-open connection and a Phiên phục vụ without voice.
- **"Keep today's camera close rule for Katana" is rejected** (Katana is far from the C920).
- **Remote test screen:** a per-browser setting **in the Settings menu**, with a label
  **"Test từ xa"** always visible while it is on (owner chose the label over a link-only switch).

## Calls made by Claude (the owner confirms them with the design)

0. **Which pages connect.** A page connects to the kiosk host when it arms the microphone (today)
   **or** when its remote setting is on. Any other page (a phone that opens the menu, Katana with the
   setting off) never connects without the microphone and stays a page-only screen. The real kiosk
   page arms the microphone, so its touch-only guests get the member functions. A kiosk page whose
   microphone cannot arm (permission refused) stays page-only: known limit.
1. **Real kiosk, session without voice — close rule.** With rule 0, such a session exists only after
   the microphone is switched off or fails during a session. It closes when: (a) the camera has seen
   the guest in this session and then sees nobody near for `leave_seconds` (today's presence rule);
   (b) no touch for `idle_seconds` (today's touch-only rule, staff setting); (c) "Hủy"; (d) the
   socket is lost. No 10-minute limit (today's touch-only guests have none). With a camera that never
   saw the guest (Visual down, guest out of view), only (b)–(d) close it: at most `idle_seconds` of
   member data on screen after the guest left. Without (a)'s "has seen" condition, a touch session
   with nobody in view would close after `leave_seconds`, mid-tap.
2. **Remote test screen — no timed close.** While its microphone is not armed, a session closes only
   by "Hủy" or socket loss: no camera, no idle close, no 10-minute limit.
   **With the microphone armed, the remote screen behaves as today's Katana voice test:** presence
   from the chosen camera opens and closes, the voice rules apply. Reason: the voice gate silences all
   audio with no tracked guest face (`voice_gate.py` `silenced_no_guest`), so voice on Katana needs
   "Camera thiết bị này" and presence anyway; with "Camera tại kiosk" from far away the tester is
   never heard (unchanged limit, not fixed here).
3. **No close when an order is paid** (today's behavior, everywhere). The paid screen stays.
4. **Voice runs in a session if and only if the page has the microphone armed.** The real kiosk
   (microphone granted) keeps today's behavior: presence opens a voice session, the greeting plays.
5. **A session without voice opens at the first touch that changes the guest's state** (add, cart
   change, note, fulfillment, table, "Tích điểm", points, payment method, voucher, Đặt đơn). Browsing
   (categories, product popup, search) opens nothing. Page load opens nothing. Presence never opens
   a session on a page without the microphone (nothing to say to the guest).
6. **Voice off in a session** (microphone switched off): voice stops; the session, Giỏ hàng, member,
   points and voucher stay. **Voice on in a session:** voice joins the open session (greeting clip as
   at a voice start); the Giỏ hàng stays. Codex learns the cart only through its existing tools
   (`kiosk_cart`, `kiosk_progress`, ...): **no new kiosk note to Codex** (owner: kiosk-made layers
   are removed, 2026-11-21/23).
7. **A refused page** (`kiosk_busy`) works as today's touch-only page (page Giỏ hàng,
   `/api/checkout`, member block hidden), so a cart never moves between page and host. **Who gets the
   kiosk when two pages want it: OPEN, waiting for the owner** (see "Open question").
8. **Remote × camera source:** without the microphone the remote setting ignores presence whatever
   the camera source, and the invite clip (`_invite`) never plays. "Camera thiết bị này" still reads
   no QR (unchanged).
10. **Voice switched on or off during a session:** the close rules follow the current voice state.
    The 10-minute limit and its warning count from the moment voice joined, not from the session
    start. The "only after it saw the guest" condition stays for a session that opened without voice.
    Example: the real kiosk microphone fails mid-session → the no-voice rules apply → the session
    closes after `idle_seconds` without a touch.
9. **Setting placement:** Settings → the general section, next to "Nguồn camera"; stored per browser
   (localStorage, like the camera source); sent in the socket's auth message; it applies to the
   next connection (changing it reconnects the page when no session is open, and is disabled while
   a session is open). The label: small, fixed, always on top, not tappable.

## Approaches

- **A. Always-open connection + Phiên phục vụ without voice (chosen).** The page connects at load
  without the microphone; the host opens a session without voice; all member, points, Xu, voucher
  and QR code paths run unchanged. Trade: `useKioskVoice.ts` must separate the connection from the
  microphone (large change), the host needs a begin without voice, and the socket must accept a
  connection without the microphone.
- **B. Connect only at the first member tap, move the page cart to the host.** Smaller start-up
  change, but the cart handover (items, options, prices, table) is error-prone and two carts exist.
  Not chosen.
- **C. Members, points, Xu and vouchers on `/api/checkout`.** A second copy of the money logic (Xu
  safety, voucher rules), and the C920 QR scan is bound to the host session anyway. Rejected.

## Design

### 1. Connection without microphone
- A page with the remote setting on opens the kiosk socket at load when the host exists
  (`/api/kiosk/status` `enabled`), without `getUserMedia`. Other pages connect when they arm the
  microphone, as today (call 0). The auth message says whether the microphone is armed and whether
  the remote setting is on.
- Arming the microphone ("Bật giọng nói", or auto-arm when permission is `granted`) adds audio to the
  existing connection; it does not open a second socket. Disarming removes audio only.
- `require_microphone` follows the microphone state, not a constant.

### 2. Phiên phục vụ without voice (host)
- A begin without voice runs `_initialize_guest` (new token, empty cart, `session` event) and nothing
  of the voice: no `_connect_voice`, no fusion/gate begin, no Codex thread, no greeting.
  `_start_recognition` runs as today (it needs the local camera and a track; Face-ID stays paused).
- Touch commands work as in a voice session (`_tool` dispatch, `_touch_lock`, `_check(generation)`).
  The first touch must never be lost: the touch that opens the session is applied in that session.
- Everything that uses `thread_id` / `voice_active` gets a defined outcome without voice:
  - `_speak` (time warning, idle nudge): not reached (no timed close or nudge without voice);
  - paid notice to Codex: skipped; the screen already shows the paid order;
  - the Xu scan sentence: skipped; the screen's Xu waiting panel shows it;
  - greeting / goodbye announcements: not played without voice;
  - "Đang kết nối giọng nói…" statuses, `watch_open_turn`, promise take-over, `points_offer` hold:
    voice only, not run.

### 3. Close rules

| Session | Camera | No touch | 10 min | "Hủy" | Socket lost |
|---|---|---|---|---|---|
| Real kiosk, voice (unchanged) | leave rule | nudge only | yes | yes | yes |
| Real kiosk, no voice | leave rule, **only after it saw the guest** | `idle_seconds` | no | yes | yes |
| Remote test screen, no microphone | **ignored** | no | no | yes | yes |
| Remote test screen, microphone armed | as real kiosk, voice | nudge only | yes | yes | yes |

A session that changes voice state takes the row of its current state (call 10).

### 4. Remote test screen
- The host keeps the flag per controller. With it and no microphone: `observe` neither opens nor
  closes the session, `_invite` does not run, `_session_step` applies no time limit. Presence keeps
  tracking (the voice gate needs it once voice joins). With the microphone armed: today's rules.
- The page shows the label "Test từ xa" while the flag is on, also on the idle screen.

### 5. Fallback (unchanged path)
- No host (`TREND_CODEX_VOICE` not `1`), a refused attach, or no connection: the page keeps today's
  page Giỏ hàng and `/api/checkout`, member block hidden. Removing this path is a non-goal.
- Socket lost during a session: the host ends it (`disconnected`, as today); the page clears the
  guest and connects again.

### 6. Page state
- `voice.active` / `isActive()` today means "host session open". It splits into **session open**
  (routes actions and Đặt đơn to the host, shows the member block, drives the idle reset) and
  **voice on** (assistant status, speaking indicator, voice settings hints, transcript). Every
  consumer is assigned one of the two (`App.tsx` dispatch, checkout, idle timer, `resetGuest`,
  `Cart` `loyalty`, `AvatarAssistant`, `SettingsDialog`).
- The idle timer: a session without voice on the real kiosk is closed through the host (`end`)
  after `idle_seconds`; on a remote screen the idle timer does nothing.

## Rules that do not change
One controller at a time; QR only by the C920 and only while the kiosk waits for a code
(member keypad open ≤60 s, or a Xu order waiting); member lookup and Xu need the "NV kiosk" staff
sign-in; the Mã QR Xu của khách pays only the member's own Đơn đã đặt; Xu safety (one attempt at a
time, a tried token never sent again, ≥30 s and an unpaid read after an unclear answer); vouchers
need a member's order; no change of points or method under a shown VietQR; no phone, slug or token
in logs; the real kiosk's voice sessions behave as today.

Operational consequence: for a Katana test the kiosk page on the host must be closed (one controller).

## Goals / non-goals / anti-goals
- **Goals:** on a page without voice, a guest can attach a member (phone; C920 QR when at the kiosk),
  use points, choose VietQR/Xu, use vouchers and pay; Katana tests all non-QR member functions with
  the remote setting; the real kiosk's voice behavior is unchanged.
- **Non-goals:** QR reading by a browser camera; several controllers; new Codex prompts or notes;
  changing voice-session rules; removing the page-cart fallback.
- **Anti-goals:** a new guest at the real kiosk sees the previous guest's member data beyond the
  limits above; a cart lost at the first touch; a remote screen that closes while the tester reads
  logs; any real payment in tests without the owner's explicit amount.

## Verification
- Host tests (fake service/merchant): begin without voice makes no Codex call; touch member, points,
  voucher, method, Đặt đơn work in it; the remote flag ignores presence and time limits; the "only
  after it saw the guest" close rule; voice on/off inside a session keeps the cart.
- Page tests: connection without microphone; actions routed by "session open"; member block shown
  without voice; the label with the setting; refused page stays local.
- Live on Katana (remote on, no microphone, staff signed in): first add opens a session; it survives
  minutes with nobody at the C920; member by phone, points, voucher, VietQR/Xu switch, Đặt đơn shows
  the QR (no payment unless the owner gives an amount); "Hủy" and closing the tab end it.
- Regression: the full root suite and frontend suite with the known failures only; a real-kiosk
  voice session on the host as today.

## Open question (owner)

Which page gets the kiosk when two pages want it (the kiosk page on the host and Katana with the
remote setting)? Today: first come, first served; a refused page never retries; after an API restart
the auto-armed kiosk page usually wins (PROGRESS ~2026-11-1x: Katana got `kiosk_busy`). Katana is far
away, so a tester cannot close the kiosk page by hand.

## Left to the builder
Message names and fields; how the first touch waits for the session; the label's exact look; the
split of `useKioskVoice.ts`; test file layout.
