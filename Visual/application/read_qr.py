"""Which QR codes the kiosk's camera reports, and how often.

The kiosk's voice session switches scanning on while it waits for a guest's
code; nothing is decoded otherwise.  Only the local C920 is scanned (the
guest's own phone camera is not the kiosk's to read), a text over
``max_chars`` is not a member code, and a code held in view is reported once
per ``repeat_secs`` instead of once per frame.  Texts are never logged.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import numpy as np

from Visual.application.ports import QrReader


class QrScan:
    def __init__(self, reader: QrReader, *, clock: Callable[[], float] = time.monotonic,
                 repeat_secs: float = 3.0, max_chars: int = 512):
        self._reader = reader
        self._clock = clock
        self._repeat_secs = repeat_secs
        self._max_chars = max_chars
        self._on = False
        self._sent: dict[str, float] = {}

    @property
    def on(self) -> bool:
        return self._on

    def set(self, on: bool) -> None:
        self._on = on
        if not on:
            self._sent.clear()

    def scan(self, frame: np.ndarray, source: str) -> list[str]:
        """The texts of *frame* to send now."""
        if not self._on or source != "local":
            return []
        texts = self._reader.read(frame)
        if not self._on:  # switched off while this frame was decoding (another thread)
            return []
        now = self._clock()
        fresh = []
        for text in texts:
            if len(text) > self._max_chars:
                continue
            last = self._sent.get(text)
            if last is not None and now - last < self._repeat_secs:
                continue
            self._sent[text] = now
            fresh.append(text)
        return fresh
