"""The daily history: what is counted, what is kept between days, and what the API hands out."""

import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient

from infraglance import config, demo, history
from infraglance.main import create_app
from infraglance.models import Resource, Snapshot
from infraglance.store import Store

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)


def resource(name, type_="sqs", account="dev", group="shop", health="ok"):
    return Resource(
        id=f"{account}/{name}",
        type=type_,
        name=name,
        account=account,
        region="us-east-1",
        group=group,
        health=health,
        status="",
    )


def snap(when, *resources, **kv):
    return Snapshot(collected_at=when, group_by_tag="Service", resources=list(resources), connections=[], **kv)


def names(changes):
    return [c.name for c in changes]


def test_a_day_counts_types_health_and_the_untagged():
    day = history.summarise(
        date(2026, 3, 10),
        "dev",
        [resource("a"), resource("b", group=None, health="warn"), resource("c", type_="rds", health="bad")],
        None,
    )
    assert (day.resources, day.untagged) == (3, 1)
    assert day.by_type == {"rds": 1, "sqs": 2}
    assert day.by_health == {"bad": 1, "ok": 1, "warn": 1}
    assert (day.added, day.removed) == ([], []), "the first day has nothing to be compared with"


def test_a_day_names_what_appeared_and_what_went_away():
    before = history.known([resource("old"), resource("stays")])
    day = history.summarise(date(2026, 3, 10), "dev", [resource("stays"), resource("new")], before)
    assert (names(day.added), names(day.removed)) == (["new"], ["old"])


def test_store_keeps_one_row_per_account_per_day(tmp_path):
    store = Store(tmp_path)
    assert store.history() == []
    store.save(snap(NOON, resource("a"), resource("b", account="prod")))
    store.save(snap(NOON + timedelta(hours=1), resource("a"), resource("a2"), resource("b", account="prod")))
    days = store.history()
    assert [(d.day, d.account, d.resources) for d in days] == [
        (date(2026, 3, 10), "dev", 2),  # the later run of the same day replaced the earlier one
        (date(2026, 3, 10), "prod", 1),
    ]
    assert days[0].added == [], "a resource that appears on the first day is not news"


def test_store_compares_each_day_with_the_one_before(tmp_path):
    store = Store(tmp_path)
    store.save(snap(NOON, resource("a"), resource("b")))
    store.save(snap(NOON + timedelta(days=1), resource("a"), resource("c"), resource("d", group=None)))
    # Later the same day, c is gone again: the day is still compared with yesterday, not with this morning.
    store.save(snap(NOON + timedelta(days=1, hours=3), resource("a"), resource("d", group=None)))
    first, second = store.history()
    assert (first.resources, second.resources, second.untagged) == (2, 2, 1)
    assert (names(second.added), names(second.removed)) == (["d"], ["b"])


def test_store_compares_with_the_last_recorded_day_across_a_gap(tmp_path):
    store = Store(tmp_path)
    store.save(snap(NOON, resource("a")))
    store.save(snap(NOON + timedelta(days=5), resource("a"), resource("b")))
    assert names(store.history()[-1].added) == ["b"]


def test_store_keeps_the_resource_list_for_the_newest_days_only(tmp_path):
    store = Store(tmp_path)
    for n in range(4):
        store.save(snap(NOON + timedelta(days=n), resource("a")))
    with closing(sqlite3.connect(store.path)) as db:
        kept = db.execute("SELECT day FROM history WHERE known IS NOT NULL ORDER BY day").fetchall()
    assert kept == [("2026-03-12",), ("2026-03-13",)]


def test_store_drops_days_older_than_it_keeps(tmp_path):
    store = Store(tmp_path)
    store.save(snap(NOON, resource("a")))
    store.save(snap(NOON + timedelta(days=history.KEEP_DAYS - 1), resource("a")))
    assert len(store.history()) == 2
    store.save(snap(NOON + timedelta(days=history.KEEP_DAYS), resource("a")))
    assert [d.day for d in store.history()] == [date(2026, 6, 7), date(2026, 6, 8)]


def test_a_run_that_missed_resources_is_not_recorded(tmp_path):
    store = Store(tmp_path)
    store.save(snap(NOON, resource("a"), resource("b"), resource("p", account="prod")))
    tomorrow = NOON + timedelta(days=1)
    store.save(snap(tomorrow, resource("a"), resource("p", account="prod"), incomplete=["dev"]))
    assert [(d.day.day, d.account) for d in store.history()] == [(10, "dev"), (10, "prod"), (11, "prod")]
    # The next good run is compared with the last good day, so the gap does not show up as a change.
    store.save(snap(tomorrow + timedelta(hours=1), resource("a"), resource("b"), resource("p", account="prod")))
    dev = [d for d in store.history() if d.account == "dev"]
    assert [(d.resources, d.added, d.removed) for d in dev] == [(2, [], []), (2, [], [])]


def test_demo_snapshots_are_not_recorded(tmp_path):
    store = Store(tmp_path)
    store.save(demo.snapshot(NOON, "service"))
    assert store.history() == []


def test_demo_history_ends_at_what_the_demo_shows_today():
    days = demo.history(NOON, "service")
    today = demo.snapshot(NOON, "service").resources
    assert len(days) == history.KEEP_DAYS
    assert [d.day for d in days] == sorted(d.day for d in days)
    assert (days[-1].day, days[-1].resources) == (NOON.date(), len(today))
    assert days[-1].untagged == sum(r.group is None for r in today)
    # Each day follows from the one before it.
    for before, day in zip(days, days[1:], strict=False):
        assert day.resources == before.resources + len(day.added) - len(day.removed)
    assert any(d.added for d in days) and any(d.removed for d in days)
    assert days[0].untagged > days[-1].untagged, "the demo shows tagging getting better"


def test_history_api_serves_what_the_store_holds(tmp_path):
    cfg = config.Config(accounts=[config.Account(name="dev", regions=["us-east-1"])], data_dir=tmp_path)
    Store(tmp_path).save(snap(NOON, resource("a"), resource("b", group=None)))
    client = TestClient(create_app(cfg))  # not entered, so no collection runs
    body = client.get("/api/history").json()
    assert [(d["day"], d["account"], d["resources"], d["untagged"]) for d in body] == [("2026-03-10", "dev", 2, 1)]


def test_history_api_in_demo_mode(tmp_path):
    client = TestClient(create_app(config.Config(demo=True, data_dir=tmp_path)))
    body = client.get("/api/history").json()
    assert len(body) == history.KEEP_DAYS and body[-1]["resources"] == len(demo._RESOURCES)
