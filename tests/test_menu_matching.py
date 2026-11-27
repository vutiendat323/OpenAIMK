"""Spoken menu names resolve only against actual catalog items."""

import json
from pathlib import Path

import pytest

from trendcoffee.menu_matching import match_menu


@pytest.fixture
def items():
    return json.loads(Path("data/trendcoffee-public.json").read_text())["menu"]["items"]


@pytest.mark.parametrize("query", ["Trà Bắc", "TRA BAC", "trà bắc!", "Cho mình 2 ly Trà Bắc nhé"])
def test_exact_catalog_name_resolves_despite_speech_filler(items, query):
    result = match_menu(items, [query])
    assert [item["name"] for item in result["items"]] == ["Trà Bắc"]
    assert result["matches"][0]["resolved_item_ids"] == [result["items"][0]["id"]]
    assert result["requires_clarification"] is False


def test_unique_small_typo_resolves(items):
    result = match_menu(items, ["cafe muois"])
    assert [item["name"] for item in result["items"]] == ["Cà phê muối"]
    assert result["matches"][0]["match_type"] == "fuzzy"
    assert result["requires_clarification"] is False


@pytest.mark.parametrize("query", ["trà bắp miền Bắc", "trà bắp miền Nam", "trà bắp trà Nam"])
def test_uncertain_spoken_variant_suggests_real_tea(items, query):
    result = match_menu(items, [query])
    assert "Trà Bắc" in [item["name"] for item in result["items"]]
    match = result["matches"][0]
    assert match["requires_clarification"] is True
    assert match["resolved_item_ids"] == []
    assert 1 <= len(match["suggestions"]) <= 3
    assert set(match["item_ids"]) <= {item["id"] for item in items}
    assert result["unmatched"] == []


@pytest.mark.parametrize(
    "query",
    ["trà sen", "trà sao hỏa", "cà phê sao hỏa", "nước sao hỏa", "động cơ tên lửa"],
)
def test_generic_beverage_word_does_not_make_unknown_flavor_a_match(items, query):
    result = match_menu(items, [query])
    assert result["items"] == []
    assert result["unmatched"] == [query]
    assert result["matches"][0]["resolved_item_ids"] == []


def test_competing_near_names_require_clarification():
    items = [{"id": "north", "name": "Trà Bắc"}, {"id": "silver", "name": "Trà Bạc"}]
    result = match_menu(items, ["trà bát"])
    assert {item["id"] for item in result["items"]} == {"north", "silver"}
    assert result["requires_clarification"] is True
    assert result["matches"][0]["resolved_item_ids"] == []


def test_exact_name_beats_close_name():
    items = [{"id": "salt", "name": "Cà phê muối"}, {"id": "smell", "name": "Cà phê mùi"}]
    result = match_menu(items, ["ca phe mui"])
    assert [item["id"] for item in result["items"]] == ["smell"]
    assert result["requires_clarification"] is False


def test_exact_normalized_names_with_different_ids_are_ambiguous():
    items = [{"id": "north", "name": "Trà Bắc"}, {"id": "silver", "name": "Trà Bạc"}]
    result = match_menu(items, ["trà bắc"])
    assert {item["id"] for item in result["items"]} == {"north", "silver"}
    assert result["requires_clarification"] is True
    assert result["matches"][0]["resolved_item_ids"] == []


def test_generic_keyword_suggestions_are_bounded(items):
    result = match_menu(items, ["trà"])
    assert 1 <= len(result["items"]) <= 3
    assert result["requires_clarification"] is True
    assert result["matches"][0]["resolved_item_ids"] == []


def test_exact_catalog_name_can_contain_a_list_separator(items):
    result = match_menu(items, ["Bánh Croissant Ham & Cheese"])
    assert [item["name"] for item in result["items"]] == ["Bánh Croissant Ham & Cheese"]
    assert result["requires_clarification"] is False


def test_every_actual_catalog_name_round_trips_as_an_exact_match(items):
    for item in items:
        result = match_menu(items, [item["name"]])
        assert [found["id"] for found in result["items"]] == [item["id"]], item["name"]
        assert result["requires_clarification"] is False, item["name"]


def test_ambiguous_exact_name_in_a_list_keeps_other_resolved_drinks():
    items = [
        {"id": "north", "name": "Trà Bắc"},
        {"id": "silver", "name": "Trà Bạc"},
        {"id": "milk", "name": "Cà phê sữa"},
    ]
    result = match_menu(items, ["2 trà bắc 1 cà phê sữa"])
    assert result["matches"][0]["resolved_item_ids"] == ["milk"]
    assert {s["item_id"] for s in result["matches"][0]["suggestions"]} == {"north", "silver"}


def test_longest_exact_names_do_not_add_embedded_drinks(items):
    result = match_menu(items, ["Matcha latte và cà phê sữa"])
    assert {item["name"] for item in result["items"]} == {"Matcha latte", "Cà phê sữa"}
    assert result["requires_clarification"] is False


@pytest.mark.parametrize(
    "queries",
    [
        ["cà phê muối cà phê sữa trà bắc"],
        ["1 cafe muoi, 2 cafe sua va 3 tra bac"],
        ["1 cà phê muối", "2 cà phê sữa", "3 trà bắc"],
    ],
)
def test_all_drinks_in_spoken_lists_and_batch_queries_are_preserved(items, queries):
    result = match_menu(items, queries)
    assert {item["name"] for item in result["items"]} == {"Cà phê muối", "Cà phê sữa", "Trà Bắc"}
    assert [match["query"] for match in result["matches"]] == queries
    assert result["unmatched"] == []
    assert result["requires_clarification"] is False


def test_batch_keeps_exact_drinks_while_suggesting_uncertain_one(items):
    result = match_menu(items, ["2 cà phê sữa", "1 trà bắp miền Nam", "nước sao hỏa"])
    by_name = {item["name"]: item for item in result["items"]}
    assert set(by_name) == {"Cà phê sữa", "Trà Bắc"}
    assert result["matches"][0]["resolved_item_ids"] == [by_name["Cà phê sữa"]["id"]]
    assert result["matches"][1]["resolved_item_ids"] == []
    assert result["unmatched"] == ["nước sao hỏa"]


def test_one_combined_query_keeps_exact_drink_and_fuzzy_candidate(items):
    result = match_menu(items, ["2 cà phê sữa 1 trà bắp miền Nam"])
    assert {item["name"] for item in result["items"]} == {"Cà phê sữa", "Trà Bắc"}
    assert len(result["matches"][0]["resolved_item_ids"]) == 1
    assert result["requires_clarification"] is True


def test_empty_query_returns_full_catalog_without_clarification(items):
    result = match_menu(items, [])
    assert result["items"] == items
    assert result["matches"] == []
    assert result["requires_clarification"] is False


# Speech recognition swaps Vietnamese finals (nh/n/t, c/p) and the vowel of k/c syllables; the
# guest never sees the written word. Rollouts 2026-11-10..14: "cam tươi" heard as "kem tươi",
# "bánh lạnh" as "bánh lạt"/"bán lạnh", "trà bắc" as "trà bắp". A sound-alike only suggests: the
# guest confirms it before it reaches the cart.
@pytest.mark.parametrize(
    ("heard", "meant"),
    [
        ("kem tươi", "Cam tươi."),
        ("Cho mình một kem tươi", "Cam tươi."),
        ("bánh lạt", "Bánh lạnh"),
        ("bán lạnh", "Bánh lạnh"),
        ("trà bắp", "Trà Bắc"),
    ],
)
def test_a_sound_alike_name_is_suggested_never_resolved(items, heard, meant):
    match = match_menu(items, [heard])["matches"][0]
    assert match["resolved_item_ids"] == []
    assert match["requires_clarification"] is True
    names = {item["id"]: item["name"] for item in items}
    assert names[match["suggestions"][0]["item_id"]] == meant


def test_a_sound_alike_does_not_pull_in_items_that_only_share_a_word(items):
    match = match_menu(items, ["kem tươi"])["matches"][0]
    names = {item["id"]: item["name"] for item in items}
    assert "Affogato (kem cà phê)" not in [names[i] for i in match["item_ids"]]


# 2026-11-19 menu knowledge: aliases and old names (menu_knowledge.name_hints).
def _rows():
    return json.loads((Path(__file__).parent / "fixtures" / "menu-2026-11-19.json").read_text())


def _hints(rows, reviewed=None, auto=None):
    from trendcoffee import menu_knowledge

    def items(fields_by_name):
        found = {}
        for name, fields in (fields_by_name or {}).items():
            row = next(r for r in rows if r["name"].strip() == name)
            found[row["product_id"]] = {
                "name": row["name"],
                "description": row["description"],
                **fields,
            }
        return found

    knowledge = {
        "synonyms": [],
        "items": {**items(auto), **items(reviewed)},
        "reviewed": set(items(reviewed)),
    }
    return menu_knowledge.name_hints(knowledge, rows)


def _match(rows, query, hints):
    return match_menu(rows, [query], *hints)["matches"][0]


def _id(rows, name):
    return next(r["id"] for r in rows if r["name"].strip() == name)


def test_confident_alias_resolves():
    rows = _rows()
    hints = _hints(rows, reviewed={"Cà Phê Bạc Xỉu": {"aliases": ["bạc xỉu"]}})
    match = _match(rows, "bạc xỉu", hints)
    assert match["resolved_item_ids"] == [_id(rows, "Cà Phê Bạc Xỉu")]
    assert match["requires_clarification"] is False


def test_old_name_is_only_a_suggestion():
    rows = _rows()
    hints = _hints(rows, reviewed={"Trà Đào Nhãn": {"old_names": ["Trà vải đào"]}})
    match = _match(rows, "cho mình một trà vải đào", hints)
    assert match["resolved_item_ids"] == []
    assert [s["item_id"] for s in match["suggestions"]] == [_id(rows, "Trà Đào Nhãn")]
    assert match["requires_clarification"] is True


def test_auto_alias_is_only_a_suggestion():
    rows = _rows()
    hints = _hints(rows, auto={"Cà Phê Bạc Xỉu": {"aliases": ["bạc xỉu"]}})
    match = _match(rows, "bạc xỉu", hints)
    assert match["resolved_item_ids"] == []
    assert match["requires_clarification"] is True


def test_shared_or_subset_alias_is_a_suggestion():
    rows = _rows()
    hints = _hints(rows, reviewed={"Cold Brew Original": {"aliases": ["cold brew"]}})
    match = _match(rows, "cold brew", hints)
    assert match["resolved_item_ids"] == []
    assert {s["item_id"] for s in match["suggestions"]} == {
        _id(rows, "Cold Brew Original"),
        _id(rows, "Cold Brew Yuzu Xoài"),
    }
    shared = _hints(
        rows,
        reviewed={
            "Cà Phê Đen": {"aliases": ["cà phê nhà"]},
            "Cà Phê Sữa": {"aliases": ["cà phê nhà"]},
        },
    )
    assert _match(rows, "cà phê nhà", shared)["resolved_item_ids"] == []


def test_misheard_kem_tuoi_suggests_ep_cam():
    rows = _rows()
    hints = _hints(rows, reviewed={"Ép Cam": {"old_names": ["Cam tươi."]}})
    match = _match(rows, "cho mình một kem tươi", hints)
    assert match["resolved_item_ids"] == []
    assert _id(rows, "Ép Cam") in [s["item_id"] for s in match["suggestions"]]


def test_real_names_still_resolve_with_hints():
    rows = _rows()
    hints = _hints(
        rows,
        reviewed={
            "Cà Phê Bạc Xỉu": {"aliases": ["bạc xỉu", "Cà Phê Sữa"]},
            "Cold Brew Original": {"aliases": ["cold brew"]},
            "Ép Cam": {"old_names": ["Cam tươi."]},
        },
    )
    for row in rows:
        match = _match(rows, row["name"], hints)
        assert match["resolved_item_ids"] == [row["id"]], row["name"]


def test_real_names_still_resolve_with_the_committed_knowledge():
    from trendcoffee import menu_knowledge

    rows = _rows()
    hints = menu_knowledge.name_hints(menu_knowledge.load(menu_knowledge.REVIEWED_PATH), rows)
    for row in rows:
        match = _match(rows, row["name"], hints)
        assert match["resolved_item_ids"] == [row["id"]], row["name"]
    cold = _match(rows, "cold brew", hints)
    assert cold["resolved_item_ids"] == [] and len(cold["suggestions"]) == 2
    assert _match(rows, "bạc xỉu", hints)["resolved_item_ids"] == [_id(rows, "Cà Phê Bạc Xỉu")]
    misheard = _match(rows, "cho mình một kem tươi", hints)
    assert misheard["resolved_item_ids"] == []
    assert _id(rows, "Ép Cam") in [s["item_id"] for s in misheard["suggestions"]]


# Final review 2026-11-19 (C1): an alias resolves only when it is the whole spoken name, and
# never drops what the real names already found.
@pytest.mark.parametrize(
    "query,not_resolved",
    [
        ("cho mình một nước ép cam", "Nước ép các loại"),
        ("hai bạc xỉu một cold brew", "Cà Phê Bạc Xỉu"),
        ("trà đào cam sả", "Trà Đào Nhãn"),
        ("bạc xỉu dừa", "Cà Phê Bạc Xỉu"),
        ("matcha sữa dâu", "Matcha Latte"),
        ("nước ép dừa", "Nước ép các loại"),
        ("bánh quế", "Cinnamon Rolls"),
    ],
)
def test_alias_inside_a_longer_name_is_only_a_suggestion(query, not_resolved):
    from trendcoffee import menu_knowledge

    rows = _rows()
    hints = menu_knowledge.name_hints(menu_knowledge.load(menu_knowledge.REVIEWED_PATH), rows)
    match = _match(rows, query, hints)
    assert _id(rows, not_resolved) not in match["resolved_item_ids"]


def test_alias_never_drops_a_real_name_match():
    from trendcoffee import menu_knowledge

    rows = _rows()
    hints = menu_knowledge.name_hints(menu_knowledge.load(menu_knowledge.REVIEWED_PATH), rows)
    match = _match(rows, "cà phê sữa trà đào", hints)
    assert _id(rows, "Cà Phê Sữa") in match["resolved_item_ids"]


# Live 2026-11-19 11:57: "yogurt đá say" sounded like the aliases "dâu xay" and "yaourt dâu"
# word by word ("đá"~"dâu", "say"~"xay"), so the guest was offered Dâu Kem and not Yaourt Xoài.
# A sound-alike needs at least one word heard exactly.
def test_sound_alike_alias_needs_one_exact_word():
    from trendcoffee import menu_knowledge

    rows = _rows()
    hints = menu_knowledge.name_hints(menu_knowledge.load(menu_knowledge.REVIEWED_PATH), rows)
    match = _match(rows, "cho mình một yogurt đá say", hints)
    suggested = {s["name"].strip() for s in match["suggestions"]}
    assert "Dâu Kem Đá Xay" not in suggested
    assert match["resolved_item_ids"] == []
    assert {"Yaourt Dâu Đá Xay", "Yaourt Xoài Đá Xay"} <= suggested
