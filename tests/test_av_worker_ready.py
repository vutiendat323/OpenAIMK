"""Session readiness uses live Visual evidence and actual processing tasks."""

import asyncio
import importlib
import sys
import time
from pathlib import Path
from types import SimpleNamespace


def test_worker_requires_visual_handshake_fresh_live_face_and_running_pipeline(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "Audio/src"))
    from audio.domain.evidence import FaceTrackBuffer

    stdout = sys.stdout
    try:
        worker_module = importlib.import_module("trendcoffee.av_worker")
    finally:
        sys.stdout = stdout

    async def run():
        worker = worker_module.Worker()
        worker.faces = FaceTrackBuffer()
        processing = asyncio.get_running_loop().create_future()
        worker.stream = SimpleNamespace(_worker=processing, _releaser=processing)
        worker.bridge = SimpleNamespace(ready=False)
        assert not worker.media_ready()
        worker.bridge.ready = True
        assert not worker.media_ready()
        worker.faces.add({"ts": time.time() - 2, "tracks": [{"track_id": 7, "distance_m": 0.5}]})
        assert not worker.media_ready()
        worker.faces.add({"ts": time.time(), "tracks": []})
        assert not worker.media_ready()
        worker.faces.add({"ts": time.time(), "tracks": [{"track_id": 7, "distance_m": 0.5}]})
        assert worker.media_ready()
        worker.bridge.ready = False
        assert not worker.media_ready()
        worker.bridge.ready = True
        processing.set_result(None)
        assert not worker.media_ready()

    asyncio.run(run())


def test_worker_acknowledges_only_completed_session_initialization(monkeypatch):
    stdout = sys.stdout
    try:
        worker_module = importlib.import_module("trendcoffee.av_worker")
    finally:
        sys.stdout = stdout
    messages = []
    monkeypatch.setattr(worker_module, "write", messages.append)

    async def run():
        worker = worker_module.Worker()
        initializing, ready = asyncio.Event(), asyncio.Event()

        async def begin(message):
            worker.generation = message["generation"]
            initializing.set()
            await ready.wait()

        worker.begin = begin
        command = asyncio.create_task(
            worker.command({"type": "begin", "generation": 8, "request_id": 3})
        )
        await initializing.wait()
        assert not messages
        ready.set()
        await command
        assert messages == [{"type": "session_ready", "generation": 8, "request_id": 3}]
        worker.media_ready = lambda: False
        await worker.command({"type": "check_ready", "generation": 8, "request_id": 4})
        assert messages[-1] == {"type": "error", "generation": 8, "request_id": 4}

    asyncio.run(run())


def test_a_session_publishes_its_fusion_state_to_the_visual_console(monkeypatch):
    """2026-11-05: the Visual console never showed "TARGET LOCKED" or the audio monitor.

    `SpeakerStream` creates its operator console (which streams `voice_monitor_start` and
    `voice_telemetry` to Visual) only when it gets `speaker_settings`; the worker passed none.
    Levels and verdicts only: no PCM leaves through the console.
    """
    from types import ModuleType

    stdout = sys.stdout
    try:
        worker_module = importlib.import_module("trendcoffee.av_worker")
    finally:
        sys.stdout = stdout
    created = {}

    class Stream:
        def __init__(self, **kwargs):
            created.update(kwargs)

        async def start(self):
            pass

        async def close(self):
            pass

    class Faces:
        def fresh(self, now, max_age):
            return True

    class Bridge:
        ready = True

        def __init__(self, url, session_id, faces):
            pass

        def offer_telemetry(self, snapshot):
            pass

    fakes = {
        "audio": ModuleType("audio"),
        "audio.application": ModuleType("audio.application"),
        "audio.application.stream": SimpleNamespace(SpeakerStream=Stream),
        "audio.application.embedding": SimpleNamespace(
            bot_audio_sink=lambda embedder, bot: lambda *args: None
        ),
        "audio.domain": ModuleType("audio.domain"),
        "audio.domain.evidence": SimpleNamespace(FaceTrackBuffer=Faces),
        "audio.domain.identity": SimpleNamespace(
            BotVoiceprint=lambda: SimpleNamespace(embedding=None)
        ),
        "audio.domain.fusion": SimpleNamespace(
            FusionGate=lambda settings, faces, fsm_state, bot_voiceprint: SimpleNamespace(
                settings=settings, bot_voiceprint=bot_voiceprint
            )
        ),
        "audio.domain.settings": SimpleNamespace(
            settings_from_mapping=lambda values: SimpleNamespace(**values)
        ),
        "audio.infrastructure": ModuleType("audio.infrastructure"),
        "audio.infrastructure.vision": ModuleType("audio.infrastructure.vision"),
        "audio.infrastructure.vision.asd_bridge": SimpleNamespace(VisionAudioBridge=Bridge),
    }
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)

    async def run():
        worker = worker_module.Worker()
        worker.diarizer = worker.embedder = worker.separator = None  # models from load()
        worker.media_ready = lambda: True
        worker.listen_faces = lambda url, generation: asyncio.sleep(0)
        await worker.begin({"generation": 1, "session_id": "s1"})
        settings = created.get("speaker_settings")
        assert settings is not None, "without settings the stream has no console"
        assert settings.vision_asd and settings.identity == "fusion"
        assert created["gate"].settings is settings, "the console shows the gate's own settings"
        assert created["gate"].bot_voiceprint == worker.bot_voiceprint  # Trend's echo by voice
        await worker.end()

    asyncio.run(run())


def _worker_module():
    stdout = sys.stdout
    try:
        return importlib.import_module("trendcoffee.av_worker")
    finally:
        sys.stdout = stdout


def test_voice_gate_mode_defaults_to_fusion_and_rejects_unknown_values(monkeypatch, capsys):
    worker_module = _worker_module()
    monkeypatch.delenv("TREND_VOICE_GATE", raising=False)
    assert worker_module.voice_gate_mode() == "fusion"
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    assert worker_module.voice_gate_mode() == "gate"
    monkeypatch.setenv("TREND_VOICE_GATE", "passthrough")
    assert worker_module.voice_gate_mode() == "passthrough"
    monkeypatch.setenv("TREND_VOICE_GATE", "fusion")
    assert worker_module.voice_gate_mode() == "fusion"
    assert capsys.readouterr().err == ""
    monkeypatch.setenv("TREND_VOICE_GATE", "abc")
    assert worker_module.voice_gate_mode() == "fusion"
    warning = capsys.readouterr().err
    assert "TREND_VOICE_GATE" in warning and warning.count("\n") == 1


def test_gate_mode_begins_a_gate_session_instead_of_the_speaker_stream(monkeypatch, tmp_path):
    """TREND_VOICE_GATE=gate: the worker drives a GateSession; Fusion's SpeakerStream is unused."""
    import base64
    from types import ModuleType

    from trendcoffee.gate_session import GateSession

    worker_module = _worker_module()
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    monkeypatch.setattr(worker_module, "GATE_LOG_DIR", tmp_path / "voice-gate")

    class Stream:
        def __init__(self, **kwargs):
            raise AssertionError("gate mode must not build the SpeakerStream")

    class Faces:
        def fresh(self, now, max_age=1.0):
            return True

        def anchor(self, now, max_m):
            return {"track_id": 4}

        def present(self, track, t0, t1):
            return True

        def tracks_at(self, t):
            return [{"track_id": 4, "distance_m": 1.1}]

        def active_speaker(self, *args, **kwargs):
            return 0.95

    bridges = []

    class Bridge:
        ready = True
        stream_id = "mic"

        def __init__(self, url, session_id, faces):
            self.pins, self.offered, self.closed = [], [], False
            bridges.append(self)

        async def start(self):
            pass

        def pin(self, track_id):
            self.pins.append(track_id)

        async def wait_for_evidence(self, faces, t0, t1, *, timeout, track_id=None):
            pass

        def offer(self, pcm, rate, channels):
            self.offered.append(pcm)
            t = len(self.offered) * 0.08
            return SimpleNamespace(start=t, end=t + 0.08, stream_id=self.stream_id)

        async def close(self):
            self.closed = True

    fakes = {
        "audio": ModuleType("audio"),
        "audio.application": ModuleType("audio.application"),
        "audio.application.stream": SimpleNamespace(SpeakerStream=Stream),
        "audio.application.embedding": SimpleNamespace(
            bot_audio_sink=lambda embedder, bot: lambda *args: None
        ),
        "audio.domain": ModuleType("audio.domain"),
        "audio.domain.evidence": SimpleNamespace(FaceTrackBuffer=Faces, VISION_WINDOW_SECS=0.2),
        "audio.domain.identity": SimpleNamespace(
            BotVoiceprint=lambda: SimpleNamespace(embedding=None)
        ),
        "audio.infrastructure": ModuleType("audio.infrastructure"),
        "audio.infrastructure.vision": ModuleType("audio.infrastructure.vision"),
        "audio.infrastructure.vision.asd_bridge": SimpleNamespace(VisionAudioBridge=Bridge),
    }
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)

    async def run():
        worker = worker_module.Worker()
        worker.diarizer = None
        worker.embedder = worker.separator = None
        worker.media_ready = lambda: True
        worker.listen_faces = lambda url, generation: asyncio.sleep(0)
        await worker.begin(
            {"generation": 1, "session_id": "s1", "track_id": 4, "presence_stay_m": 1.05}
        )
        session = worker.session
        assert isinstance(session, GateSession) and worker.stream is None
        assert session.stay_m == 1.05
        assert worker.bot is None and worker.bot_sink is None  # gate mode skips Trend voiceprint
        bridge = bridges[0]
        assert bridge.pins == [4] and session.owner == 4

        pcm = bytes(range(256)) * 10
        await worker.command(
            {"type": "audio", "generation": 1, "data": base64.b64encode(pcm).decode("ascii")}
        )
        assert bridge.offered == [pcm]
        event = await asyncio.wait_for(worker.output.get(), 1)
        assert event["type"] == "pcm" and event["generation"] == 1
        assert base64.b64decode(event["data"]) == bytes(2560)  # outside the session range
        assert event["accepted"] is False and worker.last_level > 0
        rejected = worker.output.get_nowait()
        assert rejected["verdict"] == "REJECT"
        assert rejected["source"] == "silenced_outside_range"

        played = []
        session.playback = played.append
        await worker.command({"type": "playback", "generation": 1, "playing": True})
        assert played == [True]
        await worker.command({"type": "owner", "generation": 0, "track_id": 8})  # a past guest
        await worker.command({"type": "owner", "generation": 1, "track_id": 9})
        assert session.owner == 9 and bridge.pins == [4, 9]

        # One decided packet becomes the host's existing "fusion" event (numbers only).
        session.on_decision({"reason": "guest_asd", "accepted": True, "guest_asd": 0.9, "owner": 9})
        fusion = worker.output.get_nowait()
        assert fusion["type"] == "fusion" and fusion["generation"] == 1
        assert fusion["locked"] is True and fusion["verdict"] == "ACCEPT"
        assert fusion["source"] == "guest_asd" and fusion["tse_ready"] is False
        assert fusion["diagnostics"]["asd_probability"] == 0.9

        now = time.time()
        assert worker.media_missing(now) == session.media_missing(now) == []
        bridge.ready = False
        assert worker.media_missing(now) == ["asd_bridge_not_ready"]
        bridge.ready = True
        session._runner.cancel()
        await asyncio.gather(session._runner, return_exceptions=True)
        assert "gate_tasks_stopped" in worker.media_missing(now)
        try:
            await worker.command(
                {"type": "audio", "generation": 1, "data": base64.b64encode(pcm).decode("ascii")}
            )
        except RuntimeError as error:
            assert str(error) == "fusion_processing_stopped"
        else:
            raise AssertionError("a stopped gate must fail the audio path")

        await worker.end()
        assert worker.session is None and bridge.closed  # nothing survives the guest

    asyncio.run(run())


def _fake_models(monkeypatch, worker_module):
    from types import ModuleType

    built = []

    def model(name):
        def build(*args, **kwargs):
            built.append(name)
            return SimpleNamespace(name=name, args=args, kwargs=kwargs)

        return build

    audio = ModuleType("audio")
    audio.__file__ = str(worker_module.ROOT / "Audio/src/audio/__init__.py")
    fakes = {
        "audio": audio,
        "torch": SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False)),
        "audio.application": ModuleType("audio.application"),
        "audio.application.embedding": SimpleNamespace(EMBEDDING_EXECUTOR="embedding-thread"),
        "audio.infrastructure": ModuleType("audio.infrastructure"),
        "audio.infrastructure.nemo": ModuleType("audio.infrastructure.nemo"),
        "audio.infrastructure.nemo.sortformer": SimpleNamespace(
            SortformerDiarizer=model("sortformer")
        ),
        "audio.infrastructure.nemo.titanet": SimpleNamespace(TitaNetEmbedder=model("titanet")),
        "audio.infrastructure.tse": ModuleType("audio.infrastructure.tse"),
        "audio.infrastructure.tse.bsrnn": SimpleNamespace(TseSeparator=model("bsrnn")),
        "audio.infrastructure.tse.mossformer2_separator": SimpleNamespace(
            MossFormer2Separator=model("mossformer2")
        ),
        "trendcoffee.vad": SimpleNamespace(SileroVad=model("silero")),
    }
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)

    from trendcoffee import gate_session

    warmed = []
    monkeypatch.setattr(
        gate_session, "tse_executor", lambda separator: warmed.append(separator) or "pool"
    )
    monkeypatch.setenv("TREND_TSE", "mossformer2")
    monkeypatch.setenv("TREND_SPEAKER_EMBEDDER", "titanet")
    monkeypatch.setenv("TREND_GATE_VAD", "0")
    monkeypatch.delenv("TREND_TSE_MODEL", raising=False)
    return built, warmed


def test_the_gate_separates_with_mossformer2_unless_bsrnn_is_chosen(monkeypatch):
    worker_module = _worker_module()
    built, warmed = _fake_models(monkeypatch, worker_module)
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    worker = worker_module.Worker()
    worker.load()
    separator = worker.separator
    assert separator.name == "mossformer2" and warmed == [separator]
    checkpoint, embedder = separator.args
    assert checkpoint == str(
        worker_module.ROOT / ".runtime/models/mossformer2_ss_16k/last_best_checkpoint.pt"
    )
    assert separator.kwargs == {"device": "cpu"}
    # TitaNet is not thread-safe: the separator's embeds (on the TSE thread) run on the
    # embedding thread, beside the gate's voice scores.
    assert embedder.embedder is worker.embedder
    assert embedder.executor == "embedding-thread"

    monkeypatch.setenv("TREND_TSE_MODEL", "/models/other.pt")
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "mossformer2"
    assert worker.separator.args[0] == "/models/other.pt"

    monkeypatch.setenv("TREND_TSE", "bsrnn")
    monkeypatch.delenv("TREND_TSE_MODEL")
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "bsrnn" and warmed[-1] is worker.separator
    assert worker.separator.args == (
        str(worker_module.ROOT / ".runtime/models/bsrnn_spk_emb_100.ts"),
    )

    monkeypatch.setenv("TREND_TSE", "sepformer")  # unknown: the default, said on stderr
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "mossformer2"


class _Log:
    def __init__(self):
        self.lines = []

    def _add(self, level):
        return lambda message, *args: self.lines.append((level, message % args))

    def __getattr__(self, level):
        return self._add(level)


def _failing_mossformer2(monkeypatch, error):
    def build(*args, **kwargs):
        raise error

    monkeypatch.setitem(
        sys.modules,
        "audio.infrastructure.tse.mossformer2_separator",
        SimpleNamespace(MossFormer2Separator=build),
    )


def test_a_mossformer2_load_failure_falls_back_to_bsrnn_and_says_so(monkeypatch):
    # Final review 2026-11-16: a missing checkpoint or rotary_embedding_torch stopped voice.
    worker_module = _worker_module()
    built, warmed = _fake_models(monkeypatch, worker_module)
    log = _Log()
    monkeypatch.setattr(worker_module, "logger", log)
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    monkeypatch.setenv("TREND_TSE_MODEL", "/models/missing.pt")  # MossFormer2's override
    for error in (
        FileNotFoundError("/models/missing.pt"),
        ModuleNotFoundError("No module named 'rotary_embedding_torch'"),
    ):
        _failing_mossformer2(monkeypatch, error)
        log.lines.clear()
        worker = worker_module.Worker()
        worker.load()
        assert worker.separator.name == "bsrnn" and warmed[-1] is worker.separator
        # BSRNN's own default checkpoint, not the override meant for MossFormer2
        assert worker.separator.args == (
            str(worker_module.ROOT / ".runtime/models/bsrnn_spk_emb_100.ts"),
        )
        errors = [line for level, line in log.lines if level == "error"]
        assert len(errors) == 1 and str(error) in errors[0] and "BSRNN" in errors[0]


def test_a_mossformer2_checkpoint_that_fails_its_manifest_falls_back_to_bsrnn(
    monkeypatch, tmp_path
):
    import hashlib
    import json

    worker_module = _worker_module()
    built, warmed = _fake_models(monkeypatch, worker_module)
    log = _Log()
    monkeypatch.setattr(worker_module, "logger", log)
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    checkpoint = tmp_path / "last_best_checkpoint.pt"
    checkpoint.write_bytes(b"weights")
    monkeypatch.setenv("TREND_TSE_MODEL", str(checkpoint))
    manifest = tmp_path / "last_best_checkpoint.pt.json"

    manifest.write_text(json.dumps({"sha256": "0" * 64}))
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "bsrnn" and "mossformer2" not in built
    assert any(level == "error" and "sha256" in line for level, line in log.lines)

    manifest.write_text(json.dumps({"sha256": hashlib.sha256(b"weights").hexdigest()}))
    log.lines.clear()
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "mossformer2"
    assert worker.separator.args[0] == str(checkpoint)
    (loaded,) = [line for level, line in log.lines if level in ("info", "warning")]
    assert "MossFormer2" in loaded and str(checkpoint) in loaded and "sha256 verified" in loaded

    manifest.unlink()  # no manifest: loaded, and the log says it was not verified
    log.lines.clear()
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "mossformer2"
    assert any(level == "warning" and "no manifest" in line for level, line in log.lines)


def test_gate_mode_loads_silero_without_the_diarizer(monkeypatch):
    worker_module = _worker_module()
    built, warmed = _fake_models(monkeypatch, worker_module)
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    monkeypatch.delenv("TREND_GATE_VAD", raising=False)
    worker = worker_module.Worker()
    worker.load()
    assert sorted(built) == ["mossformer2", "silero", "titanet"]
    assert worker.vad is not None and worker.vad.name == "silero"
    # One warmed TSE thread per worker, shared by every guest's gate session.
    assert warmed == [worker.separator] and worker.tse_pool == "pool"

    built.clear()
    monkeypatch.setenv("TREND_GATE_VAD", "0")
    worker = worker_module.Worker()
    worker.load()
    assert sorted(built) == ["mossformer2", "titanet"]
    assert worker.vad is None

    built.clear()
    monkeypatch.delenv("TREND_VOICE_GATE")
    monkeypatch.delenv("TREND_GATE_VAD", raising=False)
    worker = worker_module.Worker()
    worker.load()
    assert sorted(built) == ["bsrnn", "sortformer", "titanet"]  # today's Fusion is unchanged
    assert worker.vad is None
    assert worker.tse_pool is None and len(warmed) == 2  # Fusion has its own TSE path


def test_fusion_process_sends_owner_only_during_a_session():
    from trendcoffee.av_transport import FusionProcess

    async def run():
        fusion = FusionProcess(Path(__file__).resolve().parents[1], None)
        sent = []

        async def write(message):
            sent.append(message)

        fusion._write = write
        fusion.process = SimpleNamespace(returncode=None)
        await fusion.owner(7)
        assert sent == []  # no session
        fusion.generation = 5
        await fusion.owner(7)
        await fusion.owner(None)
        assert sent == [
            {"type": "owner", "generation": 5, "track_id": 7},
            {"type": "owner", "generation": 5, "track_id": None},
        ]
        sent.clear()
        fusion.process.returncode = 1  # the worker is gone
        await fusion.owner(7)
        assert sent == []

    asyncio.run(run())


def test_passthrough_mode_skips_models_and_forwards_unmodified_pcm(monkeypatch):
    import base64
    import struct

    worker_module = _worker_module()
    monkeypatch.setenv("TREND_VOICE_GATE", "passthrough")
    worker = worker_module.Worker()
    worker.load()
    assert worker.diarizer is None
    assert worker.embedder is None
    assert worker.separator is None
    assert worker.av_separator is None

    async def run():
        await worker.begin({"type": "begin", "generation": 1, "session_id": "s1", "track_id": 7})
        assert worker.media_ready() is True
        fusion_event = worker.output.get_nowait()
        assert fusion_event["type"] == "fusion"
        assert fusion_event["locked"] is True
        assert fusion_event["source"] == "passthrough"

        quiet_pcm = struct.pack("<1280h", *([20] * 1280))
        speech_pcm = struct.pack("<1280h", *([2000] * 1280))
        await worker.command(
            {
                "type": "audio",
                "generation": 1,
                "data": base64.b64encode(quiet_pcm).decode("ascii"),
            }
        )
        await worker.command(
            {
                "type": "audio",
                "generation": 1,
                "data": base64.b64encode(speech_pcm).decode("ascii"),
            }
        )
        quiet_out = worker.output.get_nowait()
        speech_out = worker.output.get_nowait()
        assert quiet_out["type"] == "pcm"
        assert base64.b64decode(quiet_out["data"]) == quiet_pcm
        assert quiet_out["accepted"] is False
        assert quiet_out["reason"] == "silenced_no_voice"
        assert speech_out["type"] == "pcm"
        assert base64.b64decode(speech_out["data"]) == speech_pcm
        assert speech_out["accepted"] is True
        assert speech_out["reason"] == "passthrough"

    asyncio.run(run())


def test_solo_fast_enabled_defaults_true_and_respects_zero_rollback(monkeypatch):
    worker_module = _worker_module()
    monkeypatch.delenv("TREND_GATE_SOLO_FAST", raising=False)
    assert worker_module.solo_fast_enabled() is True
    monkeypatch.setenv("TREND_GATE_SOLO_FAST", "1")
    assert worker_module.solo_fast_enabled() is True
    monkeypatch.setenv("TREND_GATE_SOLO_FAST", "0")
    assert worker_module.solo_fast_enabled() is False
