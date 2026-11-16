"""Reads kiosk voice-gate decision logs: where lip sync cut speech and where the VAD started late.

    python3 -I scripts/voice_gate_trace.py [--json] .runtime/voice-gate/gate-HHMMSS-N.jsonl ...

Overlap: speech while another visible face talked and what happened to it (TSE separated, the
raw mix sent, or cut); the times of every TSE call are in av-worker.log ("TSE calls this guest").
Lip-sync cuts: runs of `silenced_lip_sync` packets (80 ms each) with their length, lowest lip-sync
score and whether the guest's face was talking (ASD >= 0.7, Trend silent): a cut over a talking
face is the suspect kind. VAD onsets: the first speech packet of each run carries the packets just
before it (`onset`, written by trendcoffee/gate_session.py); a speech-level packet there means the
VAD said "speech" late and the word's start went to Trend as silence. Since 2026-11-16 the gate
sends up to two such packets with their utterance (`kept_lead_in`); they are counted per utterance.
Numbers only; reads files.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

PACKET_S = 0.08
ASD_TALKING = 0.7
ONSET_SPEECH_DBFS = -38.0  # as in trendcoffee/gate_session.py
ONSET_NEAR_DB = 10.0


def _clock(t: float) -> str:
    return datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S.%f")[:-4]


def read(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def lip_sync_cuts(rows: list[dict]) -> list[dict]:
    runs: list[list[dict]] = []
    for r in rows:
        if r.get("reason") != "silenced_lip_sync":
            continue
        if runs and r["t"] - runs[-1][-1]["t"] <= PACKET_S * 1.5:
            runs[-1].append(r)
        else:
            runs.append([r])
    cuts = []
    for run in runs:
        scores = [r["guest_sync"] for r in run if r.get("guest_sync") is not None]
        cuts.append(
            {
                "t": run[0]["t"],
                "packets": len(run),
                "ms": round(len(run) * PACKET_S * 1000),
                "min_sync": min(scores) if scores else None,
                "guest_face": any(
                    (r.get("guest_asd") or 0) >= ASD_TALKING and not r.get("playing") for r in run
                ),
                "voice": max((r["guest_voice"] for r in run if r.get("guest_voice")), default=None),
            }
        )
    return cuts


def onsets(rows: list[dict]) -> dict:
    traced = [r for r in rows if isinstance(r.get("onset"), dict)]
    # A run that starts while Trend plays is its own echo, not a guest word the VAD missed.
    runs = [r for r in traced if not r.get("playing")]
    missed = []
    for r in runs:
        onset = r["onset"]
        if not onset.get("missed"):
            continue
        level = r.get("rms_dbfs")
        floor = (
            ONSET_SPEECH_DBFS if level is None else max(ONSET_SPEECH_DBFS, level - ONSET_NEAR_DB)
        )
        loud = [p for p in onset.get("pre", []) if (p.get("rms_dbfs") or -96.0) >= floor]
        missed.append(
            {
                "t": r["t"],
                "ms": round(len(loud) * PACKET_S * 1000),
                "pre_vad": [p.get("vad") for p in onset.get("pre", [])],
                "pre_rms_dbfs": [p.get("rms_dbfs") for p in onset.get("pre", [])],
                "onset_rms_dbfs": level,
                "reason": r.get("reason"),
            }
        )
    lead = [r for r in rows if r.get("reason") == "kept_lead_in"]
    utterances = sum(
        1 for i, r in enumerate(lead) if i == 0 or r["t"] - lead[i - 1]["t"] > PACKET_S * 1.5
    )
    return {
        "runs": len(runs),
        "missed": len(missed),
        "missed_runs": missed,
        "during_playback": len(traced) - len(runs),
        "lead_in": {
            "utterances": utterances,
            "packets": len(lead),
            "ms": round(len(lead) * PACKET_S * 1000),
        },
    }


OVERLAP_REASONS = ("separated", "kept_mix_tse_failed", "kept_mix_overlap", "silenced_overlap")


def overlap(rows: list[dict]) -> dict:
    """Speech while another visible face talked, and what the gate did with overlapped audio:
    `separated` (TSE extracted the guest), `kept_mix_*` (the raw mix went to Trend), or cut."""
    outcomes: dict[str, int] = {}
    for r in rows:
        if r.get("reason") in OVERLAP_REASONS:
            outcomes[r["reason"]] = outcomes.get(r["reason"], 0) + 1
    return {"others_talking": sum(1 for r in rows if r.get("others_talking")), "outcomes": outcomes}


def report(path: Path) -> dict:
    rows = read(path)
    return {
        "file": path.name,
        "packets": len(rows),
        "lip_sync_cuts": lip_sync_cuts(rows),
        "onsets": onsets(rows),
        "overlap": overlap(rows),
    }


def show(result: dict) -> None:
    cuts = result["lip_sync_cuts"]
    suspect = [c for c in cuts if c["guest_face"]]
    print(f"{result['file']}: {result['packets']} speech packets")
    print(
        f"  lip-sync cuts: {len(cuts)} runs, {sum(c['ms'] for c in cuts)} ms; over the guest's "
        f"talking face: {len(suspect)} runs, {sum(c['ms'] for c in suspect)} ms"
    )
    for c in cuts:
        mark = "!" if c["guest_face"] else " "
        print(
            f"   {mark} {_clock(c['t'])} {c['ms']:4d} ms  lowest sync {c['min_sync']}  "
            f"voice {c['voice']}"
        )
    ov = result["overlap"]
    print(
        f"  overlap: {ov['others_talking']} packets with another face talking; outcomes "
        f"{ov['outcomes'] or 'none'} (separated = TSE worked, kept_mix_* = raw mix sent)"
    )
    o = result["onsets"]
    print(
        f"  VAD onsets while Trend is silent: {o['runs']} runs, word start missed in "
        f"{o['missed']} ({o['during_playback']} runs during Trend's playback not counted)"
    )
    lead = o["lead_in"]
    print(
        f"  word starts sent with their utterance: {lead['utterances']} utterances, "
        f"{lead['packets']} packets ({lead['ms']} ms)"
    )
    for m in o["missed_runs"]:
        pairs = zip(m["pre_vad"], m["pre_rms_dbfs"], strict=True)
        pre = ", ".join(f"{vad}/{level}" for vad, level in pairs)
        print(
            f"   ! {_clock(m['t'])} ~{m['ms']} ms before the VAD onset (vad/dBFS: {pre}; "
            f"onset {m['onset_rms_dbfs']} dBFS, {m['reason']})"
        )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="one JSON report (one log) or a list")
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    results = [report(path) for path in args.logs]
    if args.json:
        print(json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False))
    else:
        for result in results:
            show(result)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
