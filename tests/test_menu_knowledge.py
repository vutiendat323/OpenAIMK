"""Item knowledge for Codex: the knowledge files, matching, alcohol and ingredient search."""

import json
from pathlib import Path

import pytest

from trendcoffee import menu_knowledge as mk

FIXTURE = Path(__file__).parent / "fixtures" / "menu-2026-11-19.json"
EMPTY = {"synonyms": [], "distinct": [], "items": {}, "candidates": {}, "reviewed": set()}


@pytest.fixture
def rows():
    return json.loads(FIXTURE.read_text())


def by_name(rows, name):
    return next(row for row in rows if row["name"].strip() == name)


def entry(row, **fields):
    return {"name": row["name"], "description": row["description"], **fields}


def write(path, data):
    path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
    return path


def test_no_paths_missing_and_invalid_files_are_empty(tmp_path):
    assert mk.load() == EMPTY
    assert mk.load(tmp_path / "missing.json") == EMPTY
    assert mk.load(write(tmp_path / "a.json", "{")) == EMPTY
    assert mk.load(write(tmp_path / "b.json", {"schema_version": 2, "items": {}})) == EMPTY


def test_invalid_entry_is_dropped_others_kept(tmp_path, rows):
    matcha = by_name(rows, "Matcha Đá Xay")
    data = {
        "schema_version": 1,
        "items": {
            matcha["product_id"]: entry(matcha, has=["matcha"]),
            "bad": entry(matcha, has="matcha"),
        },
    }
    loaded = mk.load(write(tmp_path / "k.json", data))
    assert list(loaded["items"]) == [matcha["product_id"]]


def test_reviewed_entry_wins_over_auto(tmp_path, rows):
    matcha = by_name(rows, "Matcha Đá Xay")
    pid = matcha["product_id"]
    reviewed = write(
        tmp_path / "r.json", {"schema_version": 1, "items": {pid: entry(matcha, vi="duyệt")}}
    )
    auto = write(tmp_path / "a.json", {"schema_version": 1, "items": {pid: entry(matcha, vi="tự")}})
    knowledge = mk.load(reviewed, auto)
    assert mk.applying(knowledge, rows)[matcha["id"]]["vi"] == "duyệt"
    assert knowledge["reviewed"] == {pid}


def test_entry_applies_only_to_unchanged_item(rows):
    matcha = by_name(rows, "Matcha Đá Xay")
    pid, ident = matcha["product_id"], matcha["id"]

    def applies(**changes):
        knowledge = {**EMPTY, "items": {pid: {**entry(matcha, vi="x"), **changes}}}
        return ident in mk.applying(knowledge, rows)

    assert applies()
    assert applies(name="  MATCHA ĐÁ XAY ", description=matcha["description"].upper() + " ")
    assert not applies(name="Matcha Đá Xay Mới")
    assert not applies(description="Matcha powder and ice.")


@pytest.mark.parametrize(
    "name,description,category,expected",
    [
        ("Coffee Trend", None, None, "Baileys"),
        ("Tiramisu Choco Đá Xay", None, None, "rum"),
        ("Bia Tiger", "", "bia/ rượu vang", "bia/ rượu vang"),
        ("Rượu vang đỏ", "", "món ăn", "Rượu"),
        ("Trà Kiwi vàng", "Green tea and golden kiwi", "món trà", None),
        ("Sinh tố xoài vàng", "Ice, mango", "sinh tố", None),
        ("Root beer float", "root beer and ice cream", "sinh tố", None),
        ("Fruit cocktail", "Mixed fruit cocktail", "sinh tố", None),
        ("Drum cake", "A drum shaped cake", "món bánh", None),
        ("Ginger tea", "Ginger and honey", "món trà", None),
        ("Cà Phê Đen", None, None, None),
    ],
)
def test_alcohol_marks(rows, name, description, category, expected):
    known = next((row for row in rows if row["name"].strip() == name), None)
    item = dict(known) if known else {"name": name}
    if description is not None:
        item["description"] = description
    if category is not None:
        item["category"] = category
    assert mk.alcohol(item) == expected


def test_ingredient_search_vi_and_en_same_items(rows):
    matcha = by_name(rows, "Matcha Đá Xay")
    knowledge = {
        **EMPTY,
        "synonyms": [["kem tươi", "whipped cream"]],
        "items": {matcha["product_id"]: entry(matcha, has=["matcha", "kem tươi"])},
    }
    expected = {
        by_name(rows, name)["id"]
        for name in ("Matcha Đá Xay", "Dâu Kem Đá Xay", "Tiramisu Choco Đá Xay")
    }
    vi, _ = mk.ingredient_search(rows, knowledge, "kem tươi")
    en, _ = mk.ingredient_search(rows, knowledge, "Whipped Cream")
    assert set(vi) == set(en) >= expected


def test_ingredient_search_whole_words(rows):
    shake = {
        "id": "shake",
        "name": "Shake",
        "description": "Chocolate milkshake.",
        "product_id": "p-shake",
    }
    milk_tea = {"id": "milktea", "name": "Trà", "description": "", "product_id": "p-milktea"}
    knowledge = {**EMPTY, "items": {"p-milktea": entry(milk_tea, has=["trà", "sữa tươi"])}}
    catalog = [shake, milk_tea]
    assert mk.ingredient_search(catalog, knowledge, "milk")[0] == []
    assert mk.ingredient_search(catalog, knowledge, "sữa")[0] == ["milktea"]


def test_without_ingredient_never_claims_unlisted(rows):
    knowledge = {**EMPTY, "synonyms": [["sữa", "milk"]]}
    ids, unlisted = mk.ingredient_search(rows, knowledge, "sữa", without=True)
    kiwi, black = by_name(rows, "Trà Nho Xanh Kiwi")["id"], by_name(rows, "Cà Phê Đen")["id"]
    assert kiwi in unlisted and kiwi not in ids
    assert black in ids
    assert by_name(rows, "Cà Phê Sữa")["id"] not in ids


def test_fingerprint_changes_with_content(rows):
    matcha = by_name(rows, "Matcha Đá Xay")
    one = {**EMPTY, "items": {matcha["product_id"]: entry(matcha, vi="a")}}
    two = {**EMPTY, "items": {matcha["product_id"]: entry(matcha, vi="b")}}
    assert mk.fingerprint(one) != mk.fingerprint(two)
    assert mk.fingerprint(one) == mk.fingerprint(json.loads(json.dumps({**one, "reviewed": []})))


def test_default_service_has_no_knowledge(tmp_path):
    from trendcoffee.service import Service

    assert Service(tmp_path / "x.db").menu_knowledge() == EMPTY


def test_service_reads_knowledge_from_its_paths(tmp_path, rows):
    from trendcoffee.service import Service

    matcha = by_name(rows, "Matcha Đá Xay")
    path = write(
        tmp_path / "k.json",
        {"schema_version": 1, "items": {matcha["product_id"]: entry(matcha, vi="x")}},
    )
    service = Service(tmp_path / "x.db", menu_knowledge_paths=(path,))
    assert list(service.menu_knowledge()["items"]) == [matcha["product_id"]]


def test_service_passes_name_hints(tmp_path, rows):
    from trendcoffee.service import Service

    peach = by_name(rows, "Trà Đào Nhãn")
    path = write(
        tmp_path / "k.json",
        {
            "schema_version": 1,
            "items": {peach["product_id"]: entry(peach, old_names=["Trà vải đào"])},
        },
    )
    service = Service(tmp_path / "x.db", menu_knowledge_paths=(path,))
    service.ingest({"menu": {"items": rows}})
    match = service.menu_search("trà vải đào")["matches"][0]
    assert [s["item_id"] for s in match["suggestions"]] == [peach["id"]]


# kiosk_menu(ingredient=…, without_ingredient=…): the kiosk finds the items, Codex words them.
def _menu_service(tmp_path, rows):
    from trendcoffee.service import Service

    path = write(
        tmp_path / "k.json",
        {
            "schema_version": 1,
            "synonyms": [["kem tươi", "whipped cream"], ["sữa", "milk"]],
            "items": {},
        },
    )
    service = Service(tmp_path / "x.db", menu_knowledge_paths=(path,))
    service.ingest({"menu": {"items": rows}})
    return service


def _kiosk_call(service, arguments):
    import asyncio

    from test_kiosk_runtime import FakeCodex

    from trendcoffee.kiosk import InteractionHost

    async def run():
        events = []

        async def send(event):
            events.append(event)

        host = InteractionHost(service, codex=FakeCodex())
        await host.attach(service.new_session(), send)
        await host.begin(manual=True)
        try:
            call, _ = host.codex.callbacks[host.thread_id]
            result = await call({"tool": "kiosk_menu", "arguments": arguments})
            views = [event for event in events if event["type"] == "view"]
            return result, views[-1] if views else None
        finally:
            await host.close()

    return asyncio.run(run())


def test_ingredient_filter_returns_every_match_and_shows_them(tmp_path, rows):
    service = _menu_service(tmp_path, rows)
    expected = [r["id"] for r in rows if "whipped cream" in r["description"].lower()]
    assert len(expected) >= 3
    result, view = _kiosk_call(service, {"ingredient": "kem tươi"})
    ids = [item["id"] for item in result["items"]]
    assert sorted(ids) == sorted(expected)
    assert view["item_ids"] == ids
    assert result["filters"]["ingredient"] == "kem tươi"
    assert all("description" not in item for item in result["items"])


def test_ingredient_combines_with_category_and_price(tmp_path, rows):
    service = _menu_service(tmp_path, rows)
    result = service.menu_search(ingredient="milk", category="cà phê", max_price_vnd=45000)
    assert result["items"]
    for item in result["items"]:
        assert item["category"] == "cà phê" and item["price_vnd"] <= 45000
    names = {item["name"].strip() for item in result["items"]}
    assert "Cà Phê Sữa" in names and "Cà Phê Đen" not in names


def test_ingredient_with_item_ids_or_both_params_is_rejected(tmp_path, rows):
    from trendcoffee.service import ServiceError

    service = _menu_service(tmp_path, rows)
    with pytest.raises(ServiceError, match="invalid_menu_selection"):
        service.menu_search(item_ids=[rows[0]["id"]], ingredient="sữa")
    for bad in (
        {"ingredient": "sữa", "without_ingredient": "đường"},
        {"ingredient": "  "},
        {"ingredient": "x" * 101},
        {"without_ingredient": 3},
    ):
        with pytest.raises(ServiceError, match="invalid_menu_filter"):
            service.menu_search(**bad)


def test_no_match_returns_empty_items_and_unfiltered_screen(tmp_path, rows):
    service = _menu_service(tmp_path, rows)
    result, view = _kiosk_call(service, {"ingredient": "sầu riêng"})
    assert result["items"] == []
    assert view["query"] == "" and view["item_ids"] is None


def test_without_ingredient_reports_unlisted(tmp_path, rows):
    service = _menu_service(tmp_path, rows)
    result = service.menu_search(without_ingredient="sữa")
    names = {item["name"].strip() for item in result["items"]}
    kiwi = by_name(rows, "Trà Nho Xanh Kiwi")["id"]
    assert "Cà Phê Đen" in names and "Cà Phê Sữa" not in names
    assert kiwi in result["unlisted_item_ids"]
    assert kiwi not in {item["id"] for item in result["items"]}


def test_kiosk_menu_schema_has_ingredient_params():
    from trendcoffee.kiosk import TOOLS

    spec = next(tool for tool in TOOLS if tool["name"] == "kiosk_menu")
    properties = spec["inputSchema"]["properties"]
    for name in ("ingredient", "without_ingredient"):
        assert properties[name] == {"type": "string", "maxLength": 100}
    assert "ingredient=" in spec["description"]


def test_menu_rules_cover_ingredients_alcohol_and_always_suggest():
    from trendcoffee.codex_voice import INSTRUCTIONS

    for phrase in (
        "ingredient=",
        "without_ingredient=",
        "unlisted_item_ids",
        "cho mình một kem tươi",
        "alcohol",
        "child",
        "closest",
        "dị ứng",
    ):
        assert phrase in INSTRUCTIONS, phrase
    assert "allergen details it does not list are unknown" not in INSTRUCTIONS


# Final review 2026-11-19 (C2, I1): marks count, dairy words count for "sữa", accents matter.
def _committed():
    return mk.load(mk.REVIEWED_PATH)


@pytest.mark.parametrize(
    "word,excluded",
    [
        ("cà phê", ["Americano", "Espresso", "Cold Brew Original"]),
        ("trà", ["Matcha Latte", "Matcha Đá Xay", "Matcha Trend"]),
        (
            "sữa",
            [
                "Tiramisu Choco Đá Xay",
                "Passion Fruit Mousse",
                "Blueberry Mousse",
                "Mousse Tiramisu",
                "Croissant Ham & Cheese",
                "Salted Egg Danish",
                "Affogato - Kem Cà Phê",
            ],
        ),
    ],
)
def test_without_ingredient_respects_marks_and_dairy(rows, word, excluded):
    ids, _ = mk.ingredient_search(rows, _committed(), word, without=True)
    names = {r["name"].strip() for r in rows if r["id"] in ids}
    assert not names & set(excluded), names & set(excluded)


@pytest.mark.parametrize(
    "word,wrong",
    [
        ("dâu", "Đậu Đỏ Đá Xay"),
        ("dứa", "Nước Dừa"),
        ("bơ", "Pizza Bò sốt nước tương"),
        ("chanh", "Passion Fruit Mousse"),
    ],
)
def test_ingredient_words_keep_their_accents(rows, word, wrong):
    ids, _ = mk.ingredient_search(rows, _committed(), word)
    assert by_name(rows, wrong)["id"] not in ids


def test_reviewed_entry_that_no_longer_applies_lets_the_auto_draft_apply(tmp_path, rows):
    americano = by_name(rows, "Americano")
    pid = americano["product_id"]
    reviewed = write(
        tmp_path / "r.json",
        {"schema_version": 1, "items": {pid: {**entry(americano, vi="cũ"), "description": "Old"}}},
    )
    auto = write(
        tmp_path / "a.json", {"schema_version": 1, "items": {pid: entry(americano, vi="mới")}}
    )
    knowledge = mk.load(reviewed, auto)
    assert mk.applying(knowledge, rows)[americano["id"]]["vi"] == "mới"
    confident, suggest = mk.name_hints({**knowledge, "candidates": knowledge["candidates"]}, rows)
    assert americano["id"] not in confident  # an auto draft's aliases are never confident


# Live 2026-11-19 13:26: "vừa có tôm vừa có rau củ" got "chưa có thông tin… hỏi nhân viên" with no
# item: Codex searched kiosk_knowledge, and the pizzas have only names, no ingredient list.
def test_menu_rules_suggest_by_name_when_ingredients_are_unlisted():
    from trendcoffee.codex_voice import INSTRUCTIONS

    flat = " ".join(INSTRUCTIONS.split())
    assert "by what its name says" in flat
    assert "look up each" in flat
    assert "never kiosk_knowledge for menu questions" in flat


def test_spoken_names_for_the_voice_are_reviewed_aliases_and_old_names(tmp_path, rows):
    """Names that bias what the voice hears (2026-11-19): a reviewed alias, an old name from
    any entry; never a draft's alias, a real item name, or one whose words the item's own name
    already holds (the voice hears those words in the name list)."""
    yaourt, peach = by_name(rows, "Yaourt Xoài Đá Xay"), by_name(rows, "Trà Đào Nhãn")
    black = by_name(rows, "Cà Phê Đen")
    reviewed = write(
        tmp_path / "r.json",
        {
            "schema_version": 1,
            "items": {
                yaourt["product_id"]: entry(
                    yaourt, aliases=["yogurt đá xay", "xoài đá xay", "Cà Phê Đen"]
                ),
                black["product_id"]: entry(black, aliases=["black coffee", "yogurt đá xay"]),
            },
        },
    )
    auto = write(
        tmp_path / "a.json",
        {
            "schema_version": 1,
            "items": {
                peach["product_id"]: entry(
                    peach, aliases=["trà đào cam sả"], old_names=["Trà vải đào"]
                )
            },
        },
    )
    names = mk.spoken_names(mk.load(reviewed, auto), rows)
    assert names == ["Trà vải đào", "yogurt đá xay", "black coffee"]  # menu order
    assert mk.spoken_names(None, rows) == []


def test_che_is_a_synonym_of_tra_in_the_reviewed_knowledge():
    # "Chè" is the northern word for tea (2026-12-09, owner): "món nào có chè" finds the teas.
    knowledge = mk.load(mk.REVIEWED_PATH)
    group = next(g for g in knowledge["synonyms"] if "trà" in g)
    assert "chè" in group
