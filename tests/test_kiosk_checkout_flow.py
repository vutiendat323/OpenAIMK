"""An order-required payment read must retain the real pending cart for reasoning."""

import asyncio
import threading

import pytest
from test_kiosk_runtime import FakeCodex

from trendcoffee.kiosk import InteractionHost
from trendcoffee.service import ServiceError


@pytest.mark.parametrize("connected", [False, True])
def test_payment_without_order_returns_pending_cart_without_placing_it(svc, connected):
    async def run():
        svc.merchant = object() if connected else None  # No order/payment HTTP call is needed.
        host = InteractionHost(svc, codex=FakeCodex())
        host.token = svc.new_session()
        host.active, host.generation = True, 1
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
        await host._tool("kiosk_fulfillment", {"fulfillment": "takeaway"})
        before = host.snapshot()
        result = await host._tool("kiosk_payment", {})
        assert result["payment"]["status"] == "order_required"
        assert result["payment_connected"] is connected
        assert result["pending_cart"] == before
        assert result["pending_cart"]["cart"][0]["item"]["id"] == "coffee"
        assert result["pending_cart"]["fulfillment"] == "takeaway"
        assert host.snapshot() == before
        assert svc.progress(host.token)["orders"] == []
        assert not result["qr_available"]

    asyncio.run(run())


@pytest.mark.parametrize("fails", [False, True])
def test_checkout_reports_processing_until_the_order_or_error_is_known(svc, monkeypatch, fails):
    async def run():
        events = []
        entered, release = threading.Event(), threading.Event()
        original = svc.checkout

        def checkout(*args, **kwargs):
            entered.set()
            assert release.wait(5)
            if fails:
                raise ServiceError("merchant_unreachable", 502)
            return original(*args, **kwargs)

        monkeypatch.setattr(svc, "checkout", checkout)
        host = InteractionHost(svc, codex=FakeCodex())
        host.token = svc.new_session()
        host.active, host.generation = True, 1

        async def send(event):
            events.append(event)

        host.send = send
        await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee"})
        await host._tool("kiosk_fulfillment", {"fulfillment": "takeaway"})
        await host._tool("kiosk_checkout", {"hold": True})
        assert not any(event["type"] == "checkout" for event in events)
        task = asyncio.create_task(host._tool("kiosk_checkout", {}))
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            processing = [event for event in events if event["type"] == "checkout"]
            assert len(processing) == 1 and processing[0]["pending"] is True
        finally:
            release.set()
        if fails:
            with pytest.raises(ServiceError, match="merchant_unreachable"):
                await task
            assert host.cart, "A rejected order stays available to correct or retry"
        else:
            await task
            assert events[-2]["type"] == "order"
        assert events[-1]["type"] == "checkout" and events[-1]["pending"] is False
        assert events[-1].get("error") == ("merchant_unreachable" if fails else None)

    asyncio.run(run())
