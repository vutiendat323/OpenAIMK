"""Silero VAD (v5 ONNX) as a per-packet speech detector for the voice gate.

Runs in the Fusion worker under the perception environment (numpy and onnxruntime).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import onnxruntime

SAMPLE_RATE = 16000
FRAME = 512  # samples per Silero v5 frame at 16 kHz (32 ms)
CONTEXT = 64  # trailing samples of the previous frame prepended to each frame


class SileroVad:
    """Speech in each 80 ms packet (16 kHz mono int16), with a short hangover."""

    def __init__(self, path: str | Path, threshold: float = 0.5, hangover_packets: int = 3) -> None:
        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.threshold = threshold
        self.hangover_packets = hangover_packets
        self.last_probability = 0.0
        self._sr = np.array(SAMPLE_RATE, dtype=np.int64)
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(CONTEXT, dtype=np.float32)
        self._pending = np.zeros(0, dtype=np.float32)
        self._hangover = 0
        self.last_probability = 0.0

    def packet(self, pcm: bytes) -> bool:
        samples = np.frombuffer(pcm, dtype="<i2", count=len(pcm) // 2).astype(np.float32)
        self._pending = np.concatenate([self._pending, samples / 32768.0])
        probabilities = []
        while len(self._pending) >= FRAME:
            frame, self._pending = self._pending[:FRAME], self._pending[FRAME:]
            probabilities.append(self._probability(frame))
        if probabilities:
            self.last_probability = max(probabilities)
        if probabilities and max(probabilities) >= self.threshold:
            self._hangover = self.hangover_packets
            return True
        if self._hangover > 0:
            self._hangover -= 1
            return True
        return False

    def _probability(self, frame: np.ndarray) -> float:
        model_input = np.concatenate([self._context, frame])[None, :]
        output, self._state = self.session.run(
            None, {"input": model_input, "state": self._state, "sr": self._sr}
        )
        self._context = frame[-CONTEXT:]
        return float(output[0][0])
