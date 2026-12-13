"""Compares two versions of the voice gate core on the logged per-packet signals, offline.

    python3 -I scripts/voice_gate_counterfactual.py --old-ref GIT_REF [LOG ...]
        [--log-dir DIR]

The old core is `trendcoffee/voice_gate.py` as of GIT_REF (read with `git show`); the new core is
the working tree's. Each decision log (`.runtime/voice-gate/gate-*.jsonl`, or the LOG paths) is
replayed packet by packet through a fresh gate of each version, from the logged signals, and one
JSON summary goes to stdout, per session and in total: packets the new core keeps that the old
cut (by old reason), packets it cuts that the old kept (by new reason), each core's hold delay
(median, p90, max in ms, by guest voiceprint phase) and the newly kept packets that are unsafe.
The exit code is 1 when any newly kept packet is unsafe. It never contacts the kiosk or any
network service.

Limits of the replay (final review 2026-11-16):

- The logs hold no audio: every packet carries silence.
- Only speech packets and accepted lead-in packets are logged, so the real pauses between them are
  absent; the cores see consecutive speech where the guest paused (phrase-gap and phrase-end rules
  run on fewer pauses than live).
- `speech` is the logged packet activity when the record has it (logs from 2026-11-16 on); older
  records fall back to `vad >= 0.5`, which can differ from the live decision.
- On-time silence that a core drops while it owes debt to the native input has no `Out`: such a
  packet shows as `no_decision` (not accepted).
- Target speaker extraction always fails (every request is answered as failed), so overlap stretches
  leave by the failed-separation rule.
- The kiosk rotates its decision logs (`gate_session.LOG_KEEP`, 30 files): archive the logs a
  recorded result is computed from.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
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
PACKET_MS = 80
UNSAFE_ASD = 0.3  # a visible face this quiet is not the speaker
UNSAFE_VOICE = 0.25  # a guest voice score this low is not the guest
DEFAULT_LOG_DIR = Path(".runtime/voice-gate")
CORE_PATH = "trendcoffee/voice_gate.py"
PHASES = {True: "ready", False: "not_ready"}  # by the guest voiceprint being ready


def signals_from_log(line: dict[str, Any], signals_cls: type = Signals) -> Signals:
    """The gate's input for one logged packet. The log has no audio: the packet is silence.

    `signals_cls` is the `Signals` class of the core under test: a core loaded from a git ref has
    its own class, and its `isinstance` checks reject another module's instances.
    """
    vad = line.get("vad")
    speech = line.get("speech")  # PCM activity in new logs, historical VAD decision in old ones
    values = dict(
        t=float(line["t"]),
        pcm=bytes(PACKET_BYTES),
        speech=bool(speech) if speech is not None else vad is not None and float(vad) >= SPEECH_VAD,
        guest_asd=line.get("guest_asd"),
        guest_visible=bool(line.get("guest_visible")),
        others_talking=bool(line.get("others_talking")),
        others_near=bool(line.get("others_near")),
        scope=line.get("voice_scope", "owner"),
        playing=bool(line.get("playing")),
        guest_voice=line.get("guest_voice"),
        trend_voice=line.get("trend_voice"),
        guest_sync=line.get("guest_sync"),
        # 2026-12-05: whether the voice score was taken on this speech run / over a silent face;
        # logs from before then hold neither (a fresh score, as their core treated every score)
        voice_fresh=bool(line.get("voice_fresh", True)),
        voice_silent_face=bool(line.get("voice_silent_face", False)),
        voice_from=line.get("voice_from"),  # the score's window (2026-12-05; older logs: None)
        rms_dbfs=line.get("rms_dbfs"),
        vad=None if vad is None else float(vad),
    )
    known = {f.name for f in fields(signals_cls)}  # a core without a field ignores that signal
    return signals_cls(**{name: value for name, value in values.items() if name in known})


def replay_detailed(
    lines: list[dict[str, Any]], gate_factory: Callable[[], VoiceGate]
) -> list[dict]:
    """Like `replay`, with `delay_ms`: how long each packet's Out waited behind later packets.

    The delay is (the step call that returned the Out - the packet's own step) x 80 ms.
    """
    ordered = sorted(lines, key=lambda line: line["t"])
    gate = gate_factory()
    module = sys.modules.get(type(gate).__module__)
    signals_cls = getattr(module, "Signals", Signals)
    index: dict[float, int] = {}
    for number, line in enumerate(ordered):
        index.setdefault(line["t"], number)
    decided: dict[float, dict[str, Any]] = {}

    def take(outs: list, step: int) -> None:
        for out in outs:  # a late output carries the t of the packet it belongs to
            delay = (step - index.get(out.t, step)) * PACKET_MS
            decided[out.t] = {
                "t": out.t,
                "accepted": bool(out.accepted),
                "reason": out.reason,
                "delay_ms": float(delay),
            }

    for step, line in enumerate(ordered):
        take(gate.set_owner(line.get("owner")), step)
        gate.set_enrolment(bool(line.get("voiceprint_ready")), bool(line.get("tse_ready")))
        take(gate.step(signals_from_log(line, signals_cls)), step)
        while requests := gate.take_tse_requests():
            for request in requests:  # no TSE offline: every separation fails
                take(gate.separated(request.id, None), step)
    unknown = {"accepted": False, "reason": "no_decision", "delay_ms": 0.0}
    return [{"t": line["t"], **decided.get(line["t"], unknown)} for line in ordered]


def replay(lines: list[dict[str, Any]], gate_factory: Callable[[], VoiceGate]) -> list[dict]:
    """One decision per logged packet, in time order, from a fresh gate of `gate_factory`."""
    return [
        {key: d[key] for key in ("t", "accepted", "reason")}
        for d in replay_detailed(lines, gate_factory)
    ]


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


def _plain_result(result: dict[str, Any]) -> dict[str, Any]:
    return {
        **_plain(result),
        "by_phase": {name: _plain(part) for name, part in result["by_phase"].items()},
    }


def delay_stats(delays: list[float]) -> dict[str, Any]:
    """Median, p90 (nearest rank) and max of hold delays in ms; None values when there are none."""
    if not delays:
        return {"count": 0, "median_ms": None, "p90_ms": None, "max_ms": None}
    ordered = sorted(delays)
    rank = max(1, -(-9 * len(ordered) // 10))  # ceil(0.9 * n)
    return {
        "count": len(ordered),
        "median_ms": float(statistics.median(ordered)),
        "p90_ms": float(ordered[rank - 1]),
        "max_ms": float(ordered[-1]),
    }


def _empty_delays() -> dict[str, list[float]]:
    return {"total": [], **{name: [] for name in PHASES.values()}}


def _delays(decisions: list[dict[str, Any]], lines: list[dict[str, Any]]) -> dict[str, list]:
    """Hold delays of the accepted packets, in total and by the voiceprint phase."""
    delays = _empty_delays()
    for decision, line in zip(decisions, lines, strict=True):
        if decision["accepted"]:
            delays["total"].append(decision["delay_ms"])
            delays[PHASES[bool(line.get("voiceprint_ready"))]].append(decision["delay_ms"])
    return delays


def _plain_delays(delays: dict[str, dict[str, list]]) -> dict[str, Any]:
    return {core: {k: delay_stats(v) for k, v in parts.items()} for core, parts in delays.items()}


def _session(
    lines: list[dict[str, Any]], old_factory: Callable, new_factory: Callable
) -> tuple[dict[str, Any], dict[str, dict[str, list]]]:
    ordered = sorted(lines, key=lambda line: line["t"])
    old, new = replay_detailed(ordered, old_factory), replay_detailed(ordered, new_factory)
    delays = {"old": _delays(old, ordered), "new": _delays(new, ordered)}
    return compare(old, new, ordered), delays


def session_result(
    lines: list[dict[str, Any]], old_factory: Callable, new_factory: Callable
) -> dict[str, Any]:
    """One guest session through both cores: the differences and each core's hold delays."""
    result, delays = _session(lines, old_factory, new_factory)
    return {
        "packets": len(lines),
        **_plain_result(result),
        "hold_delay_ms": _plain_delays(delays),
    }


def summarize(paths: list[Path], old_ref: str) -> dict[str, Any]:
    old_factory = load_core_from_ref(old_ref).VoiceGate
    total = {**_empty(), "by_phase": {name: _empty() for name in PHASES.values()}}
    delays = {"old": _empty_delays(), "new": _empty_delays()}
    sessions: dict[str, Any] = {}
    packets = 0
    for path in paths:  # each file is one guest session: fresh gates
        lines = read_log(path)
        result, session_delays = _session(lines, old_factory, VoiceGate)
        _add(total, result)
        for name, part in total["by_phase"].items():
            _add(part, result["by_phase"][name])
        for core, parts in session_delays.items():
            for key, values in parts.items():
                delays[core][key].extend(values)
        key = path.name if path.name not in sessions else str(path)
        sessions[key] = {
            "packets": len(lines),
            **_plain_result(result),
            "hold_delay_ms": _plain_delays(session_delays),
        }
        packets += len(lines)
    return {
        "old_ref": old_ref,
        "files": len(paths),
        "packets": packets,
        **_plain_result(total),
        "hold_delay_ms": _plain_delays(delays),
        "sessions": sessions,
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
    summary = summarize(paths, args.old_ref)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 1 if summary["unsafe_accepts"] > 0 else 0  # a newly accepted unsafe packet fails


if __name__ == "__main__":
    raise SystemExit(main())
