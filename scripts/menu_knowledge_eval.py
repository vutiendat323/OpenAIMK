#!/usr/bin/env python3
"""How Codex answers menu questions, with real turns on the kiosk's own Codex.

Each question runs on a fresh guest thread with the kiosk's tools and the real menu. Only
kiosk_menu is answered (through Service.menu_search, as the kiosk does); every other tool call
is recorded and refused, so nothing reaches a cart, an order or the merchant. No guest data is
used. Per run it records the tool calls, Codex's final answer, the seconds from the turn's start
to its completion and the input tokens of the turn's first model call.

Run: PYTHONPATH=. .venv/bin/python scripts/menu_knowledge_eval.py --out <file.json>
     [--knowledge] (pass the real knowledge files; leave out for today's behaviour)
"""

import argparse
import asyncio
import inspect
import json
import statistics
import time
from pathlib import Path

from trendcoffee import codex_voice
from trendcoffee.codex_voice import CodexVoice
from trendcoffee.kiosk import MENU_FILTERS, TOOLS, menu_for_codex
from trendcoffee.service import Service

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = [
    "quán có món nào có whipped cream",
    "món nào không có sữa",
    "món nào ít ngọt",
    "món mát không có cà phê",
    "cho bé uống gì",
    "món nào có rượu",
    "cho mình một cà phê bạc sỉu",
]
# The eval also needs Codex's answers, the turn's end and its token use, which the kiosk does not
# forward (it stopped forwarding answers on 2026-11-21, with the unheard-answer relay).
codex_voice.FORWARDED_EVENTS = (
    *codex_voice.FORWARDED_EVENTS,
    "item/completed",
    "turn/completed",
    "thread/tokenUsage/updated",
)


def knowledge_for(service, use_knowledge):
    if use_knowledge and hasattr(service, "menu_knowledge"):
        return service.menu_knowledge()
    return None


async def one_run(codex, service, question, use_knowledge):
    calls, answers, tokens = [], [], []
    done = asyncio.Event()

    async def on_tool(params):
        name, args = params.get("tool"), params.get("arguments") or {}
        calls.append({"name": name, "args": args})
        if name != "kiosk_menu":
            raise RuntimeError("eval_only")
        result = service.menu_search(
            str(args.get("query", ""))[:500],
            args.get("queries"),
            item_ids=args.get("item_ids"),
            **{key: args[key] for key in MENU_FILTERS if key in args},
        )
        return menu_for_codex(result)

    async def on_event(method, params):
        if method == "item/completed":
            item = params.get("item") or {}
            if item.get("type") == "agentMessage" and item.get("text"):
                answers.append(item["text"])
        elif method == "thread/tokenUsage/updated" and not tokens:
            tokens.append(params["tokenUsage"]["last"]["inputTokens"])
        elif method == "turn/completed":
            done.set()

    catalog = service.menu()
    extra = {}
    if "knowledge" in inspect.signature(codex.create_thread).parameters:
        extra["knowledge"] = knowledge_for(service, use_knowledge)
    thread = await codex.create_thread(TOOLS, on_tool, on_event, catalog, **extra)
    try:
        started = time.monotonic()
        await codex.start_turn(thread, question)
        await asyncio.wait_for(done.wait(), 120)
        seconds = round(time.monotonic() - started, 2)
    finally:
        await codex.stop_voice(thread)
    return {
        "question": question,
        "tool_calls": calls,
        "answer": answers[-1] if answers else "",
        "seconds": seconds,
        "input_tokens": tokens[0] if tokens else None,
    }


async def main(args):
    paths = ()
    if args.knowledge:
        from trendcoffee import menu_knowledge

        paths = (menu_knowledge.REVIEWED_PATH, menu_knowledge.AUTO_PATH)
    kwargs = {"menu_knowledge_paths": paths} if paths else {}
    service = Service(ROOT / ".runtime" / "trendcoffee.db", **kwargs)
    codex = CodexVoice(ROOT)
    rows = []
    for _ in range(args.repeat):
        for question in QUESTIONS + (args.question or []):
            row = await one_run(codex, service, question, bool(paths))
            rows.append(row)
            print(f"{row['seconds']:6.2f}s {row['input_tokens']} {question}: {row['answer'][:90]}")
    if codex.process is not None:
        codex.process.terminate()
        await codex.process.wait()
    summary = {
        "median_seconds": statistics.median(r["seconds"] for r in rows),
        "input_tokens": sorted({r["input_tokens"] for r in rows if r["input_tokens"]}),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "runs": rows}, ensure_ascii=False, indent=1))
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--knowledge", action="store_true")
    parser.add_argument("--question", action="append", help="an extra question (repeatable)")
    asyncio.run(main(parser.parse_args()))
