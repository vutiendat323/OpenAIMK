"""AV-MossFormer2 lip-conditioned target-speaker extraction for the gate's AV request.

The guest is the talker whose lips the model is shown; a 3 s window of the mix and
the 75 matching grey 112x112 lip crops (25 Hz) go in, one stream comes out.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from audio.domain.signal import SAMPLE_RATE
from audio.infrastructure.tse.mossformer2_separator import Embedder, _pcm16, _unit

logger = logging.getLogger(__name__)

# ClearVoice config/inference/AV_MossFormer2_TSE_16K.yaml (clearvoice 0.1.2).
_CONFIG = {
    "network_reference": {"cue": "lip", "backbone": "resnet18", "emb_size": 256},
    "network_audio": {
        "backbone": "mossformer2",
        "encoder_kernel_size": 16,
        "encoder_out_nchannels": 512,
        "encoder_in_nchannels": 1,
        "masknet_numspks": 1,
        "masknet_chunksize": 250,
        "masknet_numlayers": 1,
        "masknet_norm": "ln",
        "masknet_useextralinearlayer": False,
        "masknet_extraskipconnection": True,
        "intra_numlayers": 24,
        "intra_nhead": 8,
        "intra_dffn": 1024,
        "intra_dropout": 0,
        "intra_use_positional": True,
        "intra_norm_before": True,
    },
}
# ClearVoice utils/video_process.py: (crop / 255 - mean) / std.
_LIP_MEAN, _LIP_STD = 0.4161, 0.1688
_CROP = 112

# (samples,) float32 peak-normalised audio, (frames, 112, 112) float32 normalised
# lips -> (samples,) float32.
AvModel = Callable[[np.ndarray, np.ndarray], np.ndarray]

# The compiled fp16 network (2026-12-06, output/gpu-stack-2026-12-06/): torch.compile
# under fp16 autocast, the FLASH attention kept in fp32 by the vendored model, ran a
# gate window in 355 ms against 552 ms TF32 eager (paired), 340 against 519 ms beside
# Visual on TensorRT fp16; its output 43-64 dB from fp32, SI-SDR unchanged on 24
# ViCocktail cases. It is built while the worker loads (about 40 s with a warm inductor
# cache, 2 min cold), before any other thread uses torch: a build on its own thread
# deadlocked beside autocast on another thread (dynamo's tracing against
# `clear_autocast_cache`, output/gpu-stack-2026-12-06/gil_during_build_hang.log); at
# run time it never traces again (`fail_on_recompile`).
MIN_AGREEMENT_DB = 30.0
NON_FINITE_LIMIT = 3  # non-finite compiled answers in a row before TF32 serves for good
_WINDOW = 3 * SAMPLE_RATE
_FRAMES = _WINDOW * 25 // SAMPLE_RATE


class CompiledModel:
    """An AvModel: ``eager`` serves until ``build_now`` (once, with no other thread
    using torch) gets ``(fast, reference)`` from ``build``; ``fast`` serves from then on
    when it is finite and within ``MIN_AGREEMENT_DB`` of ``reference`` on a fixed window
    of the live shape. A failed or disagreeing build, a ``fast`` call that raises, or
    ``NON_FINITE_LIMIT`` non-finite answers in a row leave ``eager`` serving for good;
    a single non-finite answer is replaced by the eager one (all logged).
    """

    def __init__(
        self, eager: AvModel, build: Callable[[], tuple[AvModel, AvModel]]
    ) -> None:
        self._eager = eager
        self._build = build
        self._fast: AvModel | None = None
        self._non_finite = 0
        self.state = "eager"  # building | compiled | failed

    def build_now(self) -> None:
        self.state = "building"
        started = time.monotonic()
        try:
            fast, reference = self._build()
            rng = np.random.default_rng(20261206)
            audio = rng.standard_normal(_WINDOW).astype(np.float32)
            audio /= float(np.abs(audio).max())
            visual = rng.standard_normal((_FRAMES, _CROP, _CROP)).astype(np.float32)
            want = np.asarray(reference(audio, visual), np.float64)
            got = np.asarray(fast(audio, visual), np.float64)
            if not np.isfinite(got).all():
                raise ValueError("its output is not finite")
            error = float(((got - want) ** 2).sum())
            signal = float((want**2).sum())
            agreement = 10 * np.log10((signal + 1e-12) / (error + 1e-12))
            if not agreement >= MIN_AGREEMENT_DB:
                raise ValueError(
                    f"it does not agree with TF32 ({agreement:.1f} dB, "
                    f"{MIN_AGREEMENT_DB:.0f} needed)"
                )
        except Exception as error:  # noqa: BLE001 - the TF32 network keeps serving
            self.state = "failed"
            logger.error(
                "AV-MossFormer2 compiled fp16 not used (%s: %s); TF32 serves",
                type(error).__name__,
                error,
            )
            return
        self._fast = fast
        self.state = "compiled"
        took = time.monotonic() - started
        logger.info(
            f"AV-MossFormer2 compiled fp16 serves (built in {took:.0f} s, "
            f"{agreement:.0f} dB from TF32)"
        )

    def __call__(self, audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        fast = self._fast
        if fast is not None:
            try:
                out = fast(audio, visual)
            except Exception as error:  # noqa: BLE001 - this call and the next: TF32
                self._give_up(f"call failed ({type(error).__name__}: {error})")
            else:
                if np.isfinite(out).all():
                    self._non_finite = 0
                    return out
                self._non_finite += 1
                logger.warning(
                    "AV-MossFormer2 compiled fp16 answer not finite (%d in a row); "
                    "TF32 answers this call",
                    self._non_finite,
                )
                if self._non_finite >= NON_FINITE_LIMIT:
                    self._give_up(f"{self._non_finite} non-finite answers in a row")
        return self._eager(audio, visual)

    def _give_up(self, why: str) -> None:
        self._fast = None
        self.state = "failed"
        logger.error("AV-MossFormer2 compiled fp16 %s; TF32 from now", why)


class AvMossFormer2Separator:
    """AV_MossFormer2_TSE_16K (ClearerVoice-Studio), TF32 (with ``compiled``, then
    compiled fp16 once built: ``CompiledModel``), on the newest 3 s of the mix.

    ``separate`` takes the mix as the caller holds it, the lip crops of the newest 3 s
    (75 at ``fps``, oldest first) and returns the ``n`` samples at
    ``mix[skip:skip + n]`` (the gate's 0.48 s stretch, with 2.28 s of earlier audio and
    0.24 s of look-ahead around it), scaled by least squares onto the mix's own stretch.
    ``skip`` counts in ``mix``, so a mix shorter than the window (a session's start) is
    zero-padded at the front and ``skip`` still names the same samples; a stretch
    outside the window raises ``ValueError``, as do lips that are not 75 112x112 crops.

    With an enrolment the output must be the enrolled voice: the TitaNet embedding of
    the model's output over the ``check_s`` (2.0 s) ending at the stretch's end (from
    the mix's first sample when the mix is shorter) needs a cosine above
    ``min_cosine`` (the gate's ``voice_reject``, 0.25) to the enrolment's, else the
    output is silence. The stretch alone (0.24-0.96 s live) lost the guest's own
    short phrases (68 % of speech packets at 0.24 s); the 2 s keep them as
    MossFormer2 does (owner's pick ③, 2026-12-05,
    output/av-tse-2026-12-04/acceptance.md section 6). Either way the host checks
    the output per packet against the active-speaker scores.
    A non-finite output (stretch or checked 2 s) raises ``ValueError`` before any
    cosine, so the host sends its fallback; a non-finite cosine is silence. An
    enrolment without an ``embedder`` raises ``ValueError``: the check is never
    skipped silently.

    ``model`` (see ``AvModel``) replaces the network in tests.
    """

    window_samples = 3 * SAMPLE_RATE
    context_s = 2.28
    lookahead_packets = 3
    fps = 25
    enroll_samples = 3 * SAMPLE_RATE
    check_s = 2.0

    def __init__(
        self,
        checkpoint: str,
        embedder: Embedder | None,
        *,
        device: str = "cuda",
        model: AvModel | None = None,
        min_cosine: float = 0.25,
        compiled: bool = False,
    ) -> None:
        self._embedder = embedder
        self.min_cosine = min_cosine
        self._enrolment: bytes | None = None
        self._voiceprint: np.ndarray | None = None
        if model is not None:
            self._model = model
            return
        self._model = _load(checkpoint, device, compiled=compiled)
        started = time.monotonic()
        self.separate(
            np.zeros(self.window_samples, np.float32),
            np.zeros(
                (self.window_samples * self.fps // SAMPLE_RATE, _CROP, _CROP), np.uint8
            ),
            None,
            int(self.context_s * SAMPLE_RATE),
            int(0.48 * SAMPLE_RATE),
        )
        logger.info(
            f"AV-MossFormer2 separator loaded from {checkpoint} "
            f"(warm-up {time.monotonic() - started:.2f} s)"
        )
        if isinstance(self._model, CompiledModel):
            self._model.build_now()  # here, while the caller's load runs nothing else

    @property
    def compile_state(self) -> str:
        """TF32 only ("eager"), or a ``CompiledModel``'s state."""
        return getattr(self._model, "state", "eager")

    def separate(
        self,
        mix: np.ndarray,
        lips: np.ndarray,
        enroll: np.ndarray | None,
        skip: int,
        n: int,
    ) -> np.ndarray:
        frames = self.window_samples * self.fps // SAMPLE_RATE
        if lips.shape != (frames, _CROP, _CROP):
            raise ValueError(
                f"lips must be {frames} crops of {_CROP}x{_CROP}, got {lips.shape}"
            )
        if enroll is not None and self._embedder is None:
            raise ValueError("an enrolment needs an embedder")
        window = np.asarray(mix[-self.window_samples :], np.float32)
        pad = self.window_samples - len(window)  # zeros before a short mix
        start = skip + pad - max(len(mix) - self.window_samples, 0)
        if n <= 0 or start < pad or start + n > self.window_samples:
            raise ValueError(
                f"the stretch [{skip}, {skip + n}) is outside the "
                f"{self.window_samples}-sample window"
            )
        padded = np.zeros(self.window_samples, np.float32)
        padded[pad:] = window
        peak = float(np.abs(padded).max())
        heard = padded / peak if peak > 0 else padded
        seen = (lips.astype(np.float32) / 255.0 - _LIP_MEAN) / _LIP_STD
        full = np.asarray(self._model(heard, seen), np.float32).reshape(-1)
        stream = full[start : start + n]
        if len(stream) != n or not np.isfinite(stream).all():
            raise ValueError("non-finite separation")
        target = padded[start : start + n]
        scale = float(stream @ target) / (float(stream @ stream) + 1e-9)
        out = (scale * stream).astype(np.float32)
        if not np.isfinite(out).all():
            raise ValueError("non-finite separation")
        if enroll is not None:
            heard_from = max(start + n - int(self.check_s * SAMPLE_RATE), pad)
            # The model's own level: _pcm16 sets the level TitaNet hears.
            checked = full[heard_from : start + n]
            if not np.isfinite(checked).all():
                raise ValueError("non-finite separation")
            cosine = float(
                _unit(self._embedder.embed(_pcm16(checked)))
                @ self._enrolment_voiceprint(enroll)
            )
            if not np.isfinite(cosine) or cosine <= self.min_cosine:
                return np.zeros(n, np.float32)  # not the enrolled guest
        return out

    def _enrolment_voiceprint(self, enroll: np.ndarray) -> np.ndarray:
        """The enrolment's unit embedding, embedded again only when it changes."""
        enroll = np.asarray(enroll[-self.enroll_samples :], np.float32)
        pcm = _pcm16(enroll, normalize=False)
        key = pcm.tobytes()
        if key != self._enrolment or self._voiceprint is None:
            self._voiceprint = _unit(self._embedder.embed(pcm))
            self._enrolment = key
        return self._voiceprint


def _load(checkpoint: str, device: str, *, compiled: bool = False) -> AvModel:
    """The network as an AvModel: TF32 eager, or with ``compiled`` (CUDA only) a
    ``CompiledModel`` the caller builds (``build_now``) once nothing else uses torch."""
    from types import SimpleNamespace

    import torch

    from audio.infrastructure.tse.av_mossformer2.av_mossformer2 import (
        AV_MossFormer2_TSE_16K,
    )

    args = SimpleNamespace(**{k: SimpleNamespace(**v) for k, v in _CONFIG.items()})
    network = AV_MossFormer2_TSE_16K(args).model
    state = torch.load(
        str(Path(checkpoint).expanduser()), map_location="cpu", weights_only=True
    )
    raw = state.get("model", state)
    weights = {k.removeprefix("module."): v for k, v in raw.items()}
    # As ClearVoice's _load_model, but a missing or mis-shaped weight is an error,
    # not a silently untrained layer.
    own = network.state_dict()
    wrong = [k for k in own if k not in weights or weights[k].shape != own[k].shape]
    if wrong:
        raise RuntimeError(
            f"AV-MossFormer2 checkpoint lacks {len(wrong)} weights, e.g. {wrong[:3]}"
        )
    network.load_state_dict({k: weights[k] for k in own})
    network.to(device).eval()
    eager = _runner(network, device, fp16=False)
    if not (compiled and device.startswith("cuda")):
        return eager

    def build() -> tuple[AvModel, AvModel]:
        import copy

        # A copy taken after the warm-up (its rotary cache filled), so the eager network
        # stays exactly as it was; the reference is the copy itself, eager.
        private = copy.deepcopy(network)
        first = _runner(torch.compile(private, dynamic=False), device, fp16=True)
        first(  # the compile, on the live window's shape
            np.zeros(_WINDOW, np.float32), np.zeros((_FRAMES, _CROP, _CROP), np.float32)
        )

        def fast(audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
            # Never trace again at run time: another shape or state raises instead.
            with torch.compiler.set_stance("fail_on_recompile"):
                return first(audio, visual)

        return fast, _runner(private, device, fp16=False)

    return CompiledModel(eager, build)


def _runner(network, device: str, *, fp16: bool) -> AvModel:
    import torch

    def run(audio: np.ndarray, visual: np.ndarray) -> np.ndarray:
        a = torch.from_numpy(audio)[None].to(device)
        v = torch.from_numpy(visual)[None].to(device)
        half = torch.autocast("cuda", torch.float16, enabled=fp16)
        with torch.inference_mode(), half:
            out = network(a, v)
        return out.detach().float().cpu().numpy().reshape(-1)

    return run
