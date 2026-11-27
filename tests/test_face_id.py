"""Face-ID profile store (2026-11-25): encrypted names and templates, 1:N match with a margin,
usual items from linked orders, forget and expiry. No images are ever stored."""

import json
import math
import stat
import struct

import pytest

from trendcoffee.face_id import MAX_TEMPLATES, FaceProfiles, valid_name
from trendcoffee.service import ServiceError
from trendcoffee.store import Store

DAY = 86400.0


def _unit(*v):
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v]


class _Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def profiles(tmp_path):
    clock = _Clock()
    store = Store(tmp_path / "kiosk.db")
    p = FaceProfiles(store, tmp_path / "face-id.key", threshold=0.6, margin=0.05, clock=clock)
    p.test_clock = clock
    return p


def _order(store, order_id, names, created):
    data = {
        "id": order_id,
        "created_at": created,
        "lines": [{"item_id": n.lower(), "name": n, "quantity": 1} for n in names],
    }
    with store.connect(write=True) as db:
        db.execute("INSERT INTO orders(id, data) VALUES (?, ?)", (order_id, json.dumps(data)))


def test_enrol_then_match_returns_the_name(profiles):
    pid = profiles.enroll("Minh", _unit(1, 0, 0), None)
    match = profiles.match(_unit(1, 0.1, 0))
    assert match.profile_id == pid and match.name == "Minh" and match.score > 0.9


def test_a_stranger_below_threshold_matches_nobody(profiles):
    profiles.enroll("Minh", _unit(1, 0, 0), None)
    assert profiles.match(_unit(0, 1, 0)) is None


def test_two_close_profiles_within_the_margin_match_nobody(profiles):
    profiles.enroll("Minh", _unit(1, 0, 0), None)
    profiles.enroll("Lan", _unit(0, 1, 0), None)
    assert profiles.match(_unit(1, 1, 0)) is None  # 0.707 to both: ambiguous


def test_enrolling_a_known_face_adds_a_template_instead_of_a_duplicate(profiles):
    first = profiles.enroll("Minh", _unit(1, 0, 0), None)
    again = profiles.enroll("Minh Anh", _unit(1, 0.05, 0), None)
    assert again == first and profiles.count() == 1
    assert profiles.match(_unit(1, 0, 0)).name == "Minh Anh"


def test_templates_are_capped_oldest_replaced(profiles):
    pid = profiles.enroll("Minh", _unit(1, 0, 0), None)
    for i in range(MAX_TEMPLATES + 2):
        profiles.test_clock.now += 1
        profiles.enroll("Minh", _unit(1, 0.01 * (i + 1), 0), None)
    with profiles.store.connect() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM face_templates WHERE profile=?", (pid,)
        ).fetchone()[0]
    assert count == MAX_TEMPLATES


def test_templates_and_names_are_not_stored_in_clear(profiles, tmp_path):
    vec = _unit(0.3, 0.5, 0.8)
    profiles.enroll("Nguyễn Thị Minh", vec, None)
    raw = b"".join(p.read_bytes() for p in tmp_path.glob("kiosk.db*"))
    assert "Nguyễn Thị Minh".encode() not in raw
    assert struct.pack("<3f", *vec) not in raw


def test_key_file_is_created_0600(profiles, tmp_path):
    mode = stat.S_IMODE((tmp_path / "face-id.key").stat().st_mode)
    assert mode == 0o600 and (tmp_path / "face-id.key").stat().st_size == 32


def test_usual_items_by_frequency_then_recency(profiles):
    pid = profiles.enroll("Minh", _unit(1, 0, 0), None)
    _order(profiles.store, "o1", ["Latte"], "2026-11-01T08:00:00+00:00")
    _order(profiles.store, "o2", ["Latte", "Bánh mì"], "2026-11-02T08:00:00+00:00")
    _order(profiles.store, "o3", ["Trà đào"], "2026-11-03T08:00:00+00:00")
    for o in ("o1", "o2", "o3"):
        profiles.link_order(pid, o)
    assert profiles.usual_items(pid) == ["Latte", "Trà đào", "Bánh mì"]
    assert profiles.usual_items(pid, limit=1) == ["Latte"]


def test_forget_removes_profile_templates_and_links_but_keeps_orders(profiles):
    pid = profiles.enroll("Minh", _unit(1, 0, 0), None)
    _order(profiles.store, "o1", ["Latte"], "2026-11-01T08:00:00+00:00")
    profiles.link_order(pid, "o1")
    assert profiles.forget(pid) is True
    assert profiles.forget(pid) is False
    with profiles.store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM face_templates").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM face_orders").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1
    assert profiles.match(_unit(1, 0, 0)) is None


def test_expire_deletes_profiles_unseen_for_365_days(profiles):
    old = profiles.enroll("Minh", _unit(1, 0, 0), None)
    profiles.test_clock.now += 200 * DAY
    kept = profiles.enroll("Lan", _unit(0, 1, 0), None)
    profiles.test_clock.now += 170 * DAY
    assert profiles.expire() == 1
    assert [p["id"] for p in profiles.list()] == [kept] and old != kept


def test_seen_keeps_a_visiting_guest(profiles):
    pid = profiles.enroll("Minh", _unit(1, 0, 0), None)
    profiles.test_clock.now += 300 * DAY
    profiles.seen(pid)
    profiles.test_clock.now += 100 * DAY
    assert profiles.expire() == 0


def test_invalid_names_are_rejected():
    for bad in ("", "   ", "x" * 41, None, 7):
        with pytest.raises(ServiceError) as error:
            valid_name(bad)
        assert error.value.code == "invalid_face_id_name"
    assert valid_name("  Minh  ") == "Minh"


def test_face_id_stays_off_until_the_bake_off_sets_thresholds(svc, monkeypatch):
    import trendcoffee.face_id as face_id

    monkeypatch.setenv("TREND_FACE_ID", "1")
    monkeypatch.setattr(face_id, "MATCH_THRESHOLD", None)
    assert face_id.profiles_for(svc) is None
    monkeypatch.setattr(face_id, "MATCH_THRESHOLD", 0.6)
    monkeypatch.setattr(face_id, "MATCH_MARGIN", 0.05)
    assert isinstance(face_id.profiles_for(svc), FaceProfiles)
    monkeypatch.setenv("TREND_FACE_ID", "0")
    assert face_id.profiles_for(svc) is None


def test_cross_visit_face_id_is_off_unless_turned_on(svc, monkeypatch):
    """User 2026-11-25: greeting by name, consent card and Quên tôi are paused; only the
    in-session re-identification in Visual stays. TREND_FACE_ID=1 turns them back on."""
    import trendcoffee.face_id as face_id

    monkeypatch.delenv("TREND_FACE_ID", raising=False)
    assert face_id.profiles_for(svc) is None


def test_match_decrypts_templates_once_until_they_change(profiles, monkeypatch):
    """Final review 2026-11-25 (Important 3): no decrypt of every template per match."""
    profiles.enroll("Minh", _unit(1, 0, 0), None)
    calls = []
    original = profiles._open
    monkeypatch.setattr(profiles, "_open", lambda blob: calls.append(1) or original(blob))
    profiles.match(_unit(1, 0, 0))
    first = len(calls)
    profiles.match(_unit(1, 0, 0))
    assert len(calls) - first <= 1  # only the matched name, no template
    profiles.enroll("Lan", _unit(0, 1, 0), None)
    assert profiles.match(_unit(0, 1, 0)).name == "Lan"


def test_match_with_a_thousand_profiles_is_fast(profiles):
    import random
    import time

    rng = random.Random(1)
    with profiles.store.connect(write=True) as db:
        for i in range(1000):
            v = _unit(*[rng.gauss(0, 1) for _ in range(512)])
            pid = f"p{i}"
            db.execute(
                "INSERT INTO face_profiles(id, name, consented_at, last_seen) VALUES (?,?,?,?)",
                (pid, profiles._seal(b"x"), 0.0, 0.0),
            )
            db.execute(
                "INSERT INTO face_templates(profile, created, blob) VALUES (?,?,?)",
                (pid, 0.0, profiles._seal(struct.pack("<512f", *v))),
            )
    probe = _unit(*[rng.gauss(0, 1) for _ in range(512)])
    profiles.match(probe)  # fills the cache
    started = time.perf_counter()
    profiles.match(probe)
    assert time.perf_counter() - started < 0.1
