"""Staff buttons (Settings, microphone on/off, start talking) start hidden on every page load.

User request 2026-11-10: hidden by default; Ctrl+Alt+S shows them, and a reload hides them again
(the choice is no longer remembered in the browser).
"""

import asyncio
import shutil
import threading
import time

import pytest
import uvicorn
from test_kiosk_runtime import FakeCodex

from trendcoffee.api import create_app
from trendcoffee.kiosk import InteractionHost


class ConnectingCodex(FakeCodex):
    async def create_thread(self, *args):
        await asyncio.Event().wait()


def test_staff_buttons_start_hidden_and_hide_again_after_a_reload(svc):
    from playwright.sync_api import expect, sync_playwright

    executable = shutil.which("chromium") or shutil.which("chromium-browser")
    if not executable:
        pytest.skip("Local Chromium required")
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
                page = browser.new_page(permissions=["microphone", "camera"])
                # A browser that had shown them before this change.
                page.add_init_script("localStorage.setItem('trendcoffee.settingsButton', 'shown')")
                page.goto(f"http://127.0.0.1:{port}/")
                settings = page.get_by_role("button", name="Cài đặt", exact=True)
                begin = page.get_by_role("button", name="Bắt đầu nói", exact=True)
                disarm = page.get_by_role("button", name="Tắt micro", exact=True)
                expect(page.locator(".assistant-idle")).to_have_count(1)  # the voice is ready
                for button in (settings, begin, disarm):
                    expect(button).to_have_count(0)
                page.keyboard.press("Control+Alt+s")
                expect(begin).to_be_visible()
                expect(disarm).to_be_visible()
                page.reload()
                expect(page.locator(".assistant-idle")).to_have_count(1)
                for button in (settings, begin, disarm):
                    expect(button).to_have_count(0)
            finally:
                browser.close()
    finally:
        server.should_exit = True
        worker.join(timeout=5)
