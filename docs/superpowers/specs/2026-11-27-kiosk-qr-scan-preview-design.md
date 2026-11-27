# Kiosk QR scan dialog with a live camera preview — design

Date: 2026-11-27. Status: **approved by the owner 2026-11-27** (in conversation, from the sketch below).
Builds on `2026-11-27-kiosk-camera-qr-design.md` (camera QR for the member ID and Xu payment), whose
non-goal "a live camera preview on screen" this design lifts.

## Intent

After the live test of the camera QR feature, the owner found the screen gives the guest too little: the
"Tích điểm" keypad has one small line about the camera, and a Xu order waiting for the scan shows text only.
The owner wants what the counter POS shows (dialog "Quét thẻ / QR để tìm kiếm thành viên" with tabs) and a
**live camera picture with orange corner brackets**, so the guest sees their QR inside the frame while aiming.

## Decisions (owner, 2026-11-27)

- "Tích điểm" opens a **dialog** like the POS one, with two tabs: **"Mã QR"** (default) and **"Số điện thoại"**
  (the existing keypad).
- The "Mã QR" tab and the **Xu waiting panel** show the **live C920 picture** inside **orange corner brackets**.
- The frame **turns green briefly** when the kiosk reads a code.
- The picture is **mirrored** (selfie view).
- C920 only; "Camera thiết bị này" stays as today.

## Sketch (approved)

```
┌─ ⛶ Quét QR để tìm thành viên ──────────── ✕ ┐
│  [ ▦ Mã QR ]   [ ☎ Số điện thoại ]           │
│   ┌────────────────────────────┐             │
│   │ ┏━━                    ━━┓ │  ← live     │
│   │      (camera picture)      │    camera   │
│   │ ┗━━                    ━━┛ │             │
│   └────────────────────────────┘             │
│  Mở app Trend → Mã QR của tôi, rồi đưa mã vào khung │
└──────────────────────────────────────────────┘
```

## Approaches

| | Preview transport | Verdict |
|---|---|---|
| **A** | Visual sends preview JPEGs to the kiosk's video-owner socket while scanning; the kiosk forwards them to the page over the kiosk socket | **Chosen**: works for the local kiosk and remote test browsers, keeps the one-owner rule, frames only while a scan purpose is open |
| B | The page connects to Visual's port 9877 directly (like the console monitor) | Rejected: the port is local-only (remote browsers cannot reach it) and it bypasses the owner rule |
| C | The page opens the C920 itself (getUserMedia) | Rejected: Visual holds the C920 |

## Design

1. **Visual.** While `qr_scan` is on for the video owner and the frame source is `local`, Visual also sends
   preview frames to the owner only: `{"event": "qr_preview", "jpeg": "<base64 JPEG>"}`, at most **10 per
   second**, downscaled to **480×360**, JPEG quality **70**, encoded off the event loop. Never to monitors,
   faces clients or the console stream; never stored or logged. Mirroring is done by the page (CSS), not Visual.
2. **Kiosk host.** `_vision_loop` handles `qr_preview` itself (never `observe()`). The host forwards it to the
   page as `emit("qr_preview", jpeg=...)` only while a scan purpose is open, the session is active and the
   generation is the same; it keeps only the latest frame and drops frames while a previous send is still in
   flight (no backlog on a slow socket). It emits `qr_read` (no payload) each time a scanned code is routed
   (member or Xu), so the page can flash the frame green.
3. **Page.**
   - `CameraPreview` component: the latest preview frame as an image, mirrored, inside orange corner brackets;
     a QR icon placeholder when no frame arrived in the last second; the brackets turn green for ~1 s on
     `qr_read`.
   - `QrScanDialog` (opened by "Tích điểm"): title `Quét QR để tìm thành viên`, tabs `Mã QR` / `Số điện
     thoại`, ✕ to close. "Mã QR" tab: `CameraPreview` + `Mở app Trend → Mã QR của tôi, rồi đưa mã vào khung`.
     "Số điện thoại" tab: the existing keypad. `member_scan` is on while the dialog is open (either tab) and off
     when it closes, sends a number, or a member gets attached (the dialog closes then). When `qrCamera` is
     false the dialog opens on "Số điện thoại" and the "Mã QR" tab shows `Camera tại kiosk chưa sẵn sàng. Bạn
     nhập số điện thoại nhé.`
   - Xu waiting panel: `CameraPreview` above the text, which becomes `Mở app Trend → Thanh toán bằng Xu, rồi đưa
     mã vào khung`; amount, pickup card, "Đổi sang VietQR" and "Không quét được? Hiện mã của quán" stay.
   - The old keypad line `hoặc đưa mã QR định danh trong app Trend lại gần camera` is removed (the dialog
     replaces it). Hints (`qr_hint`) are unchanged. Trend's spoken sentence is unchanged.
   - English entries in `translations.ts` for every new string.

## Goals, non-goals, anti-goals

- **Goals:** a guest sees where to hold the QR and that the kiosk read it; same look for the member and Xu scans.
- **Non-goals:** a preview for "Camera thiết bị này"; showing the QR outline position; RFID/printed cards.
- **Anti-goals:** preview frames when no scan purpose is open; frames to anyone but the kiosk's own socket and
  page; frames in a log, file or Codex; a slower face pipeline (V4 is measured after this change: track-loop
  median with scanning + preview on vs off in the same session).

## Left to the builder

Component file names and CSS details (use existing tokens); how the page stores the latest frame (a ref or
state, revoking nothing since it is a data URL); the exact green-flash timing (~1 s).

## Changes after the final review (2026-11-27)

- The dialog reads `memberQrReady` (C920 ready and merchant staff signed in) for its tab and camera-not-ready
  text; `qrCamera` stays for the Xu choice line. The starting tab is chosen once, when the dialog opens.
- When the 60 s member window ends with the dialog open and no member, the QR tab shows "Hết thời gian quét."
  and "Quét lại" (sends `member_scan` true again).
- After a member is attached the dialog stays open about 600 ms so the green brackets show.
- A preview encode failure still sends the frame's `qr` codes.
- Live bug fixed: the dialog opened under the cart sidebar (`z-index` 70); the dialog and its overlay are now 1006.

## Live results (2026-11-27, owner at the kiosk)

- The dialog opened with the live mirrored picture in orange corners; "Mã QR của tôi" flashed green and the
  member card appeared; after the stacking fix the dialog shows above the cart sidebar.
- V4, same live session with a guest: Visual track loop median 15.0 ms / p95 38.3 ms with the dialog open
  (scan + preview) vs 15.2 ms / p95 37.7 ms closed: no measurable cost.
