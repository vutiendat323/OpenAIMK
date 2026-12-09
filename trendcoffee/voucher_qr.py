"""The id inside a voucher QR, read as the POS reads it (merchant web bundle `Z_e`, 2026-12-02).

The owner's sample voucher QR holds the voucher's slug (`ffc6043e7a`); a QR may also hold a URL
whose path is `/voucher/<id>`. Spec: docs/superpowers/specs/2026-12-02-kiosk-voucher-qr-scan-design.md.
"""

from urllib.parse import unquote, urlsplit

VOUCHER_QR_CHARS = 128  # the POS's limit on the id (`X_e`)


def voucher_qr_id(text):
    """The voucher id a scanned QR text holds, or None when it holds no voucher id."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not text:
        return None
    parts = urlsplit(text)
    if parts.scheme and parts.netloc:
        segments = [segment for segment in parts.path.split("/") if segment]
        if len(segments) != 2 or segments[0] != "voucher":
            return None
        found = unquote(segments[1])
    elif any(character.isspace() for character in text):
        return None
    else:
        found = text
    return found if found and len(found) <= VOUCHER_QR_CHARS else None
