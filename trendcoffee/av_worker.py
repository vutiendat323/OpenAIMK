"""Model process: copied Audio ports, no STT/LLM/TTS implementation here.

stdin/stdout are private JSONL IPC. Raw PCM exists only in memory. All library
prints go to stderr so they cannot corrupt or masquerade as protocol messages.
"""

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import math
import os
import sys
import time
from pathlib import Path

from .av_transport import FusionPreroll

WIRE = sys.stdout
sys.stdout = sys.stderr
ROOT = Path(__file__).resolve().parent.parent
GATE_LOG_DIR = ROOT / ".runtime/voice-gate"
CAMPP_MODEL = ".runtime/models/campplus_sv_zh_en_16k.onnx"
CAMPP_MIN_SCORE_PACKETS = 6  # 0.48 s: scores short Vietnamese phrases on CAM++
CAMPP_EMBED_EVERY_PACKETS = 2  # 0.16 s between CAM++ embeddings (~7 ms CPU each)
MOSSFORMER2_MODEL = ".runtime/models/mossformer2_ss_16k/last_best_checkpoint.pt"
AV_MOSSFORMER2_MODEL = ".runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt"
VOXLOCK_MODEL = ".runtime/models/voxlock/onnx/v2"
DPDFNET_MODEL = ".runtime/models/dpdfnet/dpdfnet4.onnx"
SILERO_VAD_MODEL = ".runtime/models/silero_vad.onnx"
BSRNN_MODEL = ".runtime/models/bsrnn_spk_emb_100.ts"
VALID_PCM_BYTES = (1280, 2560)  # 40 ms or 80 ms of 16 kHz mono int16
# Speech-level RMS (~-38 dBFS on 16-bit PCM) used only for activity/idle bookkeeping in
# `passthrough` A/B mode; 100% of raw PCM is still forwarded unmodified to NativePeer.
PASSTHROUGH_SPEECH_RMS = 412.5
# Named, not __name__: run as `python -m`, this module is __main__.
logger = logging.getLogger("trendcoffee.av_worker")


def voice_gate_mode():
    """`TREND_VOICE_GATE`: "fusion" (today's gate, the default), "gate" (the kiosk voice gate),
    "voxlock_thin" (always-on VoxLock v2 causal streaming + thin guards for a nearby guest),
    "voxlock_native" (VoxLock v2 separation with turn detection entirely in Realtime),
    or "passthrough" (A/B test mode: forwards raw post-EasyEffects PCM directly to native voice
    without gating).

    Rollback is setting it back and restarting the API; any other value keeps Fusion and says so.
    """
    value = os.environ.get("TREND_VOICE_GATE", "").strip()
    if value in ("", "fusion", "gate", "voxlock_thin", "voxlock_native", "passthrough"):
        return value or "fusion"
    print(
        f"[av_worker] TREND_VOICE_GATE={value[:32]!r} is not one of 'fusion', 'gate', "
        "'voxlock_thin', 'voxlock_native', 'passthrough'; using fusion",
        file=sys.stderr,
        flush=True,
    )
    return "fusion"


def vad_enabled():
    """`TREND_GATE_VAD`: Silero v5 ONNX VAD for gate mode (default on; `0`/`off` disables it)."""
    return os.environ.get("TREND_GATE_VAD", "").strip().lower() not in ("0", "false", "no", "off")


def dpdfnet_enabled():
    """`TREND_DPDFNET`: DPDFNet4 causal 16 kHz denoiser before VoxLock (default on; `0`/`off` disables)."""
    return os.environ.get("TREND_DPDFNET", "1").strip().lower() not in ("0", "false", "no", "off")


def tse_choice():
    """`TREND_TSE`: the gate's overlap separator, "av_mossformer2" (the default: lip-conditioned,
    with MossFormer2 behind it), "av_voxlock" (lip-conditioned pre-enrolment + VoxLock v2 causal
    streaming once enrolled), "voxlock", "mossformer2" or "bsrnn".

    `TREND_TSE_MODEL` overrides MossFormer2's (or BSRNN's) checkpoint, `TREND_AV_TSE_MODEL`
    AV-MossFormer2's, and `TREND_VOXLOCK_MODEL` VoxLock's ONNX directory. Any other value is the
    default and says so.
    """
    value = os.environ.get("TREND_TSE", "").strip()
    if value in ("", "av_mossformer2", "av_voxlock", "voxlock", "mossformer2", "bsrnn"):
        return value or "av_mossformer2"
    print(
        f"[av_worker] TREND_TSE={value[:32]!r} is none of 'av_mossformer2', 'av_voxlock', "
        "'voxlock', 'mossformer2' and 'bsrnn'; using av_mossformer2",
        file=sys.stderr,
        flush=True,
    )
    return "av_mossformer2"


def av_compile():
    """`TREND_AV_COMPILE`: "0" keeps AV-MossFormer2 on TF32; otherwise it is compiled in fp16
    while the worker loads, before it is ready (2026-12-06: 355 against 552 ms a window, output
    unchanged; about 40 s more load with a warm cache; output/gpu-stack-2026-12-06/). A build on
    its own thread deadlocked beside autocast on another thread."""
    return os.environ.get("TREND_AV_COMPILE", "").strip() != "0"


def av_after_enrol():
    """`TREND_AV_AFTER_ENROL`: "1" keeps AV-MossFormer2 after the 3 s TSE enrolment (pick ③).
    Default off: once enrolled, MossFormer2 serves immediately with 0 look-ahead (~250 ms vs
    ~630 ms for AV + look-ahead), while AV still handles pre-enrolment overlap."""
    return os.environ.get("TREND_AV_AFTER_ENROL", "").strip() == "1"


def solo_fast_enabled():
    """`TREND_GATE_SOLO_FAST`: "0" forces strict fail-closed VoiceGate even when solo;
    default enabled ("1") uses Solo Pass-Through / Multi-Face Gate inside `gate` mode."""
    return os.environ.get("TREND_GATE_SOLO_FAST", "").strip() != "0"


def embedder_choice():
    """`TREND_SPEAKER_EMBEDDER`: "campp" (default, ONNX CPU ~7 ms / 0 VRAM) or "titanet" (NeMo).

    Any other value uses "campp" and logs a single warning to stderr.
    """
    value = os.environ.get("TREND_SPEAKER_EMBEDDER", "").strip()
    if value in ("", "campp", "titanet"):
        return value or "campp"
    print(
        f"[av_worker] TREND_SPEAKER_EMBEDDER={value[:32]!r} is neither 'campp' nor 'titanet'; "
        "using campp",
        file=sys.stderr,
        flush=True,
    )
    return "campp"


def campp_thresholds():
    """Calibrated CAM++ (hf=7600, int16) VoiceGate thresholds on 4 real kiosk captures (2026-12-09).

    0.48 s SAME p10=0.279/med=0.449 vs DIFF max=0.304; 1.04 s SAME min=0.525/med=0.593 vs
    DIFF max=0.382.
    """
    from .voice_gate import Thresholds

    return Thresholds(
        voice_match=0.48, voice_solo_match=0.38, voice_reject=0.20, soft_reject_floor=0.15
    )


def check_manifest(checkpoint):
    """True when `<checkpoint>.json` exists and its "sha256" matches the file (as SyncNet's
    loader checks), False without a manifest; a mismatch raises ValueError."""
    manifest = Path(f"{checkpoint}.json")
    if not manifest.is_file():
        return False
    expected = json.loads(manifest.read_text(encoding="utf-8")).get("sha256")
    digest = hashlib.sha256()
    with open(checkpoint, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    if expected != digest.hexdigest():
        raise ValueError(f"{checkpoint} does not match the sha256 in {manifest}")
    return True


class SerialEmbedder:
    """TitaNet for the separator, called on the embedding thread like every other embed.

    TitaNet is not thread-safe and `EMBEDDING_EXECUTOR` serialises it; the separator runs on
    the TSE thread, so its embeds queue there instead of running beside the gate's voice scores.
    """

    def __init__(self, embedder, executor):
        self.embedder = embedder
        self.executor = executor

    def embed(self, pcm):
        return self.executor.submit(self.embedder.embed, pcm).result()


def configure_logging():
    """The Audio library's INFO evidence (speaker_lock, speaker_identity, separated) to stderr.

    Until 2026-11-11 nothing configured logging here, so only WARNINGs reached av-worker.log and
    no lock or voice-identity line existed to explain an accepted row. Model libraries stay quiet.
    """
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s", "%H:%M:%S")
    )
    for name in ("audio", logger.name):  # the worker's own lines: which separator loaded
        library = logging.getLogger(name)
        library.setLevel(logging.INFO)
        library.addHandler(handler)
        library.propagate = False


def write(event):
    WIRE.write(json.dumps(event, ensure_ascii=False) + "\n")
    WIRE.flush()


class Worker:
    def __init__(self):
        self.stream = self.faces_task = None
        self.generation = None
        self.track_id = None
        self.output = asyncio.Queue(maxsize=16)
        self.last_level = 0.0
        self.bridge = None
        self.vad = None  # gate mode: Silero v5 ONNX VAD when loaded (load())
        self.denoiser = None  # voxlock modes: DPDFNet4 causal 16 kHz CPU denoiser when loaded
        self.av_separator = None  # gate mode: AV-MossFormer2 when it loaded (load())
        self.crops = None  # this guest's face crops (memory only), while AV is loaded
        self.preroll = FusionPreroll()
        self.bot = self.bot_sink = None
        # Read once per worker process: the API restarts the worker to change it.
        self.mode = voice_gate_mode()
        self.session = None  # gate mode: one GateSession per guest
        self.tse_pool = None  # gate mode: one warmed TSE thread shared by every guest
        self.denoise_pool = (
            None  # voxlock modes: one warmed CPU denoiser thread shared by every guest
        )
        self.embedder_kind = "titanet"

    def new_bot_voice(self):
        """Trend's voiceprint for this guest, from its first 3 s of speech (the voice may
        change between guests). Without it Trend's echo was known only after a slot had been
        heard for 2 s, mostly during playback."""
        from audio.application.embedding import bot_audio_sink
        from audio.domain.identity import BotVoiceprint

        self.bot = BotVoiceprint()
        self.bot_sink = bot_audio_sink(self.embedder, self.bot)

    def bot_voiceprint(self):
        return self.bot.embedding if self.bot is not None else None

    def load(self):
        if self.mode == "passthrough":
            self.diarizer = self.embedder = self.separator = self.av_separator = self.vad = None
            logger.warning(
                "voice gate: PASSTHROUGH A/B mode active (TREND_VOICE_GATE=passthrough); "
                "forwarding raw PCM directly to native voice without gating"
            )
            return
        if self.mode in ("voxlock_thin", "voxlock_native"):
            import audio
            import torch

            if not Path(audio.__file__).resolve().is_relative_to(ROOT / "Audio/src"):
                raise RuntimeError("audio_import_outside_workspace")
            device = "cuda" if torch.cuda.is_available() else "cpu"
            self.diarizer = self.embedder = self.av_separator = None
            self.vad = self.load_vad() if self.mode == "voxlock_thin" and vad_enabled() else None
            self.denoiser = self.load_dpdfnet()
            self.separator = self.load_voxlock(device)
            if self.separator is None:
                if self.mode == "voxlock_native":
                    raise RuntimeError("voxlock_native requires VoxLock v2")
                from audio.infrastructure.tse.bsrnn import TseSeparator

                checkpoint = str(ROOT / BSRNN_MODEL)
                self.separator = TseSeparator(checkpoint, device=device)
                logger.warning("voxlock_thin: VoxLock failed, fell back to BSRNN %s", checkpoint)
            from .gate_session import tse_executor
            from .voxlock_thin import denoise_executor

            self.tse_pool = tse_executor(self.separator)
            self.denoise_pool = (
                denoise_executor(self.denoiser) if self.denoiser is not None else None
            )
            return
        if av_compile():
            # Before torch is imported (inductor reads them once): the compiled kernels survive
            # reboots under .runtime/ (a cold compile is about 2 min), and four compile processes,
            # not one per core, run beside the live kiosk.
            os.environ.setdefault("TORCHINDUCTOR_CACHE_DIR", str(ROOT / ".runtime/torchinductor"))
            os.environ.setdefault("TORCHINDUCTOR_COMPILE_THREADS", "4")
        import audio
        import torch

        if self.mode == "fusion":
            from audio.infrastructure.nemo.sortformer import SortformerDiarizer
        from audio.infrastructure.tse.bsrnn import TseSeparator

        if not Path(audio.__file__).resolve().is_relative_to(ROOT / "Audio/src"):
            raise RuntimeError("audio_import_outside_workspace")
        device = "cuda" if torch.cuda.is_available() else "cpu"
        if self.mode == "gate":
            # VoiceGate uses face and voice evidence directly on the incoming PCM.
            self.diarizer = None
            self.vad = self.load_vad() if vad_enabled() else None
        else:
            self.diarizer = SortformerDiarizer(device=device)
            self.vad = None
        self.embedder = None
        self.embedder_kind = "titanet"
        if embedder_choice() == "campp":
            self.embedder = self.load_campp(device)
            if self.embedder is not None:
                self.embedder_kind = "campp"
        if self.embedder is None:
            from audio.infrastructure.nemo.titanet import TitaNetEmbedder

            self.embedder = TitaNetEmbedder(device=device)
            self.embedder_kind = "titanet"
        # Fusion's stream holds stretches up to BSRNN's 8 s window: it keeps BSRNN.
        self.separator = self.av_separator = None
        choice = tse_choice() if self.mode == "gate" else "bsrnn"
        if choice in ("av_voxlock", "voxlock"):
            # VoxLock v2 causal streaming serves enrolled stretches; degrades to MossFormer2 -> BSRNN.
            self.separator = self.load_voxlock(device)
            if self.separator is None:
                self.separator = self.load_mossformer2(device)
            checkpoint = str(ROOT / BSRNN_MODEL)
            if choice == "av_voxlock":
                self.av_separator = self.load_av_mossformer2(device)
        elif choice in ("av_mossformer2", "mossformer2"):
            # MossFormer2 stays the voiceprint path: once enrolled it serves the requests AV
            # cannot (all of them when AV did not load); BSRNN behind it.
            self.separator = self.load_mossformer2(device)
            checkpoint = str(ROOT / BSRNN_MODEL)  # the fallback: BSRNN's own checkpoint
            if choice == "av_mossformer2":
                self.av_separator = self.load_av_mossformer2(device)
        else:
            checkpoint = os.environ.get("TREND_TSE_MODEL", str(ROOT / BSRNN_MODEL))
        if self.separator is None:
            self.separator = TseSeparator(checkpoint, device=device)
            if self.mode == "gate":
                logger.info("gate separator: BSRNN from %s", checkpoint)
        if self.mode == "gate":
            from .gate_session import tse_executor

            self.tse_pool = tse_executor(
                *(s for s in (self.separator, self.av_separator) if s is not None)
            )

    def load_vad(self):
        """Silero v5 ONNX VAD for gate mode, or None after a warning (falls back to PCM activity)."""
        checkpoint = os.environ.get("TREND_VAD_MODEL", str(ROOT / SILERO_VAD_MODEL))
        try:
            from .vad import SileroVad

            vad = SileroVad(checkpoint)
        except Exception as error:  # noqa: BLE001 - falls back to PCM activity
            logger.warning(
                "voice gate VAD: Silero from %s failed to load (%s: %s); falling back to PCM "
                "activity",
                checkpoint,
                type(error).__name__,
                error,
            )
            return None
        logger.info("voice gate VAD: Silero from %s", checkpoint)
        return vad

    def load_campp(self, device):
        """The CAM++ ONNX speaker embedder, or None after an ERROR line (falls back to TitaNet)."""
        checkpoint = os.environ.get("TREND_EMBEDDER_MODEL", str(ROOT / CAMPP_MODEL))
        try:
            verified = check_manifest(checkpoint)
            from audio.infrastructure.wespeaker.campp import CamPlusPlusEmbedder

            embedder = CamPlusPlusEmbedder(checkpoint, device=device)
        except Exception as error:  # noqa: BLE001 - falls back to TitaNet
            logger.error(
                "speaker embedder: CAM++ from %s failed to load (%s: %s); falling back to "
                "TitaNet. Set TREND_SPEAKER_EMBEDDER=titanet in .runtime/kiosk.env to choose it "
                "outright.",
                checkpoint,
                type(error).__name__,
                error,
            )
            return None
        if verified:
            logger.info("speaker embedder: CAM++ from %s (sha256 verified)", checkpoint)
        else:
            logger.warning(
                "speaker embedder: CAM++ from %s (no manifest %s.json: sha256 not checked)",
                checkpoint,
                checkpoint,
            )
        return embedder

    def load_mossformer2(self, device):
        """The gate's MossFormer2 separator, or None after an ERROR line: a missing or corrupt
        checkpoint, a checkpoint that fails its manifest, or a missing dependency
        (rotary_embedding_torch) degrades to BSRNN (today's separator), never stops voice."""
        checkpoint = os.environ.get("TREND_TSE_MODEL", str(ROOT / MOSSFORMER2_MODEL))
        try:
            verified = check_manifest(checkpoint)
            from audio.application.embedding import EMBEDDING_EXECUTOR
            from audio.infrastructure.tse.mossformer2_separator import MossFormer2Separator

            separator = MossFormer2Separator(
                checkpoint, SerialEmbedder(self.embedder, EMBEDDING_EXECUTOR), device=device
            )
        except Exception as error:  # noqa: BLE001 - voice goes on with BSRNN
            logger.error(
                "gate separator: MossFormer2 from %s failed to load (%s: %s); falling back "
                "to BSRNN. Set TREND_TSE=bsrnn in .runtime/kiosk.env to choose it outright.",
                checkpoint,
                type(error).__name__,
                error,
            )
            return None
        if verified:
            logger.info("gate separator: MossFormer2 from %s (sha256 verified)", checkpoint)
        else:
            logger.warning(
                "gate separator: MossFormer2 from %s (no manifest %s.json: sha256 not checked)",
                checkpoint,
                checkpoint,
            )
        return separator

    def load_voxlock(self, device):
        """Load VoxLock v2 or let the selected mode decide how to handle a failure."""
        model_dir = (
            os.environ.get("TREND_VOXLOCK_MODEL", "").strip()
            or (os.environ.get("TREND_TSE_MODEL", "").strip() if tse_choice() == "voxlock" else "")
            or str(ROOT / VOXLOCK_MODEL)
        )
        try:
            verified = all(
                check_manifest(str(Path(model_dir) / name))
                for name in ("enroll.onnx", "chunk.onnx")
            )
            from audio.infrastructure.tse.voxlock_separator import VoxLockSeparator

            separator = VoxLockSeparator(model_dir, device=device)
        except Exception as error:  # noqa: BLE001 - falls back to MossFormer2 / BSRNN
            logger.error(
                "gate separator: VoxLock from %s failed to load (%s: %s)",
                model_dir,
                type(error).__name__,
                error,
            )
            return None
        if verified:
            logger.info("gate separator: VoxLock v2 from %s (sha256 verified)", model_dir)
        else:
            logger.warning(
                "gate separator: VoxLock v2 from %s (no manifest: sha256 not checked)",
                model_dir,
            )
        return separator

    def load_dpdfnet(self):
        """Load DPDFNet4 16 kHz causal CPU denoiser, or None on opt-out/missing/failure."""
        if not dpdfnet_enabled():
            logger.info("voice denoiser: DPDFNet disabled via TREND_DPDFNET")
            return None
        model_path = os.environ.get("TREND_DPDFNET_MODEL", "").strip() or str(ROOT / DPDFNET_MODEL)
        if not Path(model_path).is_file():
            logger.warning(
                "voice denoiser: DPDFNet model not found at %s; continuing without denoiser",
                model_path,
            )
            return None
        try:
            from audio.infrastructure.tse.dpdfnet_denoiser import DPDFNetDenoiser

            denoiser = DPDFNetDenoiser(model_path, threads=1)
        except Exception as error:  # noqa: BLE001 - never stop VoxLock if denoiser fails
            logger.error(
                "voice denoiser: DPDFNet from %s failed to load (%s: %s); continuing without denoiser",
                model_path,
                type(error).__name__,
                error,
            )
            return None
        logger.info("voice denoiser: DPDFNet from %s on %s", model_path, denoiser.provider)
        return denoiser

    def load_av_mossformer2(self, device):
        """The gate's AV-MossFormer2 separator, or None after an ERROR line: a missing or corrupt
        checkpoint, a failed manifest, a missing dependency (einops, rotary_embedding_torch) or no
        CUDA (the model needs it) leaves MossFormer2 serving overlap without lips, never stops
        voice."""
        checkpoint = os.environ.get("TREND_AV_TSE_MODEL", str(ROOT / AV_MOSSFORMER2_MODEL))
        if device != "cuda":
            # On the CPU a 3 s window takes seconds and would hold the one TSE thread.
            logger.error(
                "gate separator: AV-MossFormer2 needs CUDA (device %s); MossFormer2 serves "
                "overlap without the lips.",
                device,
            )
            return None
        import torch

        # TF32 matmuls for the AV call (2026-12-05, RTX 3060: 442 -> 399 ms, output 73 dB SNR
        # against fp32). Process-wide: TitaNet's embeddings did not change (cosine 1.000000);
        # MossFormer2 runs under fp16 autocast anyway. Set before the separator is built: its
        # compiled build traces then, and dynamo puts back the matmul precision it found.
        torch.backends.cuda.matmul.allow_tf32 = True
        try:
            verified = check_manifest(checkpoint)
            from audio.application.embedding import EMBEDDING_EXECUTOR
            from audio.infrastructure.tse.av_mossformer2_separator import AvMossFormer2Separator

            separator = AvMossFormer2Separator(
                checkpoint,
                SerialEmbedder(self.embedder, EMBEDDING_EXECUTOR),
                device=device,
                compiled=av_compile(),
            )
        except Exception as error:  # noqa: BLE001 - voice goes on with MossFormer2
            torch.backends.cuda.matmul.allow_tf32 = False  # only AV asked for it
            logger.error(
                "gate separator: AV-MossFormer2 from %s failed to load (%s: %s); MossFormer2 "
                "serves overlap without the lips. Set TREND_TSE=mossformer2 in "
                ".runtime/kiosk.env to choose it outright.",
                checkpoint,
                type(error).__name__,
                error,
            )
            return None
        if verified:
            logger.info("gate separator: AV-MossFormer2 from %s (sha256 verified)", checkpoint)
        else:
            logger.warning(
                "gate separator: AV-MossFormer2 from %s (no manifest %s.json: sha256 not checked)",
                checkpoint,
                checkpoint,
            )
        return separator

    async def begin(self, message):
        if self.mode == "passthrough":
            await self.end()
            self.generation = message["generation"]
            self.track_id = message.get("track_id")
            self.offer(
                {
                    "type": "fusion",
                    "generation": self.generation,
                    "locked": True,
                    "verdict": "ACCEPT",
                    "source": "passthrough",
                    "tse_ready": False,
                    "diagnostics": {
                        "input_rms": 0.0,
                        "asd_probability": None,
                        "mouth": None,
                        "labels": [],
                        "echo_rejects": 0,
                        "asd_late": 0,
                        "asd_wait_timed_out": False,
                    },
                }
            )
            return
        if self.mode == "gate":
            await self.begin_gate(message)
            return
        if self.mode in ("voxlock_thin", "voxlock_native"):
            await self.begin_voxlock(message)
            return
        from audio.application.stream import SpeakerStream
        from audio.domain.evidence import FaceTrackBuffer
        from audio.domain.fusion import FusionGate
        from audio.domain.settings import settings_from_mapping
        from audio.infrastructure.vision.asd_bridge import VisionAudioBridge

        await self.end()
        self.generation = message["generation"]
        generation = self.generation
        self.track_id = message.get("track_id")
        # Gate mode skips Trend's BotVoiceprint (measured 0/5104 blocks across live sessions;
        # Light-ASD already blocks playback echo cleanly without extra CAM++ bot embeddings).
        self.faces = FaceTrackBuffer()
        url = os.environ.get("TREND_VISUAL_URL", "ws://127.0.0.1:9877")
        bridge = VisionAudioBridge(url, message["session_id"], self.faces)
        self.bridge = bridge
        settings = settings_from_mapping(
            {
                "enabled": True,
                "diarizer": "sortformer",
                "diarizer_latency": "ultra_low",
                "vision_faces": True,
                "vision_asd": True,
                "identity": "fusion",
                "stt_mask": True,
                "stt_mask_delay_secs": 0.7,
                "separator": "tse",
                "anchor_max_m": 0.8,
                "embedder_model": "titanet_small",
            }
        )
        gate = FusionGate(
            settings,
            self.faces,
            fsm_state=lambda: "active" if self.generation == generation else "idle",
            bot_voiceprint=self.bot_voiceprint,
        )

        async def audio(item):
            if self.generation != generation:
                return
            fresh = self.faces.fresh(time.time(), max_age=1.0) and bridge.ready
            # A row retains its own face evidence. Early accepted words wait
            # for that same face's lock rather than being irrevocably silenced.
            packets = self.preroll.push(
                pcm=item.audio,
                verdict=item.verdict,
                reason=item.reason,
                track_id=item.track_id,
                locked_track=gate.lock.target_track if gate.locked else None,
                owner_track=self.track_id,
                fresh=fresh,
                now=time.monotonic(),
            )
            for pcm, reason in packets:
                await self.offer_pcm(
                    {
                        "type": "pcm",
                        "generation": generation,
                        "data": base64.b64encode(pcm).decode("ascii"),
                        "accepted": any(pcm),
                        "reason": reason,
                    }
                )

        async def verdict(item):
            if self.generation == generation:
                evidence = gate.last_evidence_detail or {}
                self.offer(
                    {
                        "type": "fusion",
                        "generation": generation,
                        "locked": item.locked,
                        "verdict": item.verdict.value,
                        "source": item.source,
                        "tse_ready": self.stream.tse_ready,
                        # Numeric/category diagnostics only; no PCM, transcript,
                        # face IDs or embeddings leave this observation.
                        "diagnostics": {
                            "input_rms": round(self.last_level, 1),
                            "asd_probability": evidence.get("probability"),
                            "mouth": evidence.get("mouth"),
                            "labels": list(evidence.get("labels", {}).values()),
                            "echo_rejects": gate.echo_rejects,
                            "asd_late": bridge.asd_late,
                            "asd_wait_timed_out": bridge.last_wait_timed_out,
                        },
                    }
                )

        self.stream = SpeakerStream(
            diarizer=self.diarizer,
            gate=gate,
            separator=self.separator,
            embedder=self.embedder,
            stt_delay_secs=0.7,
            vision_audio=bridge,
            # With settings the stream runs its operator console: it streams lock, verdict
            # and audio levels (never PCM) to Visual, so the Visual console shows the target
            # lock and the audio monitor. Without them that console stayed empty.
            speaker_settings=settings,
            on_stt_audio=audio,
            on_verdict=verdict,
        )
        self.faces_task = asyncio.create_task(self.listen_faces(url, generation))
        await self.stream.start()
        # start() schedules the Visual handshake; it does not await its completion.
        try:
            async with asyncio.timeout(10):
                while not self.media_ready():
                    await asyncio.sleep(0.05)
        except TimeoutError:
            print(self.media_report(time.time(), "begin"), file=sys.stderr, flush=True)
            raise

    async def begin_gate(self, message):
        """The kiosk voice gate for one guest instead of Fusion's SpeakerStream.

        Same faces and ASD link as Fusion; the host gets the same `pcm` events
        and one `fusion` event per decided speech packet (docs/superpowers/specs/
        2026-11-11-kiosk-voice-gate-design.md).
        """
        from audio.domain.evidence import FaceTrackBuffer
        from audio.infrastructure.vision.asd_bridge import VisionAudioBridge

        from .gate_console import TargetAudioMonitor
        from .gate_session import GateSession

        await self.end()
        self.generation = message["generation"]
        generation = self.generation
        self.track_id = message.get("track_id")
        # Gate mode skips Trend's BotVoiceprint (measured 0/5104 blocks across live sessions;
        # Light-ASD already blocks playback echo cleanly without extra CAM++ bot embeddings).
        self.faces = FaceTrackBuffer()
        url = os.environ.get("TREND_VISUAL_URL", "ws://127.0.0.1:9877")
        # The guest's face crops: one memory-only buffer per session, only when AV can use them.
        av_kwargs = {}
        if self.av_separator is not None:
            from audio.domain.lips import LipCrops

            self.crops = LipCrops()
            av_kwargs = {"crops": self.crops}
        bridge = VisionAudioBridge(url, message["session_id"], self.faces, **av_kwargs)
        self.bridge = bridge

        async def on_pcm(pcm, accepted, reason):
            if self.generation != generation:
                return
            await self.offer_pcm(
                {
                    "type": "pcm",
                    "generation": generation,
                    "data": base64.b64encode(pcm).decode("ascii"),
                    "accepted": accepted,
                    "reason": reason,
                }
            )

        def on_decision(record):
            if self.generation != generation:
                return
            # The host's existing Fusion telemetry: numbers and labels only, never PCM.
            self.offer(
                {
                    "type": "fusion",
                    "generation": generation,
                    "locked": record.get("owner") is not None,
                    "verdict": "ACCEPT" if record.get("accepted") else "REJECT",
                    "source": record.get("reason"),
                    "tse_ready": bool(record.get("tse_ready")),
                    "diagnostics": {
                        "input_rms": round(self.last_level, 1),
                        "asd_probability": record.get("guest_asd"),
                        "mouth": None,
                        "labels": [],
                        "echo_rejects": 0,
                        "asd_late": 0,
                        "asd_wait_timed_out": False,
                    },
                }
            )

        embed_kwargs = {}
        if self.embedder_kind == "campp":
            embed_kwargs.update(
                thresholds=campp_thresholds(),
                min_score_packets=CAMPP_MIN_SCORE_PACKETS,
                embed_every_packets=CAMPP_EMBED_EVERY_PACKETS,
            )
        self.session = GateSession(
            owner=self.track_id,
            bridge=bridge,
            faces=self.faces,
            embedder=self.embedder,
            separator=self.separator,
            on_pcm=on_pcm,
            on_decision=on_decision,
            log_dir=GATE_LOG_DIR,
            # The Visual console's "listen to target audio" toggle: off for every new guest.
            monitor=TargetAudioMonitor(),
            tse_pool=self.tse_pool,
            av_after_enrol=av_after_enrol(),
            solo_fast=solo_fast_enabled(),
            stay_m=message.get("presence_stay_m", 1.0),
            vad=self.vad,
            **embed_kwargs,
            **({"av_separator": self.av_separator, **av_kwargs} if av_kwargs else {}),
        )
        self.faces_task = asyncio.create_task(self.listen_faces(url, generation))
        await self.session.start()
        try:
            async with asyncio.timeout(10):
                while not self.media_ready():
                    await asyncio.sleep(0.05)
        except TimeoutError:
            print(self.media_report(time.time(), "begin"), file=sys.stderr, flush=True)
            raise

    async def begin_voxlock(self, message):
        """Start one guest's VoxLock session with local or Realtime turn detection."""
        from audio.domain.evidence import FaceTrackBuffer
        from audio.infrastructure.vision.asd_bridge import VisionAudioBridge

        from .gate_console import TargetAudioMonitor
        from .voxlock_thin import ThinVoxLockSession

        await self.end()
        self.generation = message["generation"]
        generation = self.generation
        self.track_id = message.get("track_id")
        self.faces = FaceTrackBuffer()
        url = os.environ.get("TREND_VISUAL_URL", "ws://127.0.0.1:9877")
        bridge = VisionAudioBridge(url, message["session_id"], self.faces)
        self.bridge = bridge

        async def on_pcm(pcm, accepted, reason):
            if self.generation != generation:
                return
            await self.offer_pcm(
                {
                    "type": "pcm",
                    "generation": generation,
                    "data": base64.b64encode(pcm).decode("ascii"),
                    "accepted": accepted,
                    "reason": reason,
                }
            )

        def on_decision(record):
            if self.generation != generation:
                return
            verdict = "ACCEPT" if record.get("accepted") else "REJECT"
            self.offer(
                {
                    "type": "fusion",
                    "generation": generation,
                    "locked": record.get("owner") is not None,
                    "verdict": "FORWARD" if self.mode == "voxlock_native" else verdict,
                    "source": record.get("reason"),
                    "tse_ready": bool(record.get("tse_ready")),
                    "diagnostics": {
                        "input_rms": round(self.last_level, 1),
                        "asd_probability": record.get("guest_asd"),
                        "mouth": None,
                        "labels": [],
                        "echo_rejects": 0,
                        "asd_late": 0,
                        "asd_wait_timed_out": False,
                    },
                }
            )

        self.session = ThinVoxLockSession(
            owner=self.track_id,
            native_turns=self.mode == "voxlock_native",
            bridge=bridge,
            faces=self.faces,
            separator=self.separator,
            on_pcm=on_pcm,
            on_decision=on_decision,
            vad=self.vad,
            denoiser=self.denoiser,
            log_dir=GATE_LOG_DIR,
            monitor=TargetAudioMonitor(),
            tse_pool=self.tse_pool,
            denoise_pool=self.denoise_pool,
            stay_m=message.get("presence_stay_m", 1.0),
        )
        self.faces_task = asyncio.create_task(self.listen_faces(url, generation))
        await self.session.start()
        try:
            async with asyncio.timeout(10):
                while not self.media_ready():
                    await asyncio.sleep(0.05)
        except TimeoutError:
            print(self.media_report(time.time(), "begin"), file=sys.stderr, flush=True)
            raise

    def media_missing(self, now):
        """The conditions that keep the voice session from starting (empty when ready)."""
        if self.mode == "passthrough":
            return [] if self.generation is not None else ["no_session"]
        if self.mode in ("gate", "voxlock_thin", "voxlock_native"):
            return self.session.media_missing(now) if self.session else ["no_session"]
        missing = []
        if not self.stream:
            missing.append("no_stream")
        if not (self.bridge and self.bridge.ready):
            missing.append("asd_bridge_not_ready")
        faces = getattr(self, "faces", None)
        if faces is None:
            missing.append("no_faces")
        elif not faces.fresh(now, max_age=1.0):
            missing.append("faces_stale")
        elif faces.anchor(now, 0.8) is None:
            missing.append("no_live_face_within_0.8m")
        if self.stream and not all(
            task is not None and not task.done()
            for task in (self.stream._worker, self.stream._releaser)
        ):
            missing.append("fusion_tasks_stopped")
        return missing

    def media_ready(self):
        return not self.media_missing(time.time())

    def media_report(self, now, stage="check"):
        """One stderr line (av-worker.log) explaining a media wait; numbers only."""
        missing = self.media_missing(now)
        faces = getattr(self, "faces", None)
        tracks = faces.tracks_at(now) if faces is not None else []
        distances = [t["distance_m"] for t in tracks if t.get("distance_m") is not None]
        nearest = f"{min(distances):.2f} m" if distances else "none"
        bridge = self.bridge
        state = (
            "absent"
            if bridge is None
            else f"ready={bool(bridge.ready)} terminal={getattr(bridge, '_terminal', None)} "
            f"closed={getattr(bridge, '_closed', None)} version={getattr(bridge, '_version', None)}"
        )
        return (
            f"[av_worker] media not ready at {time.strftime('%H:%M:%S')} ({stage}): "
            f"{','.join(missing) or 'ready'}; faces {len(tracks)} "
            f"(live {sum(t.get('is_live') is True for t in tracks)}), nearest {nearest}; "
            f"asd bridge {state}"
        )

    def offer(self, event):
        if self.output.full():
            # Telemetry may be coalesced; it must never evict approved PCM.
            return
        self.output.put_nowait(event)

    async def offer_pcm(self, event):
        # Apply backpressure to the delayed-audio releaser rather than dropping
        # customer words when multiple verdict-covered chunks arrive together.
        await self.output.put(event)

    async def send(self):
        while True:
            event = await self.output.get()
            if event.get("generation") == self.generation:
                await asyncio.to_thread(write, event)

    async def listen_faces(self, url, generation):
        import websockets

        last_seq = -1
        while self.generation == generation:
            try:
                async with websockets.connect(url, max_size=1048576, close_timeout=1) as socket:
                    await socket.send(json.dumps({"cmd": "faces"}))
                    async for raw in socket:
                        event = json.loads(raw)
                        if event.get("event") != "faces":
                            continue
                        seq, captured = event.get("frame_seq"), event.get("captured_at")
                        if (
                            type(seq) is not int
                            or seq <= last_seq
                            or type(captured) not in (int, float)
                            or not 0 <= time.time() - captured <= 1.0
                        ):
                            continue
                        last_seq = seq
                        # No anti-spoof result is not a live-person result.
                        event["tracks"] = [
                            p for p in event.get("tracks", []) if p.get("is_live") is True
                        ]
                        event["ts"] = captured
                        self.faces.add(event)
            except Exception:
                await asyncio.sleep(1)

    async def command(self, message):
        kind = message.get("type")
        if kind == "begin":
            started = time.monotonic()
            try:
                await self.begin(message)
            except Exception:
                import traceback

                print(
                    f"[av_worker] begin failed after {time.monotonic() - started:.1f}s "
                    f"(generation {message.get('generation')}):\n{traceback.format_exc()}",
                    file=sys.stderr,
                    flush=True,
                )
                await self.end()
                await asyncio.to_thread(
                    write,
                    {
                        "type": "error",
                        "generation": message["generation"],
                        "request_id": message["request_id"],
                    },
                )
            else:
                print(
                    f"[av_worker] begin ready after {time.monotonic() - started:.1f}s "
                    f"(generation {message.get('generation')})",
                    file=sys.stderr,
                    flush=True,
                )
                await asyncio.to_thread(
                    write,
                    {
                        "type": "session_ready",
                        "generation": self.generation,
                        "request_id": message["request_id"],
                    },
                )
            return
        if message.get("generation") != self.generation:
            return
        if kind == "end":
            await self.end()
        elif kind == "check_ready":
            # The native handshake can outlast one camera/liveness frame.
            # Wait for fresh evidence without tearing down that new voice call
            # on a transient miss. Audio remains fail-closed throughout.
            deadline = time.monotonic() + 3
            ready = self.media_ready()
            while (
                not ready
                and self.generation == message["generation"]
                and time.monotonic() < deadline
            ):
                await asyncio.sleep(0.05)
                ready = self.media_ready()
            if not ready:
                print(self.media_report(time.time(), "check_ready"), file=sys.stderr, flush=True)
            await asyncio.to_thread(
                write,
                {
                    "type": "session_ready" if ready else "error",
                    "generation": self.generation,
                    "request_id": message["request_id"],
                },
            )
        elif kind == "bot_audio" and self.bot_sink is not None:
            rate = message.get("sample_rate")
            if type(rate) is int and 8000 <= rate <= 96000:
                self.bot_sink(base64.b64decode(message["data"], validate=True), rate, 1)
        elif kind == "playback" and self.stream:
            (self.stream.bot_started if message.get("playing") else self.stream.bot_stopped)()
        elif kind == "playback" and self.session:
            self.session.playback(bool(message.get("playing")))
        elif kind == "owner" and self.session:
            # Presence found the guest after a touch start, or re-acquired them under a new track.
            track = message.get("track_id")
            if track is None or type(track) is int:
                self.track_id = track
                self.session.set_owner(track)
        elif kind == "audio" and self.mode == "passthrough":
            pcm = base64.b64decode(message["data"], validate=True)
            if len(pcm) not in VALID_PCM_BYTES:
                return
            samples = memoryview(pcm).cast("h")
            self.last_level = math.sqrt(sum(s * s for s in samples) / len(samples))
            speech_level = self.last_level >= PASSTHROUGH_SPEECH_RMS
            await self.offer_pcm(
                {
                    "type": "pcm",
                    "generation": self.generation,
                    "data": message["data"],
                    "accepted": speech_level,
                    "reason": "passthrough" if speech_level else "silenced_no_voice",
                }
            )
        elif kind == "audio" and self.session:
            pcm = base64.b64decode(message["data"], validate=True)
            if len(pcm) not in VALID_PCM_BYTES:
                return
            # Bookkeeping only (diagnostics), as in Fusion mode; it never authorizes a tool.
            samples = memoryview(pcm).cast("h")
            self.last_level = math.sqrt(sum(s * s for s in samples) / len(samples))
            if "gate_tasks_stopped" in self.session.media_missing(time.time()):
                raise RuntimeError("fusion_processing_stopped")
            self.session.push_audio(pcm)
        elif kind == "audio" and self.stream:
            import numpy as np
            from audio.application.stream import AudioChunk

            pcm = base64.b64decode(message["data"], validate=True)
            if len(pcm) not in VALID_PCM_BYTES:
                return
            # Raw-level VAD is bookkeeping only; accepted PCM and native VAD
            # decide actual turns. This level must never authorize a tool.
            level = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
            self.last_level = float(np.sqrt(np.mean(level * level)))
            for task in (self.stream._worker, self.stream._releaser):
                if task is None or task.done():
                    raise RuntimeError("fusion_processing_stopped")
            self.stream.push_audio(AudioChunk(pcm, 16000, 1))

    async def end(self):
        self.generation = None
        self.preroll.clear()
        self.bridge = None
        if self.crops is not None:  # the guest's face crops go with the guest
            self.crops.clear()
            self.crops = None
        self.bot = self.bot_sink = None
        if self.faces_task:
            self.faces_task.cancel()
            await asyncio.gather(self.faces_task, return_exceptions=True)
            self.faces_task = None
        if self.stream:
            # Privacy boundary: drop delayed/TSE audio; do not call finish().
            await self.stream.close()
            self.stream = None
        if self.session:
            # Privacy boundary: queued and separating audio and the guest voiceprint go with it.
            await self.session.close()
            self.session = None
        while not self.output.empty():
            self.output.get_nowait()


async def main():
    configure_logging()
    worker = Worker()
    await asyncio.to_thread(worker.load)
    write({"type": "ready"})
    sender = asyncio.create_task(worker.send())
    try:
        while raw := await asyncio.to_thread(sys.stdin.buffer.readline, 65537):
            if len(raw) > 65536:
                raise RuntimeError("ipc_frame_too_large")
            await worker.command(json.loads(raw))
    finally:
        sender.cancel()
        await worker.end()
        with contextlib.suppress(asyncio.CancelledError):
            await sender


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        import traceback

        traceback.print_exc(file=sys.stderr)
        write({"type": "fatal", "error": type(error).__name__})
        raise SystemExit(1) from None
