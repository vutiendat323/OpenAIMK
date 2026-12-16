"""One physical kiosk, one guest authority, native Codex voice and scoped tools."""

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import math
import re
import secrets
import struct
import time
import wave
from array import array
from collections import OrderedDict, deque
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from .camera_rtc import CameraPeer
from .claim_guard import (
    PAID,
    TOOL_ALLOWANCE,
    UNVERIFIED_PAID_NOTE,
    ClaimGuard,
    paid_turn,
    promises,
    recovery_turn,
    says_paid,
    spoken_items,
    takeover_note,
    wrong_card,
    wrong_card_turn,
)
from .codex_voice import CodexVoice
from .face_id import valid_name
from .invite import InvitePolicy
from .kiosk_timing import KioskTiming
from .merchant import voucher_discount
from .next_say import MEMBER_CAMERA, MEMBER_PHONE, NEXT, VOUCHER_POPUP, held_say, stop_say
from .service import MIN_PAID_VND, ServiceError, normalize
from .session_notices import (
    fallback_text,
    guest_situation,
    idle_nudge_turn,
    known_guest_turn,
    open_turn_turn,
    qr_sentence,
    time_warning_turn,
    xu_qr_sentence,
    xu_scan_sentence,
)
from .speaker import SpeakerPeer, audible
from .voucher_qr import voucher_qr_id


class KioskError(ServiceError):
    pass


VOICE_CLIPS = Path(__file__).parent / "static/voice"
SPEECH_RMS = 300  # 16-bit RMS, about -41 dBFS: quieter than this is not usable speech
BOUNDARY_TEXT = {
    "greeting": (
        "Trend xin chào bạn! Cứ nói với mình, mình sẽ giúp bạn gọi món nhé. "
        "Hôm nay bạn muốn uống gì nhỉ?"
    ),
    "goodbye": "Tạm biệt bạn, hẹn gặp lại tại Trend Coffee.",
    # Said to a person who faces the kiosk at 1.2-2.0 m; it never opens a session (invite.py).
    "invite": "Bạn ơi, ghé Trend chọn món yêu thích nhé!",
}
# A voice is selectable with these clips; a voice without the invite just never says it.
REQUIRED_CLIPS = ("greeting", "goodbye")
INVITE_OPENING_GRACE = 2.0  # seconds with no invite after a session, or someone waiting for one


SPEAKER_STOP_DELAY = 0.15
# How long a gate-triggered barge-in interrupt stays valid while waiting for Realtime's userTurn.
BARGE_INTERRUPT_WINDOW = 4.0
# Trend's first audible seconds per guest go to Fusion for its voiceprint (it needs 3 s); after
# that nothing more is sent. 2026-11-11: without it Trend's echo was known only after 2 s.
BOT_VOICE_SECONDS = 3.5
BOT_VOICE_BYTES = int(BOT_VOICE_SECONDS * 48000) * 2
# The browser's own numbers for the device camera's WebRTC sender (outbound-rtp video).
BROWSER_CAMERA_STATS = (
    "framesSent",
    "framesEncoded",
    "framesPerSecond",
    "frameWidth",
    "frameHeight",
    "packetsSent",
    "bytesSent",
    "nackCount",
    "pliCount",
    "firCount",
    "totalEncodeTime",
    "qualityLimitationResolutionChanges",
)
CAMERA_LIMIT_REASONS = ("none", "cpu", "bandwidth", "other")
BROWSER_SPEAKER_STATS = (
    "packetsReceived",
    "packetsLost",
    "jitter",
    "jitterBufferDelay",
    "jitterBufferEmittedCount",
    "totalSamplesReceived",
    "concealedSamples",
    "silentConcealedSamples",
    "concealmentEvents",
    "insertedSamplesForDeceleration",
    "removedSamplesForAcceleration",
    "audioLevel",
    "totalAudioEnergy",
)


def speech_pcm(audio):
    """48 kHz mono PCM16 for the speaker, from a native or boundary-clip payload."""
    if not isinstance(audio, dict) or not isinstance(audio.get("data"), str):
        return b""
    pcm = base64.b64decode(audio["data"])
    rate, channels = audio.get("sampleRate"), audio.get("numChannels")
    if rate == 48000 and channels == 1:
        return pcm[: len(pcm) // 2 * 2]
    if channels not in (1, 2) or not isinstance(rate, int) or not 8000 <= rate <= 96000:
        return b""
    from av import AudioFrame, AudioResampler

    width = 2 * channels
    frame = AudioFrame(
        format="s16", layout="mono" if channels == 1 else "stereo", samples=len(pcm) // width
    )
    frame.planes[0].update(pcm[: len(pcm) // width * width])
    frame.sample_rate = rate
    resampler = AudioResampler(format="s16", layout="mono", rate=48000)
    out = [*resampler.resample(frame), *resampler.resample(None)]
    return b"".join(bytes(f.planes[0])[: f.samples * 2] for f in out)


@lru_cache(maxsize=64)
def boundary_speech(kind, voice=None):
    with wave.open(str(VOICE_CLIPS / (voice or "default") / f"{kind}.wav")) as source:
        audio = {
            "data": base64.b64encode(source.readframes(source.getnframes())).decode("ascii"),
            "sampleRate": source.getframerate(),
            "numChannels": source.getnchannels(),
        }
    return {"text": BOUNDARY_TEXT[kind], "voice": voice, "audio": audio}


# After an idle/time-limit/next-guest end, a guest still standing at the kiosk is treated as
# a new customer: no pause, only the usual enter_seconds (user decision 2026-11-05). A
# positive value would hold the same track back for that long after a session ends.
BLOCK_SECONDS = 0.0
# While the kiosk waits for a code from the C920, the phone held to the lens hides the guest's
# face and body: an absence ends the session only after this long (owner 2026-11-28, spec
# docs/superpowers/specs/2026-11-28-kiosk-presence-qr-hold-design.md).
SCAN_LEAVE_SECONDS = 10.0


class PresencePolicy:
    def __init__(
        self,
        *,
        threshold=0.6,
        enter_seconds=2.0,
        leave_seconds=3.0,
        freshness=1.5,
        block_seconds=BLOCK_SECONDS,
        stay_threshold=1.0,
    ):
        self.threshold, self.enter_seconds = threshold, enter_seconds
        # The guest's own face may be this far once the session is open (the QR step-back).
        self.stay_threshold = stay_threshold
        self.leave_seconds, self.freshness = leave_seconds, freshness
        self.block_seconds = block_seconds
        self.blocked_since = None
        self.active = False
        self.track_id = None
        self.candidate = None
        self.since = None
        self.absent_since = None
        self.last_received = None
        self.last_seq = -1
        self.blocked_track = None
        self.other_tracks = set()  # tracks seen alongside the guest: never a re-bind for them
        self.reasons = {}
        self.last = None
        self.scanning = False  # the kiosk waits for a code from the camera (set_scanning)
        self.scan_leave_seconds = SCAN_LEAVE_SECONDS
        self._kept_logged = False
        self._scan_restarted = False  # one restart per absence: a blinking scan cannot hold forever

    def _why(self, reason, **values):
        """Numbers only: why the last camera event did or did not open a session."""
        self.reasons[reason] = self.reasons.get(reason, 0) + 1
        self.last = {"reason": reason, **values}

    def diagnostics(self):
        return {
            "last": self.last,
            "reasons": dict(self.reasons),
            "active": self.active,
            "track_id": self.track_id,
            "blocked_track": self.blocked_track,
            "threshold_m": self.threshold,
            "stay_m": self.stay_threshold,
            "enter_seconds": self.enter_seconds,
            "scanning": self.scanning,
        }

    def set_scanning(self, on, now):
        """The kiosk waits for a code from the camera, or no longer does. A guest still hidden
        when the scan stops gets the usual leave time from that moment."""
        on = bool(on)
        if on == self.scanning:
            return
        self.scanning = on
        if not on and self.active and self.absent_since is not None and not self._scan_restarted:
            self.absent_since = now
            self._scan_restarted = True

    def observe(self, event, now, wall, *, authorized=False):
        result = self._observe(event, now, wall, authorized=authorized)
        if result == "enter":
            self._why("enter", track=self.track_id)
        return result

    def _observe(self, event, now, wall, *, authorized=False):
        seq, captured = event.get("frame_seq"), event.get("captured_at")
        if (
            type(seq) is not int
            or seq <= self.last_seq
            or type(captured) not in (int, float)
            or not math.isfinite(captured)
            or not -0.5 <= wall - captured <= self.freshness
        ):
            age = wall - captured if type(captured) in (int, float) else None
            self._why("stale", age_s=round(age, 2) if age is not None else None)
            return self.tick(now)
        if self.last_received is not None and now - self.last_received > self.freshness:
            self.since = None
        self.last_received, self.last_seq = now, seq
        track = event.get("track_id")
        distance = event.get("nearest_m", 0)
        near = (
            event.get("event") == "person_near"
            and type(distance) in (float, int)
            and math.isfinite(distance)
            and 0 < distance < self.threshold
            and type(track) is int
        )
        self._why(
            "near" if near else "far",
            event=str(event.get("event"))[:24],
            distance_m=round(distance, 2) if type(distance) in (int, float) else None,
            track=track if type(track) is int else None,
            age_s=round(wall - captured, 2),
        )
        if self.active:
            tracks = event.get("tracks") or []
            owner = next((p for p in tracks if p.get("track_id") == self.track_id), None)
            if owner is not None:
                for p in tracks:
                    tid = p.get("track_id")
                    if type(tid) is int and tid != self.track_id:
                        self.other_tracks.add(tid)
            value = (owner.get("distance_m") or owner.get("body_m") or 0) if owner else 0
            present = bool(owner and self._near(value, self.stay_threshold))
            if not tracks:
                present = track == self.track_id and self._near(distance, self.stay_threshold)
            if owner is None and not present:
                present = self._reacquire(tracks, event.get("body_m"))
            if present:
                self.absent_since = None
            elif self.absent_since is None:
                self.absent_since = now
            return self.tick(now)
        if not near:
            self.candidate = self.since = None
            self.blocked_track = None
            if authorized:
                if self.absent_since is None:
                    self.absent_since = now
                if now - self.absent_since >= self.leave_seconds:
                    return "leave"
            return None
        self.absent_since = None
        if track == self.blocked_track and not authorized:
            if self.blocked_since is None:
                self.blocked_since = now
            wait = self.block_seconds - (now - self.blocked_since)
            if wait > 1e-6:
                self._why("blocked_same_guest", track=track, wait_s=round(wait, 1))
                return None
            self.blocked_track = self.blocked_since = None  # still here: welcome them again
        if authorized:
            self.blocked_track = None
        if track != self.candidate or self.since is None:
            self.candidate, self.since = track, now
        if authorized or now - self.since + 1e-6 >= self.enter_seconds:
            self.active, self.track_id = True, track
            self.absent_since = None
            self.other_tracks = {
                tid
                for p in (event.get("tracks") or [])
                if type(tid := p.get("track_id")) is int and tid != track
            }
            return "enter"
        return None

    def _near(self, value, limit=None):
        limit = self.threshold if limit is None else limit
        return type(value) in (int, float) and math.isfinite(value) and 0 < value < limit

    def _reacquire(self, tracks, body_m):
        """The guest's face is gone. Visual gives a face hidden for over a second a new track id
        (live 2026-11-16: every turn, lean, bow or head tilt did), so exactly one near face is the
        guest again; with none, or several (user decision 2026-11-16), a near body keeps them.
        With no face in view at all the body can only be the guest's, so it keeps them up to the
        stay distance (live 2026-12-14 10:28: a guest stepping back with the face hidden read
        0.77-0.96 m and lost the session at the start distance); a body beside another face may
        be that person's, so it keeps them only within the start distance.
        A track already seen alongside the guest (or older than the guest's track id) is a
        companion, never a re-acquired track for the guest (live 2026-12-08: 75->73, 104->103)."""
        faces = [p for p in tracks if self._near(p.get("distance_m"))]
        if len(faces) == 1:
            candidate = faces[0].get("track_id")
            if candidate in self.other_tracks or (
                type(candidate) is int
                and type(self.track_id) is int
                and candidate < self.track_id
            ):
                return False
            previous, self.track_id = self.track_id, candidate
            self._why("rebind", track=self.track_id, was=previous)
            logging.getLogger(__name__).warning(
                "Kiosk guest found again as track %s (was %s) at %s",
                self.track_id,
                previous,
                time.strftime("%H:%M:%S"),
            )
            return True
        return self._near(body_m, None if tracks else self.stay_threshold)

    def tick(self, now):
        if self.last_received is not None and now - self.last_received > self.freshness:
            self.since = None
            if self.active and self.absent_since is None:
                self.absent_since = self.last_received + self.freshness
        if self.absent_since is None:
            self._kept_logged = self._scan_restarted = False
        limit = (
            max(self.scan_leave_seconds, self.leave_seconds)
            if self.scanning
            else self.leave_seconds
        )
        if self.active and self.absent_since is not None and now - self.absent_since >= limit:
            self.active = False
            self.candidate = self.since = self.absent_since = None
            self.track_id = None
            self.other_tracks.clear()
            return "leave"
        if (
            self.scanning
            and self.active
            and self.absent_since is not None
            and now - self.absent_since >= self.leave_seconds
            and not self._kept_logged
        ):
            self._kept_logged = True  # once per absence: the hold kept a guest
            logging.getLogger(__name__).warning(
                "Kiosk guest kept during a QR scan (absent %.1f s) at %s",
                now - self.absent_since,
                time.strftime("%H:%M:%S"),
            )
        return None

    def reset(self, *, block=False):
        if block:
            self.blocked_track, self.blocked_since = self.track_id, None
        self.active = False
        self.track_id = self.candidate = self.since = self.absent_since = None
        self.other_tracks.clear()


def _tool(name, description, properties=None, required=()):
    return {
        "type": "function",
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties or {},
            "required": list(required),
            "additionalProperties": False,
        },
    }


TEXT = {"type": "string"}
SCREEN_TOOLS = {
    "kiosk_cart",
    "kiosk_checkout",
    "kiosk_payment",
    "kiosk_progress",
    "kiosk_tables",
    "kiosk_fulfillment",
    "kiosk_customer",
    "kiosk_points",
    "kiosk_voucher",
    "kiosk_scan",
}
# Trend's words for points already taken off ("đã dùng 2.747 điểm"), not for an offer or the
# sign-in ("tích điểm"). Other wording only means one more points_applied stop.
POINTS_SAID = re.compile(
    r"(?:đã|được) (?:dùng|trừ|đổi|áp dụng)[^?]{0,80}? điểm|dùng [^?.]{0,60}? điểm, còn"
    r"|dùng \d[\d.]* điểm, còn|used [^?]{0,60}? points",
    re.IGNORECASE,
)
PAYMENT_METHODS = ("vietqr", "xu")
# After a failed voucher lookup the merchant is not asked again for this long: each state waits
# for it under the host lock, 4 s per call while it hangs (final review 2026-11-27).
VOUCHER_RETRY_SECONDS = 15.0
# The C920 reads a member ID QR only while the Tích điểm dialog is open; it stays open until the
# guest closes it (owner 2026-11-30; was 60 s). Longer texts are no Trend-app code.
QR_TEXT_LIMIT = 512
QR_PREVIEW_LIMIT = 200_000  # characters of one base64 scan preview
# Every code the host sends in a qr_hint event: frontend/src/qrHints.ts has the words for each
# (tests/test_kiosk_qr.py keeps the two the same).
QR_HINT_CODES = frozenset(
    {
        "xu_token_refused",
        "xu_failed",
        "xu_checking",
        "xu_not_payable",
        "xu_not_owner",
        "member_qr_while_xu",
        "xu_qr_while_member",
        "member_not_found",
        "member_lookup_unavailable",
    }
)


# Voice tools whose result can report a paid order to Codex.
PAYMENT_TOOLS = ("kiosk_payment", "kiosk_checkout")
PAID_NOTICE_WAIT = 20.0  # seconds a paid notice waits for such a tool call to finish
# A spoken session warning waits this long at most for Trend to finish the current reply.
WARNING_WAIT = 12.0
WARNING_POLL = 0.1
# A promise with no Codex turn behind it is taken over after this long (2026-11-06); Codex may
# start up to PROMISE_ALLOWANCE before the guest's transcript arrives.
PROMISE_WAIT = 3.0
PROMISE_ALLOWANCE = 3.0
# A guest turn the native voice leaves open (2026-11-12: a ~0.3 s burst, 3 of 4 probe trials; the
# V3 session has no turn-detection setting and no commit event) is handed to Codex after this
# long without guest speech, new words or Trend speech. Turns that closed by themselves did so
# within 1.3-3.2 s in the probe.
OPEN_TURN_WAIT = 4.0
# Face-ID (2026-11-25): Visual's answer and the match must come this soon after session open;
# later means no name for this guest, never a slower start.
FACE_WAIT = 0.3
FACE_EXPIRY_EVERY = 86400.0
OPEN_TURN_POLL = 0.25


def screen_order(menu, ids):
    """`ids` in menu order, so an added drink does not reshuffle what was already shown."""
    wanted = set(ids)
    return [item["id"] for item in menu if item["id"] in wanted]


LINES = {
    "type": "array",
    "minItems": 1,
    "maxItems": 20,
    "items": {
        "type": "object",
        "properties": {
            "item_id": TEXT,
            "quantity": {"type": "integer", "minimum": 1, "maximum": 100},
            "options": {"type": "object", "additionalProperties": {"type": "string"}},
            "note": {"type": "string", "maxLength": 300},
        },
        "required": ["item_id", "quantity"],
        "additionalProperties": False,
    },
}
PRICE = {"type": "integer", "minimum": 0, "maximum": 10000000}
MENU_FILTERS = (
    "category",
    "categories",
    "min_price_vnd",
    "max_price_vnd",
    "sort",
    "ingredient",
    "without_ingredient",
)
# What Codex can use of a menu item; source URLs, merchant ids and evidence are for the screen
# and staff. Codex's instructions already hold the whole menu snapshot, so a vague search does not
# send it again (2026-11-12 16:03: 26k chars, the context doubled for the rest of the session and
# the next turn took 14.2 s).
MENU_ITEM_FIELDS = ("id", "name", "category", "price_vnd", "options", "availability", "stale")
# The merchant's best-seller and new marks, sent only where set (2026-11-14: dropping them made
# Codex answer "món bán chạy" and "món mới" with "chưa có thông tin"). best_seller: this week's
# POS top 5 (kiosk_menu sort=best_sellers, 2026-11-26).
MENU_ITEM_MARKS = ("is_top_sell", "is_new", "best_seller")


def menu_for_codex(result):
    slim = {key: value for key, value in result.items() if key != "catalog"}
    slim["items"] = [
        {
            **{key: item[key] for key in MENU_ITEM_FIELDS if key in item},
            **{key: True for key in MENU_ITEM_MARKS if item.get(key)},
        }
        for item in result.get("items", [])
    ]
    return slim


TOOLS = [
    _tool(
        "kiosk_tables",
        "Read LIVE merchant table status now, optionally for table_label. Use this for free-table/count/current-status questions. Only status=available means free. This read does not select, reserve or order. Report missing live data honestly.",
        {"table_label": TEXT},
    ),
    _tool(
        "kiosk_menu",
        "Read the whole current menu with no arguments. For preferences/recommendations, reason over the whole catalog and show your chosen real item_ids; query may label the customer's request. For a category or price question call it ONCE with category (or categories=[...] when the guest asks for several categories together, so the screen shows all of them at once) and/or min_price_vnd/max_price_vnd (integer VND: '40k'/'bốn mươi nghìn' = 40000) and sort=price_asc for cheapest or price_desc for most expensive: it returns and shows EVERY matching item. For 'which items have/do not have X' call it ONCE with ingredient=X or without_ingredient=X: it returns and shows every match; never call items in unlisted_item_ids free of X. Text queries are only a convenience for named drinks, never evidence that no suitable drink exists. sort=best_sellers returns only this week's best sellers (best_seller=true); if best_sellers_unavailable: use the items marked top_sell. Suggest at most 2 drinks per turn, from best_seller items or the member's usual_items; say 'bán chạy' only for items marked best_seller or top_sell. This tool displays choices; it does not order them.",
        {
            "query": TEXT,
            "queries": {"type": "array", "items": TEXT, "minItems": 1, "maxItems": 20},
            "item_ids": {"type": "array", "items": TEXT, "minItems": 1, "maxItems": 20},
            "category": {"type": "string", "maxLength": 100},
            "categories": {
                "type": "array",
                "items": {"type": "string", "maxLength": 100},
                "minItems": 1,
                "maxItems": 20,
            },
            "min_price_vnd": PRICE,
            "max_price_vnd": PRICE,
            "sort": {"enum": ["price_asc", "price_desc", "best_sellers"]},
            "ingredient": {"type": "string", "maxLength": 100},
            "without_ingredient": {"type": "string", "maxLength": 100},
        },
    ),
    _tool(
        "kiosk_cart",
        "Show/add/set/remove/clear cart. For multiple drinks use action=add, lines=[{item_id,quantity,options,note},...]; added lines add to what the cart holds. set/remove take the item_id of a drink already in the cart (line_key only when it has several lines) and set its quantity or drop it. Item notes are requests and may not be possible. Never concatenate names into one item_id. Exact catalog IDs/options only.",
        {
            "action": {"enum": ["view", "add", "set", "remove", "clear"]},
            "item_id": TEXT,
            "line_key": TEXT,
            "quantity": {"type": "integer", "minimum": 1, "maximum": 100},
            "options": {"type": "object", "additionalProperties": {"type": "string"}},
            "note": {"type": "string", "maxLength": 300},
            "lines": LINES,
        },
        ["action"],
    ),
    _tool(
        "kiosk_order_note",
        "Set an optional whole-order request note (up to 1000 characters). It is a request, not a promise that the merchant can accommodate it.",
        {"note": {"type": "string", "maxLength": 1000}},
        ["note"],
    ),
    _tool(
        "kiosk_fulfillment",
        "Set the customer's explicit fulfillment choice. At-table with no table_label automatically selects the first available live merchant table; retain an already selected table. Preserve a table the customer specifies. Selection does not reserve it.",
        {"fulfillment": {"enum": ["takeaway", "at_table"]}, "table_label": TEXT},
        ["fulfillment"],
    ),
    _tool(
        "kiosk_checkout",
        "Put the guest's drinks in the cart and, without hold, place the cart as the order and display its payment QR inline. Place an order only after the guest said yes to paying. Each line names a drink in full, lines=[{item_id,quantity,options,note},...]: a drink already waiting in the cart replaces that drink's line (give the new total quantity), a new drink is added, drinks not named stay. hold=true puts the lines in the cart on screen without ordering (held=true). Supply fulfillment here when known; without hold and with none chosen yet the kiosk places tại quán, the screen's default: never pick takeaway yourself. At-table auto-selects the first available live table if none is selected or specified. Repeating checkout without cart changes returns the same order. method: the way the guest chose; never choose it for them. A question how to pay ('thanh toán như thế nào') is not a yes: place nothing, hold the lines and answer 'Dạ, anh chị có thể quét mã VietQR bằng app ngân hàng, hoặc trả bằng Xu trong app Trend ạ. Anh chị chọn cách nào ạ?', then place with the chosen method. A plain yes with no method uses VietQR, the default. After the QR the only switch is xu -> vietqr. If a Xu QR could not be made, offer VietQR: for a placed order kiosk_payment(method='vietqr'); after xu_unavailable nothing was placed, so checkout again with method=vietqr. A Xu order may wait for the guest to show the app's Thanh toán bằng Xu QR to the camera (status awaiting_scan, qr_available true): say qr_reply; paid is only what kiosk_payment reports. xu_attempt_running: a Xu payment for this order is being checked; ask the guest to wait a moment, change nothing. If points_used is 0 or member_attached is false after the guest chose points, say the points could not be used this time; never claim points were used. Use `say` as guidance. Keep the discount, points, total and next question exact in meaning. points_applied, total_changed, voucher_dropped: nothing was placed; explain `say` and follow `next`. Never ask whether to use points. voucher_unverified: nothing was placed; say the shop cannot check the voucher now, so the guest pays without it (kiosk_voucher action=off) or tries later. Never read the phone number.",
        {
            "lines": LINES,
            "fulfillment": {"enum": ["takeaway", "at_table"]},
            "table_label": TEXT,
            "hold": {"type": "boolean"},
            "method": {"enum": list(PAYMENT_METHODS)},
        },
    ),
    _tool(
        "kiosk_payment",
        "Show the merchant-generated payment QR for this guest's submitted order and refresh its real status. Never invent QR or approve funds. method sets VietQR or Xu for the order placed next; on a placed order only xu -> vietqr is possible (set it only to the way the guest chose; when they ask how to pay, offer both as kiosk_checkout's method says). If a Xu QR could not be made, offer VietQR with kiosk_payment(method='vietqr'). A Xu order may wait for the guest to show the app's Thanh toán bằng Xu QR to the camera (status awaiting_scan, qr_available true): say qr_reply; paid is only what kiosk_payment reports. xu_attempt_running: a Xu payment for this order is being checked; ask the guest to wait a moment, change nothing.",
        {"method": {"enum": list(PAYMENT_METHODS)}},
    ),
    _tool(
        "kiosk_customer",
        "Find the Trend member whose phone number the guest just said (action=find) and attach them to this guest's next order, or drop that member (action=forget, also for 'Không phải tôi'). Call find before placing whenever the guest mentions points, an account, the app or a phone number; never ask every guest for a number. A member may instead show the Mã QR định danh from the Trend app: call kiosk_scan(action=open), which opens the Tôi là thành viên sign-in. Returns found, label, points and usual_items, or found=false. Never read the number back: say only the label and points. member_lookup_unavailable: say you cannot check it now and go on with the order. applies_from_next_order: say the member counts from the next order.",
        {
            "phone": {"type": "string", "maxLength": 20},
            "action": {"enum": ["find", "forget"]},
        },
        ["action"],
    ),
    _tool(
        "kiosk_scan",
        "Open (action=open) the Tích điểm sign-in when the guest says they are a member or wants to sign in or use points (thành viên, đăng nhập, tích điểm, dùng điểm, tài khoản app Trend); never unasked. Then say 'Dạ, bạn đưa Mã QR của tôi trong app Trend trước camera, hoặc đọc số điện thoại ạ.' (camera=false: only the phone). Close (action=close) when the guest says bỏ, thôi or không cần. already_member: say the label and points. applies_from_next_order: say the member counts from the next order.",
        {"action": {"enum": ["open", "close"]}},
        ["action"],
    ),
    _tool(
        "kiosk_points",
        "Spend the attached member's points on the order before it is placed (action=use with points=N, or all=true for the whole allowed amount), or not (action=cancel). All the member's points are used by default without asking; call this only when the guest themselves speaks of points: 'không dùng điểm' -> cancel, an amount -> use with points=N, 'dùng điểm' after a cancel -> use with all=true. Returns the cart state with pointsUsed. order_locked: the placed order's points are fixed. If the placed order's points_used is 0 or member_attached is false after the guest chose points, say the points could not be used this time; never claim points were used.",
        {
            "action": {"enum": ["use", "cancel"]},
            "points": {"type": "integer", "minimum": 1},
            "all": {"type": "boolean"},
        },
        ["action"],
    ),
    _tool(
        "kiosk_voucher",
        "Trend never reads or spells a code; when the guest mentions a voucher, code or discount call action=enter (it opens the voucher popup) and say 'Anh chị đưa mã QR voucher vào camera, hoặc chạm ô để gõ mã nhé', never ask the guest to say or read a code; some codes need the guest's phone first: on voucher_needs_member say 'Mã này cần tài khoản Trend, bạn đọc hoặc gõ số điện thoại giúp mình nhé.'; say the discount only from results ('Bạn được giảm <percent> % theo ưu đãi <title>, còn <payable> đồng'); the guest may say 'không dùng voucher' (off), 'dùng lại voucher' (on) or pick another (choose). When a result's error or voucher.error has a code, say it in one short sentence: voucher_no_longer_applies: the voucher no longer applies to this cart, and the new payableVnd; voucher_unavailable: the shop's voucher check is not available now, pay without it or try later; voucher_needs_cart: choose drinks first; voucher_not_listed: that voucher is not available for this cart; voucher_needs_member: as above; voucher_rejected or another code: say in your own short Vietnamese words that the code cannot be used for this order (the screen shows why), never read the shop's English reason aloud. After action=enter returns an error, never tell the guest to type or scan.",
        {
            "action": {"enum": ["enter", "off", "on", "choose"]},
            "title": {"type": "string", "maxLength": 100},
        },
        ["action"],
    ),
    _tool("kiosk_progress", "Show this guest's actual local request progress."),
    _tool(
        "kiosk_knowledge",
        "Retrieve sourced current Trend Coffee facts.",
        {"query": TEXT},
        ["query"],
    ),
    _tool(
        "kiosk_face_id",
        "Face-ID for this guest. action=propose_name with the name the guest just said puts it on the consent card (they confirm it by touch; never say it is saved). action=forget deletes the recognised guest's stored face, name and usual items at once.",
        {
            "action": {"enum": ["propose_name", "forget"]},
            "name": {"type": "string", "maxLength": 80},
        },
        ["action"],
    ),
    _tool(
        "kiosk_support",
        "Save customer's support message locally; not delivered to the merchant.",
        {"reason": TEXT},
        ["reason"],
    ),
]


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def public_order(order):
    """An order as Trend and the screen see it: the hidden voucher (2026-11-06), the member's
    merchant slug (2026-11-26) and a voucher's slug and payment methods (2026-11-27) stay out.
    What is to pay is the QR's amount: the hidden voucher may lower it after the quote."""
    member = order.get("member")
    if isinstance(member, dict) and "slug" in member:
        order = {**order, "member": {k: v for k, v in member.items() if k != "slug"}}
    voucher = order.get("voucher")
    if isinstance(voucher, dict):
        shown = {
            "title": voucher.get("title"),
            "percent": voucher.get("percent"),
            "discount_vnd": order.get("voucher_discount_vnd"),
        }
        order = {**order, "voucher": shown}
    payment = order.get("payment")
    amount = payment.get("amount_vnd") if isinstance(payment, dict) else None
    if "payable_vnd" in order and type(amount) is int:
        order = {**order, "payable_vnd": amount}
    merchant = order.get("merchant")
    hidden = ("voucher", "voucher_percent", "voucher_methods", "voucher_hidden")
    if not isinstance(merchant, dict) or not any(key in merchant for key in hidden):
        return order
    return {**order, "merchant": {k: v for k, v in merchant.items() if k not in hidden}}


def codex_result(result):
    """A tool result as Codex gets it: the receipt gift is for the screen's pop-up only, and
    Trend is not told of it (spec 2026-12-09). New dicts: the screen's orders keep the gift."""
    if not isinstance(result, dict):
        return result
    shown = {k: v for k, v in result.items() if k != "gift"}
    if isinstance(shown.get("orders"), list):
        shown["orders"] = [
            {k: v for k, v in o.items() if k != "gift"} if isinstance(o, dict) else o
            for o in shown["orders"]
        ]
    return shown


def _member_outcome(order):
    """Whether a member order really went under the member (a public order has no owner, so its
    points were dropped); nothing for an order without a member."""
    if not order.get("member"):
        return {}
    return {"member_attached": bool((order.get("merchant") or {}).get("member_attached"))}


class InteractionHost:
    def __init__(
        self,
        service,
        *,
        codex=None,
        visual_url=None,
        fusion=None,
        clock=time.monotonic,
        wall=time.time,
        speaker_factory=SpeakerPeer,
        camera_factory=CameraPeer,
        timing=None,
        local_mic=None,
    ):
        self.service = service
        # Staff-tuned session boundaries; a guest keeps the values their session began with.
        self.timing = timing or KioskTiming()
        self.session_timing = dict(self.timing.values)
        # In device-camera mode the browser sends its camera over WebRTC; JPEG packets
        # on the kiosk socket remain the fallback until that video arrives.
        self.camera_factory = camera_factory
        self.camera_peer = None
        # Trend's speech reaches the browser over WebRTC once it negotiates a speaker;
        # until then, or if that connection drops, PCM events use the kiosk socket.
        self.speaker_factory = speaker_factory
        self.speaker = None
        self.discard_logged = False  # one log per reply when its audio is not played
        self.promise_wait = PROMISE_WAIT
        self.open_turn_wait = OPEN_TURN_WAIT
        self.open_turn_poll = OPEN_TURN_POLL
        self.playback_lock = asyncio.Lock()
        self.playback_tasks = set()
        self.bot_voice_bytes = 0
        self._speaker_stop = None
        self.codex = codex or CodexVoice(Path(__file__).resolve().parent.parent, manage_home=True)
        self.visual_url = visual_url
        self.fusion = fusion
        self.fusion_owner = None  # the guest track the Fusion worker was last told about
        self.voice_active = False
        self.voice_ready = False
        self.voice_connection = None
        self.recovery_task = None
        self.last_microphone_at = None
        self.microphone_ready = asyncio.Event()
        self.require_microphone = False
        self.last_accepted_audio_at = None
        self.audio_gate = {"locked": False, "source": None, "reason": "not_started"}
        self.audio_metrics = {}
        self._audio_packet_times = {}
        self.playing = False
        self._playback_stopped_at = None
        self.closing = False
        self.last_audio_at = 0
        self.clock, self.wall = clock, wall
        self.policy = PresencePolicy(**self._presence_limits())
        self.invite = InvitePolicy()
        self.invite_wait_until = float("-inf")  # no invite before this clock time (see _invite)
        self.generation = 0
        self.thread_id = None
        self.session_wall = 0.0  # wall time the current guest session began
        # Seconds to let a delegated tool show its own result before speech is shown.
        self.show_delay = 4.0
        self.screen = None  # what the last display tool put on the guest's screen
        self._voice_failure_stage = None
        self.token = ""
        self.active = False
        self.cart = []
        self.fulfillment = ""
        self.table_label = ""
        self.order_note = ""
        # This guest's member (Service.find_member's result: its slug never reaches the screen or
        # Codex), the points to spend and the payment method of the next order (2026-11-26).
        self.member = None
        self.points_used = 0
        self.payment_method = "vietqr"
        # A member's points are used by default and said before the order, never asked about
        # (owner, 2026-12-03). _points_offered: Trend said them (_trend_said), a points_applied
        # stop asked her to, or the guest chose on the screen; until then a spoken yes is held
        # once. _points_by_guest: the guest chose (kiosk_points, the cart's switch), so the
        # default no longer applies. _points_turn: the Codex turn of the last stop, which cannot
        # place: live 15:45 Codex got the stop and placed in one turn, Trend silent.
        self._points_offered = False
        self._points_by_guest = False
        self._points_turn = None
        self._reset_say()
        # This guest's vouchers (2026-11-27, see _reset_vouchers); voucher_entry is the kiosk's:
        # whether its staff sign-in lets a code be typed now, as the last voucher refresh found.
        self._reset_vouchers()
        self.voucher_entry = False
        # Kiosk camera QR (2026-11-27, see _qr_wait): this guest's QR waits (_reset_qr), whether
        # Visual was last told to scan on this link, and, for the process, whether the merchant
        # refused SELF Xu for the kiosk's staff account (then every Xu order shows the shop's QR).
        self._reset_qr()
        self.qr_scan_sent = False
        self._preview_task = None  # sends the newest scan preview to the page, while one waits
        self.xu_self_disabled = False
        # What Visual's events last said of the C920 on this link (None until they say).
        self.local_camera_available = None
        # Whether the lock holder is the screen (command), and how deep _tool calls are nested:
        # only the outermost Codex result tells Trend a total (_told_payable).
        self._touching, self._tool_depth = False, 0
        self.quote = None
        self.revision = 0
        self.send = None
        self.controller = None
        self.camera_source = "local"
        self.local_mic = local_mic
        self.mic_source = "browser"
        self._last_mic_level_emit = 0.0
        self.voice = None
        self.session_voice = None
        self.greeted = False
        self.vision = None
        # Face-ID (2026-11-25): None when off; the session's match and its first embedding.
        self.face_profiles = None
        self.face_guest = None
        self.face_open_embedding = None
        self.face_task = None
        self.face_started = 0.0
        self.face_offered = False
        self.face_last_order = None
        self.face_expired_at = None
        self._face_requests = {}
        self.vision_task = self.tick_task = self.start_task = None
        self.manual = False
        self.started = self.activity_at = 0
        # The guest's own activity (speech, touch, cart); Trend's speech is not counted, so
        # Trend's own question does not reset the guest's quiet stretch.
        self.guest_activity_at = 0
        self.idle_nudge = None  # guest_activity_at when Trend last asked a quiet guest
        self.warned = False
        self.calls = OrderedDict()
        self.submitted = {}
        self.cleanup_tasks = set()
        self.lock = asyncio.Lock()
        # A merchant-verified payment can be found by the screen's QR poll, the invoice worker
        # or a voice tool; the guest hears about each paid order once (see _order_paid).
        self.loop = None
        self.paid_seen = set()  # orders this guest was told about, by a notice or a tool
        self.paid_reported = set()  # orders a voice tool result already reported as paid
        self.payment_reads = 0  # voice kiosk_payment/kiosk_checkout calls in progress
        self.payment_reads_idle = asyncio.Event()
        self.payment_reads_idle.set()
        listeners = getattr(service, "paid_listeners", None)
        if listeners is not None:
            listeners.append(self._order_paid)

    async def voice_options(self):
        try:
            return [
                voice
                for voice in await self.codex.list_voices()
                if all((VOICE_CLIPS / voice / f"{kind}.wav").is_file() for kind in REQUIRED_CLIPS)
            ]
        except Exception as exc:
            raise KioskError("voice_options_unavailable", 503) from exc

    async def validate_voice(self, voice):
        if voice is not None and (
            not isinstance(voice, str) or voice not in await self.voice_options()
        ):
            raise KioskError("invalid_voice")

    async def set_voice(self, voice):
        await self.validate_voice(voice)
        self.voice = voice
        if not self.active:
            self.codex.voice = voice
        return {"voice": voice, "applies": "next_session" if self.active else "next_voice"}

    async def attach(
        self,
        token,
        send,
        *,
        camera_source="local",
        mic_source="browser",
        voice=None,
        require_microphone=False,
    ):
        self.service.memory(token)
        if camera_source not in ("local", "device"):
            raise KioskError("invalid_camera_source")
        if mic_source not in ("local", "browser"):
            raise KioskError("invalid_mic_source")
        await self.validate_voice(voice)
        if self.controller is not None:
            raise KioskError("kiosk_busy", 409)
        self.controller = secrets.token_urlsafe(24)
        self.loop = asyncio.get_running_loop()
        self.camera_source = camera_source
        self.mic_source = mic_source
        self._last_mic_level_emit = 0.0
        logging.getLogger(__name__).warning(
            "Kiosk controller attached at %s (camera %s, mic %s)",
            time.strftime("%H:%M:%S"),
            camera_source,
            mic_source,
        )
        self.require_microphone = require_microphone
        self.voice = self.codex.voice = voice
        self.send = send
        if self.mic_source == "local":
            if self.local_mic is not None:
                available = await self.local_mic.check()
                error = self.local_mic.error
                await self.local_mic.start(self._local_microphone_pcm, self._local_microphone_status)
            else:
                available, error = False, "local_mic_unconfigured"
            if available:
                await self.emit("status", status="waiting", message="Đang chờ khách trước kiosk.")
            else:
                await self.emit(
                    "status", status="unavailable", message=self._local_mic_error_message()
                )
            await self.emit("microphone", source="local", local_available=available, error=error)
        else:
            if self.local_mic is not None:
                await self.local_mic.stop()
            await self.emit("status", status="waiting", message="Đang chờ khách trước kiosk.")
        return self.controller

    def _local_mic_error_message(self):
        source = self.local_mic.source if self.local_mic is not None else "easyeffects_source"
        return f"Không tìm thấy nguồn micro {source} trên kiosk. Kiểm tra Easy Effects."

    async def _local_microphone_pcm(self, pcm):
        if self.controller is None or self.mic_source != "local" or not self.active:
            return
        with contextlib.suppress(KioskError):
            await self.microphone(self.generation, pcm)

    async def _local_microphone_status(self, available, error):
        if self.controller is None or self.mic_source != "local":
            return
        source = self.local_mic.source if self.local_mic is not None else "easyeffects_source"
        if not available:
            logging.getLogger(__name__).warning(
                "Local microphone %s unavailable: %s", source, error
            )
        with contextlib.suppress(Exception):
            await self.emit("microphone", source="local", local_available=available, error=error)
            if not available:
                await self.emit(
                    "status", status="unavailable", message=self._local_mic_error_message()
                )
            elif not self.active:
                await self.emit("status", status="waiting", message="Đang chờ khách trước kiosk.")

    async def warmup(self):
        # Warm only local audio/vision models; no idle Codex thread or voice call.
        if self.local_mic is not None:
            with contextlib.suppress(Exception):
                await self.local_mic.check()
        work = [self.fusion.start()] if self.fusion else []
        results = await asyncio.gather(*work, return_exceptions=True)
        return all(not isinstance(result, BaseException) for result in results)

    def start_background(self):
        if self.visual_url and self.vision_task is None:
            self.vision_task = asyncio.create_task(self._vision_loop())
        if self.tick_task is None:
            self.tick_task = asyncio.create_task(self._ticks())

    async def emit(self, kind, **data):
        if self.send is not None:
            await asyncio.wait_for(
                self.send({"type": kind, "generation": self.generation, **data}), 2
            )

    def _cart_ready(self):
        """Drinks and a way to serve them (a table when at the table): ready for Thanh toán."""
        return bool(self.cart and self.fulfillment) and (
            self.fulfillment != "at_table" or bool(self.table_label)
        )

    def snapshot(self):
        return {
            "cart": self.cart,
            "fulfillment": self.fulfillment,
            "tableLabel": self.table_label,
            "orderNote": self.order_note,
            "quote": self.quote,
            "revision": self.revision,
            "member": (
                {
                    "label": self.member["label"],
                    "points": self.member["points"],
                    "usualItems": self.member["usual_items"],
                    # The member's Xu wallet for the menu's greeting, only when it was read.
                    **({"xu": self.member["xu"]} if self.member.get("xu") is not None else {}),
                }
                if self.member
                else None
            ),
            "pointsUsed": self._shown_points(),
            "paymentMethod": self.payment_method,
            "voucher": self._voucher_view(),
            "payableVnd": self._payable(),
            "voucherEntry": self.voucher_entry,
            # The keypad's line "hoặc đưa mã QR định danh..." and the Xu choice line (no DB read).
            "memberScan": self._member_window(),
            # The Tích điểm dialog is open: Codex (kiosk_scan) or the guest's tap opened it.
            "memberDialog": self.member_dialog,
            "qrCamera": self._qr_camera(),
            # The Tích điểm dialog's QR tab: the C920 and the staff sign-in (no Xu signal).
            "memberQrReady": self._member_qr_ready(),
            # The "Quét mã QR voucher" dialog is open, and a scanned voucher is being checked.
            "voucherDialog": self.voucher_dialog,
            "voucherChecking": self.voucher_checking,
        }

    def _shown_points(self):
        """The points the waiting drinks can really spend: the service leaves at least
        MIN_PAID_VND to pay (final review 2026-11-26), after the voucher. With no drinks yet,
        the guest's choice."""
        if not self.cart:
            return self.points_used
        total = self._cart_total() - self._voucher_discount()
        return min(self.points_used, max(total - MIN_PAID_VND, 0))

    def _reset_vouchers(self):
        """No voucher of this guest's, for a new guest. The typed voucher is kept as the merchant validated it, never with its code; the choice is a
        slug; voucher_off is the guest's "không dùng voucher"."""
        self.voucher_code_record = None
        self.voucher_off = False
        self.voucher_choice = None
        self.voucher_options = []
        self.voucher_error = None
        self._voucher_key = None  # what the vouchers were last asked for
        self._voucher_refused = {}  # slug -> that key, for a voucher refused at placing
        self._voucher_refusal_told = set()  # refused slugs the screen has said are gone
        # The payableVnd of the last Codex result that carried one (None: nothing told for this
        # cart): a spoken yes never places more than this unsaid (owner, 2026-11-27).
        self._told_payable = None
        self._voucher_retry_at = float("-inf")  # no merchant lookup before this (clock)

    def _order_lines(self):
        return [
            {
                "item_id": line["item"]["id"],
                "quantity": line["quantity"],
                "options": line["options"],
                "note": line.get("note", ""),
            }
            for line in self.cart
        ]

    def _cart_total(self):
        return sum(line["item"]["price_vnd"] * line["quantity"] for line in self.cart)

    def _shown_voucher(self):
        """The voucher on the guest's cart (applied, or declined with voucher_off), or None."""
        options = self.voucher_options
        chosen = (option for option in options if option["slug"] == self.voucher_choice)
        return next(chosen, options[0] if options else None)

    def _applied_voucher(self):
        """The voucher the next order is placed with, or None."""
        if self.voucher_off or not self.cart:
            return None
        shown = self._shown_voucher()
        # Without a member, only a voucher that verifies no identity applies (owner B, 12-02).
        if shown is None or (self.member is None and shown.get("identity", True)):
            return None
        return shown

    def _voucher_discount(self):
        applied = self._applied_voucher()
        return (voucher_discount(self._cart_total(), applied["percent"]) or 0) if applied else 0

    def _payable(self):
        """What the waiting drinks cost after the voucher and the points, or None with no drinks.
        The hidden voucher may still lower it at placing (the QR's amount is shown then)."""
        if not self.cart:
            return None
        return self._cart_total() - self._voucher_discount() - self._shown_points()

    def _voucher_view(self):
        """The voucher block of the screen and Codex: never a slug or a code."""
        shown = self._shown_voucher() if self.cart else None
        if shown is None and not self.voucher_error:
            return None
        percent = shown["percent"] if shown else None
        return {
            "title": shown["title"] if shown else None,
            "percent": percent,
            "discountVnd": voucher_discount(self._cart_total(), percent) if shown else None,
            "off": self.voucher_off,
            "options": [
                {"title": o["title"], "percent": o["percent"]} for o in self.voucher_options
            ],
            "error": self.voucher_error,
        }

    def _reset_say(self):
        """What `say` has told this guest (next_say.py): the note question, the voucher and the
        points, each said once and again only when it changes."""
        self._note_asked, self._said_voucher, self._said_points = False, None, 0

    def _held_say(self, lines, base):
        """{"say": ...} for a held cart; nothing with a voucher error (Codex explains it) or an
        empty cart. `lines` are this call's, `base` the cart before them: a drink Codex names again
        is not said as added."""
        view = self._voucher_view() or {}
        if not self.cart or view.get("error"):
            return {}
        before = {line["item"]["id"]: line["quantity"] for line in base}
        names = {line["item"]["id"]: line["item"]["name"] for line in self.cart}
        new = [i for i in lines if i["item_id"] not in before]
        resized = [i for i in lines if before.get(i["item_id"], i["quantity"]) != i["quantity"]]
        verb = "thêm" if new else "đổi thành" if resized else "cập nhật"
        added = [(names[i["item_id"]], i["quantity"]) for i in new or resized or lines]
        title = None if view.get("off") else view.get("title")
        points = self._shown_points()
        noted = bool(self.order_note) or any(line.get("note") for line in self.cart)
        text = held_say(
            added,
            self.fulfillment,
            verb=verb,
            note_asked=self._note_asked or noted,
            voucher=view if title and title != self._said_voucher else None,
            points=points if points != self._said_points else 0,
            payable=self._payable(),
            member=self.member is not None,
        )
        self._note_asked = self._note_asked or "ghi chú" in text
        self._said_voucher, self._said_points = title, points
        return {"say": text}

    def _stop(self, error, method=None):
        """A checkout that placed nothing: the cart, the sentence and the next step."""
        points = self._shown_points()
        self._said_points = points
        say = stop_say(
            error,
            payable=self._payable(),
            points=points,
            method=method,
            member=self.member is not None,
        )
        return {"error": error, "say": say, "next": NEXT[error], **self.snapshot()}

    def _codex_turn(self):
        """The id of the Codex turn running on this guest's thread, or None."""
        running = getattr(self.codex, "running_turn", None)
        return running(self.thread_id) if running else None

    def _trend_said(self, text):
        """Trend finished a reply: one that says the points used counts as telling them."""
        if self._shown_points() and POINTS_SAID.search(text):
            self._points_offered = True

    def _voucher_reply(self):
        """The voucher part of a tool result, when there is one to say."""
        view = self._voucher_view()
        return {"voucher": view, "payableVnd": self._payable()} if view else {}

    def _voucher_key_now(self):
        """What a voucher depends on: the drinks and their quantities (never a note, an option
        or the line order), the member and the payment method."""
        drinks = tuple(sorted((line["item"]["id"], line["quantity"]) for line in self.cart))
        return drinks, (self.member or {}).get("slug"), self.payment_method

    async def _voucher_entry_now(self):
        """Whether a code can be typed now: the merchant's staff sign-in (it may sign in)."""
        merchant = getattr(self.service, "merchant", None)
        signed_in = getattr(merchant, "staff_signed_in", None)
        if signed_in is None or getattr(merchant, "staff", None) is None:
            return False
        try:
            return bool(await asyncio.to_thread(signed_in))
        except Exception:
            return False

    async def _refresh_vouchers(self, *, force=False):
        """The vouchers the waiting drinks can use, asked again after a cart, member or method
        change (never for a note or a table): the member's group vouchers and the typed one,
        checked again by its slug, largest first. The guest's choice stays while it is listed;
        a shown voucher that is gone says voucher_no_longer_applies. Never raises: the change
        that led here is already made. A failed lookup keeps what was shown and asks again at
        the next state: a short merchant outage is not "no longer applies"."""
        key = self._voucher_key_now()
        if key == self._voucher_key and not force:
            return
        self._voucher_key = key
        token, shown = self.token, self._shown_voucher()
        # A lookup failed a moment ago: no merchant call (the sign-in check included) until
        # VOUCHER_RETRY_SECONDS have passed, as each one may wait seconds under the host lock.
        paused = not force and self.clock() < self._voucher_retry_at
        entry = self.voucher_entry if paused else await self._voucher_entry_now()
        if token != self.token:
            return
        self.voucher_entry = entry
        typed = self.voucher_code_record
        # A guest with no member keeps only a voucher that verifies no identity (owner B,
        # 2026-12-02); no group vouchers without a member.
        guest_typed = typed is not None and typed.get("identity", True) is False
        if not getattr(self.service, "merchant", None) or (self.member is None and not guest_typed):
            self.voucher_code_record, self.voucher_options = None, []
            self.voucher_choice = self.voucher_error = None
            return
        if not self.cart:  # the merchant prices no empty cart; a typed voucher waits for drinks
            self.voucher_options, self.voucher_error = [], None
            return
        if paused:  # what was shown stays; the first state after the pause asks
            self._voucher_key = None
            refused = self._refused_now()
            self.voucher_options = [o for o in self.voucher_options if o["slug"] not in refused]
            return
        lines, member = self._order_lines(), self._voucher_member()
        groups, failed = [], False
        try:
            if member is not None:
                found = await asyncio.to_thread(
                    self.service.voucher_options,
                    lines,
                    member=member,
                    code=None,
                    payment_method=self.payment_method,
                )
                groups, failed = found["options"], bool(found.get("group_failed"))
            if typed is not None and not failed:
                typed = await asyncio.to_thread(
                    self.service.recheck_voucher,
                    typed,
                    lines,
                    member=member,
                    payment_method=self.payment_method,
                )
        except Exception as error:  # the sale goes on with what is known
            failed = True
            logging.getLogger(__name__).warning(
                "Kiosk voucher refresh failed: %s %s",
                type(error).__name__,
                getattr(error, "code", ""),
            )
        if token != self.token:
            return
        if failed:
            self._voucher_key = None  # the first state after the pause asks again
            self._voucher_retry_at = self.clock() + VOUCHER_RETRY_SECONDS
            refused = self._refused_now()
            self.voucher_options = [o for o in self.voucher_options if o["slug"] not in refused]
            return
        self._set_vouchers(typed, groups, shown)

    def _refused_now(self):
        """The vouchers the merchant refused at placing for this cart."""
        key = self._voucher_key_now()
        return {slug for slug, at in self._voucher_refused.items() if at == key}

    def _set_vouchers(self, typed, groups, shown):
        """List the typed and group vouchers, largest first, without one refused at placing for
        this cart; a `shown` voucher that is gone says so."""
        refused = self._refused_now()
        offered = [typed, *groups] if typed else groups
        if typed is not None and typed["slug"] in refused:
            typed = None
        unique = {}
        for option in offered:
            if option["slug"] not in refused:
                unique.setdefault(option["slug"], option)
        self.voucher_code_record = typed
        self.voucher_options = sorted(unique.values(), key=lambda option: -option["percent"])
        # A voucher refused at create comes back with the same cart: it is gone, said once.
        told = self._voucher_refusal_told
        again = next((o for o in offered if o["slug"] in refused - told), None)
        told |= {o["slug"] for o in offered if o["slug"] in refused}
        gone = shown if shown is not None and shown["slug"] not in unique else again
        self.voucher_error = "voucher_no_longer_applies" if gone else None

    def _voucher_unlocked(self):
        # The placed order's voucher is fixed; drinks in a new cart take one (owner 2026-12-01).
        if not self.cart and self._open_order() is not None:
            raise KioskError("order_locked", 409)

    def _voucher_member(self):
        """The member as the voucher checks take them, or None for a guest with no member."""
        return {k: self.member[k] for k in ("slug", "label")} if self.member else None

    async def _voucher_code(self, code):
        """A code the guest typed on the screen. It goes to the merchant's lookup only: never to
        Codex, a result, an event or the log."""
        self._voucher_unlocked()
        if not isinstance(code, str) or not code.strip() or len(code) > 100:
            raise KioskError("invalid_voucher_code")
        await self._apply_guest_voucher(code=code)
        return self.snapshot()

    async def _apply_guest_voucher(self, *, code=None, scanned=None):
        """Look up a typed `code` or a `scanned` voucher QR id (voucher_qr_id) for this cart and
        guest, and apply the voucher when the merchant accepts it. Returns the voucher error
        code it set, or None when the voucher applied. Without a member only a voucher that
        verifies no identity applies (owner B, 2026-12-02). The code and the id go only to the
        merchant's lookup. Runs under the caller's lock."""
        if not self.cart:
            await self._refresh_vouchers()  # what the last change left to ask, before the error
            error = "voucher_needs_cart"  # the merchant validates a voucher for a cart
        else:
            token, shown = self.token, self._shown_voucher()
            found = await asyncio.to_thread(
                self.service.voucher_options,
                self._order_lines(),
                member=self._voucher_member(),
                code=code,
                scanned=scanned,
                payment_method=self.payment_method,
            )
            if token != self.token:
                raise KioskError("stale_interaction", 409)
            typed = next((o for o in found["options"] if o["source"] == "typed"), None)
            if typed is not None:  # the guest asked for a voucher: the largest one applies
                self.voucher_code_record, self.voucher_choice = typed, None
                self.voucher_off = False
            self._voucher_key = self._voucher_key_now()
            groups = [o for o in found["options"] if o["source"] == "group"]
            if found.get("group_failed"):  # keep the group vouchers shown; the next state asks
                groups = [o for o in self.voucher_options if o["source"] == "group"]
                self._voucher_key = None
                self._voucher_retry_at = self.clock() + VOUCHER_RETRY_SECONDS
            # A new voucher replacing the shown one is no voucher_no_longer_applies (final
            # review I1): only one gone without the guest asking says so.
            self._set_vouchers(self.voucher_code_record, groups, None if typed else shown)
            error = found["code_error"] or self.voucher_error
        self.voucher_error = error
        self._changed()
        await self.state()
        return error

    async def _voucher_dropped(self, voucher):
        """The merchant refused the announced voucher at placing and nothing was placed: it is
        not offered again for this cart, and Trend says the new total (after a touch order, the
        next spoken yes says total_changed first)."""
        self._voucher_refused[voucher["slug"]] = self._voucher_key_now()
        self._changed()
        await self._refresh_vouchers(force=True)
        self.voucher_error = "voucher_no_longer_applies"
        await self.state()
        return self._stop("voucher_dropped")

    @contextlib.asynccontextmanager
    async def _touch_lock(self):
        """The host lock for the screen's own commands: their results never reach Codex."""
        async with self.lock:
            self._touching = True
            try:
                yield
            finally:
                self._touching = False

    def audio_packet(self, stage):
        now = self.clock()
        metric = self.audio_metrics.setdefault(stage, {"packets": 0, "max_gap_ms": 0})
        metric["packets"] += 1
        previous = self._audio_packet_times.get(stage)
        if previous is not None:
            metric["max_gap_ms"] = max(metric["max_gap_ms"], round((now - previous) * 1000, 1))
        self._audio_packet_times[stage] = now

    def _speaker_ready(self):
        return self.speaker is not None and self.speaker.connected

    async def _speaker_offer(self, sdp):
        if not isinstance(sdp, str) or not sdp or len(sdp) > 12000:
            raise KioskError("invalid_speaker_offer")
        await self._close_speaker()
        speaker = self.speaker_factory(self._speaker_playing)
        try:
            answer = await asyncio.wait_for(speaker.answer(sdp), 10)
        except Exception as error:
            with contextlib.suppress(Exception):
                await speaker.close()
            raise KioskError("invalid_speaker_offer") from error
        self.speaker = speaker
        return {"sdp": answer}

    async def _camera_offer(self, sdp):
        if (
            self.camera_source != "device"
            or not isinstance(sdp, str)
            or not sdp
            or len(sdp) > 12000
        ):
            raise KioskError("invalid_camera_offer")
        await self._close_camera()
        camera = self.camera_factory(lambda jpeg: self.camera_frame(jpeg))
        try:
            answer = await asyncio.wait_for(camera.answer(sdp), 10)
        except Exception as error:
            with contextlib.suppress(Exception):
                await camera.close()
            raise KioskError("invalid_camera_offer") from error
        self.camera_peer = camera
        self.audio_metrics["camera_transport"] = camera.metrics
        return {"sdp": answer}

    async def _watch_camera(self, now):
        """Drop a device camera connection whose video stopped; the browser reconnects it."""
        camera = self.camera_peer
        if camera is None or not camera.stalled(now):
            return
        browser = self.audio_metrics.get("browser_camera", {})
        logging.getLogger(__name__).warning(
            "Device camera stalled at %s after %s frames (browser sent %s); reconnecting it",
            time.strftime("%H:%M:%S"),
            camera.metrics.get("frames"),
            browser.get("framesSent", "?"),
        )
        self.audio_metrics["camera_stalls"] = self.audio_metrics.get("camera_stalls", 0) + 1
        await self._close_camera()
        with contextlib.suppress(Exception):
            await self.emit("camera_reset")

    async def _close_camera(self):
        camera, self.camera_peer = self.camera_peer, None
        if camera is not None:
            with contextlib.suppress(Exception):
                await camera.close()

    async def _close_speaker(self):
        speaker, self.speaker = self.speaker, None
        if self._speaker_stop is not None:
            self._speaker_stop.cancel()
            self._speaker_stop = None
        if speaker is not None:
            with contextlib.suppress(Exception):
                await speaker.close()

    def _speaker_playing(self, playing):
        """Called by the speaker clock when buffered speech starts or runs out."""
        if self._speaker_stop is not None:
            self._speaker_stop.cancel()
            self._speaker_stop = None
        if playing:
            self._schedule_playback(True)
        else:
            # The browser still plays its own short buffer and the room echo
            # decays after the last frame leaves; a short underrun is not a stop.
            self._speaker_stop = asyncio.get_running_loop().call_later(
                SPEAKER_STOP_DELAY, self._schedule_playback, False
            )

    def _stop_playback_now(self):
        """Drop playback state at once after a hard interrupt (skipping `SPEAKER_STOP_DELAY`,
        since the browser also mutes immediately)."""
        if self._speaker_stop is not None:
            self._speaker_stop.cancel()
            self._speaker_stop = None
        self._schedule_playback(False)

    def _schedule_playback(self, playing):
        task = asyncio.create_task(self._apply_playback(playing))
        self.playback_tasks.add(task)
        task.add_done_callback(self.playback_tasks.discard)

    async def _apply_playback(self, playing):
        async with self.playback_lock:
            if playing == self.playing:
                return
            self.playback_transition(playing)
            self.playing = playing
            if self.fusion and self.voice_active:
                with contextlib.suppress(Exception):
                    await self.fusion.playback(playing)
                self.activity_at = self.clock()
            with contextlib.suppress(Exception):
                await self.emit("speaking", playing=playing)

    def _announce(self, announcement):
        """Speak a boundary clip through the speaker; the event keeps only its text."""
        if self._wants_bot_voice():
            # The greeting is Trend's first speech: its voiceprint is ready before the guest's.
            task = asyncio.create_task(self._offer_bot_voice(speech_pcm(announcement["audio"])))
            self.playback_tasks.add(task)
            task.add_done_callback(self.playback_tasks.discard)
        if not self._speaker_ready():
            return announcement
        self.speaker.push(speech_pcm(announcement["audio"]))
        return {**announcement, "audio": None}

    def _wants_bot_voice(self):
        return (
            self.voice_active
            and self.bot_voice_bytes < BOT_VOICE_BYTES
            and hasattr(self.fusion, "bot_audio")
        )

    async def _offer_bot_voice(self, pcm):
        """Trend's audible 48 kHz speech to Fusion for its voiceprint, up to BOT_VOICE_BYTES."""
        room = BOT_VOICE_BYTES - self.bot_voice_bytes
        if not self._wants_bot_voice() or not pcm or not audible(pcm):
            return
        chunk = pcm[: room // 2 * 2]
        self.bot_voice_bytes += len(chunk)
        with contextlib.suppress(Exception):  # a voiceprint must never cost Trend's speech
            await self.fusion.bot_audio(chunk, 48000)

    async def _assistant_audio(self, audio, thread=None):
        if hasattr(self.codex, "set_output_continuous"):
            self.codex.set_output_continuous(thread or self.thread_id, self._speaker_ready())
        if self._speaker_ready():
            pcm = speech_pcm(audio)
            if pcm:
                ignored = self.speaker.metrics.get("ignored_suspended_ms", 0)
                self.speaker.push(pcm)
                if (
                    self.speaker.metrics.get("ignored_suspended_ms", 0) > ignored
                    and not self.discard_logged
                ):
                    # Evidence for replies lost without a logged cut (2026-11-05, "Dạ, kem
                    # tươi..."): the speaker was still stopped from an earlier guest turn.
                    self.discard_logged = True
                    logging.getLogger(__name__).warning(
                        "Trend's reply audio arrived at %s while the speaker was stopped; "
                        "it is not played",
                        time.strftime("%H:%M:%S"),
                    )
                    self._recent_fusion(discarded=True)
            self.audio_metrics["speaker_transport"] = self.speaker.metrics
        else:
            await self.emit("audio", audio=audio)
        if self._wants_bot_voice():  # after playback, so it never delays Trend's voice
            await self._offer_bot_voice(speech_pcm(audio))

    def _reply_cut(self, dropped_ms):
        """A guest turn began while Trend was speaking: the rest of the reply is not heard.

        Either the guest spoke over Trend or Trend's own voice came back through the
        microphone; fusion_recent around this time tells which. `dropped_ms` is the speech still
        queued (audible frames only, not native's silent ones) and is known only for the server
        speaker (Pet); the browser player (Avatar 3D) does not report it.
        """
        cuts = self.audio_metrics.setdefault(
            "reply_cuts", {"count": 0, "dropped_ms": 0, "unmeasured": 0}
        )
        cuts["count"] += 1
        if dropped_ms:
            cuts["dropped_ms"] += dropped_ms
        else:
            cuts["unmeasured"] = cuts.get("unmeasured", 0) + 1
        logging.getLogger(__name__).warning(
            "A guest turn cut Trend off at %s; %s of the reply dropped",
            time.strftime("%H:%M:%S"),
            f"{dropped_ms} ms" if dropped_ms else "an unmeasured part",
        )

    def _recent_fusion(self, **values):
        """Numbers and categories only: the last 200 Fusion decisions (not plain silence)."""
        recent = self.audio_metrics.setdefault("fusion_recent", [])
        recent.append({"t": round(self.clock(), 2), **values})
        del recent[:-200]

    def playback_transition(self, playing):
        """Numbers only: a restart within 500 ms of a stop is a browser buffer underrun."""
        metric = self.audio_metrics.setdefault(
            "browser_playback", {"starts": 0, "stops": 0, "restarts_within_500ms": 0}
        )
        now = self.clock()
        if playing and not self.playing:
            metric["starts"] += 1
            stopped = self._playback_stopped_at
            metric["restarts_within_500ms"] += stopped is not None and now - stopped < 0.5
        elif not playing and self.playing:
            metric["stops"] += 1
            self._playback_stopped_at = now

    def audio_level(self, pcm):
        """Numbers only: how loud the microphone is, never its audio."""
        samples = array("h", pcm)
        rms = round(math.sqrt(sum(value * value for value in samples) / len(samples)))
        metric = self.audio_metrics.setdefault(
            "microphone_level", {"last_rms": 0, "peak_rms": 0, "speech_packets": 0, "packets": 0}
        )
        metric["packets"] += 1
        metric["last_rms"] = rms
        metric["peak_rms"] = max(metric["peak_rms"], rms)
        metric["speech_packets"] += rms >= SPEECH_RMS
        return rms

    async def state(self):
        await self._refresh_vouchers()
        if self.voucher_dialog and self._voucher_scan_refusal() is not None:
            # The cart emptied, a Xu QR is awaited or the voucher check is down: no voucher scan.
            self.voucher_dialog = False
        await self.emit("state", **self.snapshot())
        await self._sync_qr_scan()

    async def begin(self, *, manual=False):
        async with self.lock:
            generation = await self._initialize_guest(manual)
        if generation is not None:
            self._start_recognition(generation)
            await self._connect_voice(generation)

    async def _initialize_guest(self, manual):
        if self.active:
            return
        self.generation += 1
        generation = self.generation
        self.active, self.manual = True, manual
        self.session_wall = self.wall()
        self.session_timing = dict(self.timing.values)
        self.screen = None
        self.session_voice = self.voice
        if self.speaker is not None:
            self.speaker.clear()
        self.greeted = False
        self.codex.voice = self.voice
        self.voice_ready = False
        self.last_microphone_at = None
        self.microphone_ready.clear()
        self.last_accepted_audio_at = None
        self.audio_gate = {"locked": False, "source": None, "reason": "not_started"}
        self.audio_metrics = {}
        self.bot_voice_bytes = 0  # this guest's voice may differ from the last one's
        if self.camera_peer is not None:  # the camera connection outlives a guest
            self.audio_metrics["camera_transport"] = self.camera_peer.metrics
        self._audio_packet_times = {}
        self.playing = False
        self._playback_stopped_at = None
        self.token = self.service.new_session()
        self.cart, self.fulfillment, self.table_label, self.quote = [], "", "", None
        self.order_note = ""
        self.member, self.points_used, self.payment_method = None, 0, "vietqr"
        self._points_offered = self._points_by_guest = False
        self._reset_say()
        self._reset_vouchers()
        self._reset_qr()
        self.revision = 0
        self.calls.clear()
        self.submitted.clear()
        self.paid_seen.clear()
        self.paid_reported.clear()
        self.started = self.activity_at = self.guest_activity_at = self.clock()
        self.warned = False
        self.idle_nudge = None
        self.face_guest = self.face_open_embedding = self.face_last_order = None
        self.face_offered = False
        if self.face_task is not None and not self.face_task.done():
            self.face_task.cancel()
        self.face_task = None
        await self.emit(
            "session",
            session_token=self.token,
            voice=self.session_voice,
            **self.snapshot(),
        )
        await self.emit(
            "status", status="connecting", message="Trend đang mở phiên trò chuyện mới…"
        )

        return generation

    async def _disconnect_voice(self):
        self.voice_connection = None
        self.voice_active = self.voice_ready = False
        thread, self.thread_id = self.thread_id, None
        if self.fusion:
            with contextlib.suppress(Exception):
                await self.fusion.end()
        if thread:
            await self._retire_voice(thread, self.session_wall)

    async def _drop_call(self):
        """End the realtime call but keep the guest's thread for the next call."""
        if not hasattr(self.codex, "end_call"):
            await self._disconnect_voice()
            return
        self.voice_connection = None
        self.voice_active = self.voice_ready = False
        if self.fusion:
            with contextlib.suppress(Exception):
                await self.fusion.end()
        if self.thread_id:
            with contextlib.suppress(Exception):
                await self.codex.end_call(self.thread_id)

    async def _connect_voice(self, generation):
        attempt = 0
        while self.active and generation == self.generation:
            if not self.active or generation != self.generation:
                return
            if self.thread_id and self.voice_connection is not None:
                await self._drop_call()  # a call that dropped mid-session
            if not self.active or generation != self.generation:
                return
            if attempt or self.voice_connection is None:
                await self.emit("status", status="connecting", message="Đang kết nối giọng nói…")
            self._voice_failure_stage = None
            if await self._open_voice(generation):
                return
            if self._voice_failure_stage in ("codex_thread", "codex_voice"):
                await self._disconnect_voice()  # this thread could not carry a call: replace it
            else:
                await self._drop_call()  # camera, microphone or A-V: keep the conversation
            if not self.active or generation != self.generation:
                return
            # Presence/idle limits own the retry lifetime. Never strand the
            # current guest after two failed calls and require a page reload.
            await asyncio.sleep(min(0.15 * 2**attempt, 2))
            attempt = min(attempt + 1, 5)

    async def _open_voice(self, generation):
        connection = object()
        self.voice_connection = connection
        transcript_buffers = {}
        # The guest's latest request and the kiosk tools behind it (see claim_guard.py).
        guard = ClaimGuard()
        reply_stopped = [False]
        # Whether Trend's reply has words not yet finished, and whether the speaker may play the
        # next reply from its first words (only when a guest turn cut no reply: see below).
        reply_open = [False]
        early_resume = [False]
        barge_interrupted_at = [0.0]
        paid_verified = [False]  # set only by a tool result that says paid
        paid_flagged = set()
        card_flagged = set()  # replies already stopped for naming the wrong pickup card
        codex_turn_at = [None]  # when Codex last took up work on this thread
        history = deque(maxlen=6)  # (role, text) of recent finished turns, for a recovery turn
        recovered = set()  # guest requests the kiosk already ran itself
        answered_mid_turn = [False]  # a Codex turn ran when the guest's last turn finished

        def cli_voice():
            """Client speech ownership with a backup for missed café requests."""
            return getattr(self.codex, "client_handoffs", False) is True

        recovery_timer = None

        def client_input(turn_id, words, *, complete):
            nonlocal recovery_timer
            thread = self.thread_id
            key = str(turn_id) if turn_id else None
            if not self.codex.guest_input(thread, key):
                return  # A late final must not cancel a newer request's timer.
            if recovery_timer:
                recovery_timer.cancel()
            recover = getattr(self.codex, "recover_guest", None)
            if not recover or not key:
                return

            async def wait_for_delegation():
                nonlocal recovery_timer
                wait = min(1.5, self.open_turn_wait) if complete else self.open_turn_wait
                await asyncio.sleep(wait)
                while (
                    self.active
                    and generation == self.generation
                    and self.voice_connection is connection
                ):
                    if (
                        self.playing
                        or codex_running()
                        or (
                            self.last_accepted_audio_at
                            and self.clock() - self.last_accepted_audio_at < wait
                        )
                    ):
                        await asyncio.sleep(self.open_turn_poll)
                        continue
                    # A new transcript may cancel a timer, never an in-flight turn/start.
                    recovery_timer = None
                    try:
                        if await recover(thread, key, words, complete=complete):
                            self.audio_metrics["voice_recoveries"] = (
                                self.audio_metrics.get("voice_recoveries", 0) + 1
                            )
                    except Exception:
                        logging.getLogger(__name__).exception("Kiosk missed voice request failed")
                    return

            recovery_timer = asyncio.create_task(wait_for_delegation())
            self.cleanup_tasks.add(recovery_timer)
            recovery_timer.add_done_callback(self.cleanup_tasks.discard)

        # The QR sentence the kiosk had the voice say: when, and which reply carried it.

        async def stop_unbacked_result(note, *, payment=False):
            reply_stopped[0] = True
            if self.speaker is not None:
                self.speaker.interrupt()
            self.audio_metrics["unbacked_claims"] = self.audio_metrics.get("unbacked_claims", 0) + 1
            self._recent_fusion(claim="unbacked")  # when, never what
            logging.getLogger(__name__).warning(
                "Trend stated a result with no kiosk tool behind it at %s; reply stopped",
                time.strftime("%H:%M:%S"),
            )
            # The browser stops this reply as it does for a guest interruption.
            await self.emit("voice_turn", role="user", hold=True)
            thread = self.thread_id
            request = guard.request_text
            key = (guard.request_at, payment)

            async def recover():
                # The voice never delegated: run the guest's request here, then tell the
                # voice so it neither repeats nor invents the result. If Codex refuses the
                # turn, fall back to asking the voice to delegate. The note stays for the
                # unverified "paid" claim (2026-11-23): without it the voice said "đã thanh
                # toán" again in 8/8 synthetic runs (output/note-removal-eval-2026-11-23).
                told = note
                if request and key not in recovered and hasattr(self.codex, "start_turn"):
                    recovered.add(key)
                    try:
                        await self.codex.start_turn(
                            thread, recovery_turn(request, list(history), payment=payment)
                        )
                        told = takeover_note(request)
                    except Exception:
                        logging.getLogger(__name__).exception("Kiosk recovery turn failed")
                if hasattr(self.codex, "append_text"):
                    await self.codex.append_text(thread, "developer", told)

            if thread:
                # Not awaited here: this event arrives from Codex's own reader loop.
                task = asyncio.create_task(recover())
                self.cleanup_tasks.add(task)
                task.add_done_callback(self.cleanup_tasks.discard)

        async def stop_wrong_card(card):
            """Trend named a pickup card that is not the order's own: stop and correct it."""
            reply_stopped[0] = True
            if self.speaker is not None:
                self.speaker.interrupt()
            self.audio_metrics["wrong_card_claims"] = (
                self.audio_metrics.get("wrong_card_claims", 0) + 1
            )
            logging.getLogger(__name__).warning(
                "Trend named the wrong pickup card at %s (order card %s); reply stopped",
                time.strftime("%H:%M:%S"),
                card,
            )
            await self.emit("voice_turn", role="user", hold=True)
            thread = self.thread_id
            if not thread or not hasattr(self.codex, "start_turn"):
                return

            async def correct():
                # A Codex turn, whose answer the voice says: documented app-server methods only.
                try:
                    await self.codex.start_turn(thread, wrong_card_turn(card))
                except Exception:
                    logging.getLogger(__name__).exception("Kiosk wrong-card turn failed")

            # Not awaited here: this event arrives from Codex's own reader loop.
            task = asyncio.create_task(correct())
            self.cleanup_tasks.add(task)
            task.add_done_callback(self.cleanup_tasks.discard)

        def delegated(request_at):
            turn = codex_turn_at[0]
            return guard.backed() or (turn is not None and turn >= request_at - PROMISE_ALLOWANCE)

        def codex_running():
            """A Codex turn runs on the thread, by Codex's own turn/started and turn/completed."""
            running = getattr(self.codex, "running_turn", None)
            return bool(running and self.thread_id and running(self.thread_id))

        def answer_delegated(said_at):
            """A short answer has its own Codex turn or tool; the request's tool does not count."""
            turn, tool = codex_turn_at[0], guard.tool_at
            return (turn is not None and turn >= said_at - PROMISE_ALLOWANCE) or (
                tool is not None and tool >= said_at - TOOL_ALLOWANCE
            )

        async def take_over_promise():
            """Trend promised to act; if Codex took up nothing, run the guest's words here.

            A short answer ("Có") after the request is handed over by itself (user, 2026-11-24),
            unless a Codex turn ran when it was said or runs now: Codex's turn/start then joins
            that turn (output/inject-steer-probe-2026-11-23), so it already has the words."""
            await asyncio.sleep(self.promise_wait)
            request, request_at = guard.request_text, guard.request_at
            said_at = guard.said_at
            if said_at is not None and said_at != request_at:
                if answered_mid_turn[0] or codex_running() or answer_delegated(said_at):
                    return
                request, request_at = guard.said_text, said_at
            elif request_at is not None and delegated(request_at):
                return
            if (
                not self.active
                or generation != self.generation
                or not request
                or request_at is None
                or (request_at, False) in recovered
                or not hasattr(self.codex, "start_turn")
            ):
                return
            recovered.add((request_at, False))
            thread = self.thread_id
            self.audio_metrics["undelegated_promises"] = (
                self.audio_metrics.get("undelegated_promises", 0) + 1
            )
            logging.getLogger(__name__).warning(
                "Trend promised at %s but handed nothing to Codex; the kiosk runs the request",
                time.strftime("%H:%M:%S"),
            )
            try:
                await self.codex.start_turn(thread, recovery_turn(request, list(history)))
            except Exception:
                logging.getLogger(__name__).exception("Kiosk promise takeover failed")

        # The guest turn now open, if any. Words are found by role, not by turn id: NativePeer
        # numbers a turn by role once a delta has arrived, so the id in userTurn/started can
        # differ from the transcript's, and a delta can come just before the start event.
        open_turn = {"serial": 0, "open": False, "at": 0.0}
        heard_key = [None]  # transcript_buffers key of the newest guest delta

        async def watch_open_turn(serial):
            """The native voice never closed this guest turn: hand the words heard so far to Codex."""
            while True:
                if not (
                    open_turn["open"]
                    and open_turn["serial"] == serial
                    and self.active
                    and generation == self.generation
                ):
                    return
                if self.playing:
                    open_turn["at"] = self.clock()  # Trend is speaking: not a stuck turn yet
                last = max(open_turn["at"], self.last_accepted_audio_at or 0.0)
                quiet = self.clock() - last
                if quiet >= self.open_turn_wait:
                    break
                await asyncio.sleep(min(self.open_turn_wait - quiet, self.open_turn_poll))
            open_turn["open"] = False  # one hand-over per turn
            if not hasattr(self.codex, "start_turn"):
                return
            words = transcript_buffers.get(heard_key[0], "").strip() if heard_key[0] else ""
            stamp = time.strftime("%H:%M:%S")
            if not words:
                logging.getLogger(__name__).warning(
                    "A guest turn stayed open at %s with no words heard; nothing handed to Codex",
                    stamp,
                )
                return
            logging.getLogger(__name__).warning(
                "A guest turn stayed open at %s, %.0f s after the last speech; the kiosk hands "
                "the %d words heard to Codex",
                stamp,
                quiet,
                len(words.split()),
            )
            self.audio_metrics["open_turn_handoffs"] = (
                self.audio_metrics.get("open_turn_handoffs", 0) + 1
            )
            thread = self.thread_id
            try:
                await self.codex.start_turn(thread, open_turn_turn(words, list(history)))
            except Exception:
                logging.getLogger(__name__).exception("Kiosk open guest turn handover failed")

        def show_spoken_items(text):
            """Drinks Trend names without a kiosk tool behind them still reach the screen."""
            ids = spoken_items(text, self.service.menu())
            if not ids:
                return

            async def later():
                await asyncio.sleep(self.show_delay)
                if (
                    not self.active
                    or generation != self.generation
                    or self.voice_connection is not connection
                ):
                    return
                show = ids
                if guard.backed(self.clock()):
                    # A tool answered. Only a menu view for this request that lacks the drinks
                    # Trend named needs help; cart, payment and other screens are left alone.
                    screen = self.screen
                    if (
                        not screen
                        or screen["kind"] != "menu"
                        or guard.request_at is None
                        or screen["at"] < guard.request_at - 2.5
                        or screen["ids"] is None  # the whole menu is already on screen
                        or set(ids) <= screen["ids"]
                    ):
                        return
                    show = list(dict.fromkeys([*screen["ids"], *ids]))
                    show = [i for i in screen_order(self.service.menu(), show)]
                await self.emit("view", view="menu", query="", item_ids=show)
                self.audio_metrics["shown_for_speech"] = (
                    self.audio_metrics.get("shown_for_speech", 0) + 1
                )

            task = asyncio.create_task(later())
            self.cleanup_tasks.add(task)
            task.add_done_callback(self.cleanup_tasks.discard)

        async def tool(params):
            async with self.lock:
                self._check(generation)
                if self.voice_connection is not connection:
                    raise KioskError("stale_interaction", 409)
                call = params.get("callId")
                if call and call in self.calls:
                    return self.calls[call]
                name, args = params.get("tool"), params.get("arguments") or {}
                spec = next((t for t in TOOLS if t["name"] == name), None)
                if not spec or not Draft202012Validator(spec["inputSchema"]).is_valid(args):
                    raise KioskError("invalid_tool_arguments")
                reads = name in PAYMENT_TOOLS
                if reads:
                    self.payment_reads += 1
                    self.payment_reads_idle.clear()
                try:
                    result = codex_result(await self._tool(name, args))
                    # A call that failed backs no result: 2026-11-13 every call failed with
                    # item_not_found, Codex never saw it and the voice said "đã thêm vào giỏ".
                    guard.tool(self.clock())
                finally:
                    if reads:
                        self.payment_reads -= 1
                        if not self.payment_reads:
                            self.payment_reads_idle.set()
                if says_paid(result):
                    paid_verified[0] = True
                    payment = result.get("payment")
                    payment = payment if isinstance(payment, dict) else {}
                    # Codex already has this result: no separate paid notice for these orders.
                    self.paid_reported.update(
                        i
                        for i in (result.get("order_id"), result.get("id"), payment.get("order_id"))
                        if i
                    )
                if name == "kiosk_menu":
                    shown = [i["id"] for i in result.get("items", [])]
                    self.screen = {"kind": "menu", "ids": set(shown) or None, "at": self.clock()}
                elif name in SCREEN_TOOLS:
                    self.screen = {"kind": name, "ids": None, "at": self.clock()}
                if call:
                    self.calls[call] = result
                    while len(self.calls) > 128:
                        self.calls.popitem(last=False)
                return result

        async def event(method, params):
            if (
                not self.active
                or generation != self.generation
                or self.voice_connection is not connection
            ):
                return
            if method == "turn/started":
                codex_turn_at[0] = self.clock()
                return
            if (
                method
                in ("thread/realtime/userTurn/started", "thread/realtime/assistantTurn/started")
                and self.greeted
            ):
                if "/userTurn/" in method:
                    dropped = None
                    # Pet plays through the server speaker; Avatar 3D plays in the browser,
                    # which reports playback, so `playing` covers both characters.
                    speaking = self.playing
                    if self.speaker is not None:
                        dropped = self.speaker.audible_ms()
                    already_cut = (
                        barge_interrupted_at[0] > 0.0
                        and (self.clock() - barge_interrupted_at[0]) <= BARGE_INTERRUPT_WINDOW
                    )
                    expired_barge = barge_interrupted_at[0] > 0.0 and not already_cut
                    barge_interrupted_at[0] = 0.0
                    # Hold Trend only when the guest cut it off: audible, queued or a reply still
                    # streaming (including an immediate gate barge-in interrupt). Into silence a
                    # hold lost whole short replies (2026-11-23 16:28).
                    cut_off = bool(reply_open[0] or speaking or dropped or already_cut)
                    if self.speaker is not None:
                        if cut_off:
                            self.speaker.interrupt()
                        else:
                            if expired_barge and getattr(self.speaker, "suspended", False):
                                self.speaker.resume()
                            self.speaker.flush()
                    early_resume[0] = not cut_off
                    self._recent_fusion(turn="user", dropped_ms=dropped)
                    if not already_cut and (dropped or speaking):
                        self._reply_cut(dropped)
                    open_turn["serial"] += 1
                    open_turn.update(open=True, at=self.clock())
                    if not cli_voice():
                        task = asyncio.create_task(watch_open_turn(open_turn["serial"]))
                        self.cleanup_tasks.add(task)
                        task.add_done_callback(self.cleanup_tasks.discard)
                else:
                    open_turn["open"] = False  # Trend answers: the guest turn is closed
                    reply_stopped[0] = False
                    barge_interrupted_at[0] = 0.0
                    self.discard_logged = False
                    if self.speaker is not None:
                        self.speaker.resume()
                    self._recent_fusion(turn="assistant")
                if "/userTurn/" in method:
                    if expired_barge and not cut_off:
                        await self.emit("voice_turn", role="assistant")
                    # The browser holds only when the server does (hold=False: drop its queue).
                    await self.emit("voice_turn", role="user", hold=cut_off)
                    if cut_off:
                        self._stop_playback_now()
                else:
                    await self.emit("voice_turn", role="assistant")
            elif method == "thread/realtime/transcript/delta" and self.greeted:
                role = params.get("role")
                turn_id = params.get("turnId")
                if role not in ("user", "assistant") or not turn_id:
                    return
                key = (role, str(turn_id))
                if role == "user":
                    heard_key[0] = key
                    open_turn["at"] = self.clock()  # words still arriving: not a stuck turn
                if key not in transcript_buffers:
                    self._recent_fusion(tr=role, final=False)  # when, never what
                    if (
                        role == "assistant"
                        and early_resume[0]
                        and getattr(self.speaker, "suspended", False)
                        and not reply_stopped[0]
                    ):
                        # A new reply's first words: play it now. Native announces the
                        # assistant turn only after the guest's transcript is done, 1.1 s after
                        # the reply began (live 2026-11-19 15:32), and its start was lost. Only
                        # when the guest turn cut no reply: the rest of a cut reply can come
                        # under a new turn id (15:35:28) and must stay stopped.
                        early_resume[0] = False
                        self.speaker.resume()
                        self._recent_fusion(resumed="first_words")
                    if role == "assistant":
                        reply_open[0] = True
                text = (transcript_buffers.get(key, "") + str(params.get("delta", "")))[:4000]
                transcript_buffers[key] = text
                if cli_voice():
                    if role == "user" and hasattr(self.codex, "guest_input"):
                        client_input(turn_id, text, complete=False)
                elif (
                    role == "assistant"
                    and not paid_verified[0]
                    and str(turn_id) not in paid_flagged
                    and PAID.search(text)
                ):
                    # A tool may have run, but none reported the order as paid.
                    paid_flagged.add(str(turn_id))
                    await stop_unbacked_result(UNVERIFIED_PAID_NOTE, payment=True)
                elif (
                    role == "assistant"
                    and str(turn_id) not in card_flagged
                    and wrong_card(text, self._order_card())
                ):
                    card_flagged.add(str(turn_id))
                    await stop_wrong_card(self._order_card())
                await self.emit(
                    "transcript",
                    role=role,
                    text=text[:4000],
                    turnId=str(turn_id),
                    partial=True,
                )
            elif method == "thread/realtime/transcript/done" and self.greeted:
                text = str(params.get("text", ""))[:4000]
                role = params.get("role")
                turn_id = params.get("turnId")
                if role in ("user", "assistant") and text.strip():
                    history.append((role, text.strip()[:240]))
                if role == "assistant":
                    reply_open[0] = False
                if role == "user":
                    if cli_voice() and text.strip() and hasattr(self.codex, "guest_input"):
                        client_input(turn_id, text, complete=True)
                    open_turn["open"] = False  # the voice closed the guest turn itself
                    self.activity_at = self.guest_activity_at = self.clock()
                    guard.guest(text, self.clock())
                    answered_mid_turn[0] = codex_running()
                if role == "assistant":
                    guard.done(text, self.clock())
                    self._trend_said(text)
                    if not cli_voice():
                        show_spoken_items(text)
                    if promises(text) and not cli_voice():
                        task = asyncio.create_task(take_over_promise())
                        self.cleanup_tasks.add(task)
                        task.add_done_callback(self.cleanup_tasks.discard)
                if role in ("user", "assistant"):
                    self._recent_fusion(tr=role, final=True)
                if turn_id:
                    transcript_buffers.pop((role, str(turn_id)), None)
                await self.emit(
                    "transcript",
                    role=role,
                    text=text,
                    **({"turnId": str(turn_id)} if turn_id else {}),
                    partial=False,
                )
            elif (
                method == "thread/realtime/outputAudio/delta" and self.voice_active and self.greeted
            ):
                self.audio_packet("native_output")
                if hasattr(self.codex, "output_diagnostics"):
                    self.audio_metrics["native_output_transport"] = self.codex.output_diagnostics(
                        params.get("threadId")
                    )
                if reply_stopped[0]:
                    return  # the rest of a reply that stated a result no tool produced
                await self._assistant_audio(params.get("audio", {}), params.get("threadId"))
            elif method in ("thread/realtime/error", "thread/realtime/closed"):
                was_ready = self.voice_ready
                self.voice_active = self.voice_ready = False
                if was_ready:
                    # Evidence for how often and why calls drop mid-session.
                    logging.getLogger(__name__).warning(
                        "Voice call dropped at %s (%s, reason %s); reconnecting on the same thread",
                        time.strftime("%H:%M:%S"),
                        method.rsplit("/", 1)[-1],
                        str(params.get("reason", ""))[:80] or "-",
                    )
                if was_ready and (self.recovery_task is None or self.recovery_task.done()):
                    self.recovery_task = asyncio.create_task(self._connect_voice(generation))

        stage = "microphone"
        try:
            await self._wait_for_microphone(generation)
            stage = "codex_thread"
            # One guest, one conversation: a reconnect reuses the guest's thread when the
            # app-server still holds it, so the voice keeps the context and the session list
            # keeps one row per guest.
            thread = None
            if self.thread_id and hasattr(self.codex, "resume_thread"):
                try:
                    thread = await self.codex.resume_thread(self.thread_id, tool, event)
                except Exception:
                    old, self.thread_id = self.thread_id, None
                    await self._retire_voice(old, self.session_wall)
            created = thread is None
            if created:
                thread = await self.codex.create_thread(
                    TOOLS, tool, event, self.service.menu(), self.service.menu_knowledge()
                )
            if not self.active or generation != self.generation:
                await self.codex.stop_voice(thread)
                return True
            self.thread_id = thread
            if created:
                self._name_thread_later(
                    thread, f"Kiosk {self._hhmm(self.session_wall)} — đang phục vụ"
                )
            if self.fusion is None:
                await self.emit(
                    "status",
                    status="unavailable",
                    message="Trợ lý giọng nói chưa được bật. Bạn vẫn có thể dùng màn hình.",
                )
                return True

            async def fused(event):
                if (
                    not self.active
                    or generation != self.generation
                    or self.voice_connection is not connection
                ):
                    return
                if event.get("type") == "pcm":
                    self.audio_packet("fusion_output")
                    self.audio_gate["reason"] = event.get("reason")
                    reasons = self.audio_metrics.setdefault("fusion_reasons", {})
                    reason = str(event.get("reason", "unknown"))
                    if reason != "silenced_no_voice" or event.get("accepted"):
                        backlog = {}
                        if event.get("accepted") and hasattr(self.codex, "input_diagnostics"):
                            queued = self.codex.input_diagnostics(thread).get("buffer_ms")
                            backlog = {"q": round(queued)} if queued is not None else {}
                        self._recent_fusion(
                            out=reason[:32], heard=bool(event.get("accepted")), **backlog
                        )
                    reasons[reason] = reasons.get(reason, 0) + 1
                    if not self.voice_active or not self.greeted:
                        return
                    if (
                        event.get("accepted")
                        and reason == "kept_barge_in"
                        and barge_interrupted_at[0] == 0.0
                    ):
                        speaking = self.playing
                        dropped = (
                            self.speaker.audible_ms() if self.speaker is not None else None
                        )
                        if reply_open[0] or speaking or dropped:
                            barge_interrupted_at[0] = self.clock()
                            early_resume[0] = False
                            if self.speaker is not None:
                                self.speaker.interrupt()
                            self._recent_fusion(barge_stop=True, dropped_ms=dropped)
                            if dropped or speaking:
                                self._reply_cut(dropped)
                            await self.emit("voice_turn", role="user", hold=True)
                            self._stop_playback_now()
                    pcm = base64.b64decode(event["data"], validate=True)
                    if len(pcm) in (1280, 2560):
                        await self.codex.append_audio(thread, pcm)
                        if hasattr(self.codex, "input_diagnostics"):
                            self.audio_metrics["native_input_transport"] = (
                                self.codex.input_diagnostics(thread)
                            )
                        self.audio_packet("native_input")
                        if event.get("accepted"):
                            self.last_accepted_audio_at = self.clock()
                            self.activity_at = self.guest_activity_at = self.clock()
                elif event.get("type") == "fusion":
                    verdict = str(event.get("verdict", "unknown"))
                    diagnostics = event.get("diagnostics")
                    diagnostics = diagnostics if isinstance(diagnostics, dict) else {}
                    probability = diagnostics.get("asd_probability")
                    mouth = diagnostics.get("mouth")
                    self._recent_fusion(
                        v=verdict[:16],
                        lock=bool(event.get("locked")),
                        p=round(probability, 2) if type(probability) is float else None,
                        mouth=round(mouth, 2) if type(mouth) is float else None,
                    )
                    counts = self.audio_metrics.setdefault("fusion_verdicts", {})
                    counts[verdict] = counts.get(verdict, 0) + 1
                    if isinstance(event.get("diagnostics"), dict):
                        self.audio_metrics["fusion_last_" + verdict.lower()] = event["diagnostics"]
                    self.audio_gate.update(
                        locked=event.get("locked", False), source=event.get("source")
                    )
                    now = self.clock()
                    if now - self.last_audio_at > 0.5:
                        self.last_audio_at = now
                        await self.emit(
                            "fusion", locked=event.get("locked", False), source=event.get("source")
                        )
                elif event.get("type") == "error":
                    was_ready = self.voice_ready
                    self.voice_active = False
                    self.voice_ready = False
                    await self.emit(
                        "status",
                        status="unavailable",
                        message="Trợ lý giọng nói bị gián đoạn. Bạn tiếp tục chọn món trên màn hình nhé.",
                    )
                    if was_ready and (self.recovery_task is None or self.recovery_task.done()):
                        self.recovery_task = asyncio.create_task(self._connect_voice(generation))

            stage = "av_fusion"
            self.fusion_owner = self.policy.track_id
            await self.fusion.begin(
                generation,
                secrets.token_hex(16),
                fused,
                self.fusion_owner,
                self.session_timing["presence_stay_m"],
            )
            self._check(generation)
            # Initialize Fusion and native voice before allowing guest audio through.
            self.voice_active = True
            await self.fusion.playback(self.playing)
            stage = "codex_voice"
            # The transport owns a 30 s handshake; do not cancel it at 20 s.
            await asyncio.wait_for(self.codex.start_filtered_voice(thread), 35)
            stage = "microphone"
            await self._wait_for_microphone(generation)
            stage = "av_check"
            if hasattr(self.fusion, "check_ready"):
                await self.fusion.check_ready()
            self._check(generation)
            if not self.voice_active:
                raise RuntimeError("native_voice_closed_during_start")
            self.voice_ready = True
            await self.emit(
                "status",
                status="listening",
                message="Bạn nói món muốn gọi nhé.",
            )
            self._check(generation)
            if not self.greeted:
                self.greeted = True
                await self.emit(
                    "announcement",
                    announcement=self._announce(boundary_speech("greeting", self.session_voice)),
                )
                await self._greet_known_guest(generation)
            return True
        except Exception:
            self._voice_failure_stage = stage
            if not self.active or generation != self.generation:
                return True
            logging.getLogger(__name__).exception("Voice connection failed at %s", stage)
            self.voice_active = self.voice_ready = False
            message = {
                "microphone": "Chưa nhận được âm thanh micro. Chạm màn hình và kiểm tra quyền micro.",
                "av_fusion": "Đang chờ camera thấy rõ khuôn mặt và kết nối A‑V…",
                "av_check": "Camera/A‑V bị gián đoạn. Trend đang kết nối lại…",
            }.get(stage, "Hội thoại chưa kết nối xong. Trend đang thử lại…")
            await self.emit("status", status="connecting", message=message)
            return False

    def _check(self, generation):
        if not self.active or generation != self.generation:
            raise KioskError("stale_interaction", 409)

    async def _wait_for_microphone(self, generation):
        if not self.require_microphone:
            return
        async with asyncio.timeout(30):
            while self.last_microphone_at is None or self.clock() - self.last_microphone_at > 1:
                self.microphone_ready.clear()
                if self.mic_source == "local":
                    wait_message = (
                        f"Đang chờ micro {self.local_mic.source} trên kiosk…"
                        if self.local_mic is not None and self.local_mic.available
                        else self._local_mic_error_message()
                    )
                else:
                    wait_message = (
                        "Đang chờ micro. Chạm màn hình để bật âm thanh nếu trình duyệt đang tạm dừng."
                    )
                await self.emit(
                    "status",
                    status="connecting",
                    message=wait_message,
                )
                self._check(generation)
                if (
                    self.last_microphone_at is not None
                    and self.clock() - self.last_microphone_at <= 1
                ):
                    continue
                await self.microphone_ready.wait()
                self._check(generation)

    async def microphone(self, generation, pcm):
        self._check(generation)
        rms = None
        if len(pcm) in (1280, 2560):
            self.audio_packet("microphone")
            rms = self.audio_level(pcm)
            self.last_microphone_at = self.clock()
            self.microphone_ready.set()
        if self.voice_active and self.fusion and len(pcm) in (1280, 2560):
            try:
                await self.fusion.audio(pcm)
            except Exception:
                was_ready = self.voice_ready
                self.voice_active = False
                self.voice_ready = False
                self.audio_gate["reason"] = "fusion_input_error"
                await self.emit(
                    "status",
                    status="unavailable",
                    message="Trợ lý giọng nói bị gián đoạn. Bạn tiếp tục bằng màn hình nhé.",
                )
                if was_ready and (self.recovery_task is None or self.recovery_task.done()):
                    self.recovery_task = asyncio.create_task(self._connect_voice(generation))
        if rms is not None and self.mic_source == "local" and self.send is not None:
            now = self.clock()
            if now - self._last_mic_level_emit >= 0.08:
                self._last_mic_level_emit = now
                with contextlib.suppress(Exception):
                    await self.emit("mic_level", rms=rms)

    def _changed(self):
        self.revision += 1
        self.quote = None
        self.activity_at = self.guest_activity_at = self.clock()

    def _item_id(self, value, menu):
        """The id a line names: an id, or a drink name that exactly one menu item has.

        2026-11-13 (output/instructions-ab-2026-11-13, run 3): Codex passed "Latte" as item_id
        and every call failed. Case, accents and a trailing dot are ignored; a name two items
        share is not guessed."""
        if not isinstance(value, str) or any(item["id"] == value for item in menu):
            return value
        wanted = normalize(value).strip().rstrip(".")
        found = [i["id"] for i in menu if normalize(i["name"]).strip().rstrip(".") == wanted]
        if len(found) > 1:
            raise KioskError("ambiguous_item_name")
        return found[0] if found else value

    async def _tool(self, name, args):
        """A kiosk tool for Codex or the screen. The outermost Codex result that carries the
        cart's payableVnd (at its top or one level down, as kiosk_payment's pending_cart) is the
        total Trend was told; a result without one keeps the last told total."""
        self._tool_depth += 1
        try:
            result = await self._run_tool(name, args)
        finally:
            self._tool_depth -= 1
        if not self._tool_depth and not self._touching and isinstance(result, dict):
            places = [result, *(v for v in result.values() if isinstance(v, dict))]
            told = next((p["payableVnd"] for p in places if type(p.get("payableVnd")) is int), None)
            if told is not None:
                self._told_payable = told
        return result

    async def _run_tool(self, name, args):
        self.activity_at = self.clock()
        if name == "kiosk_tables":
            return await asyncio.to_thread(self.service.tables, args.get("table_label"))
        if name == "kiosk_menu":
            query = str(args.get("query", ""))[:500]
            # Off the loop: sort=best_sellers asks the merchant (HTTP, up to 4 s plus sign-in).
            result = await asyncio.to_thread(
                self.service.menu_search,
                query,
                args.get("queries"),
                item_ids=args.get("item_ids"),
                **{key: args[key] for key in MENU_FILTERS if key in args},
            )
            # Best sellers (2026-11-26): Codex and the screen get only the marked items, never
            # the whole ranked catalog (a whole-menu result doubled the context, 2026-11-12).
            best = args.get("sort") == "best_sellers"
            unavailable = best and result.get("best_sellers_unavailable")
            ids = [
                i["id"] for i in result["items"] if not best or unavailable or i.get("best_seller")
            ]
            await self.emit(
                "view",
                view="menu",
                # An empty list means "show nothing" to the screen: when the search found no
                # dish, show the whole menu and do not filter it by the failed wording.
                query=(query or ", ".join(args.get("queries", []))) if ids else "",
                item_ids=ids or None,
            )
            if unavailable:
                return {"best_sellers_unavailable": True, "items": []}
            slim = menu_for_codex(result)
            if best:
                slim["items"] = [item for item in slim["items"] if item.get("best_seller")]
            return slim
        if name == "kiosk_cart":
            action = args.get("action")
            if "lines" in args:
                if action != "add" or any(
                    k in args for k in ("item_id", "line_key", "quantity", "options", "note")
                ):
                    raise KioskError("invalid_cart_action")
                candidate = [dict(line) for line in self.cart]
                items = self.service.menu()
                menu = {i["id"]: i for i in items}
                for line in args["lines"]:
                    item = menu.get(self._item_id(line["item_id"], items))
                    if item is None:
                        raise KioskError("item_not_found")
                    options = {
                        **{k: v[0] for k, v in item.get("options", {}).items() if v},
                        **line.get("options", {}),
                    }
                    note = line.get("note", "")
                    if not isinstance(note, str) or len(note) > 300:
                        raise KioskError("invalid_note")
                    identity_note = note.strip()
                    identity = item["id"] + json.dumps(
                        [sorted(options.items()), identity_note],
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                    existing = next(
                        (
                            i
                            for i in candidate
                            if i["item"]["id"] == item["id"]
                            and i["options"] == options
                            and i.get("note", "").strip() == identity_note
                        ),
                        None,
                    )
                    if existing:
                        existing["quantity"] += line["quantity"]
                    else:
                        candidate.append(
                            {
                                "key": identity + "#" + str(self.revision + len(candidate) + 1),
                                "item": item,
                                "quantity": line["quantity"],
                                "options": options,
                                "note": note,
                            }
                        )
                self.service.quote(
                    self.token,
                    [
                        {
                            "item_id": i["item"]["id"],
                            "quantity": i["quantity"],
                            "options": i["options"],
                            "note": i.get("note", ""),
                        }
                        for i in candidate
                    ],
                    "takeaway",
                )
                self.cart = candidate
                self._changed()
            elif action == "clear":
                self.cart = []
                self.order_note = ""
                self._changed()
            elif action in ("add", "set", "remove"):
                item_id, key = args.get("item_id"), args.get("line_key")
                selected_index = None
                if key is not None:
                    selected_index = next(
                        (i for i, line in enumerate(self.cart) if line["key"] == key), None
                    )
                    if selected_index is None:
                        raise KioskError("cart_line_not_found")
                    item_id = self.cart[selected_index]["item"]["id"]
                if not isinstance(item_id, str):
                    raise KioskError("invalid_cart_action")
                items = self.service.menu()
                item_id = self._item_id(item_id, items)
                item = next((item for item in items if item["id"] == item_id), None)
                if item is None:
                    raise KioskError("item_not_found")
                provided_options = args.get("options")
                if provided_options is not None and not isinstance(provided_options, dict):
                    raise KioskError("invalid_options")
                defaults = {k: v[0] for k, v in item.get("options", {}).items() if v}
                if selected_index is not None:
                    selected = self.cart[selected_index]
                    options = (
                        provided_options if provided_options is not None else selected["options"]
                    )
                    note = args.get("note", selected.get("note", ""))
                else:
                    options = {**defaults, **(provided_options or {})}
                    note = args.get("note", "")
                if not isinstance(note, str) or len(note) > 300:
                    raise KioskError("invalid_note")
                identity_note = note.strip()
                options = {**defaults, **options}
                identity = item_id + json.dumps(
                    [sorted(options.items()), identity_note],
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                if selected_index is None and action in ("set", "remove"):
                    candidates = [
                        i for i, line in enumerate(self.cart) if line["item"]["id"] == item_id
                    ]
                    if provided_options is not None:
                        candidates = [i for i in candidates if self.cart[i]["options"] == options]
                    if "note" in args:
                        candidates = [
                            i
                            for i in candidates
                            if self.cart[i].get("note", "").strip() == identity_note
                        ]
                    if len(candidates) > 1:
                        raise KioskError("ambiguous_cart_line")
                    if candidates:
                        selected_index = candidates[0]
                        selected = self.cart[selected_index]
                        options = {**defaults, **(provided_options or selected["options"])}
                        note = args.get("note", selected.get("note", ""))
                        identity_note = note.strip()
                        identity = item_id + json.dumps(
                            [sorted(options.items()), identity_note],
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                selected = self.cart[selected_index] if selected_index is not None else None
                if action == "remove":
                    if selected_index is None:
                        raise KioskError("cart_line_not_found")
                    self.cart = [line for i, line in enumerate(self.cart) if i != selected_index]
                else:
                    quantity = args.get("quantity", 1)
                    if type(quantity) is not int or not 1 <= quantity <= 100:
                        raise KioskError("invalid_quantity")
                    if action == "add" and selected_index is None:
                        selected_index = next(
                            (
                                i
                                for i, line in enumerate(self.cart)
                                if line["item"]["id"] == item_id
                                and line["options"] == options
                                and line.get("note", "").strip() == identity_note
                            ),
                            None,
                        )
                        selected = self.cart[selected_index] if selected_index is not None else None
                    total = quantity + (selected["quantity"] if action == "add" and selected else 0)
                    # Shared business validator checks availability, options and total quantity.
                    updated = {
                        "key": selected["key"]
                        if selected
                        else identity + "#" + str(self.revision + 1),
                        "item": item,
                        "quantity": total,
                        "options": options,
                        "note": note,
                    }
                    candidate = list(self.cart)
                    if selected_index is None:
                        candidate.append(updated)
                    else:
                        candidate[selected_index] = updated
                    if len(candidate) > 20 or sum(line["quantity"] for line in candidate) > 100:
                        raise KioskError("quantity_limit")
                    self.service.quote(
                        self.token,
                        [{"item_id": item_id, "quantity": total, "options": options, "note": note}],
                        "takeaway",
                    )
                    self.cart = candidate
                self._changed()
            elif action != "view":
                raise KioskError("invalid_cart_action")
            if action != "view" and not self.cart:
                self.order_note = ""
            await self.state()
            if action == "view" or (
                self._tool_depth == 1
                and not self._touching
                and action in ("add", "set")
                and "lines" not in args
                and bool(str(args.get("note") or "").strip())
            ):
                await self.emit("view", view="cart")
            return self.snapshot()
        if name == "kiosk_order_note":
            note = args.get("note")
            if not isinstance(note, str) or len(note) > 1000:
                raise KioskError("invalid_note")
            if note != self.order_note:
                self.order_note = note
                self._changed()
            await self.state()
            if self._tool_depth == 1 and not self._touching and note.strip():
                await self.emit("view", view="cart")
            return self.snapshot()
        if name == "kiosk_fulfillment":
            mode = args.get("fulfillment")
            table = str(args.get("table_label") or "").strip()[:50]
            if mode not in ("takeaway", "at_table"):
                raise KioskError("fulfillment_required")
            if mode == "at_table" and not table:
                if self.fulfillment == "at_table" and self.table_label:
                    table = self.table_label
                else:
                    try:
                        table = await asyncio.to_thread(self.service.resolve_table)
                    except ServiceError as error:
                        raise KioskError(error.code, error.status) from None
            table = table if mode == "at_table" else ""
            if (self.fulfillment, self.table_label) != (mode, table):
                self.fulfillment, self.table_label = mode, table
                self._changed()
            await self.state()
            if self._tool_depth == 1 and not self._touching and self.cart:
                await self.emit("view", view="payment" if self._cart_ready() else "cart")
            return self.snapshot()
        if name == "kiosk_checkout":
            # Each line names a drink in full: a drink already waiting in the cart is replaced by
            # it (quantity, options, note), other drinks stay, an empty cart just gets the lines.
            # Lines used to be added, and resends ordered drinks twice: a retry after an error
            # (2026-11-12 10:27; 26 of 27 retries 2026-11-06..12), the answer to a held order after
            # one cart change (2026-11-13, 5 of 6 runs) and a resend with the new total to change a
            # quantity (6 of 6 runs with the earlier prompt; output/instructions-ab-2026-11-13).
            # The cart list is replaced on every change, never mutated in place.
            method = args.get("method")
            if method is not None and method not in PAYMENT_METHODS:
                raise KioskError("invalid_payment_method")
            announced = self._applied_voucher()  # the voucher whose total the guest heard
            lines = args.get("lines") or []
            if lines:
                items = self.service.menu()
                lines = [
                    {**line, "item_id": self._item_id(line["item_id"], items)} for line in lines
                ]
            named = {line["item_id"] for line in lines}
            base = self.cart
            prev_fulfillment = (self.fulfillment, self.table_label)
            base_notes = {
                (line["item"]["id"], (line.get("note") or "").strip())
                for line in base
                if (line.get("note") or "").strip()
            }
            added = False
            # The method is the next order's while drinks are (or will be) waiting; with none, a
            # placed order may switch below. The screen hears of it before anything can fail.
            placed = None if lines or self.cart else self._open_order()
            if method is not None and placed is None and self._set_method(method):
                await self.state()
            try:
                if lines:
                    self.cart = [line for line in base if line["item"]["id"] not in named]
                    # Add and order in one call: one model round trip less per spoken order.
                    await self._tool("kiosk_cart", {"action": "add", "lines": lines})
                    added = True
                if args.get("fulfillment"):
                    await self._tool(
                        "kiosk_fulfillment",
                        {k: v for k, v in args.items() if k not in ("lines", "hold", "method")},
                    )
                if self.cart and not self.fulfillment and not args.get("hold"):
                    # A yes with the question unanswered is dine-in, the screen's lit choice
                    # (owner 2026-12-10). Only the shop's order system can pick the table.
                    if not self.service.merchant:
                        raise KioskError("fulfillment_required")
                    await self._tool("kiosk_fulfillment", {"fulfillment": "at_table"})
            except Exception:
                if lines and not added:
                    self.cart = base  # a line was rejected: the cart stays as it was
                raise
            if args.get("hold"):
                # Adding/updating drinks alone stays on the menu with the bottom dock; open the
                # sidebar only when fulfillment changes, a line note or payment method is given,
                # or holding an existing cart without drink changes (owner, 2026-12-07).
                fulfillment_changed = (self.fulfillment, self.table_label) != prev_fulfillment
                note_added = any(
                    (line.get("note") or "").strip()
                    and (line["item_id"], (line.get("note") or "").strip()) not in base_notes
                    for line in lines
                )
                if not lines or fulfillment_changed or method is not None or note_added:
                    view = "payment" if self._cart_ready() and not lines else "cart"
                    await self.emit("view", view=view)
                return {**self.snapshot(), "held": True, **self._held_say(lines, base)}
            if not self.cart and self.submitted:
                # The order as stored now: it may have been switched, paid or cancelled since.
                order = placed or self._latest_order() or next(reversed(self.submitted.values()))
                if placed and method not in (None, placed.get("payment_method", "vietqr")):
                    order = await self._switch_payment(placed, method)
                order = public_order(order)
                await self.emit("order", order=order)
                return {
                    **order,
                    **_member_outcome(order),
                    "payment": {
                        k: v for k, v in (order.get("payment") or {}).items() if k != "qr_image"
                    },
                    "qr_available": self._payment_ready(order.get("payment")),
                    **self._qr_reply(
                        order.get("payment"),
                        order.get("vibrating_card"),
                        order.get("payment_method"),
                    ),
                }
            if announced is not None and all(
                option["slug"] != announced["slug"] for option in self.voucher_options
            ):
                # This call's lines or method dropped the voucher: never a dearer order unsaid.
                return self._stop("voucher_dropped")
            turn = self._codex_turn()
            if (
                not self._touching
                and self.cart
                and self.member
                and (
                    (self._shown_points() and not self._points_offered)
                    or (turn is not None and turn == self._points_turn)
                )
            ):
                # The member's points are used by default and nothing has told it yet (a member
                # who signed in on the screen): nothing placed, once, so Trend can say the points
                # and the new total and the guest can still refuse (owner, 2026-12-03).
                self._points_offered, self._points_turn = True, turn
                await self.emit("view", view="payment")  # Trend asks the way to pay now
                return self._stop("points_applied", method)
            told, now = self._told_payable, self._payable()
            if not self._touching and told is not None and now is not None and now > told:
                # More than Trend last said (a touch, a member forgotten, a voucher off or gone,
                # Xu, points cancelled, or drinks this yes adds): this result says the new total,
                # and the next yes places it. The screen's pay button shows it already.
                await self.emit("view", view="payment")
                return self._stop("total_changed")
            if not self.fulfillment:
                raise KioskError("fulfillment_required")
            checkout_id = str(self.revision)
            voucher = self._applied_voucher()
            voucher_key = self._voucher_key_now()  # before the cart is emptied
            generation = self.generation
            failure = None
            await self.emit("checkout", pending=True)
            try:
                order = await asyncio.to_thread(
                    self.service.checkout,
                    self.token,
                    [
                        {
                            "item_id": line["item"]["id"],
                            "quantity": line["quantity"],
                            "options": line["options"],
                            "note": line.get("note", ""),
                        }
                        for line in self.cart
                    ],
                    self.fulfillment,
                    self.table_label or None,
                    checkout_id=checkout_id,
                    order_note=self.order_note,
                    member=(
                        {"slug": self.member["slug"], "label": self.member["label"]}
                        if self.member
                        else None
                    ),
                    # The service caps points at the order's total; the member's balance is here.
                    points_used=min(self.points_used, self.member["points"]) if self.member else 0,
                    payment_method=self.payment_method,
                    voucher=voucher,
                    # A member's Xu order on the C920 waits for the guest's own Xu QR (SELF Xu
                    # needs the order's owner, live 2026-11-27); else the shop's Xu QR.
                    xu_scan=self.payment_method == "xu"
                    and self.member is not None
                    and self._qr_camera(),
                )
                self.submitted[checkout_id] = order
                self.member_dialog = False  # a placed order: the member counts from the next one
                self.cart = []
                self.order_note = ""
                payment = order.get("payment") or {}
                settled = bool(
                    payment.get("qr_image") or payment.get("status") in ("paid", "awaiting_scan")
                )
                if self.member and settled:
                    # A QR (or the wait for the guest's own Xu QR) means the merchant holds the
                    # order with its points (a refusal stored 0): only then do they leave the
                    # balance shown for the next order.
                    spent = order.get("points_used") or 0
                    self.member = {**self.member, "points": max(self.member["points"] - spent, 0)}
                if payment.get("status") != "rejected":
                    # The next order starts on VietQR and the points still left; a rejected one
                    # keeps them for the retry. No points after the guest's own choice, or after
                    # an order without a QR: the merchant may hold them for it.
                    self.points_used, self.payment_method = 0, "vietqr"
                    if self.member and settled and not self._points_by_guest:
                        self.points_used = self.member["points"]
                        self._points_offered = False
                    # A declined voucher and a typed code stay for this guest's session (spec
                    # §1, §2); the next cart asks again and drops a code that is used up.
                    self.voucher_options, self._voucher_key, self._voucher_refused = [], None, {}
                    self._told_payable = None
                elif voucher is not None:
                    # The merchant refused the create, most likely for the guest's voucher: that
                    # cart is not offered it again (the told total holds a dearer spoken yes).
                    self._voucher_refused[voucher["slug"]] = voucher_key
                    self._voucher_refusal_told.discard(voucher["slug"])
                self._changed()
                await self.state()
                order = public_order(order)
                await self.emit("order", order=order)
            except Exception as error:
                failure = error.code if isinstance(error, ServiceError) else "checkout_failed"
                if failure != "voucher_dropped" or voucher is None:
                    raise
            finally:
                if generation == self.generation:
                    await self.emit("checkout", pending=False, error=failure)
            if failure == "voucher_dropped":  # nothing was placed: Trend says the new total
                return await self._voucher_dropped(voucher)
            result = {
                **order,
                **_member_outcome(order),
                "payment": {k: v for k, v in order.get("payment", {}).items() if k != "qr_image"},
                "qr_available": self._payment_ready(order.get("payment")),
                **self._qr_reply(
                    order.get("payment"), order.get("vibrating_card"), order.get("payment_method")
                ),
            }
            self.face_last_order = order.get("id")
            if self.face_guest is not None and self.face_profiles is not None and order.get("id"):
                # A recognised guest's orders feed their usual items (final review 2026-11-25).
                with contextlib.suppress(Exception):
                    await asyncio.to_thread(
                        self.face_profiles.link_order, self.face_guest["profile_id"], order["id"]
                    )
            if self._face_offer_due():
                self.face_offered = True
                result["face_id_offer"] = True
                await self.emit("face_id_offer")
            return result
        if name == "kiosk_face_id":
            if args.get("action") == "forget":
                return await self._face_forget_guest()
            try:
                guest_name = valid_name(args.get("name"))
            except ServiceError as error:
                raise KioskError(error.code) from None
            await self.emit("face_id_name", name=guest_name)
            return {"shown": True}
        if name == "kiosk_payment":
            method = args.get("method")
            if method is not None and method not in PAYMENT_METHODS:
                raise KioskError("invalid_payment_method")
            orders = self.service.progress(self.token)["orders"]
            # A cart waiting to be ordered takes the method; else the placed order may switch.
            placed = self._open_order() if orders and not self.cart else None
            if placed and method not in (None, placed.get("payment_method", "vietqr")):
                switched = await self._switch_payment(placed, method)
                await self.emit("order", order=public_order(switched))
                payment = {**switched["payment"], "vibrating_card": switched.get("vibrating_card")}
            else:
                if method is not None and placed is None:
                    self._set_method(method)  # chosen for the order placed next
                    await self.state()
                    if self.cart and orders:
                        # Live 2026-12-03 16:35: the older order's QR was read out instead.
                        await self.emit("view", view="payment")
                        return {
                            "next": "The method is set for the waiting cart, not for the older "
                            "order. If the guest asked to pay, call kiosk_checkout without hold "
                            "now; else ask whether to place it.",
                            **self.snapshot(),
                        }
                payment = (
                    await asyncio.to_thread(self.service.payment, self.token, orders[0]["id"])
                    if orders
                    else {"status": "order_required", "qr_image": None}
                )
            # Read after the payment call: a switch whose answer was lost may have landed since.
            stored = self._stored_order(orders[0]["id"]) if orders else None
            result = {
                "payment_connected": (
                    bool(payment.get("payment_connected"))
                    if orders
                    else bool(self.service.merchant)
                ),
                "payment": {k: v for k, v in payment.items() if k != "qr_image"},
                "qr_available": self._payment_ready(payment),
                **self._qr_reply(
                    payment, payment.get("vibrating_card"), (stored or {}).get("payment_method")
                ),
                "order_id": orders[0]["id"] if orders else None,
            }
            if not orders:
                result["pending_cart"] = self.snapshot()
            await self.emit("view", view="payment", payment=result)
            return result
        if name == "kiosk_scan":
            action = args.get("action")
            if action not in ("open", "close"):
                raise KioskError("invalid_action")
            if action == "close":
                await self._set_member_dialog(False)
                return {"opened": False, **self.snapshot()}
            if self.member is not None:
                # The label and points Trend is told to say (final review I3): a bare error code
                # would leave it to guess a member attached by a tap or a QR.
                return {"opened": False, "error": "already_member", **self.snapshot()}
            # A placed order waiting for payment keeps its owner: the member signs in for the
            # next order (owner 2026-12-01, live 13:58 refused twice with order_locked).
            placed = self._open_order()
            await self._set_member_dialog(True)
            # camera=false: the C920 or the staff sign-in is down, or the C920 waits for this
            # guest's own Xu QR; the phone keypad still works.
            camera = self._member_qr_ready() and not self._waits_for_xu(placed)
            return {
                "opened": True,
                "camera": camera,
                "say": MEMBER_CAMERA if camera else MEMBER_PHONE,
                **({"applies_from_next_order": True} if placed is not None else {}),
                **self.snapshot(),
            }
        if name == "kiosk_customer":
            if args.get("action", "find") == "forget":
                # Allowed on a placed order too: it clears only this session's choice.
                self._points_offered = self._points_by_guest = False
                if self.member is not None or self.points_used:
                    self.member, self.points_used = None, 0
                    self._changed()
                await self.state()
                return {"forgotten": True}
            if args.get("action", "find") != "find":
                raise KioskError("invalid_customer_action")
            # A placed order waiting for payment keeps its owner; the member counts from the
            # next order (owner 2026-12-01).
            placed = self._open_order()
            phone = args.get("phone")
            if not isinstance(phone, str) or not phone.strip() or len(phone) > 20:
                raise KioskError("invalid_phone")
            found = await asyncio.to_thread(self.service.find_member, phone)
            if not found.get("found"):
                if self.member is not None or self.points_used:
                    self.member, self.points_used = None, 0
                    self._points_offered = self._points_by_guest = False
                    self._changed()
                await self.state()
                return {"found": False}
            result = await self._attach_member(found)
            return {**result, "applies_from_next_order": True} if placed is not None else result
        if name == "kiosk_points":
            # Fixed once the order's QR exists; drinks in a new cart take them (owner 2026-12-01).
            if not self.cart and self._open_order() is not None:
                raise KioskError("order_locked", 409)
            action = args.get("action")
            if action == "cancel":
                points = 0
            elif action == "use":
                if self.member is None:
                    raise KioskError("points_need_member")
                # all=true, or no amount at all, is the whole allowed amount; a number given
                # with all=true still wins (never more than the guest named).
                every = args.get("all", False)
                wanted = args.get("points")
                if (
                    type(every) is not bool
                    or (wanted is not None and (type(wanted) is not int or wanted < 1))
                    or ("all" in args and not every and wanted is None)  # all=false: no amount
                ):
                    raise KioskError("invalid_points")
                balance = self.member["points"]
                points = balance if wanted is None else min(wanted, balance)
            else:
                raise KioskError("invalid_points_action")
            # The default no longer applies. Codex's own call is not the guest hearing it: points
            # it spends are still said before the order.
            self._points_by_guest = True
            self._points_offered = self._points_offered or self._touching or not points
            if points != self.points_used:
                self.points_used = points
                self._changed()
            await self.state()
            return self.snapshot()
        if name == "kiosk_voucher":
            self._voucher_unlocked()
            action = args.get("action")
            if action == "enter":
                # Codex never passes a code: the screen's keyboard takes it (spec 2026-11-27).
                self.voucher_entry = await self._voucher_entry_now()
                if not self.voucher_entry:
                    return {"error": "voucher_unavailable"}
                if not self.cart:
                    return {"error": "voucher_needs_cart"}
                # Saying "Mình muốn sử dụng voucher" opens the popup (owner 2026-12-03), when
                # the C920 can read; else the page only shows the code field.
                if self._member_qr_ready() and self._voucher_scan_refusal() is None:
                    self.member_dialog = False  # one QR popup at a time
                    await self._set_voucher_dialog(True)
                await self.emit("action", name="voucher_entry")
                return {"entry_open": True, "say": VOUCHER_POPUP}
            self.voucher_error = None  # the guest has answered what the screen said
            if action in ("off", "on"):
                if self.voucher_off != (action == "off"):
                    self.voucher_off = action == "off"
                    self._changed()
            elif action == "choose":
                title = args.get("title")
                wanted = normalize(title).strip() if isinstance(title, str) else None
                chosen = next(
                    (o for o in self.voucher_options if normalize(o["title"]).strip() == wanted),
                    None,
                )
                if chosen is None:
                    raise KioskError("voucher_not_listed")
                if (self.voucher_choice, self.voucher_off) != (chosen["slug"], False):
                    self.voucher_choice, self.voucher_off = chosen["slug"], False
                    self._changed()
            else:
                raise KioskError("invalid_voucher_action")
            await self.state()
            return self.snapshot()
        if name == "kiosk_progress":
            progress = self.service.progress(self.token)
            newest = (progress.get("orders") or [None])[0]
            # Hoàn tất holds a paid or local-queue order; an unpaid one is still on Thanh toán.
            done = newest is not None and (
                newest.get("payment_status") == "paid" or "merchant" not in newest
            )
            await self.emit("view", view="progress" if done else "payment")
            return {**progress, "orders": [public_order(o) for o in progress.get("orders", [])]}
        if name == "kiosk_knowledge":
            return {"results": self.service.search(str(args.get("query", ""))[:500])}
        if name == "kiosk_support":
            return self.service.handoff(self.token, str(args.get("reason", ""))[:1000])
        raise KioskError("tool_not_permitted", 403)

    async def _attach_member(self, found):
        """Attach Service.find_member's member (found by phone or by their Trend-app QR) to this
        guest's next order and return what Codex and the screen may see of them."""
        if self.member is None or self.member["slug"] != found["slug"]:
            self._points_offered = self._points_by_guest = False  # another member: told anew
        self.member = {key: found[key] for key in ("slug", "label", "points", "usual_items")}
        self.member["xu"] = found.get("xu")  # for the menu greeting; None when unread
        # All their points by default (owner, 2026-12-03); the same member keeps their own choice.
        self.points_used = (
            min(self.points_used, found["points"]) if self._points_by_guest else found["points"]
        )
        self.member_dialog = False  # the dialog's wait for a member QR is over
        self._member_misses = {}
        self._changed()
        await self.state()
        # Never the slug or the number: Codex and the screen see the label and points only.
        return {
            "found": True,
            "label": found["label"],
            "points": found["points"],
            "usual_items": found["usual_items"],
            "pointsUsed": self._shown_points(),
            **self._voucher_reply(),  # the member's group voucher, by its title
        }

    def _order_card(self):
        """The pickup card of this guest's latest order, or None."""
        order = next(reversed(self.submitted.values()), None) if self.submitted else None
        return (order or {}).get("vibrating_card")

    @staticmethod
    def _payment_ready(payment):
        """Whether the guest's payment is ready on screen (qr_available): a QR to scan, or the
        Xu panel waiting for their own Xu QR. Either way Trend says exactly the qr_reply."""
        payment = payment or {}
        return bool(payment.get("qr_image")) or payment.get("status") == "awaiting_scan"

    @staticmethod
    def _qr_reply(payment, card, method=None):
        """The exact sentence Trend says when this payment's QR is ready (names the card)."""
        if (payment or {}).get("status") == "awaiting_scan":
            # No QR on screen: the guest shows their own app's Xu QR to the camera.
            return {"qr_reply": xu_scan_sentence(card)}
        if not (payment or {}).get("qr_image"):
            return {}
        return {"qr_reply": xu_qr_sentence(card) if method == "xu" else qr_sentence(card)}

    def _set_method(self, method):
        """The payment method of the order this guest places next; True when it changed."""
        if method == self.payment_method:
            return False
        self.payment_method = method
        self._changed()
        return True

    def _stored_order(self, order_id):
        """This guest's order `order_id` as stored now, or None."""
        orders = self.service.progress(self.token)["orders"]
        return next((order for order in orders if order.get("id") == order_id), None)

    def _latest_order(self):
        """This guest's latest placed order as stored now (switched, paid or cancelled since its
        checkout), or None."""
        if not self.submitted:
            return None
        orders = self.service.progress(self.token)["orders"]
        return orders[0] if orders else None

    def _open_order(self):
        """This guest's placed order whose QR may still be paid, or None. Its member, points and
        payment method are fixed (2026-11-26); only Xu -> VietQR may still change."""
        order = self._latest_order()
        if (
            order is None
            or order.get("payment_status") == "paid"
            or order.get("id") in self.paid_seen
            # A rejected create left no merchant order: nothing is fixed. An unknown outcome
            # (uncertain, review_required) keeps the lock: the merchant may hold the order.
            or (order.get("payment") or {}).get("status")
            in ("paid", "cancelled", "expired", "rejected")
        ):
            return None
        return order

    async def _switch_payment(self, order, method):
        """Move this guest's placed order to `method` (only Xu -> VietQR: the service refuses
        anything else) and return the order as stored after the switch."""
        payment = await asyncio.to_thread(
            self.service.switch_payment, self.token, order["id"], method
        )
        stored = self._stored_order(order["id"]) or {
            **order,
            "payment_method": method,
            "payment": {k: v for k, v in payment.items() if k != "vibrating_card"},
        }
        for key, placed in self.submitted.items():
            if placed.get("id") == order["id"]:
                self.submitted[key] = stored
        self.payment_method = stored.get("payment_method", method)
        await self.state()
        return stored

    # Kiosk camera QR (docs/superpowers/specs/2026-11-27-kiosk-camera-qr-design.md): the C920
    # reads the guest's member ID QR while the Tích điểm keypad is open, and their Xu QR for a
    # member's Xu order that waits for it. The code never reaches a log, Codex, the page or an
    # event; a Xu QR is kept only as a sha256 hash.

    def _reset_qr(self):
        """No QR wait for a new guest. A Xu attempt still running finishes in the background:
        the service saves its result, and its generation keeps it off the next guest's screen."""
        self.member_dialog = False  # the Tích điểm dialog is open (owner, 2026-11-30)
        # Counts each opening: a miss found in one opening is never kept for the next.
        self.member_dialog_serial = 0
        self._member_lookup_retry_at = float("-inf")  # no member lookup before this (clock)
        # sha256 hex -> qr_hint of each code that found no member in this keypad window: Visual
        # sends a code held up every 3 s, and it is not looked up again. Empty in a new window.
        self._member_misses = {}
        self._xu_tried = {}  # order id -> {sha256 hex of each Xu QR sent for it: its qr_hint}
        self._xu_attempt = None  # the SELF payment of a scanned Xu QR, while it runs
        self._qr_lookup = None  # the member lookup of a scanned member ID QR, while it runs
        # The "Quét mã QR voucher" dialog (spec 2026-12-02): only while it is open is a QR the
        # C920 reads a voucher. Each opening counts; a refused QR is looked up once in it.
        self.voucher_dialog = False
        self.voucher_checking = False
        self.voucher_dialog_serial = 0
        # (sha256 hex of a QR text, _voucher_key_now()) -> the voucher error it got: a refusal
        # holds for that guest and cart only (final review I2).
        self._voucher_misses = {}
        self._voucher_scan_retry_at = float("-inf")  # no scanned lookup before this (clock)
        self._voucher_lookup = None  # the lookup of a scanned voucher QR, while it runs
        self._preview_latest = None  # the newest scan preview (base64 JPEG) not yet sent

    def _c920_ready(self):
        """The session's camera is the C920, its Visual link is up and Visual says it works."""
        return (
            self.camera_source == "local"
            and self.vision is not None
            and self.local_camera_available is True
        )

    def _qr_camera(self):
        """Whether a member's Xu order can wait for their own Xu QR: the C920 works, and the
        merchant has not refused SELF Xu for the kiosk."""
        return self._c920_ready() and not self.xu_self_disabled

    def _member_qr_ready(self):
        """Whether a member ID QR can be read and looked up now: the C920 works and the merchant
        staff is signed in (the lookup's sign-in). No network, and no Xu signal."""
        merchant = getattr(self.service, "merchant", None)
        return self._c920_ready() and getattr(merchant, "staff", None) is not None

    async def _set_member_dialog(self, value):
        """Open or close the Tích điểm dialog (Codex's kiosk_scan or the guest's tap). Opening
        an open dialog changes nothing; a new opening asks the merchant again for each code."""
        if value == self.member_dialog:
            return
        self.member_dialog = value
        if value:
            self.member_dialog_serial += 1
            self._member_misses = {}
            self.voucher_dialog = False  # one QR dialog at a time; the member one wins
        await self.state()

    def _member_window(self):
        """Whether the open Tích điểm dialog waits for a member ID QR now (no DB read)."""
        return self.member_dialog and self.member is None and self._member_qr_ready()

    def _waits_for_xu(self, order):
        """Whether this placed order waits for the guest's own Xu QR on the C920."""
        return (
            order is not None
            and not self.xu_self_disabled
            and order.get("payment_method") == "xu"
            and (order.get("payment") or {}).get("status") == "awaiting_scan"
            # The merchant said it cannot be paid in Xu: staff handle it (as _claim_scan).
            and (order.get("merchant") or {}).get("state") != "review_required"
        )

    def _qr_wait(self):
        """(purpose, order): what a code the C920 reads now would be. "xu" with this guest's Xu
        order that waits for their own Xu QR; else "member" while the keypad waits, also beside
        a placed order that waits for payment (the member counts from the next order, owner
        2026-12-01); else (None, None). Only in a session on the C920. The purpose gives a code
        its meaning, never the code's form."""
        if not self.active or not self._c920_ready():
            return None, None
        order = self._open_order()
        if self._waits_for_xu(order):
            return "xu", order
        if self._member_window():
            return "member", None
        if self.voucher_dialog and self.voucher_entry:
            return "voucher", None  # the "Quét mã QR voucher" dialog (spec 2026-12-02)
        return None, None

    def _voucher_scan_refusal(self):
        """Why the voucher scan dialog cannot be open now (a KioskError), or None."""
        if not self.cart:
            return KioskError("voucher_needs_cart", 409)
        if self._waits_for_xu(self._open_order()):
            # The C920 reads the guest's Xu QR then: a voucher QR would go to the Xu payment.
            return KioskError("voucher_scan_busy", 409)
        if not self.voucher_entry:
            return KioskError("voucher_unavailable", 503)
        return None

    async def _set_voucher_dialog(self, value):
        """Open or close the voucher scan dialog. A new opening forgets the QR codes refused in
        the last one and the error shown."""
        if value:
            refusal = self._voucher_scan_refusal()
            if refusal is not None:
                raise refusal
            if not self.voucher_dialog:
                self.voucher_dialog_serial += 1
                self._voucher_misses = {}
                self.voucher_error = None
        self.voucher_dialog = bool(value)
        await self.state()

    def _qr_purpose(self):
        return self._qr_wait()[0]

    def _xu_running(self):
        return self._xu_attempt is not None and not self._xu_attempt.done()

    async def _sync_qr_scan(self):
        """Visual scans for QR codes while the kiosk waits for one and only then (a video-owner
        command), told only when that changes. A failed send is sent again by the next call or
        on the next link; Visual stops scanning when the link closes. Never raises."""
        try:
            wanted = self._qr_purpose() is not None
        except Exception as error:
            logging.getLogger(__name__).warning("QR scan state unknown: %s", type(error).__name__)
            wanted = False
        # The phone held to the lens hides the guest: presence holds them meanwhile (2026-11-28).
        self.policy.set_scanning(wanted, self.clock())
        socket = self.vision
        if socket is None:
            return
        if wanted == self.qr_scan_sent:
            return
        self.qr_scan_sent = wanted  # before the send: a call meanwhile does not send it again
        if not wanted:
            self._preview_latest = None  # scanning off: no frame is shown after it
        try:
            await socket.send(json.dumps({"cmd": "qr_scan", "on": wanted}))
        except Exception:
            if self.vision is socket:
                self.qr_scan_sent = not wanted

    async def _qr_tick(self):
        """Each tick: scanning follows a paid order or a camera change. Nothing while scanning
        is off: scanning only starts with a state(). The Tích điểm dialog has no timeout."""
        if self.qr_scan_sent:
            await self._sync_qr_scan()

    async def _locked_state(self):
        """A state for the screen from outside the host lock (the C920 came or went)."""
        with contextlib.suppress(Exception):
            async with self.lock:
                if self.active:
                    await self.state()

    def _spawn(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.cleanup_tasks.add(task)
        task.add_done_callback(self.cleanup_tasks.discard)
        return task

    def _on_qr_preview(self, jpeg):
        """The newest frame Visual scans, for the scan dialog. Only while the kiosk scans for a
        guest; never awaited (the camera loop calls it) and never logged or observed."""
        if (
            not isinstance(jpeg, str)
            or not 1 <= len(jpeg) <= QR_PREVIEW_LIMIT
            or not self.active
            or not self.qr_scan_sent
        ):
            return
        self._preview_latest = jpeg
        if self._preview_task is None or self._preview_task.done():
            self._preview_task = self._spawn(self._send_previews())

    async def _send_previews(self):
        """Sends the page the newest preview waiting, then the next newest, until none waits: a
        slow page skips the frames it missed. Never raises."""
        try:
            while self._preview_latest is not None and self.active and self.qr_scan_sent:
                jpeg, self._preview_latest = self._preview_latest, None
                await self.emit("qr_preview", jpeg=jpeg)
        except Exception as error:
            self._preview_latest = None
            logging.getLogger(__name__).warning(
                "Scan preview not sent at %s: %s", time.strftime("%H:%M:%S"), type(error).__name__
            )

    async def _on_qr(self, text):
        """A code Visual read on the C920. A waiting Xu order takes it as the guest's Xu QR, else
        the open keypad as a member ID QR; anything else is dropped, and so is a code while the
        last one is still handled. Never raises: the camera loop calls it."""
        try:
            if not isinstance(text, str) or not 1 <= len(text) <= QR_TEXT_LIMIT:
                return
            purpose, order = self._qr_wait()
            if purpose == "xu" and not self._xu_running():
                # Checked and started with no await between: one attempt at a time.
                self._xu_attempt = self._spawn(self._pay_xu(order["id"], text))
            elif purpose == "member" and (self._qr_lookup is None or self._qr_lookup.done()):
                # Not awaited: a slow merchant must not hold up the camera loop (presence).
                self._qr_lookup = self._spawn(self._find_scanned_member(text))
            elif purpose == "voucher" and (
                self._voucher_lookup is None or self._voucher_lookup.done()
            ):
                self._voucher_lookup = self._spawn(self._find_scanned_voucher(text))
            else:
                return
            self._spawn(self._flash_qr_read())  # not awaited: the camera loop never waits a page
        except Exception as error:
            logging.getLogger(__name__).warning(
                "Kiosk QR code dropped at %s: %s", time.strftime("%H:%M:%S"), type(error).__name__
            )

    async def _flash_qr_read(self):
        """Tells the scan dialog a code was read (its frame flashes), unless the guest has left.
        A slow or failed send is of no consequence for the code, which was routed already."""
        generation = self.generation
        with contextlib.suppress(Exception):
            if generation == self.generation and self.active:
                await self.emit("qr_read")

    async def _find_scanned_member(self, text):
        """A member ID QR read while the keypad waits: the member is attached as by their phone
        number (the keypad's path), or the screen hears why not."""
        generation = self.generation
        try:
            async with self._touch_lock():
                if generation != self.generation or self._qr_purpose() != "member":
                    return
                digest = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
                hint, window = self._member_misses.get(digest), self.member_dialog_serial
                if hint is None and self.clock() < self._member_lookup_retry_at:
                    # The lookup was down: not asked again before the pause ends (final review
                    # M2; the dialog has no timeout, and each try may hold the lock seconds).
                    await self.emit("qr_hint", code="member_lookup_unavailable")
                    return
                if hint is None:
                    try:
                        found = await asyncio.to_thread(self.service.find_member_by_slug, text)
                    except ServiceError as error:
                        if error.code == "member_lookup_unavailable":  # never remembered
                            self._member_lookup_retry_at = self.clock() + VOUCHER_RETRY_SECONDS
                            await self.emit("qr_hint", code="member_lookup_unavailable")
                            return
                        found = {"found": False}  # invalid_member: no member ID at all
                    if found.get("found"):
                        await self._attach_member(found)
                        return
                    # The length only picks the hint (a Xu QR has 64 characters), never the
                    # meaning.
                    hint = "xu_qr_while_member" if len(text) == 64 else "member_not_found"
                    if self.member_dialog_serial == window:  # the same opening still
                        self._member_misses[digest] = hint
                await self.emit("qr_hint", code=hint)
        except Exception as error:
            logging.getLogger(__name__).warning(
                "Member QR lookup failed at %s: %s", time.strftime("%H:%M:%S"), type(error).__name__
            )

    async def _find_scanned_voucher(self, text):
        """A voucher QR read while the "Quét mã QR voucher" dialog is open: the voucher applies
        as a typed code would, and the dialog closes; else the dialog stays open with the
        reason. The text and the voucher id go only to the merchant's lookup. Never raises."""
        generation, token, serial = self.generation, self.token, self.voucher_dialog_serial
        try:
            async with self._touch_lock():
                # The guest closed the dialog, or left, before the lookup took the lock.
                if (
                    generation != self.generation
                    or token != self.token
                    or serial != self.voucher_dialog_serial
                    or self._qr_purpose() != "voucher"
                ):
                    return
                digest = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
                miss = digest, self._voucher_key_now()
                error = self._voucher_misses.get(miss)
                if error is None and self.clock() < self._voucher_scan_retry_at:
                    error = "voucher_unavailable"  # the check was down: no lookup per resend
                if error is None:
                    found = voucher_qr_id(text)
                    if found is None:
                        error = "voucher_qr_invalid"
                    else:
                        self.voucher_checking = True
                        await self.state()
                        try:
                            error = await self._apply_guest_voucher(scanned=found)
                        finally:
                            self.voucher_checking = False
                        if error == "voucher_unavailable":  # the merchant may answer later
                            self._voucher_scan_retry_at = self.clock() + VOUCHER_RETRY_SECONDS
                    if error is None:
                        self.voucher_dialog = False
                    elif error != "voucher_unavailable":
                        self._voucher_misses[miss] = error
                self.voucher_error = error
                await self.state()
        except Exception as error:
            self.voucher_checking = False
            logging.getLogger(__name__).warning(
                "Voucher QR lookup failed at %s: %s",
                time.strftime("%H:%M:%S"),
                type(error).__name__,
            )

    async def _pay_xu(self, order_id, text):
        """One SELF Xu attempt with the guest's scanned Xu QR, outside the host lock (the
        switches wait for it). Paid is only what the service says, and its paid listeners tell
        the guest. Then the screen shows the order or a hint, unless the guest has left: the
        service saved the result, and the next guest sees nothing of it."""
        generation, token = self.generation, self.token
        try:
            hint = await self._xu_attempt_hint(order_id, text, token, generation)
        except Exception as error:  # the kind of failure only, never the code
            logging.getLogger(__name__).warning(
                "Xu QR payment failed at %s: %s", time.strftime("%H:%M:%S"), type(error).__name__
            )
            hint = "xu_failed"
        finally:
            if self._xu_attempt is asyncio.current_task():
                self._xu_attempt = None
        try:
            async with self.lock:
                if generation != self.generation or not self.active:
                    return
                stored = self._keep_stored(order_id)
                if stored is not None and (stored.get("payment") or {}).get("status") != (
                    "awaiting_scan"
                ):
                    await self.emit("order", order=public_order(stored))  # paid, shop QR, review
                if hint:
                    await self.emit("qr_hint", code=hint)
                await self.state()  # scanning follows what still waits
        except Exception as error:
            logging.getLogger(__name__).warning(
                "Xu QR result not shown at %s: %s", time.strftime("%H:%M:%S"), type(error).__name__
            )

    async def _xu_attempt_hint(self, order_id, text, token, generation):
        """Pay this order with the scanned Xu QR, unless it was tried on this order before (it is
        never sent twice: Visual sends a code held up every 3 s, and a repeat gets the hint its
        first try got); the qr_hint code for the screen, or None."""
        digest = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
        tried = self._xu_tried.setdefault(order_id, {})
        if digest in tried:
            return tried[digest]
        tried[digest] = "xu_failed"  # as _pay_xu says if this attempt fails unexpectedly
        try:
            await asyncio.to_thread(self.service.pay_xu_self, token, order_id, text)
            hint = None
        except ServiceError as error:
            if error.code in ("xu_attempt_running", "xu_scan_closed"):
                del tried[digest]  # refused before anything was sent: it may be shown again
            hint = await self._xu_refusal_hint(error.code, order_id, text, token, generation)
        if digest in tried:
            tried[digest] = hint
        return hint

    async def _xu_refusal_hint(self, code, order_id, text, token, generation):
        """The qr_hint code for pay_xu_self's refusal `code` of a scanned Xu QR, or None."""
        refused = "member_qr_while_xu" if len(text) == 10 else "xu_token_refused"
        if code == "xu_attempt_running":
            # A lost answer may still be paid (30 s), or the order could not be read since:
            # nothing to say yet.
            return None
        if code == "xu_scan_closed" and self._qr_purpose() != "xu":
            return None  # the guest took the shop's QR or VietQR meanwhile
        if code in ("xu_token_refused", "xu_scan_closed"):
            return refused
        if code == "xu_not_owner":
            return "xu_not_owner"
        if code == "xu_uncertain":
            return "xu_checking"  # the service holds the order until a read shows it
        if code == "xu_self_forbidden":
            if not self.xu_self_disabled:
                self.xu_self_disabled = True
                logging.getLogger(__name__).warning(
                    "Xu SELF refused for NV kiosk; shop Xu QR from now on"
                )
            if generation != self.generation:
                return None
            try:
                await asyncio.to_thread(self.service.show_shop_xu_qr, token, order_id)
            except ServiceError:
                return "xu_failed"
            return None
        if code == "xu_order_not_payable":
            # The order goes to staff, but its stored payment still says awaiting_scan until the
            # next read: read it now, so the screen and Trend see review_required at once.
            with contextlib.suppress(Exception):
                await asyncio.to_thread(self.service.payment, token, order_id)
            return "xu_not_payable"  # staff at the counter help, not another try
        return "xu_failed"  # xu_failed or another refusal

    def _keep_stored(self, order_id):
        """This guest's order as stored now (paid, given the shop's QR or sent to review since its
        checkout), also in `submitted`, where the idle nudge reads it."""
        stored = self._stored_order(order_id)
        if stored is not None:
            for key, placed in self.submitted.items():
                if placed.get("id") == order_id:
                    self.submitted[key] = stored
        return stored

    async def _shop_xu_qr(self, order_id):
        """The fallback: this guest's waiting Xu order gets the shop's Xu QR, shown on screen."""
        await asyncio.to_thread(self.service.show_shop_xu_qr, self.token, order_id)
        order = public_order(self._keep_stored(order_id) or {"id": order_id})
        await self.emit("order", order=order)
        await self.state()  # the wait for the guest's own Xu QR is over
        return order

    async def command(self, message):
        kind = message.get("type")
        if kind == "voice_setting":
            return await self.set_voice(message.get("voice"))
        if kind == "begin":
            if self.start_task is None or self.start_task.done():
                self.start_task = asyncio.create_task(self.begin(manual=True))
            return {"starting": True}
        if kind == "end":
            await self.end("next_guest")
            return {"ended": True}
        if kind == "speaker_offer":
            return await self._speaker_offer(message.get("sdp"))
        if kind == "camera_offer":
            return await self._camera_offer(message.get("sdp"))
        if kind == "camera_stats":
            stats = message.get("stats")
            if isinstance(stats, dict):
                numbers = {
                    key: stats[key]
                    for key in BROWSER_CAMERA_STATS
                    if type(stats.get(key)) in (int, float)
                }
                if stats.get("qualityLimitationReason") in CAMERA_LIMIT_REASONS:
                    numbers["qualityLimitationReason"] = stats["qualityLimitationReason"]
                self.audio_metrics["browser_camera"] = numbers
            return {}
        if kind == "speaker_stats":
            stats = message.get("stats")
            if isinstance(stats, dict):
                # Numbers only, from the browser's WebRTC playout (NetEQ).
                self.audio_metrics["browser_speaker"] = {
                    key: stats[key]
                    for key in BROWSER_SPEAKER_STATS
                    if type(stats.get(key)) in (int, float)
                }
            return {}
        self._check(message.get("generation"))
        if kind == "playback":
            self.playback_transition(message.get("playing") is True)
            self.playing = message.get("playing") is True
            if self.fusion and self.voice_active:
                await self.fusion.playback(self.playing)
                self.activity_at = self.clock()
            return {}
        if kind == "activity":
            self.activity_at = self.guest_activity_at = self.clock()
            return {}
        # Face-ID: outside the lock, because the enrolment waits for Visual's reply, which the
        # camera loop delivers and that loop may itself need the lock (a guest leaving).
        if kind == "face_id_consent":
            return await self._face_enroll(message.get("name"), message.get("generation"))
        if kind == "face_id_forget":
            return await self._face_forget_guest()
        async with self._touch_lock():
            self._check(message.get("generation"))
            if kind == "checkout":
                return await self._tool("kiosk_checkout", {})
            if kind == "payment":
                return await self._tool("kiosk_payment", {})
            if kind != "action":
                raise KioskError("invalid_kiosk_command")
            action = message.get("action", {})
            name = action.get("type")
            if name in ("add", "quantity", "remove", "clear"):
                args = {
                    "action": {
                        "add": "add",
                        "quantity": "set",
                        "remove": "remove",
                        "clear": "clear",
                    }[name]
                }
                if name == "add":
                    args.update(
                        item_id=action.get("item", {}).get("id"),
                        quantity=action.get("quantity"),
                        options=action.get("options", {}),
                        note=action.get("note", ""),
                    )
                elif name in ("quantity", "remove"):
                    args.update(line_key=action.get("key"), quantity=action.get("value"))
                return await self._tool("kiosk_cart", args)
            if name == "line_note":
                current = next(
                    (line for line in self.cart if line["key"] == action.get("key")), None
                )
                if current is None:
                    raise KioskError("invalid_cart_action")
                return await self._tool(
                    "kiosk_cart",
                    {
                        "action": "set",
                        "line_key": current["key"],
                        "quantity": current["quantity"],
                        "note": action.get("value", ""),
                    },
                )
            if name == "order_note":
                return await self._tool("kiosk_order_note", {"note": action.get("value", "")})
            if name == "member_phone":
                # The typed number goes to the lookup only: never to Codex or back to the page.
                result = await self._tool(
                    "kiosk_customer", {"action": "find", "phone": action.get("value")}
                )
                return {**result, **self.snapshot()}
            if name == "member_forget":
                await self._tool("kiosk_customer", {"action": "forget"})
                return self.snapshot()
            if name == "points":
                value = action.get("value")
                if type(value) is int and value == 0:
                    return await self._tool("kiosk_points", {"action": "cancel"})
                if value == "all":
                    return await self._tool("kiosk_points", {"action": "use", "all": True})
                if type(value) is not int:
                    raise KioskError("invalid_points")  # never "no amount", which means all
                return await self._tool("kiosk_points", {"action": "use", "points": value})
            if name == "member_scan":
                # The Tích điểm dialog opened (true) or closed by a tap: only while it is open may
                # the C920 read a member ID QR (owner, 2026-11-27); no timeout (2026-11-30).
                value = action.get("value")
                if type(value) is not bool:
                    raise KioskError("invalid_member_scan")
                await self._set_member_dialog(value)
                return self.snapshot()
            if name == "voucher_scan":
                # "Quét mã QR voucher" opened (true) or closed (false) by a tap: only while it is
                # open may the C920 read a voucher QR (spec 2026-12-02).
                value = action.get("value")
                if type(value) is not bool:
                    raise KioskError("invalid_voucher_scan")
                await self._set_voucher_dialog(value)
                return self.snapshot()
            if name == "xu_shop_qr":
                # "Không quét được? Hiện mã của quán": the waiting Xu order gets the shop's Xu QR.
                if self._xu_running():
                    raise KioskError("xu_attempt_running", 409)
                placed = self._open_order()
                if placed is None or placed.get("payment_method") != "xu":
                    raise KioskError("xu_scan_closed", 409)
                return await self._shop_xu_qr(placed["id"])
            if name == "pay_method":
                if self._xu_running():  # the guest's own Xu QR is being paid right now
                    raise KioskError("xu_attempt_running", 409)
                method = action.get("value")
                if method not in PAYMENT_METHODS:
                    raise KioskError("invalid_payment_method")
                # The screen's "Đổi sang VietQR" on a placed order; a waiting cart takes it first.
                if not self.cart and self._open_order() is not None:
                    return await self._tool("kiosk_payment", {"method": method})
                self._set_method(method)
                await self.state()
                return self.snapshot()
            if name == "voucher_code":
                return await self._voucher_code(action.get("value"))
            if name in ("voucher_off", "voucher_on"):
                return await self._tool("kiosk_voucher", {"action": name.removeprefix("voucher_")})
            if name == "voucher_choose":
                return await self._tool(
                    "kiosk_voucher", {"action": "choose", "title": action.get("value")}
                )
            if name in ("fulfillment", "table"):
                mode = action.get("value") if name == "fulfillment" else self.fulfillment
                table = action.get("value") if name == "table" else self.table_label
                # Touch edits are drafts: allow clearing and intermediate table-number prefixes.
                if (
                    mode == "at_table"
                    and not table
                    and (name == "table" or not self.service.merchant)
                ):
                    self.fulfillment, self.table_label = mode, ""
                    self._changed()
                    await self.state()
                    return self.snapshot()
                return await self._tool(
                    "kiosk_fulfillment", {"fulfillment": mode, "table_label": table}
                )
            raise KioskError("invalid_cart_action")

    async def observe(self, event):
        result = self.policy.observe(
            event, self.clock(), self.wall(), authorized=self.active and self.manual
        )
        if result == "enter" and not self.active:
            if self.start_task is None or self.start_task.done():
                self.start_task = asyncio.create_task(self.begin())
        elif result == "leave" and self.active:
            await self.end("customer_left")
        await self._follow_owner()
        await self._invite(event)

    async def _invite(self, event):
        """Trend invites a person who faces the kiosk from 1.2-2.0 m; no session is opened.

        Never while a session runs or starts, while someone waits to open one, or without a
        speaker; a failure here must not stop the camera loop that calls it."""
        now = self.clock()
        if (
            self.active
            or (self.start_task is not None and not self.start_task.done())
            or self.policy.candidate is not None
        ):
            # One frame of someone waiting to open a session reading just past 0.6 m clears the
            # candidate: keep the invite back a little after the last frame that was busy.
            self.invite_wait_until = now + INVITE_OPENING_GRACE
        busy = now < self.invite_wait_until or not self._speaker_ready()
        invited = self.invite.observe(event, now, self.wall(), busy=busy)
        if invited is None:
            return
        track, distance = invited
        try:
            announcement = boundary_speech("invite", self.voice)
        except (OSError, KeyError):
            # A voice without its clip (porto, selva): quiet for the cooldown, one line in the log.
            self.invite.hold(self.clock())
            logging.getLogger(__name__).warning("No invite clip for voice %s", self.voice)
            return
        logging.getLogger(__name__).warning(
            "Kiosk invited track %s at %.2f m at %s", track, distance, time.strftime("%H:%M:%S")
        )
        self.audio_metrics["invites"] = self.audio_metrics.get("invites", 0) + 1
        self._announce(announcement)

    async def _follow_owner(self):
        """Tell the voice worker the guest's track when presence finds or re-acquires them.

        A touch start begins voice before presence has a track; the voice gate fails closed
        until it hears of one (voice gate spec, "Who the guest is")."""
        track = self.policy.track_id
        if (
            not (self.active and self.voice_active)
            or track == self.fusion_owner
            or not hasattr(self.fusion, "owner")
        ):
            return
        self.fusion_owner = track
        with contextlib.suppress(Exception):
            await self.fusion.owner(track)

    async def camera(self, jpeg):
        """A JPEG from the kiosk socket: the fallback while WebRTC video is not arriving."""
        if self.camera_peer is not None and self.camera_peer.receiving():
            return
        await self.camera_frame(jpeg)

    async def camera_frame(self, jpeg):
        if (
            self.camera_source == "device"
            and self.vision is not None
            and 2 <= len(jpeg) <= 256000
            and jpeg[:2] == b"\xff\xd8"
        ):
            await self.vision.send(struct.pack("<d", self.wall()) + jpeg)

    async def _vision_loop(self):
        import websockets

        delays = (1, 2, 4, 8, 15)
        attempt = 0
        while self.controller is not None:
            try:
                async with websockets.connect(
                    self.visual_url, max_size=2 * 1024 * 1024, close_timeout=1
                ) as socket:
                    self.vision = socket
                    stream = secrets.token_hex(16)
                    logging.getLogger(__name__).warning(
                        "Visual camera link open at %s (%s, stream %s)",
                        time.strftime("%H:%M:%S"),
                        self.camera_source,
                        stream[:8],
                    )
                    await socket.send(
                        json.dumps(
                            {
                                "cmd": "video_start",
                                "session_id": self.controller,
                                "stream_id": stream,
                                "prefer_remote": self.camera_source == "device",
                                "camera_source": self.camera_source,
                            }
                        )
                    )
                    # Scanning starts off on a new link (video_start never switches it on): tell
                    # Visual what the kiosk waits for now.
                    self.qr_scan_sent = False
                    self.local_camera_available = None  # unknown until Visual's events say
                    await self._sync_qr_scan()
                    await self.emit("sensor", connected=True)
                    attempt = 0
                    local_camera = None
                    async for raw in socket:
                        if isinstance(raw, str):
                            event = json.loads(raw)
                            if event.get("event") == "qr":
                                # A code the C920 read: what it means comes from what the kiosk
                                # waits for; it never reaches presence, the page or a log.
                                await self._on_qr(event.get("text"))
                                continue
                            if event.get("event") == "qr_preview":
                                self._on_qr_preview(event.get("jpeg"))  # for the page only
                                continue
                            if (
                                event.get("event") == "video_status"
                                and event.get("status") != "ready"
                            ):
                                raise RuntimeError(
                                    f"selected_camera_unavailable: {event.get('status')}"
                                )
                            available = event.get("local_camera_available")
                            if type(available) is bool and available != local_camera:
                                local_camera = available
                                await self.emit("camera", local_available=available)
                                self.local_camera_available = available
                                if self.active:  # QR scanning and the screen's lines follow
                                    self._spawn(self._locked_state())
                            if event.get("event") == "face_embedding":
                                future = self._face_requests.get(event.get("request_id"))
                                if future is not None and not future.done():
                                    future.set_result(event.get("embedding"))
                            elif "event" in event and event["event"] not in (
                                "faces",
                                "face_forget",
                            ):
                                await self.observe(event)
            except Exception as error:
                self.vision = None
                # Losing this link releases the device camera in Visual; say why.
                logging.getLogger(__name__).warning(
                    "Visual camera link lost at %s: %s: %s",
                    time.strftime("%H:%M:%S"),
                    type(error).__name__,
                    error,
                )
                with contextlib.suppress(Exception):
                    await self.emit("sensor", connected=False)
                if self.controller is None:
                    return
                await asyncio.sleep(delays[min(attempt, len(delays) - 1)])
                attempt += 1
            finally:
                self.vision = None
                self.local_camera_available = None

    async def _ticks(self):
        while self.controller is not None:
            await asyncio.sleep(0.2)
            now = self.clock()
            await self._expire_faces(now)
            await self._watch_camera(now)
            with contextlib.suppress(Exception):  # QR scanning never stops the session clock
                await self._qr_tick()
            if self.policy.tick(now) == "leave" and self.active:
                await self.end("sensor_or_customer_left")
            if not self.active:
                continue
            await self._session_step(now)

    async def _session_step(self, now):
        """One tick of a guest session: end it at the time limit, or have Trend speak up."""
        limit = self.session_limit(now)
        if limit == "time_limit":
            await self.end(limit)
        elif limit == "warning":
            self.warned = True
            seconds = self.session_timing["warning_seconds"]
            self._speak("time", time_warning_turn(seconds), fallback_text("time", seconds))
        elif limit == "idle_nudge":
            # A quiet guest is asked, never sent away (user decision 2026-11-05); the session
            # still ends when the guest leaves the camera or at the time limit.
            self.idle_nudge = self.guest_activity_at
            state, facts = self.guest_situation()
            self.audio_metrics["idle_nudges"] = self.audio_metrics.get("idle_nudges", 0) + 1
            self._speak(
                "nudge",
                idle_nudge_turn(state, facts, self.session_timing["idle_seconds"]),
                fallback_text("nudge"),
            )

    def session_limit(self, now):
        """'time_limit', 'warning' (once), 'idle_nudge' (once per quiet stretch) or None.

        Uses this guest's own limits. Trend speaking does not count as the guest's activity, so
        a guest who stays quiet after Trend's question is not asked again until they act.
        """
        limits = self.session_timing
        elapsed = now - self.started
        if elapsed >= limits["session_limit_seconds"]:
            return "time_limit"
        if self.idle_nudge is not None and self.guest_activity_at > self.idle_nudge:
            self.idle_nudge = None  # the guest acted: a new quiet stretch may be asked about
        if (
            limits["warning_seconds"] > 0
            and elapsed >= limits["session_limit_seconds"] - limits["warning_seconds"]
            and not self.warned
        ):
            return "warning"
        if self.idle_nudge is None and now - self.activity_at >= limits["idle_seconds"]:
            return "idle_nudge"
        return None

    def guest_situation(self):
        """Where this guest is: nothing chosen, cart, order awaiting payment, or paid."""
        order = next(reversed(self.submitted.values()), None) if self.submitted else None
        return guest_situation(
            self.cart,
            self.fulfillment,
            self.table_label,
            order,
            paid=bool(order and order.get("id") in self.paid_seen),
        )

    def _speak(self, kind, text, fallback):
        """Trend says it; the screen shows the fallback only if Trend cannot."""
        generation, thread = self.generation, self.thread_id
        self.audio_metrics["spoken_warnings"] = self.audio_metrics.get("spoken_warnings", 0) + 1

        async def speak():
            # Never cut Trend mid-sentence (2026-11-05: "Dạ, hiểu rồi, mình sẽ..." was lost to
            # a time warning): wait, bounded, until the current reply has finished playing.
            waited = 0.0
            while self.playing and waited < WARNING_WAIT:
                await asyncio.sleep(WARNING_POLL)
                waited += WARNING_POLL
            if not self.active or generation != self.generation:
                return
            if thread and hasattr(self.codex, "start_turn"):
                try:
                    await self.codex.start_turn(thread, text)
                    # Keep client-mode warnings visible even if speech is interrupted.
                    if getattr(self.codex, "client_handoffs", False) is not True:
                        return
                except Exception:
                    logging.getLogger(__name__).exception("Kiosk %s turn failed", kind)
            if self.active and generation == self.generation:
                await self.emit("warning", message=fallback)

        # Not awaited: a Codex request must not hold up the session clock.
        task = asyncio.create_task(speak())
        self.cleanup_tasks.add(task)
        task.add_done_callback(self.cleanup_tasks.discard)

    def _presence_limits(self):
        values = self.timing.values
        return {
            "threshold": values["presence_distance_m"],
            "stay_threshold": values["presence_stay_m"],
            "enter_seconds": values["enter_seconds"],
            "leave_seconds": values["leave_seconds"],
        }

    def apply_timing(self):
        """New presence limits take effect between guests; a current guest keeps theirs."""
        if self.active:
            return False
        for name, value in self._presence_limits().items():
            setattr(self.policy, name, value)
        return True

    async def end(self, reason):
        async with self.lock:
            if not self.active:
                return
            logging.getLogger(__name__).warning(
                "Kiosk guest session ended at %s: %s", time.strftime("%H:%M:%S"), reason
            )
            self.active, self.voice_active, self.voice_ready = False, False, False
            self.codex.voice = self.voice
            self.voice_connection = None
            if self.recovery_task and self.recovery_task != asyncio.current_task():
                self.recovery_task.cancel()
            self.generation += 1
            # The guest walking away is not a passer-by: no invite to them, and none for the cooldown.
            self.invite.hold(self.clock(), self.policy.track_id)
            self.policy.reset(block=reason in ("next_guest", "idle", "time_limit"))
            self.apply_timing()
            thread, self.thread_id = self.thread_id, None
            self.cart, self.quote = [], None
            self.token = ""
            self.fulfillment, self.table_label, self.order_note = "", "", ""
            self.member, self.points_used, self.payment_method = None, 0, "vietqr"
            self._points_offered = self._points_by_guest = False
            self._reset_say()
            self._reset_vouchers()
            self._reset_qr()
            self.playing = False
            if (
                self.start_task
                and not self.start_task.done()
                and self.start_task != asyncio.current_task()
            ):
                self.start_task.cancel()
            if thread:
                task = asyncio.create_task(self._retire_voice(thread, self.session_wall))
                self.cleanup_tasks.add(task)
                task.add_done_callback(self.cleanup_tasks.discard)
            if self.fusion:
                with contextlib.suppress(Exception):
                    await self.fusion.end()
            if self.vision is not None:  # Visual drops the faces it kept for this session
                with contextlib.suppress(Exception):
                    await self.vision.send(json.dumps({"cmd": "face_forget"}))
            await self._sync_qr_scan()  # no guest: no QR is read
            # Nothing of this guest's face stays in the kiosk after their session.
            if self.face_task is not None and not self.face_task.done():
                self.face_task.cancel()
            self.face_task = self.face_guest = self.face_open_embedding = None
            if self.speaker is not None:
                self.speaker.clear()
            await self.emit(
                "ended",
                reason=reason,
                announcement=(
                    self._announce(boundary_speech("goodbye", self.session_voice))
                    if reason != "disconnected"
                    else None
                ),
            )

    @staticmethod
    def _hhmm(wall):
        return time.strftime("%H:%M", time.localtime(wall))

    def _name_thread_later(self, thread, name):
        """Title the guest's Codex thread without holding back the greeting."""
        if not hasattr(self.codex, "name_thread"):
            return
        task = asyncio.create_task(self.codex.name_thread(thread, name))
        self.cleanup_tasks.add(task)
        task.add_done_callback(self.cleanup_tasks.discard)

    async def _retire_voice(self, thread, started=None):
        # Authority and media are already revoked; network teardown must not hold the kiosk.
        if started and hasattr(self.codex, "name_thread"):
            with contextlib.suppress(Exception):
                await self.codex.name_thread(
                    thread, f"Kiosk {self._hhmm(started)}–{self._hhmm(self.wall())}"
                )
        with contextlib.suppress(Exception):
            await self.codex.stop_voice(thread)  # archives it only if it never served a guest

    async def detach(self, controller):
        if controller is None or controller != self.controller:
            return
        self.controller = None
        logging.getLogger(__name__).warning(
            "Kiosk controller detached at %s", time.strftime("%H:%M:%S")
        )
        with contextlib.suppress(Exception):
            await self.end("disconnected")
        await self._close_speaker()
        await self._close_camera()
        if self.local_mic is not None:
            await self.local_mic.stop()
        self.mic_source = "browser"
        self.send = None
        tasks = [
            task
            for task in (self.start_task, self.recovery_task, self.vision_task, self.tick_task)
            if task is not None
        ]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.start_task = self.recovery_task = self.vision_task = self.tick_task = None
        self.policy = PresencePolicy(**self._presence_limits())

    def _order_paid(self, session, order):
        """Service listener, called from any thread when an order first becomes paid."""
        loop = self.loop
        if loop is None or loop.is_closed():
            return
        with contextlib.suppress(RuntimeError):  # the loop closed meanwhile
            loop.call_soon_threadsafe(self._paid_on_loop, session, order)

    def _paid_on_loop(self, session, order):
        if (
            not self.active
            or not self.token
            or session != self.service.session_id(self.token)
            or order.get("id") in self.paid_seen
        ):
            return
        self.paid_seen.add(order.get("id"))
        task = asyncio.create_task(self._announce_paid(self.generation, order))
        self.cleanup_tasks.add(task)
        task.add_done_callback(self.cleanup_tasks.discard)

    async def _face_embedding(self, track_id, timeout=FACE_WAIT):
        """Visual's averaged embedding of one track (the C920 only), or None."""
        socket = self.vision
        if socket is None or self.camera_source != "local" or type(track_id) is not int:
            return None
        request = secrets.token_hex(8)
        future = asyncio.get_running_loop().create_future()
        self._face_requests[request] = future
        try:
            await socket.send(
                json.dumps({"cmd": "face_embedding", "track_id": track_id, "request_id": request})
            )
            embedding = await asyncio.wait_for(future, timeout)
        except Exception:
            return None
        finally:
            self._face_requests.pop(request, None)
        return embedding if isinstance(embedding, list) and embedding else None

    def _start_recognition(self, generation):
        track = self.policy.track_id
        if self.face_profiles is None or self.camera_source != "local" or type(track) is not int:
            return
        self.face_started = self.clock()
        self.face_task = asyncio.create_task(self._recognize(generation, track))
        self.cleanup_tasks.add(self.face_task)
        self.face_task.add_done_callback(self.cleanup_tasks.discard)

    async def _recognize(self, generation, track):
        """Match the guest who opened the session; a miss or a late answer means no name."""
        started = self.clock()
        embedding = await self._face_embedding(track)
        if embedding is None or generation != self.generation:
            return
        self.face_open_embedding = embedding
        profiles = self.face_profiles
        try:
            match = await asyncio.to_thread(profiles.match, embedding)
        except Exception:
            logging.getLogger(__name__).exception("Face-ID match failed")
            return
        if generation != self.generation:
            return
        if self.clock() - started > FACE_WAIT:
            self.audio_metrics["face_late"] = self.audio_metrics.get("face_late", 0) + 1
            return
        key = "face_matches" if match else "face_unknown"
        self.audio_metrics[key] = self.audio_metrics.get(key, 0) + 1
        if match is None:
            return
        items = await asyncio.to_thread(profiles.usual_items, match.profile_id)
        await asyncio.to_thread(profiles.seen, match.profile_id)
        if generation != self.generation:
            return
        self.face_guest = {"profile_id": match.profile_id, "name": match.name, "items": items}
        await self.emit("face_id_known", name=match.name)

    async def _expire_faces(self, now):
        """Delete profiles unseen for a year: once at start, then once a day (Face-ID)."""
        if self.face_profiles is None:
            return
        if self.face_expired_at is not None and now - self.face_expired_at < FACE_EXPIRY_EVERY:
            return
        self.face_expired_at = now
        try:
            removed = await asyncio.to_thread(self.face_profiles.expire)
        except Exception:
            logging.getLogger(__name__).exception("Face-ID expiry failed")
            return
        if removed:
            logging.getLogger(__name__).warning("Face-ID: %s expired profiles deleted", removed)

    def _face_offer_due(self):
        return (
            self.face_profiles is not None
            and self.camera_source == "local"
            and self.face_guest is None
            and self.face_open_embedding is not None
            and not self.face_offered
        )

    async def _face_enroll(self, name, generation):
        """The guest touched Đồng ý: store this session's face under the confirmed name."""
        profiles, opened = self.face_profiles, self.face_open_embedding
        if profiles is None or opened is None:
            raise KioskError("face_id_unavailable")
        try:
            name = valid_name(name)
        except ServiceError as error:
            raise KioskError(error.code) from None
        now = await self._face_embedding(self.policy.track_id)
        self._check(generation)
        # The owner now must be the face that opened the session: a rebind to a companion
        # must never be stored under the guest's name.
        if now is None or _cosine(now, opened) < profiles.threshold:
            raise KioskError("face_id_unsure")
        pid = await asyncio.to_thread(profiles.enroll, name, now, self.face_last_order)
        self._check(generation)
        items = await asyncio.to_thread(profiles.usual_items, pid)
        self.face_guest = {"profile_id": pid, "name": name, "items": items}
        self.audio_metrics["face_enrolled"] = self.audio_metrics.get("face_enrolled", 0) + 1
        await self.emit("face_id_saved", name=name)
        return {"saved": True}

    async def _face_forget_guest(self):
        guest, profiles = self.face_guest, self.face_profiles
        if guest is None or profiles is None:
            return {"forgotten": False}
        forgotten = await asyncio.to_thread(profiles.forget, guest["profile_id"])
        self.face_guest = None
        self.audio_metrics["face_forgotten"] = self.audio_metrics.get("face_forgotten", 0) + 1
        await self.emit("face_id_forgotten")
        return {"forgotten": bool(forgotten)}

    async def _greet_known_guest(self, generation):
        """One Codex turn after the greeting clip: Trend names the guest (Face-ID).

        The clip has already played; only this turn may wait for the match, and never past
        FACE_WAIT after the session opened."""
        task = self.face_task
        if task is not None and not task.done():
            remaining = FACE_WAIT - (self.clock() - self.face_started)
            if remaining > 0:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(asyncio.shield(task), remaining)
        guest, thread = self.face_guest, self.thread_id
        if (
            task is None
            or not task.done()
            or guest is None
            or not thread
            or generation != self.generation
            or not hasattr(self.codex, "start_turn")
        ):
            return
        try:
            await self.codex.start_turn(thread, known_guest_turn(guest["name"], guest["items"]))
        except Exception:
            logging.getLogger(__name__).exception("Kiosk known-guest turn failed")

    async def _announce_paid(self, generation, order):
        """Show the paid order and let Trend, with the order's details, tell the guest."""
        # A voice payment read running now may be the one that found it; let it finish first.
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self.payment_reads_idle.wait(), PAID_NOTICE_WAIT)
        if (
            not self.active
            or generation != self.generation
            or order.get("id") in self.paid_reported
        ):
            return
        logging.getLogger(__name__).warning(
            "Merchant verified payment for the guest's order at %s", time.strftime("%H:%M:%S")
        )
        self.audio_metrics["paid_notices"] = self.audio_metrics.get("paid_notices", 0) + 1
        await self.emit("view", view="progress", order_id=order.get("id"))  # Hoàn tất
        thread = self.thread_id
        if not thread:
            return  # no conversation: the screen alone tells the guest
        # If Codex refuses the turn the screen alone tells the guest: no undocumented
        # `thread/realtime/appendText` fallback note (user decision 2026-11-23).
        if hasattr(self.codex, "start_turn"):
            try:
                await self.codex.start_turn(thread, paid_turn(order))
            except Exception:
                logging.getLogger(__name__).exception("Kiosk paid-order turn failed")

    async def close(self):
        self.closing = True
        listeners = getattr(self.service, "paid_listeners", None)
        if listeners is not None and self._order_paid in listeners:
            listeners.remove(self._order_paid)
        await self.detach(self.controller)
        if self.local_mic is not None:
            await self.local_mic.stop()
        await asyncio.gather(*self.cleanup_tasks, return_exceptions=True)
        await self.codex.close()
        if self.fusion:
            await self.fusion.close()
