"""On-screen keyboard function keys: tab, caps and shift (2026-11-09 report)."""

import shutil
import threading
import time

import pytest
import uvicorn
from test_kiosk_runtime import FakeCodex

from trendcoffee.api import create_app
from trendcoffee.kiosk import InteractionHost

KEYBOARD = ".kiosk-keyboard-wrapper"


@pytest.fixture
def page(svc):
    from playwright.sync_api import expect, sync_playwright

    executable = shutil.which("chromium") or shutil.which("chromium-browser")
    if not executable:
        pytest.skip("Local Chromium required")
    host = InteractionHost(svc, codex=FakeCodex())
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(service=svc, kiosk_host=host), host="127.0.0.1", port=0, log_level="error"
        )
    )
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.02)
        assert server.started
        port = server.servers[0].sockets[0].getsockname()[1]
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable, args=["--no-sandbox"])
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 800})
                page.goto(f"http://127.0.0.1:{port}")
                expect(page.get_by_role("heading", name="Thực đơn")).to_be_visible()
                page.keyboard.press("Control+Alt+s")  # staff buttons start hidden
                yield page
            finally:
                browser.close()
    finally:
        server.should_exit = True
        worker.join(timeout=5)


def key(page, name):
    page.locator(f'{KEYBOARD} [data-skbtn="{name}"]').first.click()  # two shift keys


def open_keyboard(page):
    from playwright.sync_api import expect

    expect(page.get_by_role("heading", name="Thực đơn")).to_be_visible()
    field = page.locator("input[type=text], input:not([type]), textarea").first
    field.click()
    expect(page.locator(KEYBOARD)).to_be_visible()
    return field


def test_tab_types_no_tab_character(page):
    from playwright.sync_api import expect

    field = open_keyboard(page)
    key(page, "a")
    key(page, "{tab}")
    key(page, "b")
    expect(field).to_have_value("ab")


def test_caps_keeps_the_keyboard_and_the_text_and_types_capitals(page):
    from playwright.sync_api import expect

    field = open_keyboard(page)
    key(page, "a")
    key(page, "{lock}")
    expect(page.locator(KEYBOARD)).to_be_visible()
    expect(field).to_have_value("a")
    key(page, "B")
    key(page, "C")
    expect(field).to_have_value("aBC")  # caps stays on
    key(page, "{lock}")
    key(page, "d")
    expect(field).to_have_value("aBCd")


def test_shift_capitalises_one_letter_then_returns(page):
    from playwright.sync_api import expect

    field = open_keyboard(page)
    key(page, "a")
    key(page, "{shift}")
    expect(page.locator(KEYBOARD)).to_be_visible()
    expect(field).to_have_value("a")
    key(page, "B")
    key(page, "c")  # shift applies to one key only
    expect(field).to_have_value("aBc")


def test_caps_in_the_staff_code_prompt_keeps_the_typed_code(page):
    """The report's screens: caps in the staff code prompt closed the keyboard."""
    from playwright.sync_api import expect

    expect(page.get_by_role("heading", name="Thực đơn")).to_be_visible()
    page.get_by_role("button", name="Cài đặt").click()
    field = page.get_by_role("dialog").get_by_role("textbox")
    expect(field).to_be_focused()
    expect(page.locator(KEYBOARD)).to_be_visible()
    for name in ("1", "2", "{lock}", "A", "{tab}", "{shift}"):
        key(page, name)
        expect(page.locator(KEYBOARD)).to_be_visible()
    key(page, "b")
    expect(field).to_have_value("12Ab")
    expect(field).to_be_focused()
