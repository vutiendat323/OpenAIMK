"""Staff tool for Face-ID profiles (local only): count, list, forget one or all, expire.

.venv/bin/python scripts/face_id.py count
.venv/bin/python scripts/face_id.py list            # id, name, last visit
.venv/bin/python scripts/face_id.py forget <id>
.venv/bin/python scripts/face_id.py forget-all
.venv/bin/python scripts/face_id.py expire          # profiles unseen for 365 days
"""

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trendcoffee.face_id import FaceProfiles  # noqa: E402
from trendcoffee.store import Store  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="Face-ID profiles on this kiosk")
    parser.add_argument("--db", default=os.environ.get("TREND_DB", ".runtime/trendcoffee.db"))
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("count", "list", "forget-all", "expire"):
        sub.add_parser(name)
    sub.add_parser("forget").add_argument("profile_id")
    args = parser.parse_args(argv)
    db = Path(args.db)
    store = Store(db)
    # Staff commands never match faces, so the thresholds do not matter here.
    profiles = FaceProfiles(store, db.parent / "face-id.key", threshold=1.0, margin=0.0)
    if args.command == "count":
        print(profiles.count())
    elif args.command == "list":
        for row in profiles.list():
            seen = time.strftime("%Y-%m-%d %H:%M", time.localtime(row["last_seen"]))
            print(f"{row['id']}  {seen}  {row['name']}")
    elif args.command == "forget":
        if not profiles.forget(args.profile_id):
            print("not found", file=sys.stderr)
            return 1
        print("forgotten")
    elif args.command == "forget-all":
        print(profiles.forget_all())
    elif args.command == "expire":
        print(profiles.expire())
    return 0


if __name__ == "__main__":
    sys.exit(main())
