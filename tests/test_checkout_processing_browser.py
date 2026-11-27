"""Checkout wait screen is confined to the drawer for touch and agent orders."""

import asyncio
import shutil
import threading
import time

import pytest
import uvicorn
from test_kiosk_runtime import FakeCodex

from trendcoffee.api import create_app
from trendcoffee.kiosk import InteractionHost
from trendcoffee.service import ServiceError


@pytest.mark.parametrize("channel", ["http", "agent", "voice_touch"])
@pytest.mark.parametrize("width,fails", [(1440, False), (375, False), (1440, True)])
def test_checkout_wait_screen(svc, monkeypatch, tmp_path, channel, width, fails):
    from playwright.sync_api import expect, sync_playwright

    executable = shutil.which("chromium") or shutil.which("chromium-browser")
    if not executable:
        pytest.skip("Local Chromium required")
    entered, release = threading.Event(), threading.Event()
    original = svc.checkout
    submissions = []

    def checkout(*args, **kwargs):
        submissions.append(1)
        entered.set()
        assert release.wait(15)
        if fails:
            raise ServiceError("merchant_unreachable", 502)
        return original(*args, **kwargs)

    monkeypatch.setattr(svc, "checkout", checkout)
    monkeypatch.setenv("TREND_STAFF_PROMPT", "off")
    host = InteractionHost(svc, codex=FakeCodex()) if channel != "http" else None
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(service=svc, kiosk_host=host),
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
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=executable,
                args=[
                    "--no-sandbox",
                    "--use-fake-ui-for-media-stream",
                    "--use-fake-device-for-media-stream",
                ],
            )
            try:
                page = browser.new_page(
                    viewport={"width": width, "height": 900},
                    permissions=["microphone", "camera"],
                )
                page.set_default_timeout(5000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{port}")
                if host:
                    expect(page.locator(".assistant-idle")).to_be_visible()
                    asyncio.run_coroutine_threadsafe(host.begin(manual=True), host.loop).result(5)
                page.get_by_role("button", name="Xem Cà phê sữa", exact=True).click()
                page.locator(".product-add").get_by_role("button", name="Thêm vào giỏ").click()
                page.locator(".header-cart").click()
                takeaway = page.get_by_role("button", name="Mang đi", exact=True)
                takeaway.click()
                expect(takeaway).to_have_attribute("aria-pressed", "true")
                page.get_by_role("button", name="Đóng thanh bên", exact=True).last.click()
                panel = page.locator("#checkout-panel")
                expect(panel).to_be_hidden()
                if channel == "agent":
                    future = asyncio.run_coroutine_threadsafe(
                        host._tool("kiosk_checkout", {}), host.loop
                    )
                else:
                    page.locator(".checkout-dock-action").click()
                assert entered.wait(5)
                processing = panel.get_by_role("status")
                expect(processing).to_contain_text("Xin vui lòng chờ!")
                expect(panel).to_have_attribute("aria-busy", "true")
                expect(panel.locator(".kfc-cart, .sidebar-navigation")).to_have_count(0)
                expect(page.locator(".menu-workspace")).to_have_attribute("inert", "")
                expect(page.locator(".product-photo").first).to_have_css("opacity", "1")
                expect(page.locator(".checkout-dock-action")).to_have_css("opacity", "1")
                page.keyboard.press("Escape")
                expect(processing).to_be_visible()
                page.locator(".checkout-dock-action").evaluate("button => button.click()")
                assert len(submissions) == 1
                # A complete white wait screen fits inside the sidebar at desktop and mobile widths.
                page.wait_for_function(
                    "() => document.querySelector('#checkout-panel').getBoundingClientRect().right <= innerWidth + 1"
                )
                assert processing.bounding_box()["width"] <= panel.bounding_box()["width"]
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(tmp_path / f"checkout-wait-{channel}-{width}.png"))
                release.set()
                if channel == "agent":
                    if fails:
                        with pytest.raises(ServiceError):
                            future.result(5)
                    else:
                        future.result(5)
                expect(processing).to_have_count(0)
                expect(panel).to_have_attribute("aria-busy", "false")
                if fails:
                    expect(panel.get_by_role("alert")).to_contain_text("Chưa kết nối được với quán")
                    expect(panel.locator(".kfc-cart")).to_be_visible()
                    expect(page.locator(".checkout-dock-action")).to_be_enabled()
                else:
                    expect(panel.locator(".checkout-result")).to_be_visible()
                assert not errors, errors
            finally:
                release.set()
                browser.close()
    finally:
        release.set()
        server.should_exit = True
        worker.join(5)
        assert not worker.is_alive()
