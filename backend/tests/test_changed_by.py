"""Who added or removed a resource: reading CloudTrail events, and keeping what was found in the history."""

import json
from datetime import UTC, date, datetime, timedelta

from botocore.exceptions import ClientError

from infraglance import aws, changed_by, config
from infraglance.models import Actor, Change, Resource, Snapshot
from infraglance.store import Store

ACCOUNT_ID = "123456789012"
NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
CFG = config.Config(accounts=[config.Account(name="dev", regions=["us-east-1"])])


def event(name, when, identity, username="someone"):
    return {
        "EventName": name,
        "EventTime": when,
        "Username": username,
        "CloudTrailEvent": json.dumps({"userIdentity": identity}),
    }


SSO = {
    "type": "AssumedRole",
    "sessionContext": {"sessionIssuer": {"userName": "AWSReservedSSO_Developer_0123abcd"}},
}
PIPELINE = {"type": "AssumedRole", "sessionContext": {"sessionIssuer": {"userName": "deploy-role"}}}
AUTOSCALING = {
    "type": "AssumedRole",
    "invokedBy": "autoscaling.amazonaws.com",
    "sessionContext": {"sessionIssuer": {"userName": "AWSServiceRoleForAutoScaling"}},
}


class FakeTrail:
    """A CloudTrail client that knows a few events, filed under resource names as CloudTrail files them."""

    def __init__(self, by_name=None, error=None):
        self.by_name, self.error, self.asked = by_name or {}, error, []

    def get_paginator(self, _):
        return self

    def paginate(self, LookupAttributes, StartTime):  # noqa: N803 - the AWS parameter names
        if self.error:
            raise self.error
        name = LookupAttributes[0]["AttributeValue"]
        self.asked.append(name)
        return [{"Events": [e for e in self.by_name.get(name, []) if e["EventTime"] >= StartTime]}]


class FakeSession:
    def __init__(self, trail):
        self.trail = trail

    def client(self, *_, **__):
        return self.trail


def change(type_, id_, name):
    return Change(id=id_, type=type_, name=name)


INSTANCE = change("ec2", f"arn:aws:ec2:us-east-1:{ACCOUNT_ID}:instance/i-0abc", "web-1")
QUEUE = change("sqs", f"arn:aws:sqs:us-east-1:{ACCOUNT_ID}:jobs", "jobs")
SERVICE = change("ecs", f"arn:aws:ecs:us-east-1:{ACCOUNT_ID}:service/core/api", "api")
DATABASE = change("rds", f"arn:aws:rds:us-east-1:{ACCOUNT_ID}:db:shop-db", "shop-db")


def test_each_type_is_looked_up_under_the_names_cloudtrail_uses():
    assert changed_by.names(INSTANCE) == ["i-0abc"]
    assert changed_by.names(QUEUE) == [f"https://sqs.us-east-1.amazonaws.com/{ACCOUNT_ID}/jobs"]
    assert changed_by.names(DATABASE) == ["shop-db"]
    assert changed_by.names(SERVICE) == [SERVICE.id, "api"]  # the ARN on deletes, the name on creates
    assert changed_by.region(QUEUE) == "us-east-1"
    assert changed_by.region(change("sqs", "not-an-arn", "q")) is None


def test_who_is_read_from_the_event():
    person = changed_by.actor(event("RunInstances", NOON, SSO, username="alex@example.com"))
    assert (person.kind, person.name, person.via) == ("person", "alex@example.com", "Developer")
    assert changed_by.actor(event("CreateQueue", NOON, PIPELINE, username="a1b2c3")).model_dump(
        include={"kind", "name"}
    ) == {"kind": "role", "name": "deploy-role"}
    scaled = changed_by.actor(event("RunInstances", NOON, AUTOSCALING, username="AutoScaling"))
    assert (scaled.kind, scaled.name) == ("service", "autoscaling.amazonaws.com")
    user = changed_by.actor(event("DeleteQueue", NOON, {"type": "IAMUser", "userName": "ci-bot"}))
    assert (user.kind, user.name) == ("user", "ci-bot")
    assert changed_by.actor(event("DeleteQueue", NOON, {"type": "Root"})).kind == "root"


def test_find_takes_the_newest_creating_event_and_ignores_the_rest():
    trail = FakeTrail(
        {
            "i-0abc": [
                event("RunInstances", NOON - timedelta(hours=5), PIPELINE),
                event("RunInstances", NOON - timedelta(hours=1), SSO, username="alex@example.com"),
                event("StopInstances", NOON, SSO, username="sam@example.com"),
            ]
        }
    )
    who = changed_by.find(trail, INSTANCE, added=True, since=NOON - timedelta(days=1))
    assert (who.name, who.event) == ("alex@example.com", "RunInstances")
    assert changed_by.find(trail, INSTANCE, added=False, since=NOON - timedelta(days=1)) is None


def test_find_tries_each_name_and_stops_at_the_first_that_answers():
    trail = FakeTrail({"api": [event("CreateService", NOON, PIPELINE)]})
    assert changed_by.find(trail, SERVICE, added=True, since=NOON - timedelta(days=1)).name == "deploy-role"
    assert trail.asked == [SERVICE.id, "api"]
    trail = FakeTrail({SERVICE.id: [event("DeleteService", NOON, PIPELINE)]})
    assert changed_by.find(trail, SERVICE, added=False, since=NOON - timedelta(days=1)) is not None
    assert trail.asked == [SERVICE.id]


def test_find_ignores_events_from_before_the_window():
    trail = FakeTrail({"shop-db": [event("CreateDBInstance", NOON - timedelta(days=9), PIPELINE)]})
    assert changed_by.find(trail, DATABASE, added=True, since=NOON - timedelta(days=1)) is None


def test_lookup_marks_an_empty_answer_final_only_once_the_day_is_over(monkeypatch):
    trail = FakeTrail({"jobs": []})
    monkeypatch.setattr(aws, "session_for", lambda _: FakeSession(trail))
    today = NOON.date()
    pending = [
        (today, "dev", True, QUEUE, today - timedelta(days=1)),
        (today - timedelta(days=1), "dev", True, INSTANCE, today - timedelta(days=2)),
    ]
    found = changed_by.lookup(CFG, pending, today)
    assert [(f[3], f[4], f[5]) for f in found] == [(QUEUE.id, None, False), (INSTANCE.id, None, True)]


def test_lookup_skips_an_account_cloudtrail_refuses(monkeypatch):
    denied = ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no"}}, "LookupEvents")
    trail = FakeTrail(error=denied)
    monkeypatch.setattr(aws, "session_for", lambda _: FakeSession(trail))
    today = NOON.date()
    pending = [(today, "dev", True, QUEUE, today), (today, "dev", True, INSTANCE, today)]
    assert changed_by.lookup(CFG, pending, today) == []  # not recorded, so asked again once allowed


def test_lookup_gives_up_on_what_it_cannot_place(monkeypatch):
    monkeypatch.setattr(aws, "session_for", lambda _: FakeSession(FakeTrail()))
    today = NOON.date()
    elsewhere = [(today, "unknown-account", True, QUEUE, today), (today, "dev", True, change("sqs", "q", "q"), today)]
    assert [(f[4], f[5]) for f in changed_by.lookup(CFG, elsewhere, today)] == [(None, True), (None, True)]


# ---- in the store


def resource(name):
    return Resource(
        id=f"arn:aws:sqs:us-east-1:{ACCOUNT_ID}:{name}",
        type="sqs",
        name=name,
        account="dev",
        region="us-east-1",
        group="shop",
        health="ok",
        status="",
    )


def snap(when, *names):
    return Snapshot(collected_at=when, group_by_tag="Service", resources=[resource(n) for n in names], connections=[])


def who(name):
    return Actor(kind="person", name=name, at=NOON, event="CreateQueue")


def test_pending_lists_unknown_changes_from_today_and_yesterday(tmp_path):
    store = Store(tmp_path)
    store.save(snap(NOON - timedelta(days=3), "a"))
    store.save(snap(NOON - timedelta(days=2), "a", "old"))  # too old to look up
    store.save(snap(NOON - timedelta(days=1), "a", "old", "b"))
    store.save(snap(NOON, "a", "c"))
    pending = store.pending(NOON.date())
    assert [(p[0], p[2], p[3].name, p[4]) for p in pending] == [
        (date(2026, 3, 10), True, "c", date(2026, 3, 9)),
        (date(2026, 3, 10), False, "b", date(2026, 3, 9)),
        (date(2026, 3, 10), False, "old", date(2026, 3, 9)),
        (date(2026, 3, 9), True, "b", date(2026, 3, 8)),
    ]


def test_found_authors_are_kept_when_the_day_is_rewritten(tmp_path):
    store = Store(tmp_path)
    store.save(snap(NOON - timedelta(days=1), "a"))
    store.save(snap(NOON, "a", "b", "c"))
    ids = {p[3].name: p[3].id for p in store.pending(NOON.date())}
    store.attribute(
        [
            (NOON.date(), "dev", True, ids["b"], who("alex@example.com"), True),
            (NOON.date(), "dev", True, ids["c"], None, False),  # not final: asked again
        ]
    )
    store.save(snap(NOON + timedelta(hours=1), "a", "b", "c"))  # the next run rewrites today's row
    added = {c.name: c for c in store.history()[-1].added}
    assert added["b"].by.name == "alex@example.com"
    assert (added["c"].by, added["c"].looked_up) == (None, False)
    assert [p[3].name for p in store.pending(NOON.date())] == ["c"]

    store.attribute([(NOON.date(), "dev", True, ids["c"], None, True)])
    assert store.history()[-1].added[1].looked_up is True
    assert store.pending(NOON.date()) == []
