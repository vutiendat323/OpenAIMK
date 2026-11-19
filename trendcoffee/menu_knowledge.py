"""Item knowledge that makes Codex's suggestions better: description, ingredients, marks, names.

Two files hold it (design: docs/superpowers/specs/2026-11-19-menu-knowledge-design.md). The
committed ``data/menu-knowledge.json`` holds entries the user has read; the git-ignored
``.runtime/menu-knowledge-auto.json`` holds drafts the refresh made after a menu change. Both
are keyed by the merchant's ``product_id`` and remember the name and description they were
written for: an entry applies only while the item still has them, so knowledge for one recipe
never reaches a renamed or changed product. A missing field means unknown, never "no".
Nothing here reads the real files unless their paths are passed in.
"""

import hashlib
import json
import logging
import re
import unicodedata
from pathlib import Path

from .menu_matching import _normalize

ROOT = Path(__file__).resolve().parent.parent
REVIEWED_PATH = ROOT / "data" / "menu-knowledge.json"
AUTO_PATH = ROOT / ".runtime" / "menu-knowledge-auto.json"

_ID = re.compile(r"[a-zA-Z0-9_-]{1,100}")
_FLAGS = ("coffee", "tea", "milk")
_CHOICES = {"sweet": ("ít", "vừa", "ngọt"), "serve": ("nóng", "đá", "đá xay")}
_LISTS = {"has": (20, 40), "aliases": (10, 60), "old_names": (10, 60)}
_ALCOHOL_CATEGORY = "bia/ rượu vang"
# Vietnamese words keep their accents ("vàng" is not "vang", "bìa" is not "bia"); English words
# are whole words, and "root beer" is a soft drink.
_ALCOHOL_VI = re.compile(r"(?<!\w)(rượu|bia)(?!\w)", re.IGNORECASE)
_ALCOHOL_EN = re.compile(
    r"(?<!\w)(baileys|rum|liqueur|wine|beer|vodka|whisky|whiskey|gin|soju|sake|kahlua"
    r"|tequila|brandy)(?!\w)",
    re.IGNORECASE,
)
_SOFT = re.compile(r"root\s+beer", re.IGNORECASE)


def _empty():
    return {"synonyms": [], "distinct": [], "items": {}, "candidates": {}, "reviewed": set()}


def _text(value, limit):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit


def _entry(raw):
    """A cleaned entry, or None when it cannot be trusted at all."""
    if not isinstance(raw, dict) or not _text(raw.get("name"), 200):
        return None
    if not isinstance(raw.get("description"), str) or len(raw["description"]) > 2000:
        return None
    clean = {"name": raw["name"], "description": raw["description"]}
    if "vi" in raw:
        if not _text(raw["vi"], 160):
            return None
        clean["vi"] = raw["vi"].strip()
    for key, (count, size) in _LISTS.items():
        if key in raw:
            values = raw[key]
            if not isinstance(values, list) or len(values) > count:
                return None
            if not all(_text(value, size) for value in values):
                return None
            clean[key] = [value.strip() for value in values]
    marks = raw.get("marks", {})
    if not isinstance(marks, dict):
        return None
    # Only positive marks and known choices are kept: a draft cannot store "no", nor alcohol,
    # which is always read from the merchant's own text (see alcohol()).
    kept = {key: True for key in _FLAGS if marks.get(key) is True}
    kept.update({k: marks[k] for k, options in _CHOICES.items() if marks.get(k) in options})
    if kept:
        clean["marks"] = kept
    for key in ("source", "drafted_on"):
        if _text(raw.get(key), 40):
            clean[key] = raw[key]
    return clean


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, UnicodeError):
        logging.getLogger(__name__).warning("Menu knowledge %s is unreadable; not used", path)
        return None
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != 1
        or not isinstance(data.get("items"), dict)
    ):
        logging.getLogger(__name__).warning("Menu knowledge %s has a wrong shape; not used", path)
        return None
    return data


def load(*paths):
    """Knowledge from the given files, the first one winning for a product it also holds."""
    knowledge = _empty()
    for position, path in enumerate(paths):
        data = _read(path)
        if data is None:
            continue
        groups = data.get("synonyms", [])
        for group in (groups if isinstance(groups, list) else [])[:200]:
            if (
                isinstance(group, list)
                and 2 <= len(group) <= 8
                and all(_text(word, 40) for word in group)
            ):
                knowledge["synonyms"].append([word.strip() for word in group])
        pairs = data.get("distinct", [])
        for pair in (pairs if isinstance(pairs, list) else [])[:100]:
            if isinstance(pair, list) and len(pair) == 2 and all(_text(w, 40) for w in pair):
                knowledge["distinct"].append([word.strip() for word in pair])
        for product, raw in data["items"].items():
            if not isinstance(product, str) or not _ID.fullmatch(product):
                continue
            clean = _entry(raw)
            if clean is None:
                continue
            # Every file's entry is kept, in priority order: a reviewed entry written for an
            # older name or description must not hide the draft made for the current one
            # (final review 2026-11-19).
            knowledge["candidates"].setdefault(product, []).append(
                {**clean, "reviewed": position == 0}
            )
            if product not in knowledge["items"]:
                knowledge["items"][product] = clean
                if position == 0:
                    knowledge["reviewed"].add(product)
    return knowledge


def _same(a, b):
    return " ".join(str(a).split()).casefold() == " ".join(str(b).split()).casefold()


def applying(knowledge, catalog):
    """Menu item id -> its entry, for items whose name and description it was written for."""
    found = {}
    knowledge = knowledge or {}
    candidates = knowledge.get("candidates") or {
        product: [entry] for product, entry in knowledge.get("items", {}).items()
    }
    for item in catalog:
        for entry in candidates.get(item.get("product_id"), []):
            if _same(entry["name"], item.get("name", "")) and _same(
                entry["description"], item.get("description", "")
            ):
                found[item["id"]] = entry
                break
    return found


def alcohol(item):
    """The alcohol the shop's own data names for this item, as written, or None."""
    if _same(item.get("category", ""), _ALCOHOL_CATEGORY):
        return _ALCOHOL_CATEGORY
    text = unicodedata.normalize("NFC", f"{item.get('name', '')} {item.get('description', '')}")
    text = _SOFT.sub(" ", text)
    found = [m for m in (_ALCOHOL_VI.search(text), _ALCOHOL_EN.search(text)) if m]
    return min(found, key=lambda m: m.start()).group(1) if found else None


def _words(value):
    return _normalize(str(value)).split()


def _accented(value):
    """Words with their accents kept: "dâu" (strawberry) is not "đậu" (bean)."""
    return re.findall(r"\w+", unicodedata.normalize("NFC", str(value)).casefold())


def _phrase(value):
    """(words, keeps accents): a word written with accents is matched with them."""
    accented = _accented(value)
    return (accented, True) if accented != _words(value) else (_words(value), False)


def _contains(texts, phrase, distinct=()):
    """Whether the phrase occurs as whole words, not as the start of a distinct longer name."""
    words, accents = phrase
    size = len(words)
    for text in texts[accents]:
        for i in range(len(text) - size + 1):
            if text[i : i + size] != words:
                continue
            longer_words = [_accented(lw) if accents else _words(lw) for lw in distinct]
            if any(text[i : i + len(lw)] == lw for lw in longer_words):
                continue
            if size:
                return True
    return False


def _expand(knowledge, word):
    target = _phrase(word)
    for group in (knowledge or {}).get("synonyms", []):
        members = [_phrase(member) for member in group]
        # A word written with accents finds only its own group ("dứa" is not "dừa").
        if any(
            m == target or (not target[1] and _words(" ".join(m[0])) == target[0]) for m in members
        ):
            return members
    return [target]


# Marks the shop's data sets for an item count as the ingredient, and for "without milk" every
# dairy word counts too (final review 2026-11-19: Americano was listed as having no coffee,
# the mousses as having no milk).
_MARK_WORDS = {
    "coffee": {"ca phe", "coffee", "cafe", "espresso"},
    "tea": {"tra", "tea", "matcha"},
    "milk": {"sua", "milk"},
}
_DAIRY = (
    "cream",
    "cheese",
    "yogurt",
    "yaourt",
    "butter",
    "mascarpone",
    "custard",
    "kem",
    "phô mai",
    "sữa chua",
    "bơ",
)


def _mark(phrases):
    folded = {" ".join(_words(" ".join(words))) for words, _ in phrases}
    return next((mark for mark, names in _MARK_WORDS.items() if folded & names), None)


def _listed(item, entry):
    """Whether the item has an ingredient list, not just a name in its description."""
    if entry and entry.get("has"):
        return True
    description = str(item.get("description", ""))
    return "," in description or re.search(r"\band\b", description) is not None


def ingredient_search(catalog, knowledge, word, *, without=False):
    """(item ids whose ingredients include the word, or with ``without`` do not; unlisted ids).

    Words are matched whole, without case or accents, in the item's name, its merchant
    description, and its entry's ``vi`` and ``has``; a synonym group ties Vietnamese and English
    words together. With ``without``, an item with no ingredient list is never returned as free
    of the word: it is reported as unlisted instead.
    """
    phrases = _expand(knowledge, word)
    mark = _mark(phrases)
    if without and mark == "milk":
        phrases = phrases + [_phrase(dairy) for dairy in _DAIRY]
    distinct = {}
    for short, longer in (knowledge or {}).get("distinct", []):
        distinct.setdefault(tuple(_words(short)), []).append(longer)
    entries = applying(knowledge, catalog)
    ids, unlisted = [], []
    for item in catalog:
        entry = entries.get(item["id"])
        parts = [item.get("name", ""), item.get("description", "")]
        if entry:
            parts += [entry.get("vi", ""), *entry.get("has", [])]
        texts = {False: [_words(part) for part in parts], True: [_accented(p) for p in parts]}
        has = any(
            _contains(texts, p, distinct.get(tuple(_words(" ".join(p[0]))), ())) for p in phrases
        )
        has = has or bool(mark and entry and entry.get("marks", {}).get(mark))
        if not without:
            if has:
                ids.append(item["id"])
        elif not _listed(item, entry):
            unlisted.append(item["id"])
        elif not has:
            ids.append(item["id"])
    return ids, unlisted


def name_hints(knowledge, catalog):
    """(confident, suggest): item id -> other names guests use for it.

    A reviewed alias is confident only when no other item has it, its words are not all in
    another item's name ("cold brew" names two drinks) and it is not an old name; every other
    alias, every draft's alias and every old name is only a suggestion (the recipe behind an
    old name may have changed). A name equal to a real item name is dropped: real names win.
    """
    entries = applying(knowledge, catalog)
    reviewed = (knowledge or {}).get("reviewed", set())
    names = {item["id"]: _normalize(item.get("name", "")) for item in catalog}
    real = set(names.values())
    owners = {}
    for ident, entry in entries.items():
        for alias in entry.get("aliases", []) + entry.get("old_names", []):
            owners.setdefault(_normalize(alias), set()).add(ident)
    confident, suggest = {}, {}
    products = {item["id"]: item.get("product_id") for item in catalog}
    for ident, entry in entries.items():
        old = {_normalize(name) for name in entry.get("old_names", [])}
        for alias in entry.get("aliases", []) + entry.get("old_names", []):
            key = _normalize(alias)
            if not key or key in real:
                continue
            words = set(key.split())
            sure = (
                entry.get("reviewed", products[ident] in reviewed)
                and key not in old
                and owners[key] == {ident}
                and not any(
                    words <= set(name.split()) for other, name in names.items() if other != ident
                )
            )
            target = confident if sure else suggest
            if alias not in target.setdefault(ident, []):
                target[ident].append(alias)
    return confident, suggest


def spoken_names(knowledge, catalog):
    """Other names guests say for menu items, to bias what the realtime voice hears.

    A reviewed entry's aliases and any applying entry's old names (an item renamed since its
    last review has only a draft, whose aliases nobody read), in menu order. A name equal to a
    real item name, or whose words its own item's name already holds, is left out: the voice
    already hears those words in the list of item names.
    """
    entries = applying(knowledge, catalog)
    reviewed = (knowledge or {}).get("reviewed", set())
    real = {_same_key(item.get("name", "")) for item in catalog}
    names, seen = [], set()
    for item in catalog:
        entry = entries.get(item["id"])
        if not entry:
            continue
        sure = entry.get("reviewed", item.get("product_id") in reviewed)
        own = set(_accented(item.get("name", "")))
        for name in (entry.get("aliases", []) if sure else []) + entry.get("old_names", []):
            name = name.strip(" .")
            key = _same_key(name)
            if not key or key in real or key in seen or set(_accented(name)) <= own:
                continue
            seen.add(key)
            names.append(name)
    return names


def _same_key(value):
    return " ".join(str(value).split()).strip(" .").casefold()


def fingerprint(knowledge):
    """Changes whenever the knowledge Codex would see changes."""
    data = {
        key: (knowledge or {}).get(key, default)
        for key, default in (("synonyms", []), ("distinct", []), ("candidates", {}), ("items", {}))
    }
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()
