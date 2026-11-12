"""The served kiosk page tells the browser whether the staff code prompt is on."""

import pytest
from fastapi.testclient import TestClient

from trendcoffee.api import create_app


def served_value(svc):
    page = TestClient(create_app(service=svc, staff_token="t")).get("/").text
    marker = 'name="staff-prompt" content="'
    assert marker in page
    return page.split(marker, 1)[1].split('"', 1)[0]


@pytest.mark.parametrize("value", ["off", "OFF", " off ", "0", "false", "no"])
def test_the_prompt_is_off_only_for_an_explicit_off_value(svc, monkeypatch, value):
    monkeypatch.setenv("TREND_STAFF_PROMPT", value)
    assert served_value(svc) == "off"


@pytest.mark.parametrize("value", [None, "", "on", "1", "yes", "maybe"])
def test_the_prompt_is_on_by_default_and_for_any_other_value(svc, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("TREND_STAFF_PROMPT", raising=False)
    else:
        monkeypatch.setenv("TREND_STAFF_PROMPT", value)
    assert served_value(svc) == "on"
