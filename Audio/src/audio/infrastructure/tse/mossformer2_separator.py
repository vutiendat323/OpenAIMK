"""MossFormer2 blind 2-speaker separation behind the Separator port.

The guest's stream is picked by voiceprint: of the two separated streams, the one
whose speaker embedding is closest to the embedding of the guest's enrolment audio.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

import numpy as np

from audio.domain.signal import SAMPLE_RATE

logger = logging.getLogger(__name__)

# ClearVoice config/inference/MossFormer2_SS_16K.yaml (clearvoice 0.1.2).
_CONFIG = {
    "encoder_embedding_dim": 512,
    "mossformer_sequence_dim": 512,
    "num_mossformer_layer": 24,
    "encoder_kernel_size": 16,
    "num_spks": 2,
}
# The level the 2026-11-16 evaluation fed the model (-25 dBFS).
_INPUT_RMS = 10 ** (-25 / 20)

Model = Callable[[np.ndarray], Sequence[np.ndarray]]


class Embedder(Protocol):
    def embed(self, pcm: np.ndarray) -> np.ndarray:
        """int16 mono 16 kHz -> one float32 speaker embedding (TitaNet)."""
        ...


class MossFormer2Separator:
    """MossFormer2_SS_16K (ClearerVoice-Studio), fp16, on the newest 2 s of the mix.

    Blind separation of two talkers; the stream whose TitaNet embedding has the
    highest cosine with the enrolment's is the guest's, scaled by least squares onto
    the mix window. On the 2026-11-16 two-speaker Vietnamese evaluation
    (output/blind-sep-2026-11-16) it kept more of the guest than BSRNN under real
    overlap (ok 0.42 against 0.20 with the other talker louder), at 218 ms per 2 s
    fp16 call on the kiosk's RTX 3060.

    When no stream's cosine exceeds ``min_cosine`` (the gate's ``voice_reject``,
    0.25) the guest is not in the window and the output is silence: neither talker
    is the enrolled guest (final review 2026-11-16: a companion's words over the
    guest's moving lips). A non-finite score never wins; a non-finite output raises
    ``ValueError``, so the host sends its fallback instead.

    The gate feeds 1.04 s of context before each 0.96 s overlapped stretch
    (``context_s``); the output has the mix's length, zeros before the 2 s window.
    ``model`` (a ``window_samples`` float32 window -> the separated streams)
    replaces the network in tests.
    """

    window_samples = 2 * SAMPLE_RATE
    enroll_samples = 3 * SAMPLE_RATE
    context_s = 1.04

    def __init__(
        self,
        checkpoint: str,
        embedder: Embedder,
        *,
        device: str = "cuda",
        model: Model | None = None,
        min_cosine: float = 0.25,
    ) -> None:
        self._embedder = embedder
        self.min_cosine = min_cosine
        self._enrolment: bytes | None = None
        self._voiceprint: np.ndarray | None = None
        if model is not None:
            self._model = model
            return
        self._model = _load(checkpoint, device)
        started = time.monotonic()
        self.separate(
            np.zeros(self.window_samples, np.float32),
            np.zeros(self.enroll_samples, np.float32),
        )
        logger.info(
            f"MossFormer2 separator loaded from {checkpoint} "
            f"(warm-up {time.monotonic() - started:.2f} s)"
        )

    def separate(self, mix: np.ndarray, enroll: np.ndarray) -> np.ndarray:
        out = np.zeros(len(mix), np.float32)
        window = np.asarray(mix[-self.window_samples :], np.float32)
        n = len(window)
        if n == 0:
            return out
        padded = np.zeros(self.window_samples, np.float32)  # zeros before a short mix
        padded[-n:] = window
        rms = float(np.sqrt(np.mean(padded**2)))
        if rms > 0:
            padded *= _INPUT_RMS / rms
        streams = [
            np.asarray(s, np.float32)[: self.window_samples][-n:]
            for s in self._model(padded)
        ]
        voiceprint = self._enrolment_voiceprint(enroll)
        scores = [_unit(self._embedder.embed(_pcm16(s))) @ voiceprint for s in streams]
        scores = [float(x) if np.isfinite(x) else -np.inf for x in scores]
        best = int(np.argmax(scores))
        if scores[best] <= self.min_cosine:
            return out  # neither stream is the enrolled guest
        guest = streams[best]
        scale = float(guest @ window) / (float(guest @ guest) + 1e-9)
        out[-n:] = scale * guest
        if not np.isfinite(out).all():
            raise ValueError("non-finite separation")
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


def _pcm16(audio: np.ndarray, *, normalize: bool = True) -> np.ndarray:
    """float -> TitaNet's int16; a separated stream (any level) is set to 0.9 peak."""
    if normalize:
        peak = float(np.abs(audio).max()) if len(audio) else 0.0
        if peak > 0:
            audio = audio * (0.9 / peak)
    return np.clip(np.round(audio * 32768.0), -32768, 32767).astype(np.int16)


def _unit(vector: np.ndarray) -> np.ndarray:
    vector = np.asarray(vector, np.float64).ravel()
    return vector / (np.linalg.norm(vector) + 1e-9)


def _load(checkpoint: str, device: str) -> Model:
    from types import SimpleNamespace

    import torch

    from audio.infrastructure.tse.mossformer2.mossformer2 import MossFormer2_SS_16K

    network = MossFormer2_SS_16K(SimpleNamespace(**_CONFIG)).model
    state = torch.load(str(Path(checkpoint).expanduser()), map_location="cpu")
    weights = state.get("model", state)
    # As ClearVoice's _load_model, but a missing or mis-shaped weight is an error,
    # not a silently untrained layer.
    own = network.state_dict()
    wrong = [k for k in own if k not in weights or weights[k].shape != own[k].shape]
    if wrong:
        raise RuntimeError(
            f"MossFormer2 checkpoint lacks {len(wrong)} weights, e.g. {wrong[:3]}"
        )
    network.load_state_dict({k: weights[k] for k in own})
    network.to(device).eval()
    autocast = device.startswith("cuda")

    def run(window: np.ndarray) -> list[np.ndarray]:
        x = torch.from_numpy(window)[None].to(device)
        with (
            torch.inference_mode(),
            torch.autocast("cuda", dtype=torch.float16, enabled=autocast),
        ):
            streams = network(x)
        return [s[0].float().cpu().numpy() for s in streams]

    return run
