"""The voucher QR text, read as the POS reads it (merchant web bundle `Z_e`, 2026-12-02).

Spec: docs/superpowers/specs/2026-12-02-kiosk-voucher-qr-scan-design.md ("Facts found")."""

from trendcoffee.voucher_qr import VOUCHER_QR_CHARS, voucher_qr_id


def test_a_plain_id_is_the_id():
    assert voucher_qr_id("ffc6043e7a") == "ffc6043e7a"
    assert voucher_qr_id("  ffc6043e7a\n") == "ffc6043e7a"


def test_a_voucher_url_gives_its_decoded_last_segment():
    assert voucher_qr_id("https://trendcoffee.net/voucher/ffc6043e7a") == "ffc6043e7a"
    assert voucher_qr_id("https://x.vn/voucher/VIP20%25TC") == "VIP20%TC"
    assert voucher_qr_id("https://x.vn/voucher/ffc6043e7a/") == "ffc6043e7a"


def test_other_urls_and_texts_are_not_vouchers():
    for text in (
        "https://trendcoffee.net/menu/ffc6043e7a",
        "https://x.vn/voucher",
        "https://x.vn/voucher/a/b",
        "two words",
        "",
        "   ",
        None,
        7,
    ):
        assert voucher_qr_id(text) is None, text


def test_an_id_longer_than_128_is_not_a_voucher():
    assert VOUCHER_QR_CHARS == 128
    assert voucher_qr_id("a" * VOUCHER_QR_CHARS) == "a" * 128
    assert voucher_qr_id("a" * (VOUCHER_QR_CHARS + 1)) is None
    assert voucher_qr_id("https://x.vn/voucher/" + "a" * 129) is None
