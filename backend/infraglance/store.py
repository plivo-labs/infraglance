"""A SQLite file with two things in it: the latest snapshot, so a restart serves data before the first
collection ends, and one row per account per day of history."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from infraglance import history
from infraglance.models import Change, Day, Snapshot


class Store:
    def __init__(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "infraglance.db"
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY CHECK (id = 1), body TEXT NOT NULL)"
            )
            # `known` is what the account held that day, to tell the next day what is new. Only the newest
            # day needs it, so it is emptied on older rows.
            db.execute(
                "CREATE TABLE IF NOT EXISTS history (day TEXT NOT NULL, account TEXT NOT NULL, "
                "body TEXT NOT NULL, known TEXT, PRIMARY KEY (day, account))"
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def save(self, snapshot: Snapshot) -> None:
        """Replaces the snapshot and brings today's history rows up to date with it."""
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO snapshot (id, body) VALUES (1, ?)", (snapshot.model_dump_json(),))
            if not snapshot.demo:  # demo history is made up on request, not recorded
                self._record(db, snapshot)

    def _record(self, db: sqlite3.Connection, snapshot: Snapshot) -> None:
        today = snapshot.collected_at.date()
        by_account = defaultdict(list)
        for resource in snapshot.resources:
            by_account[resource.account].append(resource)
        for account, resources in by_account.items():
            # A run that missed some resources would read as a drop, and as a rise on the next good run.
            if account in snapshot.incomplete:
                continue
            last = db.execute(
                "SELECT day, known FROM history WHERE account = ? AND day < ? AND known IS NOT NULL "
                "ORDER BY day DESC LIMIT 1",
                (account, today.isoformat()),
            ).fetchone()
            before = {c["id"]: Change(**c) for c in json.loads(last[1])} if last else None
            day = history.summarise(today, account, resources, before)
            db.execute(
                "INSERT OR REPLACE INTO history (day, account, body, known) VALUES (?, ?, ?, ?)",
                (
                    today.isoformat(),
                    account,
                    day.model_dump_json(),
                    json.dumps([c.model_dump() for c in history.known(resources).values()]),
                ),
            )
            if last:
                db.execute("UPDATE history SET known = NULL WHERE account = ? AND day < ?", (account, last[0]))
        oldest = today - timedelta(days=history.KEEP_DAYS - 1)
        db.execute("DELETE FROM history WHERE day < ?", (oldest.isoformat(),))

    def latest(self) -> Snapshot | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT body FROM snapshot WHERE id = 1").fetchone()
        return Snapshot.model_validate_json(row[0]) if row else None

    def history(self) -> list[Day]:
        """Every recorded day, oldest first."""
        with closing(self._connect()) as db:
            rows = db.execute("SELECT body FROM history ORDER BY day, account").fetchall()
        return [Day.model_validate_json(body) for (body,) in rows]
