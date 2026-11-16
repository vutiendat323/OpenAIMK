"""Replays a staff capture through the kiosk voice gate offline, to tune its thresholds.

    Visual/.venv/bin/python scripts/voice_gate_replay.py CAPTURE [--asd-accept F]
        [--voice-match F] [--out approved.wav]

CAPTURE is a `.runtime/voice-gate/capture-<HHMMSS>.jsonl` file written with
`TREND_VOICE_GATE_CAPTURE=1`. Speech is recomputed with Silero VAD, the recorded face/ASD events
feed the same `VoiceGate` with the chosen thresholds, and a one-line JSON summary of decisions per
reason goes to stdout. `--out` writes the accepted audio (16 kHz mono int16 WAV) for listening.
Voice scores and target speaker extraction are not recomputed: the replay runs the ASD-only rules
(guest voiceprint not ready). It never contacts the kiosk or any network service. Delete the
capture after use.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import wave
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trendcoffee.voice_gate import DEFAULT_THRESHOLDS, Signals, Thresholds, VoiceGate  # noqa: E402

SILERO_VAD = ROOT / ".runtime/models/silero_vad.onnx"
SAMPLE_RATE = 16000
LIMITS = "asd_vad_only"
LIMITS_TEXT = (
    "Limits: the replay reproduces only the VAD and face/ASD rules of the gate (guest voiceprint "
    "not ready, no target speaker extraction). Voice scores (TitaNet) and TSE are not "
    "recomputed, so rules that need them are not exercised offline."
)
GUEST = 1  # a capture holds one guest's session; the track number is irrelevant offline


def read_capture(path: Path) -> list[dict[str, Any]]:
    packets = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    packets.append(json.loads(line))
                except json.JSONDecodeError as error:
                    raise SystemExit(f"{path}:{number}: not JSON ({error.msg})") from error
    return packets


def replay(
    packets: list[dict[str, Any]], vad: Any, thresholds: Thresholds = DEFAULT_THRESHOLDS
) -> tuple[dict[str, Any], bytes]:
    """Feeds the packets to a fresh gate; returns (summary, accepted audio)."""
    gate = VoiceGate(thresholds)
    gate.reset(GUEST)
    vad.reset()
    reasons: Counter[str] = Counter()
    approved = bytearray()
    accepted = 0

    def take(outs: list) -> None:
        nonlocal accepted
        for out in outs:
            reasons[out.reason] += 1
            if out.accepted:
                accepted += 1
                approved.extend(out.pcm)

    for packet in packets:
        pcm = base64.b64decode(packet["pcm"])
        signals = Signals(
            t=float(packet["t"]),
            pcm=pcm,
            speech=bool(vad.packet(pcm)),
            vad=getattr(vad, "last_probability", None),
            guest_asd=packet["guest_asd"],
            guest_visible=bool(packet["guest_visible"]),
            others_talking=bool(packet["others_talking"]),
            playing=bool(packet["playing"]),
        )
        take(gate.step(signals))
        gate.take_tse_requests()  # no TSE offline: an open overlap stretch stays unanswered
    if packets:  # a silent packet ends an utterance still held at the end of the capture
        end = float(packets[-1]["t"]) + 0.08
        tail = Signals(end, bytes(len(pcm)), False, None, False, False, False)
        take([out for out in gate.step(tail) if out.t != end])
    summary = {
        "packets": len(packets),
        "reasons": dict(sorted(reasons.items())),
        "accepted": accepted,
        "limits": LIMITS,
    }
    return summary, bytes(approved)


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)


def main(argv: list[str] | None = None, *, vad: Any = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog=LIMITS_TEXT,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("capture", type=Path)
    parser.add_argument(
        "--asd-accept",
        type=float,
        default=DEFAULT_THRESHOLDS.asd_accept,
        help="guest ASD score that counts as the guest speaking (default: %(default)s)",
    )
    parser.add_argument(
        "--voice-match",
        type=float,
        default=DEFAULT_THRESHOLDS.voice_match,
        help="guest voice-match threshold; NO EFFECT offline because voice scores are not "
        "recomputed (kept for the live gate's tuning vocabulary)",
    )
    parser.add_argument("--out", type=Path, help="write the accepted audio as a 16 kHz mono WAV")
    args = parser.parse_args(argv)
    if vad is None:
        from trendcoffee.vad import SileroVad  # needs numpy + onnxruntime (perception env)

        vad = SileroVad(SILERO_VAD)
    thresholds = replace(
        DEFAULT_THRESHOLDS, asd_accept=args.asd_accept, voice_match=args.voice_match
    )
    summary, approved = replay(read_capture(args.capture), vad, thresholds)
    print(json.dumps(summary))
    if args.out is not None:
        write_wav(args.out, approved)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
