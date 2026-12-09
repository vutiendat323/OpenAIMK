#!/usr/bin/env python
"""Fill sales_history with the paid orders of a database copy that are no longer stored.

For the staff dashboard, run once after the new purge is live; running it again adds nothing.
The copy is only read.
"""

import argparse
import json
import sqlite3
from pathlib import Path

from trendcoffee.dashboard import sales_record
from trendcoffee.service import encode
from trendcoffee.store import Store

RUNTIME = Path(__file__).resolve().parent.parent / ".runtime"


def backfill(database: Path, backup: Path) -> int:
    """The number of rows added. An order that cannot be read stops it with nothing added."""
    for path in (database, backup):
        if not Path(path).is_file():  # Store() would otherwise create an empty database
            raise FileNotFoundError(path)
    source = sqlite3.connect(Path(backup).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = source.execute(
            "SELECT o.id, o.data, p.state FROM orders o LEFT JOIN print_jobs p ON p.order_id=o.id"
        ).fetchall()
    finally:
        source.close()
    added = 0
    with Store(database).connect(write=True) as db:
        present = {
            r[0] for r in db.execute("SELECT id FROM orders UNION SELECT id FROM sales_history")
        }
        for ident, data, print_state in rows:
            order = json.loads(data)
            if ident in present or order.get("payment_status") != "paid":
                continue
            record = sales_record(order, print_state)
            db.execute(
                "INSERT INTO sales_history VALUES (?,?,?)",
                (record["id"], record["created_at"], encode(record)),
            )
            added += 1
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, default=RUNTIME / "trendcoffee.db")
    parser.add_argument(
        "--backup",
        type=Path,
        default=RUNTIME / "backup-sales-history-2026-12-04" / "trendcoffee.db",
    )
    args = parser.parse_args()
    print(f"{backfill(args.database, args.backup)} paid orders added to sales_history")


if __name__ == "__main__":
    main()
