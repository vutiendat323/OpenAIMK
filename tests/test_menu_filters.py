"""Price and category questions are answered by one filtered menu read.

2026-11-07: a category question searched by keyword ("trà") returned at most three
suggestions, and price questions ("món nào dưới 40 nghìn", "rẻ nhất") had no tool support,
so Codex reasoned over the whole snapshot in extra steps and could miss items. Structured
filters return every matching item, ordered by price when asked, and the screen shows them.
"""

import asyncio
import json
import sys
from pathlib import Path

import pytest
from test_kiosk_runtime import FakeCodex
from test_menu_batch import catalog as catalog_fixture

from trendcoffee.codex_voice import INSTRUCTIONS, compact_catalog
from trendcoffee.kiosk import TOOLS, InteractionHost, menu_for_codex
from trendcoffee.service import ServiceError


@pytest.fixture
def catalog(svc):
    return catalog_fixture.__wrapped__(svc)


def categories(result):
    return {item["category"] for item in result["items"]}


@pytest.mark.parametrize("name", ["trà", "món trà", "Món Trà", "tra", "tea", "a87d969ab5"])
def test_a_category_returns_every_item_in_it_not_three_suggestions(catalog, name):
    result = catalog.menu_search(category=name)
    assert categories(result) == {"món trà"}
    assert len(result["items"]) == 17
    assert result["filters"]["category"] == "món trà"


@pytest.mark.parametrize(
    ("name", "expected"),
    [("cà phê", "cà phê"), ("cafe", "cà phê"), ("bánh", "món bánh"), ("sinh tố", "sinh tố")],
)
def test_every_published_category_can_be_named_the_way_guests_say_it(catalog, name, expected):
    assert categories(catalog.menu_search(category=name)) == {expected}


def test_a_price_ceiling_returns_every_item_at_or_under_it_cheapest_first(catalog):
    result = catalog.menu_search(max_price_vnd=40000, sort="price_asc")
    prices = [item["price_vnd"] for item in result["items"]]
    assert prices and all(price <= 40000 for price in prices)
    assert prices == sorted(prices)
    every = [i for i in catalog.menu() if i["price_vnd"] <= 40000]
    assert len(prices) == len(every)


def test_most_expensive_first_and_a_price_floor(catalog):
    result = catalog.menu_search(min_price_vnd=60000, sort="price_desc")
    prices = [item["price_vnd"] for item in result["items"]]
    assert prices and min(prices) >= 60000
    assert prices == sorted(prices, reverse=True)


def test_category_and_price_combine(catalog):
    result = catalog.menu_search(category="cà phê", max_price_vnd=40000, sort="price_asc")
    assert categories(result) == {"cà phê"}
    assert all(item["price_vnd"] <= 40000 for item in result["items"])
    assert result["items"][0]["name"] == "Cà phê đen"


def test_a_named_drink_can_be_searched_inside_a_category(catalog):
    result = catalog.menu_search(queries=["đào"], category="trà")
    assert "Trà vải đào" in {item["name"] for item in result["items"]}
    assert categories(result) == {"món trà"}


def test_an_unknown_category_is_reported_with_the_real_categories(catalog):
    result = catalog.menu_search(category="bia")
    assert result["items"] == []
    assert result["unknown_category"] == "bia"
    assert {c["name"] for c in result["categories"]} == {
        "cà phê",
        "món bánh",
        "món trà",
        "sinh tố",
    }


def test_no_item_in_a_price_range_is_an_empty_answer_not_an_error(catalog):
    result = catalog.menu_search(max_price_vnd=1000)
    assert result["items"] == [] and result["filters"]["max_price_vnd"] == 1000


@pytest.mark.parametrize(
    "filters",
    [
        {"max_price_vnd": -1},
        {"min_price_vnd": True},
        {"max_price_vnd": "40k"},
        {"min_price_vnd": 50000, "max_price_vnd": 40000},
        {"sort": "name"},
        {"category": ""},
        {"category": "x" * 101},
        {"categories": []},
        {"categories": [""]},
        {"categories": ["x" * 101]},
        {"categories": "trà"},
        {"categories": ["trà"] * 21},
        {"categories": [123]},
    ],
)
def test_malformed_filters_are_rejected(catalog, filters):
    with pytest.raises(ServiceError):
        catalog.menu_search(**filters)


def test_the_voice_tool_offers_the_filters():
    (menu,) = [tool for tool in TOOLS if tool["name"] == "kiosk_menu"]
    properties = menu["inputSchema"]["properties"]
    assert {"category", "categories", "min_price_vnd", "max_price_vnd", "sort"} <= set(properties)


def test_the_kiosk_shows_exactly_the_filtered_items(catalog):
    async def run():
        events = []

        async def send(event):
            events.append(event)

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        try:
            tool, _ = host.codex.callbacks[host.thread_id]
            events.clear()
            result = await tool(
                {
                    "tool": "kiosk_menu",
                    "arguments": {"category": "trà", "max_price_vnd": 50000},
                    "callId": "f1",
                }
            )
            (view,) = [e for e in events if e["type"] == "view"]
            assert view["item_ids"] == [item["id"] for item in result["items"]]
            assert len(view["item_ids"]) >= 1
            assert host.cart == []
        finally:
            await host.close()

    asyncio.run(run())


def test_the_mcp_menu_tool_accepts_the_filters(catalog):
    from mcp import Client, StdioServerParameters

    async def run():
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "trendcoffee", "mcp", "--db", str(catalog.store.path)],
            env={"TREND_MERCHANT_ENABLED": "0"},
        )
        async with Client(server) as client:
            result = (
                await client.call_tool("get_menu", {"category": "sinh tố", "sort": "price_desc"})
            ).structured_content
            assert {item["category"] for item in result["items"]} == {"sinh tố"}
            prices = [item["price_vnd"] for item in result["items"]]
            assert prices == sorted(prices, reverse=True)

    asyncio.run(run())


def test_multiple_categories_return_all_items_from_every_named_category(catalog):
    result = catalog.menu_search(categories=["sinh tố", "cà phê"])
    assert categories(result) == {"sinh tố", "cà phê"}
    assert result["filters"]["categories"] == ["sinh tố", "cà phê"]
    expected = {item["id"] for item in catalog.menu() if item["category"] in {"sinh tố", "cà phê"}}
    assert {item["id"] for item in result["items"]} == expected


def test_multiple_categories_combine_with_price_and_sort(catalog):
    result = catalog.menu_search(
        categories=["cà phê", "bánh"], max_price_vnd=50000, sort="price_asc"
    )
    assert categories(result) <= {"cà phê", "món bánh"}
    assert result["items"]
    prices = [item["price_vnd"] for item in result["items"]]
    assert all(price <= 50000 for price in prices)
    assert prices == sorted(prices)


def test_multiple_categories_keep_matched_items_and_report_unknown_ones(catalog):
    result = catalog.menu_search(categories=["cà phê", "bia"])
    assert categories(result) == {"cà phê"}
    assert result["unknown_categories"] == ["bia"]


def test_all_unknown_categories_return_empty_with_real_categories(catalog):
    result = catalog.menu_search(categories=["bia", "sữa chua"])
    assert result["items"] == []
    assert result["unknown_categories"] == ["bia", "sữa chua"]
    assert {c["name"] for c in result["categories"]} == {
        "cà phê",
        "món bánh",
        "món trà",
        "sinh tố",
    }


def test_kiosk_menu_with_multiple_categories_emits_one_view_with_all_items(catalog):
    async def run():
        events = []

        async def send(event):
            events.append(event)

        host = InteractionHost(catalog, codex=FakeCodex())
        await host.attach(catalog.new_session(), send)
        await host.begin(manual=True)
        try:
            tool, _ = host.codex.callbacks[host.thread_id]
            events.clear()
            result = await tool(
                {
                    "tool": "kiosk_menu",
                    "arguments": {"categories": ["sinh tố", "món bánh"]},
                    "callId": "f-multi",
                }
            )
            (view,) = [e for e in events if e["type"] == "view"]
            assert view["view"] == "menu"
            assert view["item_ids"] == [item["id"] for item in result["items"]]
            assert {item["category"] for item in result["items"]} == {"sinh tố", "món bánh"}
        finally:
            await host.close()

    asyncio.run(run())


def test_mcp_get_menu_accepts_multiple_categories(catalog):
    from mcp import Client, StdioServerParameters

    async def run():
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "trendcoffee", "mcp", "--db", str(catalog.store.path)],
            env={"TREND_MERCHANT_ENABLED": "0"},
        )
        async with Client(server) as client:
            result = (
                await client.call_tool("get_menu", {"categories": ["sinh tố", "cà phê"]})
            ).structured_content
            assert {item["category"] for item in result["items"]} == {"sinh tố", "cà phê"}

    asyncio.run(run())


def test_the_menu_snapshot_keeps_every_item_and_drops_only_repeated_fields(catalog):
    items = catalog.menu()
    items[0] = {**items[0], "availability": "sold_out"}
    text = compact_catalog(items)
    legend, body = text.split("\n")
    data = json.loads(body)
    assert [row["id"] for row in data] == [item["id"] for item in items]
    assert all(row["price_vnd"] == item["price_vnd"] for row, item in zip(data, items, strict=True))
    assert data[0]["availability"] == "sold_out", "a sold-out item stays marked"
    assert '"availability":"unknown"' not in text and '"stale":false' not in text
    # The single published size is stated once instead of on all 51 items.
    assert '"options"' not in body
    assert "tiêu chuẩn" in legend
    old = json.dumps(
        [
            {
                k: i[k]
                for k in (
                    "id",
                    "name",
                    "category",
                    "description",
                    "price_vnd",
                    "options",
                    "availability",
                    "stale",
                )
                if k in i
            }
            for i in items
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    assert len(text) < 0.75 * len(old)


# 2026-11-14 rollouts: "món bán chạy" and "các món mới" got "chưa có thông tin" because neither the
# snapshot nor kiosk_menu results carried the merchant's is_top_sell / is_new flags.
def test_the_menu_snapshot_marks_best_sellers_and_new_items(catalog):
    items = catalog.menu()
    items[0] = {**items[0], "is_top_sell": True, "is_new": False}
    items[1] = {**items[1], "is_top_sell": False, "is_new": True}
    legend, body = compact_catalog(items).split("\n")
    data = json.loads(body)
    assert data[0]["top_sell"] is True and "new" not in data[0]
    assert data[1]["new"] is True and "top_sell" not in data[1]
    assert all("top_sell" not in row and "new" not in row for row in data[2:])
    assert "top_sell" in legend and "new" in legend


def test_menu_results_for_codex_keep_only_set_best_seller_and_new_flags():
    result = {
        "items": [
            {"id": "a", "name": "A", "is_top_sell": True, "is_new": False},
            {"id": "b", "name": "B", "is_top_sell": False, "is_new": True},
            {"id": "c", "name": "C", "is_top_sell": False, "is_new": False},
        ]
    }
    slim = menu_for_codex(result)["items"]
    assert slim[0] == {"id": "a", "name": "A", "is_top_sell": True}
    assert slim[1] == {"id": "b", "name": "B", "is_new": True}
    assert slim[2] == {"id": "c", "name": "C"}


def test_instructions_answer_best_sellers_and_new_items_from_the_menu_flags():
    assert "top_sell" in INSTRUCTIONS and "new=true" in INSTRUCTIONS
    assert "never kiosk_knowledge" in INSTRUCTIONS
    # Speech recognition writes "bán chạy" as "bán chay"/"bánh chay" (2026-11-11, 2026-11-14).
    assert "bán chay" in INSTRUCTIONS


# 2026-11-19 menu knowledge (docs/superpowers/specs/2026-11-19-menu-knowledge-design.md).
def _fixture_rows():
    path = Path(__file__).parent / "fixtures" / "menu-2026-11-19.json"
    return json.loads(path.read_text())


def test_snapshot_with_empty_knowledge_differs_only_by_alcohol():
    rows = _fixture_rows()
    plain = [row for row in rows if row["name"].strip() != "Coffee Trend"]
    plain = [row for row in plain if "rum" not in row["description"]]
    plain = [row for row in plain if "Baileys" not in row["description"]]
    empty = {"synonyms": [], "items": {}, "reviewed": set()}
    assert compact_catalog(plain, empty) == compact_catalog(plain) == compact_catalog(plain, None)
    legend, body = compact_catalog(rows).split("\n")
    data = {row["name"].strip(): row for row in json.loads(body)}
    assert data["Coffee Trend"]["alcohol"] == "Baileys"
    assert data["Tiramisu Choco Đá Xay"]["alcohol"] == "rum"
    assert "alcohol" not in data["Cà Phê Đen"]
    assert "never 'no'" in legend


def test_snapshot_rows_carry_applying_knowledge():
    rows = _fixture_rows()
    matcha = next(row for row in rows if row["name"] == "Matcha Đá Xay")
    black = next(row for row in rows if row["name"] == "Cà Phê Đen")
    knowledge = {
        "synonyms": [],
        "reviewed": set(),
        "items": {
            matcha["product_id"]: {
                "name": matcha["name"],
                "description": matcha["description"],
                "vi": "Matcha xay với đá, phủ kem tươi",
                "has": ["matcha", "kem tươi"],
                "marks": {"tea": True, "milk": True, "sweet": "ngọt", "serve": "đá xay"},
                "aliases": ["matcha xay"],
                "old_names": ["Matcha cũ"],
            },
            black["product_id"]: {"name": "Cà phê đen cũ", "description": "", "vi": "x"},
        },
    }
    legend, body = compact_catalog(rows, knowledge).split("\n")
    data = {row["name"].strip(): row for row in json.loads(body)}
    row = data["Matcha Đá Xay"]
    assert row["vi"] == "Matcha xay với đá, phủ kem tươi"
    assert row["has"] == ["matcha", "kem tươi"]
    assert row["tea"] is row["milk"] is True
    # Aliases stay out of the snapshot (final review 2026-11-19: has is the fuller fact and the
    # token budget fits one of the two); kiosk_menu's name matching reads them.
    assert (row["sweet"], row["serve"]) == ("ngọt", "đá xay") and "alias" not in row
    assert "description" not in row and "Matcha cũ" not in body
    assert data["Cà Phê Đen"]["description"] == black["description"]
    assert "vi" not in data["Cà Phê Đen"]
    assert "a missing field is unknown, never 'no'" in legend
