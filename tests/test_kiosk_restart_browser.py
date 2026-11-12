"""After an API restart the kiosk page reconnects by itself (2026-11-10).

The page retried 0.5 s after its socket closed, while the API was still down; loading the audio
worklet from the API then failed, and that failure turned the microphone off for good: the page
never tried again, so the restarted API saw no request until someone pressed F5.
"""

import asyncio
import shutil
import socket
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


def serve(svc, port):
    host = InteractionHost(svc, codex=ConnectingCodex())
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(service=svc, kiosk_host=host), host="127.0.0.1", port=port, log_level="error"
        )
    )
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    for _ in range(250):
        if server.started:
            break
        time.sleep(0.02)
    assert server.started
    return host, server, worker


def stop(server, worker):
    server.should_exit = True
    worker.join(timeout=10)


def test_the_page_reconnects_after_the_api_restarts(svc):
    from playwright.sync_api import expect, sync_playwright

    executable = shutil.which("chromium") or shutil.which("chromium-browser")
    if not executable:
        pytest.skip("Local Chromium required")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    host, server, worker = serve(svc, port)
    try:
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
                page.goto(f"http://127.0.0.1:{port}/")
                expect(page.locator(".assistant-idle")).to_have_count(1)  # shortcut is mounted
                page.keyboard.press("Control+Alt+s")  # staff buttons start hidden
                begin = page.get_by_role("button", name="Bắt đầu nói", exact=True)
                expect(begin).to_be_visible(timeout=10000)
                assert host.controller is not None
                stop(server, worker)
                time.sleep(2.0)  # the page retries while the API is down
                host, server, worker = serve(svc, port)
                deadline = time.monotonic() + 25
                while host.controller is None and time.monotonic() < deadline:
                    page.wait_for_timeout(200)
                assert host.controller is not None, "the page never reconnected"
                expect(begin).to_be_visible(timeout=10000)
            finally:
                browser.close()
    finally:
        stop(server, worker)
