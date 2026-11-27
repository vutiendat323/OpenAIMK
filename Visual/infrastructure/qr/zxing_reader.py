"""QR codes from a camera frame, decoded by zxing-cpp."""

from __future__ import annotations

import numpy as np
import zxingcpp


class ZxingQrReader:
    """Reads every QR code in a frame; no other barcode format."""

    def read(self, frame: np.ndarray) -> list[str]:
        found = zxingcpp.read_barcodes(frame, formats=zxingcpp.BarcodeFormat.QRCode)
        return [code.text for code in found if code.valid and code.text]
