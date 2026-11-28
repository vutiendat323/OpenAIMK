"""A guest who covers the camera to show a QR keeps the session (owner, 2026-11-28).

While the kiosk waits for a code from the C920 (a Xu order waiting for the guest's own Xu QR, or
the Tích điểm keypad), the phone held to the lens hides the face and the body; an absence then
ends the session only after SCAN_LEAVE_SECONDS. Spec:
docs/superpowers/specs/2026-11-28-kiosk-presence-qr-hold-design.md
"""

import asyncio
import logging
import re

from test_kiosk_qr import act, qr_host, waiting_xu
from test_kiosk_runtime import observation

from trendcoffee.kiosk import PresencePolicy

STEP = 0.25  # exact in binary: the expected times below are plain sums
KEPT = re.compile(r"Kiosk guest kept during a QR scan \(absent \d+\.\d s\) at \d\d:\d\d:\d\d")


def gone(seq, ts):
    """A fresh Visual event with nobody in front: no face, no body."""
    return {
        "event": "no_person",
        "ts": ts,
        "captured_at": ts,
        "frame_seq": seq,
        "body_m": -1.0,
        "facing": False,
        "tracks": [],
    }


def entered(policy, start=100.0):
    """Feed a near face every STEP until the session opens: (last frame_seq, enter time)."""
    for seq in range(1, 100):
        t = start + (seq - 1) * STEP
        if policy.observe(observation(seq, t), t, t) == "enter":
            return seq, t
    raise AssertionError("no enter")


def absence(policy, seq, start, seconds):
    """Nobody in front every STEP from start + STEP to start + seconds, stopping at a leave:
    ([(time, result)], last frame_seq)."""
    results = []
    for k in range(1, int(seconds / STEP) + 1):
        seq += 1
        t = start + k * STEP
        result = policy.observe(gone(seq, t), t, t)
        results.append((t, result))
        if result == "leave":
            break
    return results, seq


def leave_time(results):
    return next((t for t, result in results if result == "leave"), None)


def test_absence_while_scanning_ends_only_after_the_scan_limit():
    policy = PresencePolicy(leave_seconds=3.0)
    seq, t0 = entered(policy)
    policy.set_scanning(True, t0)
    results, _ = absence(policy, seq, t0, 12.0)
    assert leave_time(results) == t0 + STEP + 10.0


def test_scanning_off_restarts_the_absence_clock():
    policy = PresencePolicy(leave_seconds=3.0)
    seq, t0 = entered(policy)
    policy.set_scanning(True, t0)
    results, seq = absence(policy, seq, t0, 6.0)
    assert leave_time(results) is None
    off = t0 + 6.0
    policy.set_scanning(False, off)
    assert policy.absent_since == off
    results, _ = absence(policy, seq, off, 5.0)
    assert leave_time(results) == off + 3.0

    seen = PresencePolicy(leave_seconds=3.0)
    _, t1 = entered(seen)
    seen.set_scanning(True, t1)
    seen.set_scanning(False, t1)
    assert seen.absent_since is None and seen.active


def test_scanning_that_starts_during_an_absence_extends_it():
    policy = PresencePolicy(leave_seconds=3.0)
    seq, t0 = entered(policy)
    results, seq = absence(policy, seq, t0, 2.5)
    assert leave_time(results) is None
    policy.set_scanning(True, t0 + 2.5)
    results, _ = absence(policy, seq, t0 + 2.5, 10.0)
    # The absence began at t0 + STEP; the scan limit counts from there.
    assert leave_time(results) == t0 + STEP + 10.0


def test_scanning_never_shortens_a_longer_leave_time():
    policy = PresencePolicy(leave_seconds=15.0)
    seq, t0 = entered(policy)
    policy.set_scanning(True, t0)
    results, _ = absence(policy, seq, t0, 20.0)
    assert leave_time(results) == t0 + STEP + 15.0


def test_a_stale_camera_during_a_scan_ends_after_the_scan_limit():
    policy = PresencePolicy(leave_seconds=3.0)
    _, t0 = entered(policy)
    policy.set_scanning(True, t0)
    # No event after t0: the absence counts from t0 + freshness (1.5 s).
    assert policy.tick(t0 + 1.5 + 9.75) is None
    assert policy.tick(t0 + 1.5 + 10.0) == "leave"


def test_scanning_does_not_change_entering():
    policy = PresencePolicy(leave_seconds=3.0)
    policy.set_scanning(True, 100.0)
    _, t = entered(policy, start=100.0)
    assert t == 100.0 + 2.0  # enter_seconds, as without a scan


def test_diagnostics_show_scanning():
    policy = PresencePolicy()
    assert policy.diagnostics()["scanning"] is False
    policy.set_scanning(True, 0.0)
    assert policy.diagnostics()["scanning"] is True


def test_the_hold_logs_once_when_it_keeps_a_guest(caplog):
    caplog.set_level(logging.WARNING, logger="trendcoffee.kiosk")
    policy = PresencePolicy(leave_seconds=3.0)
    seq, t0 = entered(policy)
    policy.set_scanning(True, t0)
    results, seq = absence(policy, seq, t0, 5.0)
    assert leave_time(results) is None
    assert len(KEPT.findall(caplog.text)) == 1
    back = t0 + 5.0 + STEP
    seq += 1
    assert policy.observe(observation(seq, back), back, back) is None
    results, _ = absence(policy, seq, back, 5.0)
    assert leave_time(results) is None
    assert len(KEPT.findall(caplog.text)) == 2


def test_the_policy_follows_the_kiosks_qr_wait(svc):
    async def run():
        host = qr_host(svc, member=False)
        assert host.policy.scanning is False
        await act(host, type="member_scan", value=True)  # the Tích điểm keypad opened
        assert host.policy.scanning is True
        await act(host, type="member_scan", value=False)
        assert host.policy.scanning is False
        host.vision = None  # no Visual link: the C920 reads nothing, so nothing is held
        await act(host, type="member_scan", value=True)
        assert host.policy.scanning is False

    asyncio.run(run())


def test_a_waiting_xu_order_scans_until_the_session_ends(svc):
    async def run():
        host = qr_host(svc)
        await waiting_xu(host)  # the guest's own Xu QR is awaited at the camera
        assert host.policy.scanning is True
        await host.end("customer_left")
        assert host.policy.scanning is False  # the next guest starts without the hold

    asyncio.run(run())


def test_a_flapping_scan_restarts_the_absence_clock_only_once():
    # A Visual reconnect turns the scan off and on again; a hidden guest's clock restarts once.
    policy = PresencePolicy(leave_seconds=3.0)
    seq, t0 = entered(policy)
    policy.set_scanning(True, t0)
    leave = None
    for k in range(1, 121):  # 30 s of nobody, the scan blinking every 2 s
        t = t0 + k * STEP
        if k % 8 == 0:
            policy.set_scanning(False, t)
            policy.set_scanning(True, t)
        seq += 1
        if policy.observe(gone(seq, t), t, t) == "leave":
            leave = t
            break
    # The first blink (t0 + 2.0) restarts the clock; later blinks do not.
    assert leave == t0 + 2.0 + 10.0
