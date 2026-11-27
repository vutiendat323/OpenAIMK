"""The zxing-cpp adapter reads QR codes from camera-sized frames."""

import numpy as np
import zxingcpp

from Visual.infrastructure.qr.zxing_reader import ZxingQrReader


def _qr(text, side):
    barcode = zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode)
    modules = np.array(zxingcpp.write_barcode_to_image(barcode, scale=1))
    if modules.ndim == 3:
        modules = modules[..., 0]
    scale = max(1, side // modules.shape[0])
    return np.kron(modules, np.ones((scale, scale), dtype=modules.dtype))


def test_reads_a_generated_qr_at_640x480():
    code = _qr("a1b2c3d4e5", 100)
    frame = np.full((480, 640, 3), 255, dtype=np.uint8)
    h, w = code.shape
    frame[200:200 + h, 300:300 + w] = code[..., None]

    assert ZxingQrReader().read(frame) == ["a1b2c3d4e5"]


def test_a_blank_frame_reads_nothing():
    assert ZxingQrReader().read(np.full((480, 640, 3), 255, dtype=np.uint8)) == []
