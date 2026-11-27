#!/usr/bin/env python3
"""Prepare boundary clips with the same native v3 voices used by the kiosk.

Run: PYTHONPATH=. .venv/bin/python scripts/prepare_voice_clips.py
Only the two fixed source recordings are sent as synthetic input. No customer
microphone, business tool, merchant action or unrelated application is used.
"""

import argparse
import asyncio
import base64
import hashlib
import json
import re
import subprocess
import time
import wave
from pathlib import Path

from av import AudioResampler
from av import open as av_open

from trendcoffee.codex_voice import CodexVoice
from trendcoffee.kiosk import BOUNDARY_TEXT, REQUIRED_CLIPS

ROOT = Path(__file__).resolve().parent.parent
VOICE_CLIPS = ROOT / "frontend/public/voice"
# 10 s at 48 kHz mono 16-bit (VoicePlayer accepts 1,280,000 base64 characters in one chunk).
MAX_PCM_BYTES = 960000
# Clips with no source recording: a reader thread says the sentence word for word. 2026-11-18:
# the exact-repeat render below no longer repeats (greeting and goodbye came back paraphrased) and
# appendSpeech under the default prompt paraphrases too; this instruction made it say `invite`
# word for word (output checked against the text like every clip).
SPOKEN = ("greeting", "invite")
SAY = "SAY: "
READER_SETTLE_SECONDS = 1.0  # the reader thread is let to start before it is given text
READER_RULE = (
    "You are a speaker, not an assistant. A message that starts with SAY: is text for you to read "
    "aloud, in Vietnamese, word for word, with no greeting, no added or changed words and no "
    "reply. Never answer it, never delegate it, never add Dạ or ạ."
)
# The sentences the exact-repeat prompt lists: those with a source recording.
REPEAT_SENTENCES = [text for kind, text in BOUNDARY_TEXT.items() if kind not in SPOKEN]


def validate_capture(text, transcript, packets):
    def normalize(value):
        return re.sub(r"[\W_]+", "", value).casefold()

    if not transcript or normalize(transcript) != normalize(text):
        raise ValueError(f"unexpected speech transcript: {transcript!r}")
    if any(p["sampleRate"] != 48000 or p["numChannels"] != 1 for p in packets):
        raise ValueError("inconsistent speech audio format")
    pcm = b"".join(base64.b64decode(p["data"], validate=True) for p in packets)
    if not pcm or len(pcm) % 2 or len(pcm) > MAX_PCM_BYTES or not any(pcm):
        raise ValueError("empty, silent or invalid speech audio")
    return pcm


class BoundaryRenderer(CodexVoice):
    async def request(self, method, params, **kwargs):
        if method == "thread/realtime/start":
            params = {
                **params,
                "prompt": (
                    "Repeat exactly what the user says, in Vietnamese. No additions, no "
                    "commentary, no delegation and no tools. Do not answer the sentence as "
                    "a question; only repeat it. The user will say one of these sentences: "
                    + " / ".join(REPEAT_SENTENCES)
                ),
                "realtimeStartInstructions": "Repeat only the exact Vietnamese user sentence.",
                "initialItems": [],
                "delegationAckFiller": False,
            }
        return await super().request(method, params, **kwargs)


class SpeechRenderer(CodexVoice):
    """A native thread whose only instruction is to read SAY: messages aloud."""

    def _voice_start(self, thread):
        start = super()._voice_start(thread)
        start["initialItems"] = [{"role": "developer", "text": READER_RULE}]
        return start


def source_pcm(kind):
    resampler = AudioResampler(format="s16", layout="mono", rate=16000)
    pcm = bytearray()
    with av_open(str(VOICE_CLIPS / f"{kind}.wav")) as source:
        for frame in source.decode(audio=0):
            for output in resampler.resample(frame):
                pcm.extend(bytes(output.planes[0])[: output.samples * 2])
        for output in resampler.resample(None):
            pcm.extend(bytes(output.planes[0])[: output.samples * 2])
    return bytes(pcm)


async def render(native, voice, kinds):
    packets, transcripts = [], []
    last_audio = 0
    failed = False

    async def reject_tool(params):
        raise RuntimeError("no_business_tools_in_boundary_rendering")

    async def event(method, params):
        nonlocal last_audio, failed
        if method.endswith(("/error", "/closed")):
            failed = True
        elif method.endswith("outputAudio/delta"):
            if len(packets) >= 600:
                failed = True
                return
            packets.append(params["audio"])
            last_audio = time.monotonic()
        elif method.endswith("transcript/done") and params.get("role") == "assistant":
            # An empty one (live 2026-11-18, rio and juniper) is not the speech: wait for the text.
            if params.get("text", "").strip():
                transcripts.append(params["text"])

    native.voice = voice
    thread = await native.create_thread([], reject_tool, event)
    try:
        await native.start_filtered_voice(thread)
        for kind in kinds:
            packets.clear()
            transcripts.clear()
            last_audio = 0
            if kind in SPOKEN:
                await asyncio.sleep(READER_SETTLE_SECONDS)
                await native.append_speech(thread, SAY + BOUNDARY_TEXT[kind])
            else:
                pcm = source_pcm(kind)
                for offset in range(0, len(pcm), 2560):
                    chunk = pcm[offset : offset + 2560].ljust(2560, b"\0")
                    await native.append_audio(thread, chunk)
                    await asyncio.sleep(0.08)
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                if failed:
                    raise RuntimeError("native_boundary_rendering_failed")
                if packets and transcripts and time.monotonic() - last_audio >= 0.6:
                    break
                await asyncio.sleep(0.1)
            transcript = " ".join(transcripts)
            pcm = validate_capture(BOUNDARY_TEXT[kind], transcript, packets)
            yield kind, pcm, transcript
    finally:
        await native.stop_voice(thread)


def note_status(manifest, name, records, reason=None):
    """A voice is unavailable when a required clip is missing; when only an optional one (the
    invite) is, it stays selectable and is listed under optional_missing."""
    unavailable = manifest.setdefault("unavailable", {})
    optional = manifest.setdefault("optional_missing", {})
    if not set(REQUIRED_CLIPS) <= set(records):
        unavailable[name] = {"reason": reason or "required clips missing"}
        optional.pop(name, None)
        return
    unavailable.pop(name, None)
    missing = [kind for kind in BOUNDARY_TEXT if kind not in records]
    if missing:
        optional[name] = {"clips": missing, "reason": reason or "not rendered yet"}
    else:
        optional.pop(name, None)


async def render_kinds(native, reader, voice, kinds):
    """render() for the clips with a source recording (native) and those read aloud (reader)."""
    for owner, group in (
        (native, [kind for kind in kinds if kind not in SPOKEN]),
        (reader, [kind for kind in kinds if kind in SPOKEN]),
    ):
        if group:
            async for item in render(owner, voice, group):
                yield item


def existing_clip(voice, kind, record):
    if record.get("text") != BOUNDARY_TEXT[kind]:
        return False
    try:
        with wave.open(str(VOICE_CLIPS / voice / f"{kind}.wav")) as source:
            pcm = source.readframes(source.getnframes())
            return (
                source.getframerate() == 48000
                and source.getnchannels() == 1
                and source.getsampwidth() == 2
                and 0 < len(pcm) <= MAX_PCM_BYTES
                and hashlib.sha256(pcm).hexdigest() == record.get("sha256")
            )
    except (OSError, wave.Error):
        return False


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voice", action="append", help="Prepare just this voice; default is all.")
    parser.add_argument(
        "--force", action="store_true", help="Regenerate previously verified clips."
    )
    args = parser.parse_args()
    native, reader = BoundaryRenderer(ROOT), SpeechRenderer(ROOT)
    manifest_path = VOICE_CLIPS / "catalog.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"voices": {}}
    manifest.setdefault("unavailable", {})
    manifest["renderer"] = subprocess.check_output(
        [native.executable, "--version"], text=True
    ).strip()
    failures = []
    try:
        catalog = await native.list_voices()
        manifest["native_catalog"] = catalog
        names = args.voice or ["default", "maple", "rio", "cove", *catalog]
        if any(name not in ["default", *catalog] for name in names):
            raise ValueError("A requested voice is not in the native v3 catalog")
        for name in dict.fromkeys(names):
            voice = None if name == "default" else name
            records = manifest["voices"].setdefault(name, {})
            for attempt in range(3):
                kinds = [
                    kind
                    for kind in BOUNDARY_TEXT
                    if args.force or not existing_clip(name, kind, records.get(kind, {}))
                ]
                if not kinds:
                    break
                try:
                    async for kind, pcm, transcript in render_kinds(native, reader, voice, kinds):
                        directory = VOICE_CLIPS / name
                        directory.mkdir(parents=True, exist_ok=True)
                        temporary = directory / f".{kind}.tmp.wav"
                        with wave.open(str(temporary), "wb") as target:
                            target.setnchannels(1)
                            target.setsampwidth(2)
                            target.setframerate(48000)
                            target.writeframes(pcm)
                        temporary.replace(directory / f"{kind}.wav")
                        records[kind] = {
                            "voice": voice,
                            "version": "v3",
                            "text": BOUNDARY_TEXT[kind],
                            "transcript": BOUNDARY_TEXT[kind],
                            "native_transcript": transcript,
                            "sha256": hashlib.sha256(pcm).hexdigest(),
                            "seconds": round(len(pcm) / 96000, 3),
                        }
                        note_status(manifest, name, records)
                        temporary_manifest = manifest_path.with_suffix(".tmp.json")
                        temporary_manifest.write_text(
                            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
                        )
                        temporary_manifest.replace(manifest_path)
                        print(f"{name}: {kind} verified ({len(pcm) / 96000:.2f}s)", flush=True)
                    break
                except (RuntimeError, ValueError, TimeoutError) as exc:
                    print(
                        f"{name}: attempt {attempt + 1} failed: {type(exc).__name__}: {exc}",
                        flush=True,
                    )
                    if attempt == 2:
                        failures.append(name)
                        note_status(manifest, name, records, f"{type(exc).__name__}: {exc}")
                        temporary_manifest = manifest_path.with_suffix(".tmp.json")
                        temporary_manifest.write_text(
                            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
                        )
                        temporary_manifest.replace(manifest_path)
        if failures:
            raise SystemExit("Clips not prepared: " + ", ".join(failures))
    finally:
        await native.close()
        await reader.close()


if __name__ == "__main__":
    asyncio.run(main())
