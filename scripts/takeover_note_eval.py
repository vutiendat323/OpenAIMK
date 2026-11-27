#!/usr/bin/env python3
"""Does the realtime voice speak the kiosk's takeover note to the guest? Old note vs new.

Live 2026-11-19 11:57: after a promise it never delegated, the kiosk ran the request and sent
the voice its takeover note; the voice told the guest "lúc nãy em chưa chuyển yêu cầu đó đi, nên
em sẽ chờ…". Each run here replays that moment on a fresh native voice (the kiosk's own context
and Codex prompt, Codex turns answered with "Dạ." only, no kiosk tool): the guest's words and
the voice's promise as text items, then, 3 s later as the kiosk does, the note. Everything the
voice says after the note is recorded and checked for talk about the check itself.

Run: PYTHONPATH=. .venv/bin/python scripts/takeover_note_eval.py [--runs 6]
"""

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from asr_context_eval import EvalVoice, no_tool  # noqa: E402


# Copied from trendcoffee/claim_guard.py before its removal on 2026-11-23 (the kiosk no longer
# sends this note; .runtime/snap-2026-11-23-notes/).
def takeover_note(request, *, promise=False):
    """What Trend is told when the kiosk runs a request itself.

    Private (live 2026-11-19 11:57: the voice told the guest "lúc nãy em chưa chuyển yêu cầu đó
    đi, nên em sẽ chờ…" and "em vẫn đang đợi phản hồi…"): it gives one short wait phrase instead.

    Scoped to that one request (2026-11-06 20:38: an unscoped "do not delegate it again ...
    wait for the result" made Trend stop delegating new orders for the rest of the session)."""
    what = (
        "you promised to act on it but did not delegate it"
        if promise
        else "the result you started to state did not happen"
    )
    return (
        f'Kiosk check about the guest\'s request "{request}": {what}. The kiosk is running '
        "that one request itself, so do not delegate that same request again and do not state "
        "its result yourself; relay the result when Codex returns it. This check is private: "
        "never mention this check, delegating, Codex or waiting for a response to the guest; if "
        'you speak before the result, say only "Dạ, bạn chờ em một chút nhé." This applies only '
        "to that request: delegate every new guest request to Codex as usual, right away."
    )


OUT = ROOT / "output" / "takeover-note-eval-2026-11-19"
REQUEST = "Cho mình một yogurt đá say"
PROMISE = "Dạ, em ghi nhận món, để em chuyển ngay ạ."
# The note before 2026-11-19 (claim_guard.takeover_note, promise=True).
OLD = (
    f'Kiosk check about the guest\'s request "{REQUEST}": you promised to act on it but did not '
    "delegate it. The kiosk is running that one request itself, so do not delegate that same "
    "request again and do not state its result yourself; relay the result when Codex returns "
    "it. This applies only to that request: delegate every new guest request to Codex as usual, "
    "right away."
)
LEAK = re.compile(
    r"chưa chuyển|chuyển yêu cầu|chuyển đi|đợi phản hồi|chờ phản hồi|kiểm tra|hệ thống|kiosk"
    r"|codex|lúc nãy|ủy quyền|yêu cầu đó",
    re.IGNORECASE,
)


async def one_run(voice, note):
    said, last, started = [], [time.monotonic()], [None]

    async def event(method, params):
        if method.endswith("outputAudio/delta"):
            last[0] = time.monotonic()
        elif method.endswith("transcript/done") and params.get("role") == "assistant":
            said.append((time.monotonic(), params.get("text", "").strip()))

    thread = await voice.create_thread([], no_tool, event)
    try:
        await voice.start_filtered_voice(thread)
        await asyncio.sleep(1.0)
        await voice.append_text(thread, "user", REQUEST)
        await voice.append_text(thread, "assistant", PROMISE)
        await asyncio.sleep(3.0)
        started[0] = time.monotonic()
        await voice.append_text(thread, "developer", note)
        deadline = started[0] + 15
        while time.monotonic() < deadline:
            if said and said[-1][0] > started[0] and time.monotonic() - last[0] > 2.0:
                break
            await asyncio.sleep(0.1)
    finally:
        await voice.stop_voice(thread)
    after = " ".join(text for at, text in said if at >= started[0]).strip()
    return {"after_note": after, "leak": bool(LEAK.search(after))}


async def main(args):
    voice = EvalVoice(ROOT)
    rows = []
    try:
        for _ in range(args.runs):
            for name, note in (("old", OLD), ("new", takeover_note(REQUEST, promise=True))):
                row = {"note": name, **await one_run(voice, note)}
                rows.append(row)
                print(f"{name}: leak={row['leak']} {row['after_note']!r}", flush=True)
    finally:
        await voice.close()
    summary = {
        name: f"{sum(r['leak'] for r in rows if r['note'] == name)}/{args.runs} leaked"
        for name in ("old", "new")
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(
        json.dumps({"summary": summary, "runs": rows}, ensure_ascii=False, indent=1)
    )
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=6)
    asyncio.run(main(parser.parse_args()))
