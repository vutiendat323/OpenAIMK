"""The agent eval's own parts (no Codex, no network)."""

import importlib.util
import sys
from pathlib import Path

import httpx

spec = importlib.util.spec_from_file_location(
    "kiosk_agent_eval", Path(__file__).parents[1] / "scripts" / "kiosk_agent_eval.py"
)
agent_eval = importlib.util.module_from_spec(spec)
sys.modules["kiosk_agent_eval"] = agent_eval
spec.loader.exec_module(agent_eval)


def test_each_fake_order_keeps_its_own_lines_points_and_payment():
    shop = agent_eval.EvalShop({"a": 55000, "b": 20000}, points=3000)
    client = httpx.Client(transport=httpx.MockTransport(shop), base_url="https://x/api/latest")

    def create(variant):
        items = [{"variant": variant, "quantity": 1}]
        return client.post("/orders", json={"orderItems": items, "owner": "m"}).json()["result"]

    one, two = create("a"), create("b")
    client.post(f"/accumulated-point/order/{one['slug']}/apply-points", json={"pointsToUse": 3000})
    pay = {"orderSlug": one["slug"], "paymentMethod": "bank-transfer"}
    client.post("/payment/initiate", json=pay)
    first = client.get(f"/orders/{one['slug']}").json()["result"]
    second = client.get(f"/orders/{two['slug']}").json()["result"]
    assert first["subtotal"] == 52000 and first["payment"]["amount"] == 52000
    assert second["subtotal"] == 20000 and second["payment"] is None


def test_every_check_and_yes_names_a_guest_line():
    assert len(agent_eval.CASES) >= 20
    for name, case in agent_eval.CASES.items():
        lines = [t for t in case.turns if isinstance(t, str)]
        assert all(0 <= index < len(lines) for index in case.checks), name
        assert case.ordering <= set(range(len(lines))), name
        assert case.checks and case.yes_at is not None, name


def test_the_summary_counts_a_crash_as_a_failure():
    turn = {"problem": "", "words": 9, "ordering": True, "no_yes": False, "seconds": 4, "tools": []}
    runs = [
        {"arm": "now", "case": "a", "repeat": 0, "turns": [turn]},
        {"arm": "now", "case": "a", "repeat": 1, "turns": [], "failed": "boom"},
    ]
    summary = agent_eval.summarize(runs)["now"]
    assert summary["passes"] == 1 and summary["cases"] == {"a": "1/2"}
    assert summary["median_ordering_words"] == 9
