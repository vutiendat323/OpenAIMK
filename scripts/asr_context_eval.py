#!/usr/bin/env python3
"""How well the native realtime voice hears guest menu words, under four conditions.

2026-11-14: guests' words reached Codex wrong ("cam tươi" → "kem tươi", "bánh lạnh" →
"bánh lạt", "bán chạy" → "bánh chay", "Thanh toán" → "Toán"). Codex's realtime start has no
transcription setting, so two things are measured on the same audio:

- context: the production VOICE_CONTEXT (A) against it plus the menu's names (B);
- onset: A with the first 80 ms (C) or 160 ms (D) of speech silenced, as the voice gate does
  when its VAD flags a word one packet late (`onset.missed` in .runtime/voice-gate/*.jsonl).

Guest speech is never recorded, so the clips are synthetic: the realtime voice says each
sentence word for word (appendSpeech) in several voices. They are cleaner than a guest at the
kiosk, so absolute error rates are a floor; the conditions are compared on identical audio.
No kiosk tool, merchant action or microphone is used.

Run: PYTHONPATH=. .venv/bin/python scripts/asr_context_eval.py synth
     PYTHONPATH=. .venv/bin/python scripts/asr_context_eval.py run
"""

import argparse
import asyncio
import base64
import json
import re
import sqlite3
import time
import unicodedata
import wave
from pathlib import Path

from av import AudioFrame, AudioResampler

from trendcoffee.codex_voice import VOICE_CONTEXT, CodexVoice

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output" / "asr-eval-2026-11-14"
VOICES = ("maple", "ember", "cove")
# (sentence, the words that must be heard for Codex to find the item)
PHRASES = [
    ("Cho mình một cam tươi", "cam tươi"),
    ("Một bánh lạnh mang đi", "bánh lạnh"),
    ("Cho mình xem những món bán chạy", "bán chạy"),
    ("Cho mình xem món mới", "món mới"),
    ("Thanh toán giúp mình", "thanh toán"),
    ("Cho mình một trà sữa bá tước", "bá tước"),
    ("Một cà phê muối mang đi", "cà phê muối"),
    ("Cho mình một cold brew yuzu xoài", "yuzu xoài"),
    ("Hai yaourt xoài đá xay", "xoài đá xay"),
    ("Một trà nhài hoa cúc", "nhài hoa cúc"),
    ("Cho mình một đậu đỏ đá xay", "đậu đỏ"),
    ("Một affogato", "affogato"),
    ("Cho mình một cà phê bạc xỉu", "bạc xỉu"),
    ("Một matcha coco mang đi", "matcha coco"),
    ("Cho mình một nước dừa", "nước dừa"),
    ("Một phô mai chanh dây", "chanh dây"),
    ("Cho mình một trà vải đào", "vải đào"),
    ("Một chocolate coco", "chocolate coco"),
    ("Cho mình một coffee trend", "coffee trend"),
    ("Một trà lựu nhãn", "lựu nhãn"),
]
CONDITIONS = {"A": (False, 0), "B": (True, 0), "C": (False, 80), "D": (False, 160)}


def menu_names():
    db = sqlite3.connect(f"file:{ROOT / '.runtime/trendcoffee.db'}?mode=ro", uri=True)
    names = sorted(
        {json.loads(row[0])["name"].strip(" .") for row in db.execute("SELECT data FROM menu")}
    )
    return names


def menu_context():
    return (
        VOICE_CONTEXT
        + " The menu's item names, which guests say often: "
        + ", ".join(menu_names())
        + ". Guests also say: món bán chạy, best seller, món mới, thanh toán, mang đi, tại quán."
    )


def plain(text):
    text = unicodedata.normalize("NFC", text.lower())
    return " ".join(re.findall(r"\w+", text))


def strip_marks(text):
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def resample(pcm, rate, target=16000):
    frame = AudioFrame(format="s16", layout="mono", samples=len(pcm) // 2)
    frame.planes[0].update(pcm[: len(pcm) // 2 * 2])
    frame.sample_rate = rate
    resampler = AudioResampler(format="s16", layout="mono", rate=target)
    out = bytearray()
    for piece in [*resampler.resample(frame), *resampler.resample(None)]:
        out.extend(bytes(piece.planes[0])[: piece.samples * 2])
    return bytes(out)


def clip_onset(pcm, ms):
    """Silence `ms` from the first 20 ms frame above -40 dBFS, as a late gate onset does."""
    if not ms:
        return pcm
    frame = 320 * 2
    for start in range(0, len(pcm) - frame, frame):
        chunk = memoryview(pcm)[start : start + frame].cast("h")
        if (sum(s * s for s in chunk) / len(chunk)) ** 0.5 > 327:  # -40 dBFS
            end = min(len(pcm), start + ms * 32)
            return pcm[:start] + bytes(end - start) + pcm[end:]
    return pcm


class EvalVoice(CodexVoice):
    """The kiosk's voice with an optional replacement context; Codex turns kept short."""

    def __init__(self, *args, context=VOICE_CONTEXT, **kwargs):
        super().__init__(*args, **kwargs)
        self.context = context

    def _voice_start(self, thread):
        params = super()._voice_start(thread)
        return {**params, "initialItems": [{"role": "developer", "text": self.context}]}

    async def request(self, method, params, **kwargs):
        if method == "thread/start":
            params = {
                **params,
                "developerInstructions": "Evaluation run: answer every request with 'Dạ.' only.",
                "config": {**params["config"], "model_reasoning_effort": "low"},
            }
        return await super().request(method, params, **kwargs)


class ReaderVoice(EvalVoice):
    """Synthesis only: the voice reads each appended sentence aloud, word for word."""

    def _voice_start(self, thread):
        return {
            **super()._voice_start(thread),
            "prompt": (
                "You are a Vietnamese text-to-speech reader. Say exactly the sentence you are "
                "given, word for word, as a customer ordering at a café would say it. Never "
                "answer, add, translate or delegate."
            ),
            "realtimeStartInstructions": "Read only the exact Vietnamese sentence.",
            "initialItems": [],
            "delegationAckFiller": False,
        }


async def no_tool(params):
    raise RuntimeError("no_tools_in_asr_eval")


async def synth(args):
    native = ReaderVoice(ROOT)
    labels = []
    try:
        for voice in args.voices:
            native.voice = voice
            packets, said = [], []
            last = [0.0]

            async def event(method, params, packets=packets, said=said, last=last):
                if method.endswith("outputAudio/delta"):
                    packets.append(params["audio"])
                    last[0] = time.monotonic()
                elif method.endswith("transcript/done") and params.get("role") == "assistant":
                    said.append(params.get("text", ""))

            thread = await native.create_thread([], no_tool, event)
            try:
                await native.start_filtered_voice(thread)
                await asyncio.sleep(1.0)
                for index, (text, key) in enumerate(PHRASES[: args.limit]):
                    for _attempt in range(3):
                        packets.clear()
                        said.clear()
                        await native.append_text(
                            thread,
                            "developer",
                            f"Say exactly this sentence and nothing else: {text}",
                        )
                        deadline = time.monotonic() + 15
                        while time.monotonic() < deadline:
                            if packets and said and time.monotonic() - last[0] > 0.8:
                                break
                            await asyncio.sleep(0.1)
                        if said and plain(" ".join(said)) == plain(text) and packets:
                            break
                        print(f"{voice} {index}: retry, said {said!r}", flush=True)
                        await asyncio.sleep(1.0)
                    else:
                        print(f"{voice} {index}: skipped", flush=True)
                        continue
                    rate = packets[0]["sampleRate"]
                    pcm = b"".join(base64.b64decode(p["data"]) for p in packets)
                    pcm = resample(pcm, rate)
                    path = OUT / "clips" / voice / f"{index:02d}.wav"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with wave.open(str(path), "wb") as wav:
                        wav.setnchannels(1)
                        wav.setsampwidth(2)
                        wav.setframerate(16000)
                        wav.writeframes(pcm)
                    labels.append({"voice": voice, "index": index, "text": text, "key": key})
                    print(f"{voice} {index}: {len(pcm) / 32000:.1f} s  {text}", flush=True)
                    await asyncio.sleep(0.5)
            finally:
                await native.stop_voice(thread)
    finally:
        await native.close()
    (OUT / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=1))


async def run_condition(name, labels, voices):
    with_menu, onset_ms = CONDITIONS[name]
    native = EvalVoice(ROOT, context=menu_context() if with_menu else VOICE_CONTEXT)
    rows = []
    try:
        for voice in voices:
            native.voice = voice
            heard, last, turns = [], [time.monotonic()], [0]

            async def event(method, params, heard=heard, last=last, turns=turns):
                if method == "turn/started":
                    turns[0] += 1  # the voice handed the guest's words to Codex
                elif method.endswith("outputAudio/delta"):
                    last[0] = time.monotonic()
                elif method.endswith("transcript/done") and params.get("role") == "user":
                    heard.append(params.get("text", ""))

            thread = await native.create_thread([], no_tool, event)
            try:
                await native.start_filtered_voice(thread)
                await asyncio.sleep(1.0)
                for label in [x for x in labels if x["voice"] == voice]:
                    with wave.open(str(OUT / "clips" / voice / f"{label['index']:02d}.wav")) as wav:
                        pcm = wav.readframes(wav.getnframes())
                    pcm = bytes(12800) + clip_onset(pcm, onset_ms) + bytes(32000)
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
                    print(f"{name} {voice} {label['index']:02d}: {text!r}", flush=True)
                    # Silence until Trend's reply is over, so the next clip is not a barge-in.
                    quiet = time.monotonic() + 10
                    while time.monotonic() < quiet and time.monotonic() - last[0] < 1.5:
                        await native.append_audio(thread, bytes(2560))
                        await asyncio.sleep(0.08)
                    rows.append(
                        {**label, "condition": name, "heard": text, "codex_turns": turns[0]}
                    )
            finally:
                await native.stop_voice(thread)
    finally:
        await native.close()
    return rows


def score(rows):
    report = {}
    for name in CONDITIONS:
        part = [r for r in rows if r["condition"] == name]
        if not part:
            continue
        exact = sum(plain(r["heard"]) == plain(r["text"]) for r in part)
        key = sum(plain(r["key"]) in plain(r["heard"]) for r in part)
        loose = sum(strip_marks(plain(r["key"])) in strip_marks(plain(r["heard"])) for r in part)
        first = sum(
            bool(r["heard"]) and plain(r["heard"]).split()[0] == plain(r["text"]).split()[0]
            for r in part
        )
        report[name] = {
            "n": len(part),
            "exact_sentence": exact,
            "item_words_heard": key,
            "item_words_without_marks": loose,
            "first_word_right": first,
        }
    return report


async def run(args):
    labels = json.loads((OUT / "labels.json").read_text())
    results = await asyncio.gather(
        *(run_condition(name, labels, args.voices) for name in args.conditions)
    )
    rows = [row for part in results for row in part]
    (OUT / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    report = score(rows)
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    for row in rows:
        if plain(row["key"]) not in plain(row["heard"]):
            print(
                f"MISS {row['condition']} {row['voice']} {row['index']:02d}: "
                f"{row['text']!r} -> {row['heard']!r}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("synth", "run", "score"))
    parser.add_argument("--voices", nargs="+", default=list(VOICES))
    parser.add_argument("--conditions", nargs="+", default=list(CONDITIONS))
    parser.add_argument("--limit", type=int, default=len(PHRASES))
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.step == "synth":
        asyncio.run(synth(args))
    elif args.step == "run":
        asyncio.run(run(args))
    else:
        rows = json.loads((OUT / "results.json").read_text())
        print(json.dumps(score(rows), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
