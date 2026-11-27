"""Face-ID profiles: a consenting guest's name, face templates and the orders they placed.

Design: docs/superpowers/specs/2026-11-25-face-id-design.md. Names and templates are encrypted
(AES-GCM, a 32-byte key kept beside the database with mode 0600); no image is ever stored. A face
matches a profile only above a "very confident" 1:N threshold and ahead of the next profile by a
margin, both measured in the bake-off (output/face-id-bakeoff-2026-11-25/). Orders are never
deleted: forgetting a guest removes the profile, its templates and its links to orders.
"""

import json
import math
import os
import secrets
import struct
import time
from pathlib import Path
from typing import NamedTuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .service import ServiceError

MAX_TEMPLATES = 5
# Set from the bake-off's results.md (1:N, zero wrong names); Face-ID stays off while None.
MATCH_THRESHOLD = 0.50  # user's choice 2026-11-25: 97.5 % of regulars named, 0 wrong names
MATCH_MARGIN = 0.03
NAME_MAX = 40
EXPIRY_DAYS = 365
_NONCE = 12


class Match(NamedTuple):
    profile_id: str
    name: str
    score: float


def valid_name(name) -> str:
    """The guest's name as they confirmed it, trimmed; 1-40 characters."""
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > NAME_MAX:
        raise ServiceError("invalid_face_id_name")
    return " ".join(name.split())


def _unit(vector):
    values = [float(x) for x in vector]
    norm = math.sqrt(sum(x * x for x in values))
    if not values or not math.isfinite(norm) or norm < 1e-12:
        raise ServiceError("invalid_face_embedding")
    return [x / norm for x in values]


def _load_key(path: Path) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = path.read_bytes()
        if len(key) != 32:
            raise RuntimeError("face_id_key_invalid") from None
        return key
    key = AESGCM.generate_key(bit_length=256)
    with os.fdopen(fd, "wb") as handle:
        handle.write(key)
    return key


class FaceProfiles:
    def __init__(self, store, key_path, *, threshold, margin, clock=time.time):
        self.store = store
        self.threshold, self.margin = float(threshold), float(margin)
        self.clock = clock
        self._aead = AESGCM(_load_key(Path(key_path)))
        # Decrypted templates, kept in memory between matches; any change clears it.
        self._cache = None

    def _seal(self, data: bytes) -> bytes:
        nonce = os.urandom(_NONCE)
        return nonce + self._aead.encrypt(nonce, data, None)

    def _open(self, blob: bytes) -> bytes:
        return self._aead.decrypt(blob[:_NONCE], blob[_NONCE:], None)

    def _templates(self, db):
        if self._cache is not None:
            return self._cache
        found = {}
        for row in db.execute("SELECT profile, blob FROM face_templates"):
            raw = self._open(row["blob"])
            found.setdefault(row["profile"], []).append(struct.unpack(f"<{len(raw) // 4}f", raw))
        self._cache = found
        return found

    def _best(self, db, vector):
        scores = sorted(
            (
                (max(math.sumprod(vector, t) for t in templates), pid)
                for pid, templates in self._templates(db).items()
            ),
            reverse=True,
        )
        return scores

    def match(self, embedding) -> Match | None:
        """The stored guest this face is, only when very confident and unambiguous."""
        vector = _unit(embedding)
        with self.store.connect() as db:
            scores = self._best(db, vector)
            if not scores:
                return None
            best, pid = scores[0]
            second = scores[1][0] if len(scores) > 1 else -1.0
            if best < self.threshold or best - second < self.margin:
                return None
            row = db.execute("SELECT name FROM face_profiles WHERE id=?", (pid,)).fetchone()
        return Match(pid, self._open(row["name"]).decode(), round(best, 4))

    def enroll(self, name, embedding, order_id) -> str:
        """Store a consenting guest; a face already stored adds a template to that profile."""
        name = valid_name(name)
        vector = _unit(embedding)
        known = self.match(vector)
        now = self.clock()
        sealed_name = self._seal(name.encode())
        template = self._seal(struct.pack(f"<{len(vector)}f", *vector))
        self._cache = None
        with self.store.connect(write=True) as db:
            if known is None:
                pid = secrets.token_hex(8)
                db.execute(
                    "INSERT INTO face_profiles(id, name, consented_at, last_seen) "
                    "VALUES (?, ?, ?, ?)",
                    (pid, sealed_name, now, now),
                )
            else:
                pid = known.profile_id
                db.execute(
                    "UPDATE face_profiles SET name=?, last_seen=? WHERE id=?",
                    (sealed_name, now, pid),
                )
            db.execute(
                "INSERT INTO face_templates(profile, created, blob) VALUES (?, ?, ?)",
                (pid, now, template),
            )
            db.execute(
                "DELETE FROM face_templates WHERE profile=? AND rowid NOT IN ("
                "SELECT rowid FROM face_templates WHERE profile=? "
                "ORDER BY created DESC, rowid DESC LIMIT ?)",
                (pid, pid, MAX_TEMPLATES),
            )
            if order_id:
                self._link(db, pid, order_id, now)
        return pid

    def _link(self, db, pid, order_id, now):
        db.execute(
            "INSERT OR IGNORE INTO face_orders(profile, order_id, created) VALUES (?, ?, ?)",
            (pid, str(order_id), now),
        )

    def link_order(self, profile_id, order_id) -> None:
        with self.store.connect(write=True) as db:
            self._link(db, profile_id, order_id, self.clock())

    def seen(self, profile_id) -> None:
        with self.store.connect(write=True) as db:
            db.execute(
                "UPDATE face_profiles SET last_seen=? WHERE id=?", (self.clock(), profile_id)
            )

    def usual_items(self, profile_id, limit=3) -> list[str]:
        """Item names this guest ordered in the most orders; ties go to the most recent."""
        counts, latest = {}, {}
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT orders.data FROM face_orders JOIN orders ON orders.id = face_orders.order_id "
                "WHERE face_orders.profile=?",
                (profile_id,),
            ).fetchall()
        for row in rows:
            order = json.loads(row["data"])
            created = str(order.get("created_at") or "")
            for name in {str(line.get("name") or "") for line in order.get("lines") or []}:
                if name:
                    counts[name] = counts.get(name, 0) + 1
                    latest[name] = max(latest.get(name, ""), created)
        ranked = sorted(counts, key=lambda n: (counts[n], latest[n]), reverse=True)
        return ranked[:limit]

    def forget(self, profile_id) -> bool:
        self._cache = None
        with self.store.connect(write=True) as db:
            return db.execute("DELETE FROM face_profiles WHERE id=?", (profile_id,)).rowcount > 0

    def forget_all(self) -> int:
        self._cache = None
        with self.store.connect(write=True) as db:
            return db.execute("DELETE FROM face_profiles").rowcount

    def expire(self, days=EXPIRY_DAYS) -> int:
        cutoff = self.clock() - days * 86400.0
        self._cache = None
        with self.store.connect(write=True) as db:
            return db.execute("DELETE FROM face_profiles WHERE last_seen < ?", (cutoff,)).rowcount

    def count(self) -> int:
        with self.store.connect() as db:
            return db.execute("SELECT COUNT(*) FROM face_profiles").fetchone()[0]

    def list(self) -> list[dict]:
        """For staff only (local script): id, name, last visit."""
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT id, name, last_seen FROM face_profiles ORDER BY last_seen DESC"
            ).fetchall()
        return [
            {"id": r["id"], "name": self._open(r["name"]).decode(), "last_seen": r["last_seen"]}
            for r in rows
        ]


def profiles_for(service):
    """The kiosk's FaceProfiles, or None while cross-visit Face-ID is off.

    Paused by the user on 2026-11-25 (greeting by name, consent card, Quên tôi): off unless
    TREND_FACE_ID=1. The in-session re-identification lives in Visual and does not need this."""
    if os.environ.get("TREND_FACE_ID", "0") != "1" or MATCH_THRESHOLD is None:
        return None
    path = Path(service.store.path)
    return FaceProfiles(
        service.store, path.parent / "face-id.key", threshold=MATCH_THRESHOLD, margin=MATCH_MARGIN
    )
