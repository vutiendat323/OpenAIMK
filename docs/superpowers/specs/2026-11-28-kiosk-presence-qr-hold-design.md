# Kiosk presence: hold the session while the camera reads a QR — design (2026-11-28)

## Intent

The kiosk must not end a guest's session (*Phiên phục vụ*) while the guest (*Khách hiện tại*) is
still at the kiosk. The owner's goal (2026-11-28): optimise the presence decision ("khách đã
đi") when the face is covered. Ending a session falsely loses the call context and Trend greets
the same person again (live 09:24 and 09:28 on 2026-11-28).

## Evidence (2026-11-28, passive recorder of Visual's 5 Hz presence stream)

- Recording 11:34–13:22 (`presence-2026-11-28.jsonl`, scratchpad) and the 2026-11-16 recordings
  (`output/presence-continuity-2026-11-16/`). Replaying the real `PresencePolicy` on the recording
  reproduced every live enter, rebind and leave to the second.
- The worst near misses today, all with the face gone and the session saved by under 0.5 s:
  - 11:40:35, a Xu QR at the camera: absent 1.6 s of 2.0 s.
  - 12:33:34 and 12:33:37, a Xu QR at the camera: absent 2.0 s and 1.8 s of 2.0 s. The phone
    hid the face and the body; the body read 4.5–6 m while the phone covered the lens.
  - 12:47:07, the staff motion test (leaning): absent 2.0 s of 2.0 s; the body read 0.67–0.74 m.
- Two of the three come from the camera QR (`docs/superpowers/specs/2026-11-27-kiosk-camera-qr-design.md`):
  the kiosk itself asks the guest to hold a phone in front of the C920 that also tracks the face.

## Approaches (replayed on the recordings; "spare" = time left at the closest call)

| Approach | Spare today | Real departures noticed later |
|---|---|---|
| Current (leave 2 s) | 0.0 s | — |
| Leave 2.5 s / 3 s | 0.5 s / 1.0 s | +0.5 s / +1 s, every departure |
| Body keeps the session up to 1.0 m | 0.2 s | +0.8 s and +2 s on 2 of 11; any body within 1 m keeps it |
| Hold while the camera reads a QR | all 3 QR near misses removed; lean case 0.0 s | none |
| **Hold while the camera reads a QR + leave 3 s** | **1.0 s** | **+1 s, every departure** |
| Face-ID resume threshold 0.35–0.40 (Visual) | no change: the risky moments have no face at all | — |
| Longer leave unless the body is far | fooled: a phone on the lens reads the body at 4.5–6 m | — |

**Picked by the owner (2026-11-28): hold while the camera reads a QR, and leave 3 s.**

## Design

1. **Leave 3 s.** `leave_seconds` back to 3.0 (the code default) through the staff timing API;
   it was set to 2.0 on 2026-11-16. No code change.
2. **QR hold.** While the kiosk waits for a code from the camera (`_qr_purpose()` is not None: a Xu
   order awaiting the guest's own Xu QR, or the Tích điểm keypad window), an absence ends the
   session only after `SCAN_LEAVE_SECONDS` (10 s), not `leave_seconds`.
   - The host tells `PresencePolicy` whether it scans, from the same place it tells Visual
     (`_sync_qr_scan`), before any early return, so the two never disagree.
   - When scanning stops while the guest is absent (paid, switched to VietQR, keypad closed), the
     absence clock starts again at that moment: the guest gets the normal `leave_seconds` from the
     end of the scan, not an instant end.
   - Only the leave time changes. Entering, re-binding, the body fallback and the stay distance
     stay as they are; a stale camera still ends the session after `freshness` + the limit.
3. **Diagnostics.** `/api/kiosk/status` `presence` shows `scanning`. One log line when the hold
   actually keeps a guest: absent longer than `leave_seconds` while scanning —
   `Kiosk guest kept during a QR scan (absent N s) at HH:MM:SS` (numbers only).

## Non-goals

- No Visual change (Face-ID threshold, track buffer): the replay showed no gain.
- No change to the body or rebind distances (0.6 m) or the stay distance (1.0 m).
- `SCAN_LEAVE_SECONDS` is a constant, not a staff setting.

## Constraints and risks

- A guest who walks away during a QR wait ends after 10 s instead of 3 s. The Xu wait can last
  minutes; the member window lasts at most 60 s.
- `trendcoffee/kiosk.py` holds other sessions' uncommitted hunks: tests go in a new file, and the
  API restart needs the `find … -newermt` check from `CLAUDE.md` first.

## Verification

- Tests first (new `tests/test_presence_scan.py`): absence while scanning survives past
  `leave_seconds` and ends at `SCAN_LEAVE_SECONDS`; scanning off restarts the clock; the host
  passes its scan state to the policy; diagnostics show it; the log line appears once.
- Replay of today's recording with the new policy: the three QR near misses no longer count down
  against 3 s; no real departure is noticed more than 1 s later outside a QR wait.
- Live: a Xu payment with the phone held to the camera; read the API log for the new line.
