"""Staff set the shop's hidden voucher code in Settings → Kiosk (user, 2026-11-28).

The saved code wins over TREND_HIDDEN_VOUCHER_CODE and the built-in code, survives a restart,
and an empty one turns the hidden voucher off. Reading or changing it needs the staff code: anyone
who knows the code can use the voucher in the Trend app. The merchant is a mock transport.
"""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from test_merchant_vouchers import iso, raw_voucher

from trendcoffee.api import create_app
from trendcoffee.hidden_voucher import FILE_NAME, HiddenVoucherSetting
from trendcoffee.merchant import MerchantClient
from trendcoffee.service import Service, ServiceError

STAFF = {"Authorization": "Bearer staff-test-secret"}
LOOKUP = "/voucher/specific/public"


def offer(code="TestAI2611", **changes):
    """A live-shaped hidden voucher: 10 % on an order, no identity check (TestAI2611, 11-28)."""
    slug = "h-" + "".join(c for c in code.lower() if c.isalnum())
    return raw_voucher(
        **{
            "code": code,
            "title": code,
            "slug": slug,
            "value": 10,
            "isVerificationIdentity": False,
            "remainingUsage": 1000,
            **changes,
        }
    )


class Pos:
    """The merchant's public voucher lookup over a set of known codes (exact spelling)."""

    def __init__(self, *offers, down=False):
        self.offers = {o["code"]: o for o in offers}
        self.down = down
        self.asked = []  # codes as the merchant received them

    def __call__(self, request):
        assert request.url.path.endswith(LOOKUP), request.url.path
        code = request.url.params["code"]
        self.asked.append(code)
        if self.down:
            return httpx.Response(502, json={"message": "bad gateway"})
        found = self.offers.get(code)
        if found is None:
            return httpx.Response(400, json={"message": "Voucher not found"})
        return httpx.Response(200, json={"result": found})


def merchant(pos, code="ENV1"):
    return MerchantClient(transport=httpx.MockTransport(pos), voucher_code=code)


def test_a_saved_code_wins_over_the_environment_and_survives_a_restart(tmp_path):
    path = tmp_path / FILE_NAME
    first = merchant(Pos(offer()))
    HiddenVoucherSetting(path, first).update("TestAI2611")
    assert first.voucher_code == "TestAI2611"
    assert json.loads(path.read_text()) == {"code": "TestAI2611"}
    assert path.stat().st_mode & 0o777 == 0o600

    restarted = merchant(Pos(offer()), code="ENV1")
    HiddenVoucherSetting(path, restarted)
    assert restarted.voucher_code == "TestAI2611"


def test_without_a_saved_file_the_environment_code_stays(tmp_path):
    client = merchant(Pos(offer()), code="ENV1")
    HiddenVoucherSetting(tmp_path / FILE_NAME, client)
    assert client.voucher_code == "ENV1"


def test_an_empty_code_turns_the_hidden_voucher_off_and_it_stays_off(tmp_path):
    path = tmp_path / FILE_NAME
    client = merchant(Pos(offer()))
    described = HiddenVoucherSetting(path, client).update("  ")
    assert client.voucher_code is None
    assert described == {"code": "", "voucher": None, "problem": "off"}
    restarted = merchant(Pos(offer()), code="ENV1")
    HiddenVoucherSetting(path, restarted)
    assert restarted.voucher_code is None, "a saved 'off' is not the same as no file"


def test_an_unknown_code_is_refused_and_nothing_changes(tmp_path):
    path = tmp_path / FILE_NAME
    client = merchant(Pos(offer()))
    setting = HiddenVoucherSetting(path, client)
    with pytest.raises(ServiceError) as refused:
        setting.update("TestAI9999")
    assert (refused.value.code, refused.value.status) == ("voucher_not_found", 404)
    assert client.voucher_code == "ENV1"
    assert not path.exists()


def test_a_merchant_that_cannot_answer_saves_nothing(tmp_path):
    path = tmp_path / FILE_NAME
    client = merchant(Pos(offer(), down=True))
    with pytest.raises(ServiceError) as refused:
        HiddenVoucherSetting(path, client).update("TestAI2611")
    assert refused.value.code.startswith("merchant_")
    assert client.voucher_code == "ENV1" and not path.exists()


@pytest.mark.parametrize("code", ["x" * 51, "line\nbreak"])
def test_a_code_the_merchant_could_never_have_is_refused_before_asking(tmp_path, code):
    pos = Pos(offer())
    with pytest.raises(ServiceError) as refused:
        HiddenVoucherSetting(tmp_path / FILE_NAME, merchant(pos)).update(code)
    assert refused.value.code == "invalid_voucher_code"
    assert pos.asked == []


def test_the_code_is_saved_as_the_merchant_spells_it(tmp_path):
    """hidden_voucher() needs the offer's own code: a code saved in another spelling would never
    apply, silently (as TestAI did once it ran out)."""

    class AnyCase(Pos):
        def __call__(self, request):
            code = request.url.params["code"]
            self.asked.append(code)
            return httpx.Response(200, json={"result": offer("TestAI2611")})

    client = merchant(AnyCase())
    described = HiddenVoucherSetting(tmp_path / FILE_NAME, client).update(" testai2611 ")
    assert client.voucher_code == "TestAI2611" and described["code"] == "TestAI2611"


def test_describe_shows_what_staff_need_to_know(tmp_path):
    client = merchant(Pos(offer(endDate="2026-12-31T07:39:59.000Z")), code="TestAI2611")
    described = HiddenVoucherSetting(tmp_path / FILE_NAME, client).describe()
    assert described == {
        "code": "TestAI2611",
        "voucher": {
            "title": "TestAI2611",
            "percent": 10,
            "remaining": 1000,
            "ends": "2026-12-31T07:39:59.000Z",
        },
        "problem": None,
    }


@pytest.mark.parametrize(
    "changes, problem",
    [
        ({"isActive": False}, "inactive"),
        ({"remainingUsage": 0}, "used_up"),
        ({"endDate": iso(-60)}, "expired"),
        ({"startDate": iso(3600)}, "not_started"),
        ({"value": 20}, "above_limit"),
        ({"type": "fixed_order"}, "not_percent"),
        ({"isVerificationIdentity": True}, "members_only"),
    ],
)
def test_describe_names_why_the_voucher_cannot_apply(tmp_path, changes, problem):
    client = merchant(Pos(offer(**changes)), code="TestAI2611")
    assert HiddenVoucherSetting(tmp_path / FILE_NAME, client).describe()["problem"] == problem


def test_describe_says_a_running_gift_campaign_turns_it_off(tmp_path):
    """Reward campaigns: an order with a gift never gets the hidden voucher."""
    running = [True]
    client = merchant(Pos(offer()), code="TestAI2611")
    setting = HiddenVoucherSetting(
        tmp_path / FILE_NAME, client, campaign_running=lambda: running[0]
    )
    described = setting.describe()
    assert described["problem"] == "gift_campaign"
    assert described["code"] == "TestAI2611" and described["voucher"]["percent"] == 10
    assert setting.update("TestAI2611")["problem"] == "gift_campaign"
    running[0] = False
    assert setting.describe()["problem"] is None
    running[0] = True
    assert setting.update("")["problem"] == "off", "no code: nothing to turn off"

    def broken():
        raise RuntimeError("database locked")

    fresh = merchant(Pos(offer()), code="TestAI2611")
    unreadable = HiddenVoucherSetting(tmp_path / "other.json", fresh, campaign_running=broken)
    assert unreadable.describe()["problem"] is None, "Settings never fails on it"


def test_the_api_reports_a_running_campaign(tmp_path, monkeypatch):
    from trendcoffee.campaign_store import Campaigns

    svc, client = app_with(tmp_path, Pos(offer()))
    assert client.get("/api/kiosk/voucher", headers=STAFF).json()["problem"] is None
    monkeypatch.setenv("TREND_CAMPAIGNS", "1")
    (draft,) = svc.campaigns.list()["campaigns"]
    Campaigns(svc.store, gift_items=lambda: {"2f43d72362": {}, "b28f719e0f": {}}).act(
        draft["id"], "start"
    )
    assert client.get("/api/kiosk/voucher", headers=STAFF).json()["problem"] == "gift_campaign"
    monkeypatch.delenv("TREND_CAMPAIGNS")
    assert client.get("/api/kiosk/voucher", headers=STAFF).json()["problem"] is None


def test_describe_flags_an_environment_code_spelled_unlike_the_merchant(tmp_path):
    class AnyCase(Pos):
        def __call__(self, request):
            return httpx.Response(200, json={"result": offer("TestAI2611")})

    client = merchant(AnyCase(), code="testai2611")
    assert HiddenVoucherSetting(tmp_path / FILE_NAME, client).describe()["problem"] == "spelling"


def test_describe_when_the_saved_code_is_gone_or_the_merchant_is_down(tmp_path):
    gone = merchant(Pos(), code="TestAI")
    assert HiddenVoucherSetting(tmp_path / FILE_NAME, gone).describe() == {
        "code": "TestAI",
        "voucher": None,
        "problem": "not_found",
    }
    down = merchant(Pos(offer(), down=True), code="TestAI2611")
    assert HiddenVoucherSetting(tmp_path / FILE_NAME, down).describe()["problem"] == "unreachable"


@pytest.mark.parametrize("content", ["not json", "[]", '{"code": 5}', '{"code": "a\\nb"}'])
def test_an_unreadable_file_keeps_the_environment_code(tmp_path, content):
    path = tmp_path / FILE_NAME
    path.write_text(content)
    client = merchant(Pos(offer()), code="ENV1")
    HiddenVoucherSetting(path, client)
    assert client.voucher_code == "ENV1"


def test_a_new_code_applies_at_once_never_the_old_cached_offer(tmp_path):
    pos = Pos(offer("OLD1"), offer("TestAI2611"))
    client = merchant(pos, code="OLD1")
    placed = {
        "total_vnd": 35000,
        "lines": [{"item_id": "coffee", "quantity": 1}],
        "payment_method": "vietqr",
    }
    assert client.hidden_voucher(placed)["slug"] == offer("OLD1")["slug"]
    HiddenVoucherSetting(tmp_path / FILE_NAME, client).update("TestAI2611")
    assert client.hidden_voucher(placed)["slug"] == offer("TestAI2611")["slug"]
    asked = len(pos.asked)
    client.hidden_voucher(placed)
    assert len(pos.asked) == asked, "the new code's offer is cached like the old one was"


def test_the_lookup_sends_a_code_with_reserved_characters_whole():
    pos = Pos(offer("A+B&C"))
    client = merchant(pos, code="A+B&C")
    assert client.hidden_voucher({"total_vnd": 35000, "lines": [{"item_id": "coffee"}]})
    assert pos.asked == ["A+B&C"]


def app_with(tmp_path, pos, code="TestAI2611"):
    svc = Service(tmp_path / "test.db", merchant=merchant(pos, code=code))
    return svc, TestClient(create_app(service=svc, staff_token="staff-test-secret"))


def test_only_staff_can_read_or_change_the_hidden_voucher(tmp_path):
    svc, client = app_with(tmp_path, Pos(offer(), offer("TestAI3011")))
    for response in (
        client.get("/api/kiosk/voucher"),
        client.get("/api/kiosk/voucher", headers={"Authorization": "Bearer guess"}),
        client.put("/api/kiosk/voucher", json={"code": "TestAI3011"}),
    ):
        assert response.status_code == 403 and response.json() == {"error": "staff_forbidden"}
    read = client.get("/api/kiosk/voucher", headers=STAFF)
    assert read.status_code == 200 and read.json()["code"] == "TestAI2611"
    saved = client.put("/api/kiosk/voucher", json={"code": "TestAI3011"}, headers=STAFF)
    assert saved.status_code == 200 and saved.json()["code"] == "TestAI3011"
    assert svc.merchant.voucher_code == "TestAI3011"
    stored = json.loads((svc.store.path.parent / FILE_NAME).read_text())
    assert stored == {"code": "TestAI3011"}
    unknown = client.put("/api/kiosk/voucher", json={"code": "nope"}, headers=STAFF)
    assert unknown.status_code == 404 and unknown.json() == {"error": "voucher_not_found"}
    extra = client.put("/api/kiosk/voucher", json={"code": "x", "more": 1}, headers=STAFF)
    assert extra.status_code in (400, 422)


def test_a_restarted_api_uses_the_saved_code(tmp_path):
    pos = Pos(offer(), offer("TestAI3011"))
    _, client = app_with(tmp_path, pos)
    client.put("/api/kiosk/voucher", json={"code": "TestAI3011"}, headers=STAFF)
    svc, _ = app_with(tmp_path, pos, code="ENV1")
    assert svc.merchant.voucher_code == "TestAI3011"


def test_without_the_merchant_there_is_no_hidden_voucher_to_set(tmp_path):
    svc = Service(tmp_path / "test.db")
    client = TestClient(create_app(service=svc, staff_token="staff-test-secret"))
    response = client.get("/api/kiosk/voucher", headers=STAFF)
    assert response.status_code == 503 and response.json() == {"error": "merchant_disabled"}


def test_the_hidden_voucher_code_never_reaches_the_log(tmp_path, caplog):
    client = merchant(Pos(offer("Secret77")), code="ENV1")
    with caplog.at_level("DEBUG"):
        HiddenVoucherSetting(tmp_path / FILE_NAME, client).update("Secret77")
        HiddenVoucherSetting(tmp_path / FILE_NAME, client).describe()
    assert "Secret77" not in caplog.text
