"""Keeps the latest snapshot in a SQLite file, so a restart serves data before the first collection ends."""

import sqlite3
from contextlib import closing
from pathlib import Path

from infraglance.models import Snapshot


class Store:
    def __init__(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "infraglance.db"
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY CHECK (id = 1), body TEXT NOT NULL)"
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def save(self, snapshot: Snapshot) -> None:
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO snapshot (id, body) VALUES (1, ?)", (snapshot.model_dump_json(),))

    def latest(self) -> Snapshot | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT body FROM snapshot WHERE id = 1").fetchone()
        return Snapshot.model_validate_json(row[0]) if row else None
