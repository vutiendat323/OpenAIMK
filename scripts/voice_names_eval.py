#!/usr/bin/env python3
"""Does adding reviewed aliases and old names to the voice's name list help it hear them?

Two arms, both built with the production `codex_voice.voice_context`: the menu's item names
(N, live since 2026-11-14) against those names plus `menu_knowledge.spoken_names` (K). Same
synthetic clips in both: the 20 phrases of scripts/asr_context_eval.py (clips from
output/asr-eval-2026-11-14, for regressions) and new phrases that use other names or the
official names heard wrong live on 2026-11-19 ("bên sushi" for Pain Suisse). Each arm counts
the item words heard and the requests the voice handed to Codex (it must stay at every one).
Synthetic clips are cleaner than a guest at the kiosk: they show harm or help on the same
audio, not live error rates.

Run: PYTHONPATH=. .venv/bin/python scripts/voice_names_eval.py synth
     PYTHONPATH=. .venv/bin/python scripts/voice_names_eval.py run
"""

import argparse
import asyncio
import json
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import asr_context_eval as asr  # noqa: E402

from trendcoffee import menu_knowledge  # noqa: E402
from trendcoffee.codex_voice import voice_context  # noqa: E402
from trendcoffee.service import Service  # noqa: E402

OUT = ROOT / "output" / "voice-names-eval-2026-11-19"
OLD = ROOT / "output" / "asr-eval-2026-11-14"
NEW_PHRASES = [
    ("Cho mình một yogurt đá xay", "yogurt đá xay"),
    ("Một nâu đá mang đi", "nâu đá"),
    ("Cho mình một sữa chua xoài", "sữa chua xoài"),
    ("Một bánh sừng bò matcha", "sừng bò"),
    ("Cho mình một pizza meat lover", "meat lover"),
    ("Một bánh trứng muối", "trứng muối"),
    ("Cho mình một cà phê mỹ", "cà phê mỹ"),
    ("Một black coffee mang đi", "black coffee"),
    ("Cho mình một pizza margherita", "margherita"),
    ("Một socola dừa", "socola dừa"),
    ("Cho mình một bánh cuộn quế", "cuộn quế"),
    ("Một trà sữa earl grey", "earl grey"),
    ("Cho mình một matcha frappe", "frappe"),
    ("Một pain suisse", "pain suisse"),
    ("Cho mình một cinnamon roll", "cinnamon roll"),
    ("Một salted egg danish", "danish"),
]


def contexts():
    catalog = Service(ROOT / ".runtime" / "trendcoffee.db").menu()
    knowledge = menu_knowledge.load(menu_knowledge.REVIEWED_PATH, menu_knowledge.AUTO_PATH)
    return {"N": voice_context(catalog), "K": voice_context(catalog, knowledge)}


def clips():
    old = [
        {**x, "set": "old", "dir": str(OLD)} for x in json.loads((OLD / "labels.json").read_text())
    ]
    new = [
        {**x, "set": "new", "dir": str(OUT)} for x in json.loads((OUT / "labels.json").read_text())
    ]
    return old + new


async def run_arm(name, context, labels, voices):
    native = asr.EvalVoice(ROOT, context=context)
    rows = []
    try:
        for voice in voices:
            native.voice = voice
            heard, last, turns = [], [time.monotonic()], [0]

            async def event(method, params, heard=heard, last=last, turns=turns):
                if method == "turn/started":
                    turns[0] += 1
                elif method.endswith("outputAudio/delta"):
                    last[0] = time.monotonic()
                elif method.endswith("transcript/done") and params.get("role") == "user":
                    heard.append(params.get("text", ""))

            thread = await native.create_thread([], asr.no_tool, event)
            try:
                await native.start_filtered_voice(thread)
                await asyncio.sleep(1.0)
                for label in [x for x in labels if x["voice"] == voice]:
                    path = Path(label["dir"]) / "clips" / voice / f"{label['index']:02d}.wav"
                    with wave.open(str(path)) as wav:
                        pcm = wav.readframes(wav.getnframes())
                    pcm = bytes(12800) + pcm + bytes(32000)
                    heard.clear()
                    turns[0] = 0
                    for offset in range(0, len(pcm), 2560):
                        await native.append_audio(
                            thread, pcm[offset : offset + 2560].ljust(2560, b"\0")
                        )
                        await asyncio.sleep(0.08)
                    deadline = time.monotonic() + 15
                    while time.monotonic() < deadline:
                        if heard and time.monotonic() - last[0] > 1.5:
                            break
                        await asyncio.sleep(0.1)
                    text = " ".join(heard).strip()
                    print(
                        f"{name} {voice} {label['set']} {label['index']:02d}: {text!r}", flush=True
                    )
                    quiet = time.monotonic() + 10
                    while time.monotonic() < quiet and time.monotonic() - last[0] < 1.5:
                        await native.append_audio(thread, bytes(2560))
                        await asyncio.sleep(0.08)
                    row = {k: v for k, v in label.items() if k != "dir"}
                    rows.append({**row, "arm": name, "heard": text, "codex_turns": turns[0]})
            finally:
                await native.stop_voice(thread)
    finally:
        await native.close()
    return rows


def score(rows):
    report = {}
    for arm in ("N", "K"):
        for part_name in ("old", "new"):
            part = [r for r in rows if r["arm"] == arm and r["set"] == part_name]
            if not part:
                continue
            report[f"{arm} {part_name}"] = {
                "n": len(part),
                "item_words_heard": sum(asr.plain(r["key"]) in asr.plain(r["heard"]) for r in part),
                "item_words_without_marks": sum(
                    asr.strip_marks(asr.plain(r["key"])) in asr.strip_marks(asr.plain(r["heard"]))
                    for r in part
                ),
                "handed_to_codex": sum(r["codex_turns"] > 0 for r in part),
            }
    return report


async def run(args):
    labels = clips()
    arms = contexts()
    print({name: len(text.split()) for name, text in arms.items()}, flush=True)
    results = await asyncio.gather(
        *(run_arm(name, arms[name], labels, args.voices) for name in ("N", "K"))
    )
    rows = [row for part in results for row in part]
    (OUT / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    report = score(rows)
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    for row in rows:
        if asr.plain(row["key"]) not in asr.plain(row["heard"]):
            print(
                f"MISS {row['arm']} {row['voice']} {row['set']} {row['index']:02d}: "
                f"{row['text']!r} -> {row['heard']!r}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("synth", "run"))
    parser.add_argument("--voices", nargs="+", default=list(asr.VOICES))
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.step == "synth":
        asr.OUT, asr.PHRASES = OUT, NEW_PHRASES  # asr.synth reads both at call time
        args.limit = len(NEW_PHRASES)
        asyncio.run(asr.synth(args))
    else:
        asyncio.run(run(args))


if __name__ == "__main__":
    main()
