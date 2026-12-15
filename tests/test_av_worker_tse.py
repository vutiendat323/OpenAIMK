"""The worker's choice and load of the gate's separators: AV-MossFormer2 beside MossFormer2.

The loader tests run in the root environment with fake models (as tests/test_av_worker_ready.py);
the warm-up shape test runs in the kiosk perception environment through a subprocess.
"""

import asyncio
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _worker_module():
    stdout = sys.stdout
    try:
        return importlib.import_module("trendcoffee.av_worker")
    finally:
        sys.stdout = stdout


class _Log:
    def __init__(self):
        self.lines = []

    def _add(self, level):
        return lambda message, *args: self.lines.append((level, message % args))

    def __getattr__(self, level):
        return self._add(level)


def _fake_models(
    monkeypatch,
    worker_module,
    *,
    av_error=None,
    voxlock_error=None,
    real_manifest=False,
    cuda=True,
):
    """Fake perception modules; the AV one raises `av_error` when built (None: it builds) and
    records whether TF32 was on when it was built."""
    built = []
    tf32_at_build = []

    def model(name):
        def build(*args, **kwargs):
            built.append(name)
            return SimpleNamespace(name=name, args=args, kwargs=kwargs)

        return build

    def av_build(*args, **kwargs):
        tf32_at_build.append(sys.modules["torch"].backends.cuda.matmul.allow_tf32)
        if av_error is not None:
            raise av_error
        return model("av_mossformer2")(*args, **kwargs)

    def voxlock_build(*args, **kwargs):
        if voxlock_error is not None:
            raise voxlock_error
        return model("voxlock")(*args, **kwargs)

    audio = ModuleType("audio")
    audio.__file__ = str(worker_module.ROOT / "Audio/src/audio/__init__.py")
    fakes = {
        "audio": audio,
        "torch": SimpleNamespace(
            cuda=SimpleNamespace(is_available=lambda: cuda),
            backends=SimpleNamespace(
                cuda=SimpleNamespace(matmul=SimpleNamespace(allow_tf32=False))
            ),
        ),
        "audio.application": ModuleType("audio.application"),
        "audio.application.embedding": SimpleNamespace(EMBEDDING_EXECUTOR="embedding-thread"),
        "audio.infrastructure": ModuleType("audio.infrastructure"),
        "audio.infrastructure.nemo": ModuleType("audio.infrastructure.nemo"),
        "audio.infrastructure.nemo.titanet": SimpleNamespace(TitaNetEmbedder=model("titanet")),
        "audio.infrastructure.tse": ModuleType("audio.infrastructure.tse"),
        "audio.infrastructure.tse.bsrnn": SimpleNamespace(TseSeparator=model("bsrnn")),
        "audio.infrastructure.tse.mossformer2_separator": SimpleNamespace(
            MossFormer2Separator=model("mossformer2")
        ),
        "audio.infrastructure.tse.av_mossformer2_separator": SimpleNamespace(
            AvMossFormer2Separator=av_build
        ),
        "audio.infrastructure.tse.voxlock_separator": SimpleNamespace(
            VoxLockSeparator=voxlock_build
        ),
        "trendcoffee.vad": SimpleNamespace(SileroVad=model("silero")),
    }
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)

    from trendcoffee import gate_session

    warmed = []
    monkeypatch.setattr(
        gate_session, "tse_executor", lambda *separators: warmed.append(separators) or "pool"
    )
    for name in ("TREND_TSE", "TREND_TSE_MODEL", "TREND_AV_TSE_MODEL", "TREND_VOXLOCK_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    if not real_manifest:  # else the checkpoints (734 MB for AV's) would be hashed
        monkeypatch.setattr(worker_module, "check_manifest", lambda checkpoint: True)
    monkeypatch.setattr(worker_module, "_TF32_AT_AV_BUILD", tf32_at_build, raising=False)
    return built, warmed


def test_tse_choice_defaults_to_av_mossformer2(monkeypatch):
    worker_module = _worker_module()
    monkeypatch.delenv("TREND_TSE", raising=False)
    assert worker_module.tse_choice() == "av_mossformer2"
    monkeypatch.setenv("TREND_TSE", "  ")
    assert worker_module.tse_choice() == "av_mossformer2"


def test_tse_choice_accepts_the_three_names(monkeypatch, capsys):
    worker_module = _worker_module()
    for name in ("av_mossformer2", "mossformer2", "bsrnn"):
        monkeypatch.setenv("TREND_TSE", name)
        assert worker_module.tse_choice() == name
    assert capsys.readouterr().err == ""
    monkeypatch.setenv("TREND_TSE", "sepformer")  # unknown: the default, said once on stderr
    assert worker_module.tse_choice() == "av_mossformer2"
    warning = capsys.readouterr().err
    assert "TREND_TSE" in warning and "av_mossformer2" in warning and warning.count("\n") == 1


def test_the_gate_loads_av_mossformer2_beside_mossformer2_by_default(monkeypatch, tmp_path):
    worker_module = _worker_module()
    built, warmed = _fake_models(monkeypatch, worker_module)
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "mossformer2"
    av = worker.av_separator
    assert av.name == "av_mossformer2" and warmed == [(worker.separator, av)]
    checkpoint, embedder = av.args
    assert checkpoint == str(
        worker_module.ROOT / ".runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt"
    )
    assert av.kwargs == {"device": "cuda", "compiled": True}
    # The same thread-safe embedding path MossFormer2 uses.
    assert embedder.embedder is worker.embedder and embedder.executor == "embedding-thread"

    # TREND_AV_TSE_MODEL is AV's own override; TREND_TSE_MODEL stays MossFormer2's.
    monkeypatch.setenv("TREND_AV_TSE_MODEL", "/models/av.pt")
    monkeypatch.setenv("TREND_TSE_MODEL", "/models/mf2.pt")
    worker = worker_module.Worker()
    worker.load()
    assert worker.av_separator.args[0] == "/models/av.pt"
    assert worker.separator.args[0] == "/models/mf2.pt"


def test_av_mossformer2_is_compiled_in_fp16_unless_trend_av_compile_is_0(monkeypatch):
    # 2026-12-06 (output/gpu-stack-2026-12-06/): compiled fp16 355 against 552 ms TF32, output
    # unchanged; the build runs on its own thread while TF32 serves. TREND_AV_COMPILE=0: TF32 only.
    worker_module = _worker_module()
    for value, compiled in ((None, True), ("1", True), ("0", False), (" 0 ", False)):
        _fake_models(monkeypatch, worker_module)
        if value is None:
            monkeypatch.delenv("TREND_AV_COMPILE", raising=False)
        else:
            monkeypatch.setenv("TREND_AV_COMPILE", value)
        worker = worker_module.Worker()
        worker.load()
        assert worker.av_separator.kwargs["compiled"] is compiled, value


def test_the_compiled_kernels_are_cached_under_runtime_with_few_compile_processes(monkeypatch):
    # /tmp's default cache is lost at every reboot (a cold compile is about 2 min), and inductor
    # would otherwise compile on one process per core beside the live kiosk.
    worker_module = _worker_module()
    for name in ("TORCHINDUCTOR_CACHE_DIR", "TORCHINDUCTOR_COMPILE_THREADS"):
        monkeypatch.setenv(name, "placeholder")  # so the test restores whatever load() sets
        monkeypatch.delenv(name)
    _fake_models(monkeypatch, worker_module)
    worker_module.Worker().load()
    assert os.environ["TORCHINDUCTOR_CACHE_DIR"] == str(
        worker_module.ROOT / ".runtime/torchinductor"
    )
    assert os.environ["TORCHINDUCTOR_COMPILE_THREADS"] == "4"
    monkeypatch.setenv("TORCHINDUCTOR_CACHE_DIR", "/elsewhere")  # an operator's choice stays
    _fake_models(monkeypatch, worker_module)
    worker_module.Worker().load()
    assert os.environ["TORCHINDUCTOR_CACHE_DIR"] == "/elsewhere"


def test_tf32_is_on_before_av_mossformer2_is_built(monkeypatch):
    # Review 2026-12-06: the compiled build traces while the separator is built; dynamo puts
    # back the matmul precision it found, so TF32 set afterwards could end up off.
    worker_module = _worker_module()
    _fake_models(monkeypatch, worker_module)
    worker_module.Worker().load()
    assert worker_module._TF32_AT_AV_BUILD == [True]


def test_without_cuda_av_mossformer2_is_not_loaded_and_mossformer2_serves(monkeypatch):
    # On the CPU a 3 s window takes seconds and would block the one TSE thread (driver
    # failure, 2026-11-23); before 2026-12-06 its CUDA-only index code failed the warm-up.
    worker_module = _worker_module()
    log = _Log()
    monkeypatch.setattr(worker_module, "logger", log)
    _fake_models(monkeypatch, worker_module, cuda=False)
    worker = worker_module.Worker()
    worker.load()
    assert worker.av_separator is None and worker.separator.name == "mossformer2"
    assert worker_module._TF32_AT_AV_BUILD == []
    assert any(level == "error" and "CUDA" in text for level, text in log.lines)
    assert sys.modules["torch"].backends.cuda.matmul.allow_tf32 is False


def test_tf32_matmuls_are_on_only_once_av_mossformer2_loaded(monkeypatch):
    # 2026-12-05 on the kiosk RTX 3060: an AV call 442 -> 399 ms with TF32 matmuls, its output
    # 73 dB SNR against fp32; TitaNet's embeddings unchanged (cosine 1.000000).
    worker_module = _worker_module()
    for choice, on in (("av_mossformer2", True), ("mossformer2", False), ("bsrnn", False)):
        _fake_models(monkeypatch, worker_module)
        monkeypatch.setenv("TREND_TSE", choice)
        worker_module.Worker().load()
        assert sys.modules["torch"].backends.cuda.matmul.allow_tf32 is on, choice
    _fake_models(monkeypatch, worker_module, av_error=FileNotFoundError("/models/missing.pt"))
    worker_module.Worker().load()
    assert sys.modules["torch"].backends.cuda.matmul.allow_tf32 is False


def test_an_av_load_failure_keeps_mossformer2(monkeypatch, tmp_path):
    worker_module = _worker_module()
    log = _Log()
    monkeypatch.setattr(worker_module, "logger", log)
    errors = (
        FileNotFoundError("/models/missing.pt"),
        ModuleNotFoundError("No module named 'einops'"),
        RuntimeError("Found no NVIDIA driver on your system"),  # no GPU: the model needs CUDA
    )
    for error in errors:
        built, warmed = _fake_models(monkeypatch, worker_module, av_error=error)
        log.lines.clear()
        worker = worker_module.Worker()
        worker.load()
        assert worker.av_separator is None
        assert worker.separator.name == "mossformer2" and warmed == [(worker.separator,)]
        (line,) = [line for level, line in log.lines if level == "error"]
        assert "AV-MossFormer2" in line and str(error) in line and "MossFormer2" in line


def test_an_av_checkpoint_that_fails_its_manifest_keeps_mossformer2(monkeypatch, tmp_path):
    worker_module = _worker_module()
    log = _Log()
    monkeypatch.setattr(worker_module, "logger", log)
    built, warmed = _fake_models(monkeypatch, worker_module, real_manifest=True)
    monkeypatch.setenv("TREND_TSE_MODEL", str(tmp_path / "mossformer2.pt"))  # no manifest
    checkpoint = tmp_path / "av.pt"
    checkpoint.write_bytes(b"weights")
    Path(f"{checkpoint}.json").write_text(json.dumps({"sha256": "0" * 64}))
    monkeypatch.setenv("TREND_AV_TSE_MODEL", str(checkpoint))
    worker = worker_module.Worker()
    worker.load()
    assert worker.av_separator is None and "av_mossformer2" not in built
    assert worker.separator.name == "mossformer2"
    assert any(level == "error" and "sha256" in line for level, line in log.lines)


def test_mossformer2_and_bsrnn_choices_load_no_av(monkeypatch):
    worker_module = _worker_module()
    for choice, name in (("mossformer2", "mossformer2"), ("bsrnn", "bsrnn")):
        built, warmed = _fake_models(monkeypatch, worker_module)
        monkeypatch.setenv("TREND_TSE", choice)
        worker = worker_module.Worker()
        worker.load()
        assert worker.separator.name == name and worker.av_separator is None
        assert "av_mossformer2" not in built and warmed == [(worker.separator,)]
    # Fusion keeps BSRNN and never loads AV.
    built, warmed = _fake_models(monkeypatch, worker_module)
    monkeypatch.setenv("TREND_VOICE_GATE", "fusion")
    monkeypatch.setitem(
        sys.modules,
        "audio.infrastructure.nemo.sortformer",
        SimpleNamespace(SortformerDiarizer=lambda **kwargs: SimpleNamespace()),
    )
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "bsrnn" and worker.av_separator is None
    assert "av_mossformer2" not in built


class _Faces:
    def fresh(self, now, max_age=1.0):
        return True

    def anchor(self, now, max_m):
        return {"track_id": 4}


class _Crops:
    instances = []

    def __init__(self, *args, **kwargs):
        self.tracks, self.cleared = [], 0
        _Crops.instances.append(self)

    def set_track(self, track_id):
        self.tracks.append(track_id)

    def clear(self):
        self.cleared += 1


def _begin_gate(monkeypatch, tmp_path, av_separator):
    """Begin one gate session with fake bridge and faces; returns (worker, session, bridge)."""
    worker_module = _worker_module()
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    monkeypatch.setattr(worker_module, "GATE_LOG_DIR", tmp_path / "voice-gate")
    bridges = []

    class Bridge:
        ready = True
        stream_id = "mic"

        def __init__(self, url, session_id, faces, **kwargs):
            self.kwargs, self.closed = kwargs, False
            bridges.append(self)

        async def start(self):
            pass

        def pin(self, track_id):
            pass

        async def close(self):
            self.closed = True

    _Crops.instances.clear()
    fakes = {
        "audio": ModuleType("audio"),
        "audio.application": ModuleType("audio.application"),
        "audio.application.embedding": SimpleNamespace(
            bot_audio_sink=lambda embedder, bot: lambda *args: None
        ),
        "audio.domain": ModuleType("audio.domain"),
        "audio.domain.evidence": SimpleNamespace(FaceTrackBuffer=_Faces, VISION_WINDOW_SECS=0.2),
        "audio.domain.identity": SimpleNamespace(
            BotVoiceprint=lambda: SimpleNamespace(embedding=None)
        ),
        "audio.domain.lips": SimpleNamespace(LipCrops=_Crops),
        "audio.infrastructure": ModuleType("audio.infrastructure"),
        "audio.infrastructure.vision": ModuleType("audio.infrastructure.vision"),
        "audio.infrastructure.vision.asd_bridge": SimpleNamespace(VisionAudioBridge=Bridge),
    }
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)

    result = {}

    async def run():
        worker = worker_module.Worker()
        worker.embedder, worker.separator = None, None
        worker.av_separator = av_separator
        worker.media_ready = lambda: True
        worker.listen_faces = lambda url, generation: asyncio.sleep(0)
        await worker.begin({"generation": 1, "session_id": "s1", "track_id": 4})
        result["started"] = (worker, worker.session, bridges[0], worker.crops)
        await worker.end()
        result["ended"] = (worker, bridges[0])

    asyncio.run(run())
    return result


def test_without_av_the_bridge_gets_no_crop_buffer(monkeypatch, tmp_path):
    result = _begin_gate(monkeypatch, tmp_path, None)
    worker, session, bridge, crops = result["started"]
    assert bridge.kwargs == {} and crops is None and worker.crops is None
    assert session.av_separator is None and session.crops is None
    assert session.av_off == "not_loaded" and not _Crops.instances


def test_with_av_the_bridge_and_the_session_share_one_crop_buffer(monkeypatch, tmp_path):
    av = SimpleNamespace(name="av")
    result = _begin_gate(monkeypatch, tmp_path, av)
    worker, session, bridge, crops = result["started"]
    (only,) = _Crops.instances  # one buffer per session
    assert crops is only and bridge.kwargs == {"crops": only}
    assert session.crops is only and session.av_separator is av and session.av_off is None
    assert only.tracks == [4]  # the session started it on the owner's track
    # The guest's face crops go with the guest: cleared and dropped at session end; the model stays.
    worker, _ = result["ended"]
    assert only.cleared >= 1 and worker.crops is None and worker.av_separator is av


def test_av_after_enrol_defaults_off_and_honors_env(monkeypatch, tmp_path):
    av = SimpleNamespace(name="av")
    monkeypatch.delenv("TREND_AV_AFTER_ENROL", raising=False)
    _, session, _, _ = _begin_gate(monkeypatch, tmp_path, av)["started"]
    assert session.gate.av_after_enrol is False
    monkeypatch.setenv("TREND_AV_AFTER_ENROL", "1")
    _, session_on, _, _ = _begin_gate(monkeypatch, tmp_path, av)["started"]
    assert session_on.gate.av_after_enrol is True


PREAMBLE = """
import json, sys, threading
import numpy as np
from trendcoffee.gate_session import tse_executor


class Plain:
    def __init__(self):
        self.calls = []

    def separate(self, mix, enroll):
        self.calls.append((mix.shape, mix.dtype.name, enroll.shape, threading.current_thread().name))
        return mix


class Av:
    lookahead_packets = 3
    fps = 25

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def separate(self, mix, lips, enroll, skip, n):
        self.calls.append((mix.shape, mix.dtype.name, lips.shape, lips.dtype.name, enroll, skip, n,
                           threading.current_thread().name))
        if self.fail:
            raise RuntimeError('no GPU')
        return mix[skip:skip + n]
"""


def _run(body):
    python = Path(os.environ.get("TREND_AV_PYTHON", ROOT / "Visual/.venv/bin/python"))
    if not python.is_file():
        pytest.skip("Kiosk perception Python environment needed")
    result = subprocess.run(
        [str(python), "-B", "-c", PREAMBLE + body],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": f"{ROOT / 'Audio/src'}{os.pathsep}{ROOT}"},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    return json.loads(result.stdout.strip().splitlines()[-1]), result.stderr


def test_tse_executor_warms_an_av_separator_with_its_own_call_shape():
    report, stderr = _run(
        """
plain, av = Plain(), Av()
pool = tse_executor(plain, av)
print(json.dumps({'plain': plain.calls, 'av': av.calls}), file=sys.__stdout__)
pool.shutdown()
"""
    )
    (plain,) = report["plain"]
    assert plain[:3] == [[16000], "float32", [48000]]
    (av,) = report["av"]
    assert av[:7] == [[48000], "float32", [75, 112, 112], "uint8", None, 36480, 7680]
    # Each on the one TSE thread, so the first real call on it is already warm.
    assert plain[3] == av[7] and plain[3].startswith("gate-tse")
    assert stderr.count("TSE thread warmed") == 2


def test_a_failed_av_warm_up_does_not_skip_the_other_separators():
    report, stderr = _run(
        """
plain, av = Plain(), Av(fail=True)
pool = tse_executor(av, plain)
print(json.dumps({'plain': len(plain.calls), 'av': len(av.calls)}), file=sys.__stdout__)
pool.shutdown()
"""
    )
    assert report == {"plain": 1, "av": 1}
    assert "warm-up failed" in stderr


def test_embedder_choice_defaults_to_campp_and_allows_titanet_rollback(monkeypatch, capsys):
    worker_module = _worker_module()
    monkeypatch.delenv("TREND_SPEAKER_EMBEDDER", raising=False)
    assert worker_module.embedder_choice() == "campp"
    monkeypatch.setenv("TREND_SPEAKER_EMBEDDER", "titanet")
    assert worker_module.embedder_choice() == "titanet"
    assert capsys.readouterr().err == ""
    monkeypatch.setenv("TREND_SPEAKER_EMBEDDER", "ecapa")
    assert worker_module.embedder_choice() == "campp"
    warning = capsys.readouterr().err
    assert "TREND_SPEAKER_EMBEDDER" in warning and "campp" in warning


def test_worker_loads_campp_when_available_and_wires_short_window_and_bot_voice(
    monkeypatch, tmp_path
):
    worker_module = _worker_module()
    built, _ = _fake_models(monkeypatch, worker_module)
    campp_calls = []

    def fake_campp(checkpoint, *, device="cuda"):
        campp_calls.append((checkpoint, device))
        return SimpleNamespace(name="campp", checkpoint=checkpoint, device=device)

    monkeypatch.setitem(
        sys.modules, "audio.infrastructure.wespeaker", ModuleType("audio.infrastructure.wespeaker")
    )
    monkeypatch.setitem(
        sys.modules,
        "audio.infrastructure.wespeaker.campp",
        SimpleNamespace(CamPlusPlusEmbedder=fake_campp),
    )
    monkeypatch.delenv("TREND_SPEAKER_EMBEDDER", raising=False)
    monkeypatch.setenv("TREND_EMBEDDER_MODEL", "/models/campp.onnx")

    worker = worker_module.Worker()
    worker.load()
    assert worker.embedder.name == "campp"
    assert worker.embedder_kind == "campp"
    assert "titanet" not in built
    assert campp_calls == [("/models/campp.onnx", "cuda")]

    # Explicit rollback loads TitaNet and skips CAM++.
    monkeypatch.setenv("TREND_SPEAKER_EMBEDDER", "titanet")
    worker_tn = worker_module.Worker()
    worker_tn.load()
    assert worker_tn.embedder.name == "titanet"
    assert worker_tn.embedder_kind == "titanet"


def test_begin_gate_wires_bot_voiceprint_and_campp_short_window_settings(monkeypatch, tmp_path):
    worker_module = _worker_module()
    monkeypatch.setenv("TREND_VOICE_GATE", "gate")
    monkeypatch.setattr(worker_module, "GATE_LOG_DIR", tmp_path / "voice-gate")

    class Bridge:
        ready = True
        stream_id = "mic"

        def __init__(self, url, session_id, faces, **kwargs):
            self.kwargs = kwargs

        async def start(self):
            pass

        def pin(self, track_id):
            pass

        async def close(self):
            pass

    fakes = {
        "audio": ModuleType("audio"),
        "audio.application": ModuleType("audio.application"),
        "audio.application.embedding": SimpleNamespace(
            bot_audio_sink=lambda embedder, bot: lambda *args: None
        ),
        "audio.domain": ModuleType("audio.domain"),
        "audio.domain.evidence": SimpleNamespace(FaceTrackBuffer=_Faces, VISION_WINDOW_SECS=0.2),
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
        worker.embedder, worker.separator = None, None
        worker.embedder_kind = "campp"
        worker.media_ready = lambda: True
        worker.listen_faces = lambda url, generation: asyncio.sleep(0)
        await worker.begin({"generation": 1, "session_id": "s1", "track_id": 4})
        session = worker.session
        assert worker.bot is not None and worker.bot_sink is not None
        assert session._bot_voiceprint is not None
        assert session._min_score_packets == worker_module.CAMPP_MIN_SCORE_PACKETS
        assert session._embed_every_packets == worker_module.CAMPP_EMBED_EVERY_PACKETS
        assert session.gate.thresholds == worker_module.campp_thresholds()
        await worker.end()

    asyncio.run(run())


def test_tse_choice_accepts_voxlock_modes(monkeypatch, capsys):
    worker_module = _worker_module()
    for name in ("av_voxlock", "voxlock"):
        monkeypatch.setenv("TREND_TSE", name)
        assert worker_module.tse_choice() == name
    assert capsys.readouterr().err == ""


def test_voxlock_choices_load_voxlock_and_fallback_to_mossformer2(monkeypatch):
    worker_module = _worker_module()

    built, warmed = _fake_models(monkeypatch, worker_module)
    monkeypatch.setenv("TREND_TSE", "av_voxlock")
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "voxlock"
    assert worker.av_separator is not None and worker.av_separator.name == "av_mossformer2"
    assert warmed == [(worker.separator, worker.av_separator)]
    assert worker.separator.args == (str(worker_module.ROOT / worker_module.VOXLOCK_MODEL),)
    assert worker.separator.kwargs == {"device": "cuda"}
    assert "mossformer2" not in built

    built, warmed = _fake_models(monkeypatch, worker_module)
    monkeypatch.setenv("TREND_TSE", "voxlock")
    monkeypatch.setenv("TREND_VOXLOCK_MODEL", "/models/voxlock-v2")
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "voxlock"
    assert worker.separator.args == ("/models/voxlock-v2",)
    assert worker.av_separator is None
    assert warmed == [(worker.separator,)]

    built, warmed = _fake_models(
        monkeypatch, worker_module, voxlock_error=FileNotFoundError("/models/missing/chunk.onnx")
    )
    monkeypatch.setenv("TREND_TSE", "av_voxlock")
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "mossformer2"
    assert worker.av_separator is not None and worker.av_separator.name == "av_mossformer2"
    assert warmed == [(worker.separator, worker.av_separator)]


def test_voxlock_modes_load_dpdfnet_respect_toggle_and_degrade_gracefully(monkeypatch, tmp_path):
    worker_module = _worker_module()
    fake_model = tmp_path / "dpdfnet4.onnx"
    fake_model.write_bytes(b"fake-onnx")

    def setup_voxlock(*, dpdf_error=None):
        built = []

        def make_vox(*args, **kwargs):
            built.append("voxlock")
            return SimpleNamespace(name="voxlock", args=args, kwargs=kwargs)

        def make_dpdf(*args, **kwargs):
            if dpdf_error is not None:
                raise dpdf_error
            built.append("dpdfnet")
            return SimpleNamespace(
                name="dpdfnet", provider="CPUExecutionProvider", args=args, kwargs=kwargs
            )

        audio = ModuleType("audio")
        audio.__file__ = str(worker_module.ROOT / "Audio/src/audio/__init__.py")
        fakes = {
            "audio": audio,
            "torch": SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True)),
            "audio.infrastructure": ModuleType("audio.infrastructure"),
            "audio.infrastructure.tse": ModuleType("audio.infrastructure.tse"),
            "audio.infrastructure.tse.voxlock_separator": SimpleNamespace(
                VoxLockSeparator=make_vox
            ),
            "audio.infrastructure.tse.dpdfnet_denoiser": SimpleNamespace(DPDFNetDenoiser=make_dpdf),
        }
        for name, mod in fakes.items():
            monkeypatch.setitem(sys.modules, name, mod)
        from trendcoffee import gate_session, voxlock_thin

        denoise_pools = []
        monkeypatch.setattr(gate_session, "tse_executor", lambda *seps: "pool")
        monkeypatch.setattr(
            voxlock_thin,
            "denoise_executor",
            lambda den: denoise_pools.append(den) or "denoise-pool",
        )
        monkeypatch.setattr(worker_module, "check_manifest", lambda checkpoint: True)
        return built, denoise_pools

    # 1. Enabled with existing model file -> loads DPDFNetDenoiser alongside VoxLock
    built, denoise_pools = setup_voxlock()
    monkeypatch.setenv("TREND_VOICE_GATE", "voxlock_native")
    monkeypatch.setenv("TREND_DPDFNET", "1")
    monkeypatch.setenv("TREND_DPDFNET_MODEL", str(fake_model))
    worker = worker_module.Worker()
    worker.load()
    assert worker.separator.name == "voxlock"
    assert worker.denoiser is not None and worker.denoiser.name == "dpdfnet"
    assert worker.denoiser.args == (str(fake_model),)
    assert worker.denoiser.kwargs == {"threads": 1}
    assert worker.denoise_pool == "denoise-pool"
    assert denoise_pools == [worker.denoiser]
    assert built == ["dpdfnet", "voxlock"]

    # 2. Disabled via TREND_DPDFNET=0 -> denoiser is None, VoxLock still loads
    built, denoise_pools = setup_voxlock()
    monkeypatch.setenv("TREND_DPDFNET", "0")
    worker = worker_module.Worker()
    worker.load()
    assert worker.denoiser is None
    assert worker.denoise_pool is None
    assert denoise_pools == []
    assert worker.separator.name == "voxlock"
    assert built == ["voxlock"]

    # 3. Missing model file -> degrades gracefully to None
    built, denoise_pools = setup_voxlock()
    monkeypatch.setenv("TREND_DPDFNET", "1")
    monkeypatch.setenv("TREND_DPDFNET_MODEL", str(tmp_path / "missing.onnx"))
    worker = worker_module.Worker()
    worker.load()
    assert worker.denoiser is None
    assert worker.denoise_pool is None
    assert denoise_pools == []
    assert worker.separator.name == "voxlock"

    # 4. Corrupt/failing ONNX load -> degrades gracefully to None without stopping VoxLock
    built, denoise_pools = setup_voxlock(dpdf_error=RuntimeError("corrupt onnx"))
    monkeypatch.setenv("TREND_DPDFNET_MODEL", str(fake_model))
    worker = worker_module.Worker()
    worker.load()
    assert worker.denoiser is None
    assert worker.denoise_pool is None
    assert denoise_pools == []
    assert worker.separator.name == "voxlock"
