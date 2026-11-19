"""Prepared native speech must be complete, intelligible and voice-specific."""

import base64
import hashlib
import json
import wave

import pytest

from trendcoffee.kiosk import BOUNDARY_TEXT, REQUIRED_CLIPS, VOICE_CLIPS


def packet(pcm=b"\x00\x01" * 480):
    return {"data": base64.b64encode(pcm).decode(), "sampleRate": 48000, "numChannels": 1}


def test_rendered_clip_requires_the_complete_expected_sentence():
    from scripts.prepare_voice_clips import validate_capture

    text = BOUNDARY_TEXT["greeting"]
    assert validate_capture(text, text, [packet()]) == b"\x00\x01" * 480
    for transcript in ("", "Chào bạn", text + " Bạn có khỏe không?"):
        with pytest.raises(ValueError, match="transcript"):
            validate_capture(text, transcript, [packet()])


@pytest.mark.parametrize(
    "packets",
    [
        [],
        [packet(bytes(960))],
        [packet(b"x")],
        [packet(), {**packet(), "sampleRate": 24000}],
        [packet(b"\x00\x01" * 240000)],
    ],
)
def test_rendered_clip_rejects_empty_silent_or_inconsistent_audio(packets):
    from scripts.prepare_voice_clips import validate_capture

    text = BOUNDARY_TEXT["greeting"]
    with pytest.raises(ValueError, match="audio"):
        validate_capture(text, text, packets)


def test_preparation_does_not_reuse_an_oversized_existing_clip(tmp_path, monkeypatch):
    from scripts import prepare_voice_clips as prepare

    monkeypatch.setattr(prepare, "VOICE_CLIPS", tmp_path)
    directory = tmp_path / "maple"
    directory.mkdir()
    pcm = b"\x00\x01" * 240000
    with wave.open(str(directory / "greeting.wav"), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(48000)
        target.writeframes(pcm)
    record = {"text": BOUNDARY_TEXT["greeting"], "sha256": hashlib.sha256(pcm).hexdigest()}
    assert not prepare.existing_clip("maple", "greeting", record)


def test_all_available_voices_have_verified_native_boundary_recordings():
    voices = {
        "default",
        "juniper",
        "maple",
        "spruce",
        "ember",
        "vale",
        "breeze",
        "arbor",
        "sol",
        "cove",
        "aube",
        "bubbie",
        "haetsal",
        "hanul",
        "himari",
        "leher",
        "miko",
        "neer",
        "porto",
        "rindo",
        "rio",
        "rivage",
        "selva",
        "sonna",
        "tinta",
        "viola",
    }
    manifest = json.loads((VOICE_CLIPS / "catalog.json").read_text())
    assert set(manifest["voices"]) == voices
    assert set(manifest["native_catalog"]) == voices - {"default"}
    assert set(manifest["unavailable"]) == {"porto", "selva"}
    for name, clips in manifest["voices"].items():
        if name in manifest["unavailable"]:
            assert not set(REQUIRED_CLIPS) <= set(clips)
            assert manifest["unavailable"][name]["reason"]
            continue
        assert set(REQUIRED_CLIPS) <= set(clips) <= set(BOUNDARY_TEXT)
        for kind, record in clips.items():
            assert record["voice"] == (None if name == "default" else name)
            assert record["version"] == "v3"
            assert record["text"] == BOUNDARY_TEXT[kind]
            assert record["transcript"] == BOUNDARY_TEXT[kind]
            with wave.open(str(VOICE_CLIPS / name / f"{kind}.wav")) as source:
                assert source.getframerate() == 48000
                assert source.getnchannels() == 1 and source.getsampwidth() == 2
                assert 0.5 < source.getnframes() / source.getframerate() < 12
                pcm = source.readframes(source.getnframes())
                assert any(pcm)
                assert len(base64.b64encode(pcm)) <= 600000
                assert hashlib.sha256(pcm).hexdigest() == record["sha256"]
    for kind in REQUIRED_CLIPS:
        assert (
            manifest["voices"]["maple"][kind]["sha256"] != manifest["voices"]["rio"][kind]["sha256"]
        )


class FakeReader:
    """Stands in for a native reader thread: it reads out what append_speech is given."""

    def __init__(self, transcript=None):
        self.transcript, self.voice, self.said, self.stopped = transcript, "x", [], False

    async def create_thread(self, tools, on_tool, on_event, catalog=None, knowledge=None):
        self.on_event = on_event
        return "thread"

    async def start_filtered_voice(self, thread):
        pass

    async def append_speech(self, thread, text):
        self.said.append(text)
        await self.on_event("thread/realtime/outputAudio/delta", {"audio": packet()})
        await self.on_event(
            "thread/realtime/transcript/done",
            {"role": "assistant", "text": self.transcript or text.removeprefix("SAY: ")},
        )

    async def stop_voice(self, thread):
        self.stopped = True


def test_a_spoken_clip_is_read_aloud_and_checked_against_its_text():
    import asyncio

    from scripts import prepare_voice_clips as prepare

    async def render(reader):
        return [item async for item in prepare.render(reader, None, ["invite"])]

    reader = FakeReader()
    [(kind, pcm, transcript)] = asyncio.run(render(reader))
    assert (kind, pcm, transcript) == ("invite", b"\x00\x01" * 480, BOUNDARY_TEXT["invite"])
    assert reader.said == ["SAY: " + BOUNDARY_TEXT["invite"]] and reader.voice is None
    assert reader.stopped
    with pytest.raises(ValueError, match="transcript"):
        asyncio.run(render(FakeReader("Dạ, mời bạn ghé Trend để chọn món yêu thích ạ.")))


def test_only_the_sentences_repeated_from_recordings_are_in_the_repeat_prompt():
    from scripts import prepare_voice_clips as prepare

    assert prepare.SPOKEN == ("invite",) and set(prepare.SPOKEN) <= set(BOUNDARY_TEXT)
    assert BOUNDARY_TEXT["invite"] not in prepare.REPEAT_SENTENCES
    assert BOUNDARY_TEXT["greeting"] in prepare.REPEAT_SENTENCES


def test_a_late_transcript_is_waited_for_and_an_empty_one_is_ignored(monkeypatch):
    import asyncio

    from scripts import prepare_voice_clips as prepare

    monkeypatch.setattr(prepare, "READER_SETTLE_SECONDS", 0)

    class SlowTranscript(FakeReader):
        async def append_speech(self, thread, text):
            await self.on_event("thread/realtime/outputAudio/delta", {"audio": packet()})
            await self.on_event(
                "thread/realtime/transcript/done", {"role": "assistant", "text": ""}
            )
            asyncio.get_running_loop().call_later(
                1.0,
                lambda: asyncio.ensure_future(
                    self.on_event(
                        "thread/realtime/transcript/done",
                        {"role": "assistant", "text": BOUNDARY_TEXT["invite"]},
                    )
                ),
            )

    async def render():
        return [item async for item in prepare.render(SlowTranscript(), None, ["invite"])]

    [(kind, pcm, transcript)] = asyncio.run(render())
    assert (kind, transcript) == ("invite", BOUNDARY_TEXT["invite"])


def test_a_failed_optional_clip_does_not_make_a_voice_unavailable():
    from scripts import prepare_voice_clips as prepare

    done = {kind: {} for kind in BOUNDARY_TEXT}
    manifest = {"unavailable": {"rio": {"reason": "old"}}, "optional_missing": {"rio": {}}}
    prepare.note_status(manifest, "rio", done)
    assert manifest == {"unavailable": {}, "optional_missing": {}}

    no_invite = {kind: {} for kind in REQUIRED_CLIPS}
    prepare.note_status(manifest, "rio", no_invite, "empty transcript")
    assert manifest == {
        "unavailable": {},
        "optional_missing": {"rio": {"clips": ["invite"], "reason": "empty transcript"}},
    }

    prepare.note_status(manifest, "juniper", {"greeting": {}}, "no speech")
    assert manifest["unavailable"] == {"juniper": {"reason": "no speech"}}
    assert "juniper" not in manifest["optional_missing"]
