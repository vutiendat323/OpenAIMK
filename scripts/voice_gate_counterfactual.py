"""Compares two versions of the voice gate core on the logged per-packet signals, offline.

    python3 -I scripts/voice_gate_counterfactual.py --old-ref GIT_REF [LOG ...]
        [--log-dir DIR]

The old core is `trendcoffee/voice_gate.py` as of GIT_REF (read with `git show`); the new core is
the working tree's. Each decision log (`.runtime/voice-gate/gate-*.jsonl`, or the LOG paths) is
replayed packet by packet through a fresh gate of each version, from the logged signals, and one
JSON summary of how the decisions differ goes to stdout. The logs hold no audio: every packet
carries silence, and target speaker extraction is never available (every separation request is
answered as failed), so only the rules that need neither are exercised. It never contacts the
kiosk or any network service.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trendcoffee.voice_gate import Signals, VoiceGate  # noqa: E402

SPEECH_VAD = 0.5  # Silero's speech threshold
PACKET_BYTES = 2560  # 80 ms of 16 kHz mono int16
UNSAFE_ASD = 0.3  # a visible face this quiet is not the speaker
UNSAFE_VOICE = 0.25  # a guest voice score this low is not the guest
DEFAULT_LOG_DIR = Path(".runtime/voice-gate")
CORE_PATH = "trendcoffee/voice_gate.py"
PHASES = {True: "ready", False: "not_ready"}  # by the guest voiceprint being ready


def signals_from_log(line: dict[str, Any]) -> Signals:
    """The gate's input for one logged packet. The log has no audio: the packet is silence."""
    vad = line.get("vad")
    values = dict(
        t=float(line["t"]),
        pcm=bytes(PACKET_BYTES),
        speech=vad is not None and float(vad) >= SPEECH_VAD,
        guest_asd=line.get("guest_asd"),
        guest_visible=bool(line.get("guest_visible")),
        others_talking=bool(line.get("others_talking")),
        playing=bool(line.get("playing")),
        guest_voice=line.get("guest_voice"),
        trend_voice=line.get("trend_voice"),
        guest_sync=line.get("guest_sync"),
        vad=None if vad is None else float(vad),
    )
    known = {f.name for f in fields(Signals)}  # a core without a field (yet) ignores that signal
    return Signals(**{name: value for name, value in values.items() if name in known})


def replay(lines: list[dict[str, Any]], gate_factory: Callable[[], VoiceGate]) -> list[dict]:
    """One decision per logged packet, in time order, from a fresh gate of `gate_factory`."""
    ordered = sorted(lines, key=lambda line: line["t"])
    gate = gate_factory()
    decided: dict[float, dict[str, Any]] = {}

    def take(outs: list) -> None:
        for out in outs:  # a late output carries the t of the packet it belongs to
            decided[out.t] = {"t": out.t, "accepted": bool(out.accepted), "reason": out.reason}

    def answer_requests() -> None:
        while requests := gate.take_tse_requests():
            for request in requests:  # no TSE offline: every separation fails
                take(gate.separated(request.id, None))

    for line in ordered:
        take(gate.set_owner(line.get("owner")))
        gate.set_enrolment(bool(line.get("voiceprint_ready")), bool(line.get("tse_ready")))
        take(gate.step(signals_from_log(line)))
        answer_requests()
    unknown = {"accepted": False, "reason": "no_decision"}
    return [{"t": line["t"], **decided.get(line["t"], unknown)} for line in ordered]


def _unsafe(line: dict[str, Any]) -> bool:
    asd, voice = line.get("guest_asd"), line.get("guest_voice")
    return (asd is not None and asd <= UNSAFE_ASD and bool(line.get("guest_visible"))) or (
        voice is not None and voice <= UNSAFE_VOICE
    )


def _empty() -> dict[str, Any]:
    return {"newly_accepted": Counter(), "newly_cut": Counter(), "unsafe_accepts": 0}


def compare(
    old: list[dict[str, Any]], new: list[dict[str, Any]], lines: list[dict[str, Any]]
) -> dict[str, Any]:
    """How the new decisions differ from the old, packet by packet (the lists line up by index).

    `newly_accepted` counts packets the new core keeps and the old cut, by old reason;
    `newly_cut` the reverse, by new reason; `unsafe_accepts` the newly accepted packets whose
    visible guest face is quiet (asd <= 0.3) or whose guest voice score is low (<= 0.25);
    `by_phase` repeats the three split by the guest voiceprint being "ready" or "not_ready".
    """
    result = _empty()
    phases = {name: _empty() for name in PHASES.values()}
    for before, after, line in zip(old, new, lines, strict=True):
        phase = phases[PHASES[bool(line.get("voiceprint_ready"))]]
        if after["accepted"] and not before["accepted"]:
            for part in (result, phase):
                part["newly_accepted"][before["reason"]] += 1
                part["unsafe_accepts"] += _unsafe(line)
        elif before["accepted"] and not after["accepted"]:
            for part in (result, phase):
                part["newly_cut"][after["reason"]] += 1
    return {**result, "by_phase": phases}


def load_core_from_ref(ref: str) -> ModuleType:
    """The voice gate core as committed at `ref`, imported under a unique module name."""
    shown = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{ref}:{CORE_PATH}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    name = f"voice_gate_core_{abs(hash((ref, shown)))}"
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / f"{name}.py"
        path.write_text(shown, encoding="utf-8")
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module  # dataclasses look their module up by name
        spec.loader.exec_module(module)
    return module


def read_log(path: Path) -> list[dict[str, Any]]:
    lines = []
    with path.open(encoding="utf-8") as handle:
        for number, text in enumerate(handle, 1):
            if text.strip():
                try:
                    lines.append(json.loads(text))
                except json.JSONDecodeError as error:
                    raise SystemExit(f"{path}:{number}: not JSON ({error.msg})") from error
    return lines


def _add(total: dict[str, Any], part: dict[str, Any]) -> None:
    total["newly_accepted"].update(part["newly_accepted"])
    total["newly_cut"].update(part["newly_cut"])
    total["unsafe_accepts"] += part["unsafe_accepts"]


def _plain(part: dict[str, Any]) -> dict[str, Any]:
    return {
        "newly_accepted": dict(part["newly_accepted"]),
        "newly_cut": dict(part["newly_cut"]),
        "unsafe_accepts": part["unsafe_accepts"],
        "newly_accepted_total": sum(part["newly_accepted"].values()),
        "newly_cut_total": sum(part["newly_cut"].values()),
    }


def summarize(paths: list[Path], old_ref: str) -> dict[str, Any]:
    old_core = load_core_from_ref(old_ref)
    total = _empty()
    phases = {name: _empty() for name in PHASES.values()}
    packets = 0
    for path in paths:  # each file is one guest session: fresh gates
        lines = sorted(read_log(path), key=lambda line: line["t"])
        result = compare(replay(lines, old_core.VoiceGate), replay(lines, VoiceGate), lines)
        _add(total, result)
        for name, part in phases.items():
            _add(part, result["by_phase"][name])
        packets += len(lines)
    return {
        "old_ref": old_ref,
        "files": len(paths),
        "packets": packets,
        **_plain(total),
        "by_phase": {name: _plain(part) for name, part in phases.items()},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--old-ref", required=True, help="git ref of the old voice gate core")
    parser.add_argument("--log-dir", type=Path, default=DEFAULT_LOG_DIR)
    parser.add_argument("logs", nargs="*", type=Path, help="decision logs (default: gate-*.jsonl)")
    args = parser.parse_args(argv)
    paths = args.logs or sorted(args.log_dir.glob("gate-*.jsonl"))
    if not paths:
        raise SystemExit(f"no decision logs found in {args.log_dir}")
    print(json.dumps(summarize(paths, args.old_ref), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
