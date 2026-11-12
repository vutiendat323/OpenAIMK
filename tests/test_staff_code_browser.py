"""Staff-only actions ask for the staff code; Ctrl+Alt+S only hides or shows the buttons.

Opening Settings and turning the microphone on or off are for staff. The code is checked
against the server's staff token (a read-only staff endpoint), is kept only in the page until
it reloads, and is never stored. Ctrl+Alt+S is a separate display toggle and asks nothing.
"""

import shutil
import threading
import time
from contextlib import contextmanager

import pytest
import uvicorn
from test_kiosk_runtime import FakeCodex

from trendcoffee.api import create_app
from trendcoffee.kiosk import InteractionHost

CODE = "staff-test-secret"


@contextmanager
def kiosk_page(svc, staff_token, viewport=(1280, 800)):
    from playwright.sync_api import sync_playwright

    executable = shutil.which("chromium") or shutil.which("chromium-browser")
    if not executable:
        pytest.skip("Local Chromium required")
    host = InteractionHost(svc, codex=FakeCodex())
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(service=svc, kiosk_host=host, staff_token=staff_token),
            host="127.0.0.1",
            port=0,
            log_level="error",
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
                page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
                page.goto(f"http://127.0.0.1:{port}")
                # The shortcut listener exists only once the app has mounted: pressing right
                # after goto raced it and failed some of these tests at random.
                page.locator(".topbar, .assistant-idle").first.wait_for()
                page.keyboard.press("Control+Alt+s")  # staff buttons start hidden
                yield page
            finally:
                browser.close()
    finally:
        server.should_exit = True
        worker.join(timeout=5)


def settings(page):
    return page.get_by_role("button", name="Cài đặt", exact=True)


def prompt(page):
    return page.get_by_role("dialog", name="Mã nhân viên")


def enter(page, code):
    prompt(page).get_by_label("Mã nhân viên").fill(code)
    prompt(page).get_by_role("button", name="Mở").click()


def test_ctrl_alt_s_only_hides_and_shows_the_buttons(svc):
    from playwright.sync_api import expect

    with kiosk_page(svc, CODE) as page:
        expect(settings(page)).to_be_visible()
        page.keyboard.press("Control+Alt+s")
        expect(settings(page)).to_have_count(0)
        expect(page.locator(".assistant-controls")).to_have_count(0)
        page.keyboard.press("Control+Alt+s")
        expect(settings(page)).to_be_visible()
        expect(page.locator(".assistant-controls")).to_be_visible()
        expect(prompt(page)).to_have_count(0)  # no staff code for the display toggle


def test_settings_opens_only_after_the_staff_code_until_the_page_reloads(svc):
    from playwright.sync_api import expect

    with kiosk_page(svc, CODE) as page:
        settings_dialog = page.locator(".settings-dialog")
        settings(page).click()
        expect(prompt(page)).to_be_visible()
        expect(settings_dialog).to_have_count(0)

        enter(page, "wrong")
        expect(prompt(page)).to_contain_text("Mã nhân viên không đúng.")
        expect(settings_dialog).to_have_count(0)

        enter(page, CODE)
        expect(prompt(page)).to_have_count(0)
        expect(settings_dialog).to_be_visible()  # the action the staff asked for goes on
        page.keyboard.press("Escape")
        expect(settings_dialog).to_have_count(0)

        settings(page).click()  # verified until the page reloads
        expect(settings_dialog).to_be_visible()
        expect(prompt(page)).to_have_count(0)
        page.keyboard.press("Escape")

        page.reload()
        expect(settings(page)).to_have_count(0)  # hidden again after a reload
        page.keyboard.press("Control+Alt+s")
        settings(page).click()
        expect(prompt(page)).to_be_visible()
        prompt(page).get_by_role("button", name="Hủy").click()
        expect(prompt(page)).to_have_count(0)
        expect(settings_dialog).to_have_count(0)


def test_the_microphone_button_asks_for_the_staff_code(svc):
    from playwright.sync_api import expect

    with kiosk_page(svc, CODE) as page:
        page.get_by_role("button", name="Bật micro").click()
        expect(prompt(page)).to_be_visible()
        prompt(page).get_by_role("button", name="Hủy").click()
        expect(prompt(page)).to_have_count(0)
        expect(page.get_by_role("button", name="Bật micro")).to_be_visible()  # still off


def test_without_a_server_staff_token_settings_stay_closed(svc):
    from playwright.sync_api import expect

    with kiosk_page(svc, "") as page:
        settings(page).click()
        enter(page, "anything")
        expect(prompt(page)).to_contain_text("TREND_STAFF_TOKEN")
        expect(page.locator(".settings-dialog")).to_have_count(0)


COVERED = """() => [...document.querySelectorAll(
    '.staff-unlock input, .staff-unlock button, .staff-unlock [role=alert]')]
  .filter(e => {
    const r = e.getBoundingClientRect()
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)
    return !e.contains(hit)
  })
  .map(e => e.outerHTML.slice(0, 40))"""


@pytest.mark.parametrize("width,height", [(1080, 1920), (1280, 800), (667, 375)])
def test_the_prompt_stays_clear_of_the_on_screen_keyboard(svc, width, height):
    """2026-11-08 at 667x375: the keyboard covered the whole prompt, then (with an error
    line) its Cancel button."""
    from playwright.sync_api import expect

    with kiosk_page(svc, CODE, (width, height)) as page:
        keyboard = page.locator(".kiosk-keyboard-wrapper")
        settings(page).click()
        field = prompt(page).get_by_label("Mã nhân viên")
        field.click()  # opens the on-screen keyboard
        expect(keyboard).to_be_visible()
        keyboard.locator('[data-skbtn="1"]').click()
        expect(field).to_have_value("1")  # typed on the on-screen keyboard: "Mở" is enabled
        page.wait_for_timeout(300)  # the keyboard slides in
        assert page.evaluate(COVERED) == []

        prompt(page).get_by_role("button", name="Mở").click()  # wrong code: an error line
        expect(prompt(page).get_by_role("alert")).to_be_visible()
        field.click()
        expect(keyboard).to_be_visible()
        keyboard.locator('[data-skbtn="1"]').click()
        page.wait_for_timeout(300)
        assert page.evaluate(COVERED) == []


def test_ctrl_alt_s_hides_and_shows_both_buttons_on_the_fullscreen_assistant(svc):
    """2026-11-09: the idle (fullscreen) assistant's "Tắt micro" and "Bắt đầu nói" follow it too."""
    import asyncio

    from playwright.sync_api import expect, sync_playwright

    executable = shutil.which("chromium") or shutil.which("chromium-browser")
    if not executable:
        pytest.skip("Local Chromium required")

    class ConnectingCodex(FakeCodex):
        async def create_thread(self, *args):
            await asyncio.Event().wait()

    host = InteractionHost(svc, codex=ConnectingCodex())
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
            browser = p.chromium.launch(
                executable_path=executable,
                args=[
                    "--no-sandbox",
                    "--use-fake-ui-for-media-stream",
                    "--use-fake-device-for-media-stream",
                ],
            )
            try:
                page = browser.new_page(
                    viewport={"width": 1224, "height": 946}, permissions=["microphone", "camera"]
                )
                page.goto(f"http://127.0.0.1:{port}/")
                begin = page.get_by_role("button", name="Bắt đầu nói", exact=True)
                disarm = page.get_by_role("button", name="Tắt micro", exact=True)
                expect(page.locator(".assistant-idle")).to_have_count(1)
                page.keyboard.press("Control+Alt+s")  # staff buttons start hidden
                expect(begin).to_be_visible()
                expect(disarm).to_be_visible()
                page.keyboard.press("Control+Alt+s")
                expect(begin).to_have_count(0)
                expect(disarm).to_have_count(0)
                expect(page.locator(".assistant-idle")).to_have_count(1)  # still fullscreen
                assert not host.active  # the shortcut does not start a guest session
                page.keyboard.press("Control+Alt+s")
                expect(begin).to_be_visible()
                expect(disarm).to_be_visible()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        worker.join(timeout=5)


def test_with_the_prompt_turned_off_only_ctrl_alt_s_guards_the_buttons(svc, monkeypatch):
    """TREND_STAFF_PROMPT=off (temporary): Settings and the microphone open without a code,
    Ctrl+Alt+S still hides and shows them, and the staff HTTP routes keep their token."""
    from playwright.sync_api import expect

    monkeypatch.setenv("TREND_STAFF_PROMPT", "off")
    with kiosk_page(svc, CODE) as page:
        settings(page).click()
        expect(page.locator(".settings-dialog")).to_be_visible()
        expect(prompt(page)).to_have_count(0)
        page.get_by_role("button", name="Đóng", exact=True).click()
        page.keyboard.press("Control+Alt+s")
        expect(settings(page)).to_have_count(0)
        expect(page.locator(".assistant-controls")).to_have_count(0)
        page.keyboard.press("Control+Alt+s")
        expect(settings(page)).to_be_visible()
        expect(page.locator(".assistant-controls")).to_be_visible()
        status = page.request.get(page.url + "api/staff/metrics").status
        assert status in (401, 403)  # the token still guards staff routes


@pytest.mark.parametrize("value", ["", "on", "yes", "OFF-ish"])
def test_the_prompt_stays_on_unless_it_is_explicitly_off(svc, monkeypatch, value):
    from playwright.sync_api import expect

    monkeypatch.setenv("TREND_STAFF_PROMPT", value)
    with kiosk_page(svc, CODE) as page:
        settings(page).click()
        expect(prompt(page)).to_be_visible()
