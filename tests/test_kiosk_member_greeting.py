"""The menu greets a known member with their points and Xu (owner, 2026-11-28)."""

import asyncio

from test_kiosk_loyalty import MEMBER, host_for, with_member
from test_kiosk_vouchers import PHONE, act


def test_the_snapshot_carries_the_member_xu(svc):
    async def run():
        for member, xu in (({**MEMBER, "xu": 50000}, 50000), (MEMBER, None)):
            with_member(svc, member)
            host = host_for(svc)
            await host._tool("kiosk_cart", {"action": "add", "item_id": "coffee", "quantity": 1})
            await act(host, type="member_phone", value=PHONE)
            assert host.snapshot()["member"].get("xu") == xu

    asyncio.run(run())
