"""QrScan: what the kiosk's camera may report of the codes it reads."""

import numpy as np

from Visual.application.read_qr import QrScan


class _Reader:
    def __init__(self, *texts):
        self.texts = list(texts)
        self.calls = 0

    def read(self, frame):
        self.calls += 1
        return list(self.texts)


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


FRAME = np.zeros((48, 64, 3), dtype=np.uint8)


def _scan(*texts, **kw):
    reader, clock = _Reader(*texts), _Clock()
    return QrScan(reader, clock=clock, **kw), reader, clock


def test_off_returns_nothing():
    scan, reader, _ = _scan("abc")

    assert scan.on is False
    assert scan.scan(FRAME, "local") == []
    assert reader.calls == 0


def test_remote_frames_are_never_scanned():
    scan, reader, _ = _scan("abc")
    scan.set(True)

    assert scan.scan(FRAME, "remote") == []
    assert reader.calls == 0


def test_the_same_text_waits_three_seconds():
    scan, _, clock = _scan("abc")
    scan.set(True)

    assert scan.scan(FRAME, "local") == ["abc"]
    clock.now = 2.9
    assert scan.scan(FRAME, "local") == []
    clock.now = 3.1
    assert scan.scan(FRAME, "local") == ["abc"]


def test_long_text_is_dropped():
    scan, _, _ = _scan("x" * 513, "y" * 512)
    scan.set(True)

    assert scan.scan(FRAME, "local") == ["y" * 512]


def test_switching_off_forgets_the_repeat_window():
    scan, _, clock = _scan("abc")
    scan.set(True)
    assert scan.scan(FRAME, "local") == ["abc"]

    scan.set(False)
    clock.now = 1.0
    scan.set(True)

    assert scan.scan(FRAME, "local") == ["abc"]
