"""Conservative catalog matching for spoken menu queries, using only the stdlib."""

import re
import unicodedata
from difflib import SequenceMatcher

# These words identify a drink family, but are not evidence for a particular flavor.
_GENERIC = {"tra", "ca", "phe", "nuoc", "banh"}
# Unaccented "tao" is the pronoun; accented "táo" is the apple drink flavor.
_PRONOUN_TAO = re.compile(r"(?<!\w)tao(?!\w)", re.IGNORECASE)
_FILLER = re.compile(
    r"\b(?:cho|minh|toi|muon|dat|goi|lay|mua|ly|coc|phan|chai|chiec|mieng|qua|"
    r"voi|them|tim|menu|xem|nhe|nha|giup|gia|bao|nhieu|co|khong|"
    # Words that describe a search rather than name a drink ("những món có hoa").
    r"mon|nhung|cac|cai|loai|nao|gi)\b|\btrai\b(?!\s+cay\b)|\b\d+\b"
)
_QUANTITY = re.compile(r"^(?:mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi)\s+")


def _strip_pronoun_tao(value):
    return _PRONOUN_TAO.sub(" ", unicodedata.normalize("NFC", value))


# "Chè" is the northern word for tea (2026-12-09, owner): the accented word only, so "chế",
# "che" and "chèn" keep their meaning. Applied to the catalog too, so a "Chè ..." item still
# matches its own spoken name.
_CHE = re.compile(r"(?<!\w)chè(?!\w)")


def _normalize(value):
    value = _CHE.sub("trà", unicodedata.normalize("NFC", value.lower()))
    value = unicodedata.normalize("NFD", value.replace("đ", "d"))
    value = "".join(c for c in value if unicodedata.category(c) != "Mn")
    value = re.sub(r"\bcafe\b", "ca phe", value)
    return " ".join(re.findall(r"[a-z0-9]+", value))


def _clean_normalized(value):
    value = " ".join(_FILLER.sub(" ", value).split())
    return _QUANTITY.sub("", value).strip()


def _clean(value):
    return _clean_normalized(_normalize(_strip_pronoun_tao(value)))


def _family(words):
    return set(words) & {"tra", "phe", "nuoc", "banh"}


def _token_similarity(a, b):
    # A one-letter substitution is credible; shared subsequences alone can
    # misleadingly make unrelated short flavors such as "sao" and "sua" close.
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return 1 - previous[-1] / max(len(a), len(b))


def _sound(word):
    """How a written word sounds to speech recognition, which swaps Vietnamese finals and the
    vowel after k/c. Rollouts 2026-11-10..14: "cam tươi" heard as "kem tươi", "bánh lạnh" as
    "bánh lạt"/"bán lạnh", "trà bắc" as "trà bắp"."""
    word = re.sub(r"^k", "c", word)
    word = re.sub(r"(?:nh|ng|n|m)$", "N", word)
    return re.sub(r"(?:ch|c|t|p)$", "T", word)


_GENERIC_SOUNDS = {_sound(word): word for word in _GENERIC}


def _rank(term, catalog):
    # A word that only sounds like a family word ("bán" for "bánh") is that word, as a sound-alike.
    words = [_GENERIC_SOUNDS.get(_sound(word), word) for word in term.split()]
    sounded = words != term.split()
    term = " ".join(words)
    core = [word for word in words if word not in _GENERIC]
    if not core:
        return []
    ranked = []
    for item, name in catalog:
        tokens = name.split()
        if _family(words) and not _family(words) & _family(tokens):
            continue
        distinctive = [word for word in tokens if word not in _GENERIC]
        if not distinctive:
            continue
        # Pair tokens once: a repeated recognition cannot count as several flavors.
        # A pair close only by sound counts as much as a one-letter typo.
        pairs = sorted(
            (
                (
                    max(
                        _token_similarity(a, b), min(_token_similarity(_sound(a), _sound(b)), 2 / 3)
                    ),
                    _token_similarity(a, b) < 2 / 3,
                    i,
                    j,
                )
                for i, a in enumerate(core)
                for j, b in enumerate(distinctive)
                if a == b or min(len(a), len(b)) >= 3
            ),
            reverse=True,
        )
        used_query, used_name, weight, by_sound = set(), set(), 0.0, sounded
        for similarity, sound_only, i, j in pairs:
            if similarity < 2 / 3 or i in used_query or j in used_name:
                continue
            used_query.add(i)
            used_name.add(j)
            weight += similarity
            by_sound |= sound_only
        coverage, precision = weight / len(distinctive), weight / len(core)
        # Sharing only "trà"/"cà phê", or one word of an unrelated longer
        # flavor, cannot turn an unknown drink into a catalog candidate.
        if coverage < 0.65 or precision < (0.2 if _family(words) else 0.65):
            continue
        similarity = SequenceMatcher(None, term, name, autojunk=False).ratio()
        score = 0.5 * coverage + 0.25 * precision + 0.25 * similarity
        ranked.append((score, coverage, precision, similarity, item, by_sound))
    return sorted(ranked, key=lambda row: (-row[0], row[4]["id"]))


def _suggestions(ranked):
    if not ranked:
        return []
    return [
        {"item_id": item["id"], "name": item["name"], "score": round(score, 3)}
        for score, _, _, _, item, _ in ranked[:3]
        if score >= ranked[0][0] - 0.16
    ]


def _phrase(term, catalog):
    return _phrase_normalized(_normalize(_strip_pronoun_tao(term)), catalog)


def _phrase_normalized(term, catalog):
    if not term:
        return [], [], "unmatched", True
    by_name = {}
    for item, name in catalog:
        by_name.setdefault(name, []).append(item)
    exact, ambiguous, occupied = [], [], []
    for name in sorted(by_name, key=len, reverse=True):
        for found in re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", term):
            if any(found.start() < end and found.end() > start for start, end in occupied):
                continue
            occupied.append(found.span())
            if len(by_name[name]) == 1:
                exact.append(by_name[name][0]["id"])
            else:
                ambiguous.extend(
                    {"item_id": item["id"], "name": item["name"], "score": 1.0}
                    for item in by_name[name]
                )
    if occupied:
        remainder = term
        for start, end in sorted(occupied, reverse=True):
            remainder = remainder[:start] + " " * (end - start) + remainder[end:]
        remainder = _clean_normalized(re.sub(r"\bva\b", " ", remainder))
        # "nước ép dưa hấu" / "nước ép cam": "nước" before "ép" is a juice prefix, not another item.
        if not remainder or (remainder == "nuoc" and re.search(r"\bnuoc\s+ep\b", term)):
            return exact, ambiguous, "exact", False
        # Retain complete drinks in a mixed spoken list. A trailing unknown
        # modifier instead downgrades the whole name to a suggestion.
        if _family(remainder.split()):
            resolved, suggestions, kind, unknown = _phrase_normalized(remainder, catalog)
            return exact + resolved, ambiguous + suggestions, "mixed", unknown
    else:
        # Resolve directly when a distinctive partial name fits only one catalog item;
        # generic family words ("cà phê", "trà") or multiple matches still clarify.
        cleaned = _clean_normalized(term)
        partial = [
            item for item, name in catalog if cleaned and set(cleaned.split()) <= set(name.split())
        ]
        if partial:
            distinctive = [word for word in cleaned.split() if word not in _GENERIC]
            if len(partial) == 1 and distinctive:
                return [partial[0]["id"]], [], "partial", False
            return (
                [],
                [
                    {"item_id": item["id"], "name": item["name"], "score": 1.0}
                    for item in partial[:3]
                ],
                "partial",
                False,
            )
    ranked = _rank(_clean_normalized(term), catalog)
    if not ranked:
        return [], [], "unmatched", True
    best = ranked[0]
    margin = best[0] - ranked[1][0] if len(ranked) > 1 else 1
    # A sound-alike is only a suggestion: the guest confirms it before it reaches the cart.
    if min(best[1:3]) >= 0.8 and best[3] >= 0.85 and margin >= 0.12 and not best[5]:
        return [best[4]["id"]], [], "fuzzy", False
    return [], _suggestions(ranked), "fuzzy", False


def _hint_sound(word):
    """How speech recognition hears a written word: Vietnamese finals and the vowel after k/c
    are swapped ("kem" for "cam"). Used only for the knowledge file's other names."""
    word = re.sub(r"^k", "c", word)
    word = re.sub(r"(?:nh|ng|n|m)$", "N", word)
    return re.sub(r"(?:ch|c|t|p)$", "T", word)


def _hint_names(hints, items):
    """(item, normalized words) for every other name in ``hints`` of an item in ``items``."""
    by_id = {item["id"]: item for item in items}
    return [
        (by_id[ident], _normalize(name).split())
        for ident, names in (hints or {}).items()
        if ident in by_id
        for name in names
        if _normalize(name)
    ]


def _within(words, name, by_sound):
    """Whether ``name`` occurs in ``words``; by sound only for names of two or more words."""
    size = len(name)
    for start in range(len(words) - size + 1):
        window = words[start : start + size]
        if window == name:
            return True
        # By sound only with one word heard exactly ("kem tươi" for "cam tươi"): two loose
        # words at once matched "đá say" to "dâu xay" (live 2026-11-19 11:57).
        if by_sound and size >= 2 and any(a == b for a, b in zip(window, name, strict=True)):
            pairs = zip(window, name, strict=True)
            if all(
                a == b
                or (
                    min(len(a), len(b)) >= 3
                    and _token_similarity(_hint_sound(a), _hint_sound(b)) >= 2 / 3
                )
                for a, b in pairs
            ):
                return True
    return False


def _hinted(part, confident, suggest):
    """Item names from the knowledge file, tried only when no real name matched exactly.

    A confident alias resolves its item; any other alias or old name, heard exactly or as a
    sound-alike ("kem tươi" for the old name "Cam tươi"), is only a suggestion the guest
    confirms (2026-11-19 menu knowledge design).
    """
    words = _clean(part).split()
    # Resolved only when the alias is the whole spoken name: "nước ép cam" holds the alias
    # "nước ép" but means Ép Cam, and "bạc xỉu dừa" is not plain Bạc Xỉu (final review
    # 2026-11-19). Inside a longer name an alias only suggests.
    resolved = list(dict.fromkeys(item["id"] for item, name in confident if words == name))
    if len(resolved) == 1:
        return resolved, []
    found = [item for item, name in confident + suggest if _within(words, name, True)]
    unique = list({item["id"]: item for item in found}.values())
    return [], [{"item_id": i["id"], "name": i["name"], "score": 1.0} for i in unique]


def match_menu(items, terms, confident=None, suggest=None):
    """Return resolved catalog IDs and at most three uncertain candidates per query.

    ``items`` includes candidates for display. Only ``resolved_item_ids`` are
    confident selections; ``suggestions`` require the customer's clarification.
    Original queries (and their quantities) are retained verbatim in ``matches``.
    The caller owns query validation and catalog freshness/stock annotations.
    ``confident`` and ``suggest`` map item ids to other names for them (aliases, old
    names; see menu_knowledge.name_hints): real names always match first.
    """
    catalog = [(item, _normalize(item["name"])) for item in items]
    by_id = {item["id"]: item for item in items}
    hints = (_hint_names(confident, items), _hint_names(suggest, items))
    matches, selected, unmatched = [], set(), []
    for original in terms:
        resolved, suggestions, kinds, missing = [], [], [], False
        # Keep complete names together; split only explicit list separators while preserving
        # accents so pronoun "tao" and accented "táo" stay distinct.
        parts = (
            [original]
            if any(_clean(original) == name for _, name in catalog)
            else re.split(
                r"[,;+&\n]|\bv[aà]\b",
                unicodedata.normalize("NFC", original),
                flags=re.IGNORECASE,
            )
        )
        for part in filter(str.strip, parts):
            ids, candidates, kind, unknown = _phrase(part, catalog)
            if kind != "exact" and (hints[0] or hints[1]):
                hinted, hinted_suggestions = _hinted(part, *hints)
                if hinted and not ids:
                    ids, candidates, kind, unknown = hinted, [], "alias", False
                else:
                    # What the real names found stays; the aliases only add suggestions.
                    hinted_items = [
                        {"item_id": ident, "name": by_id[ident]["name"], "score": 1.0}
                        for ident in hinted
                        if ident not in ids
                    ]
                    extra = list(
                        {
                            s["item_id"]: s
                            for s in hinted_items
                            + [s for s in hinted_suggestions if s["item_id"] not in ids]
                        }.values()
                    )
                    if extra:
                        if kind == "partial" and ids:
                            candidates = (
                                [
                                    {"item_id": ident, "name": by_id[ident]["name"], "score": 1.0}
                                    for ident in ids
                                ]
                                + extra
                                + candidates
                            )
                            ids = []
                            kind, unknown = "partial", False
                        else:
                            candidates = extra + candidates
                            kind, unknown = ("mixed" if ids else "alias"), False
            resolved.extend(ids)
            suggestions.extend(candidates)
            kinds.append(kind)
            missing |= unknown
        suggestions = list({s["item_id"]: s for s in suggestions}.values())[:3]
        resolved = list(dict.fromkeys(resolved))
        ids = list(dict.fromkeys(resolved + [s["item_id"] for s in suggestions]))
        if missing or not kinds:
            unmatched.append(original)
        selected.update(ids)
        matches.append(
            {
                "query": original,
                "item_ids": ids,
                "resolved_item_ids": resolved,
                "suggestions": suggestions,
                "match_type": kinds[0] if len(set(kinds)) == 1 else "mixed",
                "requires_clarification": bool(suggestions) or missing or not kinds,
            }
        )
    return {
        "items": [item for item in items if item["id"] in selected] if terms else items,
        "matches": matches,
        "unmatched": unmatched,
        "live_stock": False,
        "requires_clarification": any(match["requires_clarification"] for match in matches),
    }


def _normalize_separators(value):
    # Normalize each list member separately so punctuation still separates drinks.
    return re.sub(r"[^,;+&\n]+", lambda match: _normalize(match[0]), value)


# Words guests wrap around a category name ("các món trà", "đồ uống cà phê") and the
# English names guests use; both map onto the published category names.
_CATEGORY_FILLER = {"mon", "cac", "nhung", "loai", "do", "uong", "nuoc"}
_CATEGORY_ALIASES = {
    "tea": "tra",
    "coffee": "ca phe",
    "cake": "banh",
    "cakes": "banh",
    "pastry": "banh",
    "bakery": "banh",
    "smoothie": "sinh to",
    "smoothies": "sinh to",
}
SORTS = ("price_asc", "price_desc")


def _category_key(value):
    words = [word for word in _normalize(value).split() if word not in _CATEGORY_FILLER]
    key = " ".join(words)
    return _CATEGORY_ALIASES.get(key, key)


def resolve_category(name, categories):
    """The published category a guest's wording names, or None. Accent and case free."""
    for category in categories:
        if name.strip() == category.get("id"):
            return category
    key = _category_key(name)
    if not key:
        return None
    return next((c for c in categories if _category_key(c.get("name", "")) == key), None)


def in_category(item, category):
    if item.get("category_id") and category.get("id"):
        return item["category_id"] == category["id"]
    return _category_key(item.get("category", "")) == _category_key(category.get("name", ""))
