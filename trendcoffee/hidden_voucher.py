"""The shop's hidden voucher code, set by staff in Settings → Kiosk (user, 2026-11-28).

Kept next to the database (`.runtime/kiosk-voucher.json` by default), so it survives restarts. A
saved code wins over TREND_HIDDEN_VOUCHER_CODE and merchant.HIDDEN_VOUCHER_CODE; a saved empty code
turns the hidden voucher off, which is not the same as no file. The code is a secret (anyone who
knows it can use the voucher in the Trend app): the API answers only for the staff code, and the
code is never logged.
"""

import json
import logging
import os
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .merchant import MAX_VOUCHER_PERCENT, VOUCHER_CODE_CHARS, MerchantError
from .service import ServiceError, timestamp

FILE_NAME = "kiosk-voucher.json"


def _valid(code):
    """A code the merchant could have: text on one line, no longer than its lookup accepts."""
    return isinstance(code, str) and len(code) <= VOUCHER_CODE_CHARS and code.isprintable()


def _summary(raw):
    """What staff see of the merchant's voucher: never its slug or products."""

    def kind(value, wanted):
        return value if type(value) is wanted else None

    return {
        "title": kind(raw.get("title"), str) or "",
        "percent": kind(raw.get("value"), int),
        "remaining": kind(raw.get("remainingUsage"), int),
        "ends": kind(raw.get("endDate"), str),
    }


def _problem(raw, code):
    """Why the hidden voucher cannot apply to any order today, or None. A cart can still miss
    it (minimum, drinks, payment method): merchant.hidden_voucher decides per order."""
    try:
        if raw.get("code") != code:
            return "spelling"  # hidden_voucher() matches the merchant's own spelling only
        if raw.get("isActive") is not True:
            return "inactive"
        percent = raw.get("value")
        if raw.get("type") != "percent_order" or type(percent) is not int or percent <= 0:
            return "not_percent"
        if percent > MAX_VOUCHER_PERCENT:
            return "above_limit"
        if not raw.get("remainingUsage", 0) > 0:
            return "used_up"
        now = time.time()
        if now < timestamp(raw["startDate"]):
            return "not_started"
        if now > timestamp(raw["endDate"]):
            return "expired"
        if raw.get("isVerificationIdentity") is True:
            return "members_only"  # applies only to an order a member owns
    except (AttributeError, KeyError, TypeError, ValueError):
        return "unreadable"
    return None


class HiddenVoucherSetting:
    def __init__(self, path, merchant, campaign_running: Callable[[], bool] | None = None):
        self.path = Path(path)
        self.merchant = merchant
        # True while a reward campaign runs: its orders carry a gift, never the hidden voucher.
        self.campaign_running = campaign_running
        self.lock = threading.Lock()
        if merchant is None or not self.path.exists():
            return
        try:
            stored = json.loads(self.path.read_text())
            code = stored.get("code") if isinstance(stored, dict) else None
            if not _valid(code) or code != code.strip():
                raise ValueError("not a voucher code")
        except (OSError, ValueError):
            logging.getLogger(__name__).warning(
                "Ignoring unreadable hidden voucher file %s; the environment code stays", self.path
            )
            return
        merchant.voucher_code = code or None

    def _client(self):
        if self.merchant is None:
            raise ServiceError("merchant_disabled", 503)
        return self.merchant

    def describe(self, raw=None):
        """{"code", "voucher", "problem"}: the code in use ("" when off), what the merchant says
        of it, and why it cannot apply ("off", "not_found", "unreachable", "gift_campaign" while
        a reward campaign runs, see _problem)."""
        code = self._client().voucher_code or ""
        if not code:
            return {"code": "", "voucher": None, "problem": "off"}
        described = self._describe(code, raw)
        if self._campaign_running():
            described["problem"] = "gift_campaign"
        return described

    def _describe(self, code, raw):
        if raw is None:
            try:
                raw = self.merchant.voucher_by_code(code)
            except MerchantError:
                return {"code": code, "voucher": None, "problem": "unreachable"}
            except ServiceError:  # a code from the environment the lookup refuses
                raw = None
            if raw is None:
                return {"code": code, "voucher": None, "problem": "not_found"}
        return {"code": code, "voucher": _summary(raw), "problem": _problem(raw, code)}

    def _campaign_running(self):
        """Whether a reward campaign runs now; an unreadable answer never fails Settings."""
        if self.campaign_running is None:
            return False
        try:
            return self.campaign_running() is True
        except Exception as error:
            logging.getLogger(__name__).warning(
                "Reward campaign state unreadable (%s)", type(error).__name__
            )
            return False

    def update(self, code):
        """Use `code` from now on and keep it; "" turns the hidden voucher off. A code the
        merchant does not know is refused (voucher_not_found) and nothing changes; so is any
        code while the merchant cannot answer. The merchant's own spelling is kept."""
        merchant = self._client()
        if not isinstance(code, str):
            raise ServiceError("invalid_voucher_code")
        code = code.strip()
        if not _valid(code):
            raise ServiceError("invalid_voucher_code")
        raw = None
        if code:
            raw = merchant.voucher_by_code(code)
            if raw is None:
                raise ServiceError("voucher_not_found", 404)
            spelled = raw.get("code")
            if _valid(spelled) and spelled and spelled == spelled.strip():
                code = spelled
        with self.lock:
            self._write(code)
            merchant.voucher_code = code or None
        logging.getLogger(__name__).warning(
            "Hidden voucher %s by staff at %s",
            "changed" if code else "turned off",
            time.strftime("%H:%M:%S"),
        )
        return self.describe(raw)

    def _write(self, code):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        handle, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".kiosk-voucher-")
        try:
            with os.fdopen(handle, "w") as file:  # mkstemp: owner read/write only
                json.dump({"code": code}, file)
            os.replace(temporary, self.path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise


def for_service(service, campaign_running=None):
    """The setting kept next to `service`'s database; applies a saved code to its merchant."""
    return HiddenVoucherSetting(
        service.store.path.parent / FILE_NAME,
        getattr(service, "merchant", None),
        campaign_running=campaign_running,
    )
