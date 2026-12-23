"""A SQLite file with two things in it: the latest snapshot, so a restart serves data before the first
collection ends, and one row per account per day of history."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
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
            # Today's row is rewritten on every run; who made a change, once found, is kept.
            earlier = db.execute(
                "SELECT body FROM history WHERE day = ? AND account = ?", (today.isoformat(), account)
            ).fetchone()
            if earlier:
                day = _keep_who(day, Day.model_validate_json(earlier[0]))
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

    def pending(self, today: date) -> list[tuple[date, str, bool, Change, date]]:
        """Changes from today and yesterday whose author is not known yet, newest first, as
        (day, account, added, change, the day recorded before it). Older ones are left as they are."""
        with closing(self._connect()) as db:
            rows = db.execute("SELECT day, account, body FROM history ORDER BY account, day").fetchall()
        out, previous = [], {}
        for day_text, account, body in rows:
            day = date.fromisoformat(day_text)
            since, previous[account] = previous.get(account, day), day
            if day < today - timedelta(days=1):
                continue
            row = Day.model_validate_json(body)
            for added, changes in ((True, row.added), (False, row.removed)):
                out += [(day, account, added, c, since) for c in changes if c.by is None and not c.looked_up]
        return sorted(out, key=lambda p: p[0], reverse=True)

    def attribute(self, found: list[tuple]) -> None:
        """Records who made each change: (day, account, added, change id, actor or None, final). An unknown
        author is only recorded when `final`, so it is asked again on the next run otherwise."""
        by_row = defaultdict(list)
        for day, account, added, id_, who, final in found:
            if who is not None or final:
                by_row[day, account].append((added, id_, who))
        with closing(self._connect()) as db, db:
            for (day, account), answers in by_row.items():
                row = db.execute(
                    "SELECT body FROM history WHERE day = ? AND account = ?", (day.isoformat(), account)
                ).fetchone()
                if not row:
                    continue
                parsed = Day.model_validate_json(row[0])
                for added, id_, who in answers:
                    for c in parsed.added if added else parsed.removed:
                        if c.id == id_:
                            c.by, c.looked_up = who, who is None
                db.execute(
                    "UPDATE history SET body = ? WHERE day = ? AND account = ?",
                    (parsed.model_dump_json(), day.isoformat(), account),
                )

    def latest(self) -> Snapshot | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT body FROM snapshot WHERE id = 1").fetchone()
        return Snapshot.model_validate_json(row[0]) if row else None

    def history(self) -> list[Day]:
        """Every recorded day, oldest first."""
        with closing(self._connect()) as db:
            rows = db.execute("SELECT body FROM history ORDER BY day, account").fetchall()
        return [Day.model_validate_json(body) for (body,) in rows]


def _keep_who(day: Day, earlier: Day) -> Day:
    """`day` with the authors already found for the same changes in `earlier`, the same day's previous row."""
    known = {(True, c.id): c for c in earlier.added} | {(False, c.id): c for c in earlier.removed}
    for added, changes in ((True, day.added), (False, day.removed)):
        for c in changes:
            if old := known.get((added, c.id)):
                c.by, c.looked_up = old.by, old.looked_up
    return day
