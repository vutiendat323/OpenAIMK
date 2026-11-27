"""Staff script for Face-ID profiles (2026-11-25): count, list, forget one or all, expire."""

import importlib.util
from pathlib import Path

from trendcoffee.face_id import FaceProfiles
from trendcoffee.service import Service

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "face_id.py"


def _script():
    spec = importlib.util.spec_from_file_location("face_id_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _profiles(db):
    svc = Service(db)
    return FaceProfiles(svc.store, db.parent / "face-id.key", threshold=0.6, margin=0.05)


def test_script_counts_and_forgets_all(tmp_path, capsys):
    db = tmp_path / "kiosk.db"
    p = _profiles(db)
    p.enroll("Minh", [1.0, 0.0, 0.0], None)
    p.enroll("Lan", [0.0, 1.0, 0.0], None)
    script = _script()
    assert script.main(["--db", str(db), "count"]) == 0
    assert capsys.readouterr().out.strip() == "2"
    assert script.main(["--db", str(db), "forget-all"]) == 0
    assert p.count() == 0


def test_forget_one_by_id(tmp_path, capsys):
    db = tmp_path / "kiosk.db"
    p = _profiles(db)
    keep = p.enroll("Minh", [1.0, 0.0, 0.0], None)
    drop = p.enroll("Lan", [0.0, 1.0, 0.0], None)
    script = _script()
    assert script.main(["--db", str(db), "list"]) == 0
    listed = capsys.readouterr().out
    assert keep in listed and drop in listed and "Lan" in listed
    assert script.main(["--db", str(db), "forget", drop]) == 0
    assert [row["id"] for row in p.list()] == [keep]
    assert script.main(["--db", str(db), "forget", "nope"]) == 1


def test_script_expire(tmp_path, capsys):
    db = tmp_path / "kiosk.db"
    _profiles(db).enroll("Minh", [1.0, 0.0, 0.0], None)
    assert _script().main(["--db", str(db), "expire"]) == 0
    assert capsys.readouterr().out.strip() == "0"
