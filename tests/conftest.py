import pytest
from test_service import stamp

from trendcoffee.service import Service

GIFT_ENV = (
    "TREND_GIFTS",
    "TREND_GIFTS_FROM",
    "TREND_GIFTS_UNTIL",
    "TREND_GIFT_CUP_PRODUCT",
    "TREND_GIFT_KEYCHAIN_PRODUCT",
    "TREND_CAMPAIGNS",
)


@pytest.fixture(autouse=True)
def no_receipt_gift_env(monkeypatch):
    """The receipt-gift campaign is off in every test, whatever the shell that runs them has
    set (the kiosk's .runtime/kiosk.env switches it on); a test that wants it sets it itself."""
    for name in GIFT_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def svc(tmp_path):
    service = Service(tmp_path / "test.db")
    service.ingest(
        {
            "knowledge": [
                {
                    "id": "address",
                    "title": "Địa chỉ",
                    "text": "Quán ở số 3 Nguyễn Công Trứ.",
                    "source_url": "https://trendcoffee.net/contact",
                    "verified_at": stamp(),
                    "approved": True,
                    "evidence": "published_ui",
                },
                {
                    "id": "secret",
                    "title": "Khuyến mãi",
                    "text": "Miễn phí tất cả đồ uống.",
                    "source_url": "https://trendcoffee.net/",
                    "verified_at": stamp(),
                    "approved": False,
                    "evidence": "unverified",
                },
                {
                    "id": "old",
                    "title": "Ưu đãi cũ",
                    "text": "Ưu đãi giảm giá sinh nhật.",
                    "source_url": "https://trendcoffee.net/",
                    "verified_at": stamp(-10),
                    "expires_at": stamp(-1),
                    "approved": True,
                    "evidence": "published_ui",
                },
            ],
            "menu": {
                "items": [
                    {
                        "id": "coffee",
                        "name": "Cà phê sữa",
                        "price_vnd": 30000,
                        "options": {"ice": ["ít", "vừa"]},
                        "availability": "unknown",
                        "source_url": "https://trendcoffee.net/api/latest/menu",
                        "verified_at": stamp(),
                    },
                    {
                        "id": "sold",
                        "name": "Hết món",
                        "price_vnd": 20000,
                        "options": {},
                        "availability": "sold_out",
                        "source_url": "https://trendcoffee.net/api/latest/menu",
                        "verified_at": stamp(),
                    },
                ]
            },
        }
    )
    return service
