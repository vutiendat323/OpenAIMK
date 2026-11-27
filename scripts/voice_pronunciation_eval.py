#!/usr/bin/env python3
"""Do pronunciation hints for foreign item names help the voice write them right?

Live 2026-11-19: guests say English item names the Vietnamese way and the voice writes what it
hears ("con rô du xoài" for Cold Brew Yuzu Xoài, "Coru Original", "bên sushi" for Pain Suisse,
"rice tan ham cheese" for Croissant Ham & Cheese). Codex's realtime start has no vocabulary or
transcription setting; text in the voice's context is the only lever.

Two arms on the same audio, both with the production `voice_context` (item names and other
names): L (as live) against P (plus "how guests say the foreign names", `HINTS`). Clips: the
voice reads Vietnamese-accented sentences (`PHRASES`, spelled differently from the hints so the
test does not match a hint to itself), plus the 20 phrases of scripts/asr_context_eval.py for
regressions. Each arm counts item words written right and requests handed to Codex.

Run: PYTHONPATH=. .venv/bin/python scripts/voice_pronunciation_eval.py synth
     PYTHONPATH=. .venv/bin/python scripts/voice_pronunciation_eval.py run
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import asr_context_eval as asr  # noqa: E402
import voice_names_eval as names  # noqa: E402

OUT = ROOT / "output" / "voice-pronunciation-eval-2026-11-20"
VOICES = ("ember", "cove")
# (what the guest says, Vietnamese-accented; the words the voice must write)
PHRASES = [
    ("Cho mình hai con rô du xoài", "cold brew"),
    ("Một cô ru ô ri gi nồ", "cold brew"),
    ("Một bên xuýt", "pain suisse"),
    ("Cho mình một cờ roa xăng hem chiz", "croissant"),
    ("Một xi na môn rôn", "cinnamon"),
    ("Một xôn tịt ét đa nít", "danish"),
    ("Hai ét pres xô mang đi", "espresso"),
    ("Một a mê ri ca nô", "americano"),
    ("Một a phô ga tô", "affogato"),
    ("Một bờ lu bê ri mút", "blueberry"),
    ("Một pát sần phờ rút mút", "passion fruit"),
    ("Cho mình một mát cha ríp bần cờ roa xăng", "ribbon"),
    ("Một sờ tro bê ri mát cha la tê", "strawberry"),
    ("Một pi da bu ra ta", "burrata"),
    ("Một trà líp tông chanh mật ong", "lipton"),
    ("Một sô cô la tê", "choco latte"),
]
# How guests say the foreign words of the item names (word -> Vietnamese spellings).
HINTS = {
    "Cold Brew": "côn bru, cô bờ ru",
    "Yuzu": "du du, giu du",
    "Original": "ô ri gin, ô ri dzi nồ",
    "Pain Suisse": "panh xuýt, banh suýt",
    "Croissant": "cờ roa xăng, croa xăng",
    "Ham & Cheese": "hem en chi",
    "Cinnamon Rolls": "xi na mơn râu, xi na mon",
    "Salted Egg Danish": "xon tịt éc đa nít",
    "Espresso": "ét xờ prét xô",
    "Americano": "a mê ri ca nô",
    "Affogato": "a phô ga tô",
    "Blueberry": "blu be ri",
    "Passion Fruit": "pát xần phrút",
    "Mousse": "mút",
    "Ribbon": "ríp bơn",
    "Strawberry": "xtro be ri",
    "Matcha": "mát cha",
    "Latte": "la tê",
    "Choco": "sô cô",
    "Burrata": "bu ra ta",
    "Parma": "pác ma",
    "Njuda & Mushroom": "nờ du đa, mát rum",
    "Lipton": "líp tơn",
    "Tiramisu": "ti ra mi su",
    "Yaourt": "da ua, ya ua",
}


def hints_text():
    return (
        " Guests say the foreign words of these names the Vietnamese way; write the menu's"
        " spelling: " + "; ".join(f"{word} ({said})" for word, said in HINTS.items()) + "."
    )


def labels():
    old = json.loads((names.OLD / "labels.json").read_text())
    new = json.loads((OUT / "labels.json").read_text())
    return [
        *({**x, "set": "old", "dir": str(names.OLD)} for x in old if x["voice"] in VOICES),
        *({**x, "set": "new", "dir": str(OUT)} for x in new),
    ]


async def run(args):
    live = names.contexts()["K"]  # the live voice context: item names and other names
    arms = {
        "L": live,
        "P": live.replace(". Guests also say:", "." + hints_text() + " Guests also say:", 1),
    }
    assert arms["P"] != live
    print({name: len(text.split()) for name, text in arms.items()}, flush=True)
    rows_all = await asyncio.gather(
        *(names.run_arm(name, text, labels(), args.voices) for name, text in arms.items())
    )
    rows = [row for part in rows_all for row in part]
    (OUT / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    report = {}
    for arm in arms:
        for part in ("old", "new"):
            got = [r for r in rows if r["arm"] == arm and r["set"] == part]
            report[f"{arm} {part}"] = {
                "n": len(got),
                "item_words_heard": sum(asr.plain(r["key"]) in asr.plain(r["heard"]) for r in got),
                "item_words_without_marks": sum(
                    asr.strip_marks(asr.plain(r["key"])) in asr.strip_marks(asr.plain(r["heard"]))
                    for r in got
                ),
                "handed_to_codex": sum(r["codex_turns"] > 0 for r in got),
                "nothing_heard": sum(not r["heard"] for r in got),
            }
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    for row in rows:
        if row["set"] == "new":
            print(
                f"{row['arm']} {row['voice']} {row['index']:02d}: {row['text']!r} -> {row['heard']!r}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("synth", "run"))
    parser.add_argument("--voices", nargs="+", default=list(VOICES))
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.step == "synth":
        asr.OUT, asr.PHRASES = OUT, PHRASES  # asr.synth reads both at call time
        args.limit = len(PHRASES)
        asyncio.run(asr.synth(args))
    else:
        asyncio.run(run(args))


if __name__ == "__main__":
    main()
