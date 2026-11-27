"""The menu knowledge refresh after a menu sync, and its check (scripts/menu_knowledge.py)."""

import fcntl
import json
import sys
from pathlib import Path

import pytest

from scripts import menu_knowledge as refresher

FIXTURE = Path(__file__).parent / "fixtures" / "menu-2026-11-19.json"
TODAY = "2026-11-20"


@pytest.fixture
def rows():
    return json.loads(FIXTURE.read_text())


def item(rows, name):
    return next(row for row in rows if row["name"].strip() == name)


def entry(row, **fields):
    return {"name": row["name"], "description": row["description"], **fields}


def save(path, items, **top):
    path.write_text(json.dumps({"schema_version": 1, "items": items, **top}, ensure_ascii=False))
    return path


def auto_items(path):
    return json.loads(path.read_text())["items"]


def drafter_returning(fields, calls=None):
    def draft(row):
        if calls is not None:
            calls.append(row["name"])
        return dict(fields)

    return draft


DRAFT = {"vi": "Món mới", "has": ["đường"], "marks": {"milk": True}, "aliases": ["món mới"]}


def test_rename_records_old_name_and_redrafts_into_auto(tmp_path, rows):
    peach = item(rows, "Trà Đào Nhãn")
    reviewed = save(
        tmp_path / "r.json", {peach["product_id"]: {"name": "Trà vải đào", "description": ""}}
    )
    before = reviewed.read_bytes()
    auto = tmp_path / "a.json"
    calls = []
    result = refresher.refresh(reviewed, auto, [peach], drafter_returning(DRAFT, calls), TODAY)
    assert calls == ["Trà Đào Nhãn"]
    assert reviewed.read_bytes() == before
    stored = auto_items(auto)[peach["product_id"]]
    assert stored["old_names"] == ["Trà vải đào"]
    assert (stored["name"], stored["source"], stored["drafted_on"]) == (
        peach["name"],
        "auto",
        TODAY,
    )
    assert result["renamed"] == [peach["product_id"]]


def test_new_item_drafted_with_source_auto(tmp_path, rows):
    matcha = item(rows, "Matcha Đá Xay")
    auto = tmp_path / "a.json"
    result = refresher.refresh(tmp_path / "r.json", auto, [matcha], drafter_returning(DRAFT), TODAY)
    stored = auto_items(auto)[matcha["product_id"]]
    assert stored["vi"] == "Món mới" and stored["source"] == "auto"
    assert result["drafted"] == [matcha["name"]]


def test_unchanged_item_not_redrafted(tmp_path, rows):
    matcha = item(rows, "Matcha Đá Xay")
    reviewed = save(tmp_path / "r.json", {matcha["product_id"]: entry(matcha, vi="x")})
    calls = []
    refresher.refresh(
        reviewed, tmp_path / "a.json", rows[:0] + [matcha], drafter_returning(DRAFT, calls), TODAY
    )
    assert calls == []
    assert not (tmp_path / "a.json").exists()


def test_removed_item_entry_kept(tmp_path, rows):
    matcha, black = item(rows, "Matcha Đá Xay"), item(rows, "Cà Phê Đen")
    auto = save(tmp_path / "a.json", {black["product_id"]: entry(black, vi="cũ", source="auto")})
    refresher.refresh(tmp_path / "r.json", auto, [matcha], drafter_returning(DRAFT), TODAY)
    assert black["product_id"] in auto_items(auto)


def test_draft_cannot_store_alcohol_or_false_marks(tmp_path, rows):
    trend = item(rows, "Coffee Trend")
    auto = tmp_path / "a.json"
    draft = {**DRAFT, "marks": {"alcohol": "x", "milk": False, "coffee": True, "sweet": "ngọt"}}
    refresher.refresh(tmp_path / "r.json", auto, [trend], drafter_returning(draft), TODAY)
    assert auto_items(auto)[trend["product_id"]]["marks"] == {"coffee": True, "sweet": "ngọt"}


def test_failed_draft_leaves_auto_file_unchanged(tmp_path, rows):
    matcha, black = item(rows, "Matcha Đá Xay"), item(rows, "Cà Phê Đen")
    auto = save(tmp_path / "a.json", {black["product_id"]: entry(black, vi="cũ")})
    before = auto.read_bytes()

    def broken(row):
        raise RuntimeError("codex down")

    result = refresher.refresh(tmp_path / "r.json", auto, [matcha], broken, TODAY)
    assert auto.read_bytes() == before
    assert result["failed"] == [matcha["name"]]


def test_write_is_atomic(tmp_path, rows, monkeypatch):
    matcha, black = item(rows, "Matcha Đá Xay"), item(rows, "Cà Phê Đen")
    auto = save(tmp_path / "a.json", {black["product_id"]: entry(black, vi="cũ")})
    before = auto.read_bytes()

    def crash(source, target):
        raise OSError("disk full")

    monkeypatch.setattr(refresher.os, "replace", crash)
    with pytest.raises(OSError):
        refresher.refresh(tmp_path / "r.json", auto, [matcha], drafter_returning(DRAFT), TODAY)
    assert auto.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


def test_second_refresh_exits_while_lock_held(tmp_path, monkeypatch, capsys):
    lock = tmp_path / "menu-knowledge.lock"
    monkeypatch.setattr(refresher, "LOCK_PATH", lock)
    monkeypatch.setattr(refresher, "run_refresh", lambda args: pytest.fail("refresh ran"))
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        monkeypatch.setattr(sys, "argv", ["menu_knowledge.py", "refresh"])
        assert refresher.main() == 0
    assert "refresh already running" in capsys.readouterr().out


def test_draft_prompt_has_only_merchant_fields(rows):
    trend = {**item(rows, "Coffee Trend"), "secret_guest_note": "Anh Minh bàn 4"}
    prompt = refresher.draft_prompt(trend)
    assert trend["name"] in prompt and trend["description"] in prompt
    assert trend["category"] in prompt
    for value in ("Anh Minh", trend["id"], trend["product_id"], str(trend["price_vnd"])):
        assert value not in prompt


def test_check_lists_missing_ignored_and_auto(tmp_path, rows):
    matcha, black = item(rows, "Matcha Đá Xay"), item(rows, "Cà Phê Đen")
    reviewed = save(
        tmp_path / "r.json",
        {matcha["product_id"]: entry(matcha, vi="x"), "gone": {"name": "Cũ", "description": ""}},
        reviewed_on="2026-11-19",
    )
    auto = save(
        tmp_path / "a.json",
        {black["product_id"]: entry(black, vi="y", source="auto", drafted_on=TODAY)},
    )
    report = refresher.check(reviewed, auto, [matcha, black, item(rows, "Ép Cam")])
    assert report["missing"] == [item(rows, "Ép Cam")["name"]]
    assert report["ignored"] == ["gone"]
    assert report["auto"] == [black["product_id"]]


def test_kiosk_start_refreshes_knowledge_in_the_background(monkeypatch, tmp_path):
    from scripts import kiosk

    started = []

    class Child:
        pid = 4242

    monkeypatch.setattr(kiosk, "RUNTIME", tmp_path)
    monkeypatch.setattr(kiosk, "record", lambda name: None)
    monkeypatch.setattr(kiosk, "listening", lambda port: False)
    monkeypatch.setattr(kiosk, "identity", lambda pid: "1")
    monkeypatch.setattr(kiosk, "boot_id", lambda: "boot")
    monkeypatch.setattr(kiosk.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(kiosk, "service_environment", lambda environ, path: {})
    monkeypatch.setattr(
        kiosk.subprocess, "Popen", lambda command, **kw: started.append((command, kw)) or Child()
    )
    monkeypatch.setattr(kiosk.os, "chdir", lambda path: None)
    monkeypatch.setattr(sys, "argv", ["kiosk.py", "start", "--service", "api"])
    kiosk.main()
    refresh = [(c, kw) for c, kw in started if "menu_knowledge.py" in " ".join(map(str, c))]
    assert len(refresh) == 1
    command, kw = refresh[0]
    assert command[-2:] == ["refresh", "--sync"]
    assert kw.get("start_new_session") is True

    started.clear()
    monkeypatch.setattr(sys, "argv", ["kiosk.py", "start", "--service", "visual"])
    kiosk.main()
    assert not [c for c, _ in started if "menu_knowledge.py" in " ".join(map(str, c))]


def test_refresh_does_not_redraft_when_auto_draft_applies(tmp_path, rows):
    americano = item(rows, "Americano")
    reviewed = save(
        tmp_path / "r.json",
        {americano["product_id"]: {**entry(americano, vi="cũ"), "description": "Old text"}},
    )
    auto = tmp_path / "a.json"
    calls = []
    for _ in range(3):
        refresher.refresh(reviewed, auto, [americano], drafter_returning(DRAFT, calls), TODAY)
    assert calls == ["Americano"]


def test_the_drafter_runs_in_its_own_codex_home(tmp_path, monkeypatch, rows):
    """The kiosk home may hold the guest-service rules as AGENTS.md (2026-11-23); a draft must
    not get them, so the drafter has a Codex home of its own."""
    monkeypatch.setattr(refresher, "ROOT", tmp_path)
    monkeypatch.setattr(refresher, "DRAFTER_HOME", tmp_path / ".runtime" / "codex-home-drafter")
    seen = {}

    def run(command, *, env, **kwargs):
        seen["home"] = env["CODEX_HOME"]
        out = Path(command[command.index("-o") + 1])
        out.write_text(json.dumps(DRAFT), encoding="utf-8")

    monkeypatch.setattr(refresher.subprocess, "run", run)
    assert refresher.codex_drafter(rows[0]) == DRAFT
    assert seen["home"] == str(tmp_path / ".runtime" / "codex-home-drafter")
    assert not (tmp_path / ".runtime" / "codex-home").exists()
