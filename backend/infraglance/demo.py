"""Sample data for demo mode: a small made-up shop, so the UI can be tried without an AWS account."""

from collections import defaultdict
from datetime import datetime, timedelta

from infraglance import history as daily
from infraglance import metrics
from infraglance.models import (
    Access,
    Actor,
    Connection,
    Cost,
    CostLine,
    Day,
    DayCost,
    Exposure,
    Login,
    Metric,
    Resource,
    Snapshot,
)

ACCOUNT, REGION = "demo", "us-east-1"

# id, type, name, group, health, status, what it costs in a full month, issue
# fmt: off
_RESOURCES = [
    ("alb-public", "alb", "public-alb", "shared", "ok", "3 of 3 target groups healthy", 86, None),
    ("alb-internal", "alb", "internal-alb", "shared", "ok", "3 of 3 target groups healthy", 74, None),
    ("storefront", "ecs", "storefront", "storefront", "ok", "2 of 2 tasks running", 412, None),
    ("search", "ecs", "search", "search", "warn", "1 of 2 tasks running", 298, "Was unable to place a task because no container instance met all of its requirements"),
    ("checkout", "ecs", "checkout", "checkout", "ok", "2 of 2 tasks running", 186, None),
    ("notifications", "ecs", "notifications", "notifications", "ok", "2 of 2 tasks running", 164, None),
    ("scheduler", "ecs", "scheduler", "scheduler", "ok", "1 of 1 tasks running", 72, None),
    ("media", "ecs", "media", "media", "bad", "1 of 1 tasks running", 58, "No healthy targets behind the load balancer"),
    ("order-worker", "ecs", "order-worker", "orders", "ok", "2 of 2 tasks running", 121, None),
    ("node-1", "ec2", "ecs-node-1", "shared", "ok", "Running · m6i.xlarge", 210, None),
    ("node-2", "ec2", "ecs-node-2", "shared", "ok", "Running · m6i.xlarge", 210, None),
    ("jumpbox", "ec2", "jumpbox", None, "ok", "Running · t3.small", 18, None),
    ("load-test", "ec2", "tmp-load-test", None, "off", "Stopped 41 days ago", 22, None),
    ("shop-db", "rds", "shop-db", "storefront", "warn", "Available · postgres 16.3 · db.r6g.large", 540, "1 alarm firing: shop-db-cpu-high"),
    ("search-db", "rds", "search-db", "search", "ok", "Available · postgres 16.3 · db.r6g.large", 322, None),
    ("checkout-db", "rds", "checkout-db", "checkout", "ok", "Available · postgres 16.3 · db.t4g.medium", 240, None),
    ("orders-queue", "sqs", "orders-queue", "orders", "ok", "12 messages waiting", 4, None),
    ("orders-dlq", "sqs", "orders-dlq", "orders", "warn", "37 messages waiting", 1, "37 messages failed and landed in this dead-letter queue"),
    ("scheduler-queue", "sqs", "scheduler-queue", "scheduler", "ok", "Empty", 2, None),
    ("notification-events", "sqs", "notification-events", "notifications", "ok", "3 messages waiting", 3, None),
    ("media-jobs", "sqs", "media-jobs", "media", "ok", "Empty", 2, None),
    ("old-test-queue", "sqs", "old-test-queue", None, "ok", "Empty · no activity for 60 days", 1, None),
]

# fmt: on

# source, target, label, inferred
_CONNECTIONS = [
    ("alb-public", "storefront", "routes traffic to", False),
    ("alb-public", "checkout", "routes traffic to", False),
    ("alb-public", "notifications", "routes traffic to", False),
    ("alb-internal", "search", "routes traffic to", False),
    ("alb-internal", "scheduler", "routes traffic to", False),
    ("alb-internal", "media", "routes traffic to", False),
    ("storefront", "shop-db", "allowed to connect on port 5432", True),
    ("storefront", "orders-queue", "sends messages to", True),
    ("search", "search-db", "allowed to connect on port 5432", True),
    ("checkout", "checkout-db", "allowed to connect on port 5432", True),
    ("notifications", "shop-db", "allowed to connect on port 5432", True),
    ("notifications", "notification-events", "sends messages to", True),
    ("scheduler", "scheduler-queue", "sends messages to", True),
    ("media", "media-jobs", "sends messages to", True),
    ("order-worker", "orders-queue", "reads messages from", True),
    ("order-worker", "shop-db", "allowed to connect on port 5432", True),
    ("orders-queue", "orders-dlq", "failed messages go to", False),
]

_AWS_SERVICE = {
    "alb": "Elastic Load Balancing",
    "ecs": "Elastic Container Service",
    "ec2": "EC2 - Compute",
    "rds": "Relational Database Service",
    "sqs": "Simple Queue Service",
}


def _cost(now: datetime) -> Cost:
    """Made-up spend that agrees with the resources above: the month so far is the monthly figure pro rata."""
    today = now.date()
    elapsed = (today.day - 1) / 30  # share of this month that is complete
    by_group, by_service, untagged = defaultdict(float), defaultdict(float), defaultdict(float)
    for _, type_, _, group, _, _, monthly, _ in _RESOURCES:
        by_group[group] += monthly
        by_service[_AWS_SERVICE[type_]] += monthly
        if group is None:
            untagged[_AWS_SERVICE[type_]] += monthly

    def lines(totals: dict) -> list[CostLine]:
        return sorted(
            (
                CostLine(name=n, last_month=round(m * 0.94, 2), month_to_date=round(m * elapsed, 2))
                for n, m in totals.items()
            ),
            key=lambda line: -line.last_month,
        )

    month = sum(by_service.values())
    return Cost(
        collected_at=now,
        through=today - timedelta(days=1),
        month_to_date=round(month * elapsed, 2),
        last_month=round(month * 0.94, 2),
        by_group=lines(by_group),
        by_service=lines(by_service),
        untagged_by_service=lines(untagged),
        # A gentle weekly rhythm: a little cheaper at weekends.
        daily=[
            DayCost(day=day, amount=round(month / 30 * (0.9 if day.weekday() >= 5 else 1.04), 2))
            for day in (today - timedelta(days=n) for n in range(30, 0, -1))
        ],
    )


# kind, name, how it gets in, admin, days since last use (None = no use on record), health, issues
_LOGINS = [
    ("root", "Root user", "Password with MFA", True, 210, "ok", []),
    ("sso", "Administrators", "AWS single sign-on", True, 0, "ok", []),
    ("sso", "Developers", "AWS single sign-on", False, 0, "ok", []),
    ("sso", "ReadOnly", "AWS single sign-on", False, 3, "ok", []),
    ("user", "ci-deployer", "1 access key", False, 0, "warn", ["Access key is 412 days old"]),
    (
        "user",
        "old-contractor",
        "Password",
        False,
        190,
        "bad",
        ["Signs in with a password and no second factor (MFA)", "Not used in the last 90 days"],
    ),
    ("github", "github-deploy", "repo:example/shop:ref:refs/heads/main", False, 0, "ok", []),
    ("account", "monitoring-readonly", "All of account 222222222222", False, 1, "ok", []),
    (
        "account",
        "partner-admin",
        "All of account 333333333333",
        True,
        None,
        "warn",
        ["Another AWS account has administrator access", "No use on record"],
    ),
]

# security group, ports, used by (resource ids), public, health, issue
_EXPOSURES = [
    ("public-alb", "TCP 443", ["alb-public"], True, "ok", "Web traffic to a load balancer, as expected"),
    ("jumpbox-ssh", "TCP 22 (SSH)", ["jumpbox"], True, "bad", "SSH is reachable from the internet"),
    ("load-test", "TCP 8080", ["load-test"], True, "warn", "TCP 8080 is reachable from the internet"),
    (
        "shop-db-debug",
        "TCP 5432 (PostgreSQL)",
        ["shop-db"],
        False,
        "warn",
        "PostgreSQL is open to any address; nothing using it has a public address today",
    ),
    ("launch-wizard-3", "All ports", [], False, "off", "Nothing uses this security group"),
]


def _access(now: datetime) -> Access:
    names = {id_: name for id_, _, name, *_ in _RESOURCES}
    return Access(
        logins=[
            Login(
                id=f"{kind}/{name}",
                kind=kind,
                name=name,
                account=ACCOUNT,
                via=via,
                admin=admin,
                last_used=None if days is None else now - timedelta(days=days),
                health=health,
                issues=issues,
            )
            for kind, name, via, admin, days, health, issues in _LOGINS
        ],
        service_roles=24,
        exposures=[
            Exposure(
                id=group,
                account=ACCOUNT,
                region=REGION,
                group_id=f"sg-{n:03d}",
                group_name=group,
                ports=ports,
                used_by=[names[r] for r in used],
                resources=used,
                public=public,
                health=health,
                issue=issue,
            )
            for n, (group, ports, used, public, health, issue) in enumerate(_EXPOSURES)
        ],
    )


# Per database: CPU at its quietest and its busiest (%), connections at the busiest, free memory at the
# tightest and the disk size (GB), and the share of the disk that is free.
_DATABASES = {
    "shop-db": (38, 91, 412, 0.7, 200, 0.34),
    "search-db": (12, 47, 96, 5.2, 100, 0.61),
    "checkout-db": (9, 33, 58, 2.9, 50, 0.07),
}


def _day(low: float, high: float, shift: int) -> list[float]:
    """An hourly day that is quiet at night and busiest in the afternoon, the same on every run."""
    return [round(low + (high - low) * max(0, 1 - abs((h + shift) % 24 - 15) / 9) ** 1.5, 3) for h in range(24)]


# For the other types: each metric at its quietest and its busiest.
_BUSY = {
    "alb": {"requests": (120, 2400), "errors": (0.02, 0.4), "response_time": (0.08, 0.42)},
    "ecs": {"cpu": (8, 62), "memory": (41, 58)},
    "ec2": {"cpu": (6, 48), "network_in": (2e6, 4e7), "network_out": (1e6, 3e7)},
    "sqs": {"waiting": (0, 40), "oldest_message": (0, 240)},
}


def _metrics(id_: str, type_: str, n: int, now: datetime) -> list[Metric]:
    shift = now.hour - 23  # the last point is the hour just gone
    series: dict[str, tuple[list[float], float | None]]
    if id_ in _DATABASES:
        cpu_low, cpu_high, connections, memory, disk, free = _DATABASES[id_]
        gb = 2**30
        cpu = _day(cpu_low, cpu_high, shift)
        busy = [(c - cpu_low) / (cpu_high - cpu_low) for c in cpu]
        series = {
            "cpu": (cpu, None),
            "connections": ([round(connections * (0.4 + 0.6 * b)) for b in busy], None),
            "free_memory": ([round((memory + 2.4 * (1 - b)) * gb) for b in busy], None),
            "free_storage": ([round(disk * gb * (free + 0.0004 * (23 - h))) for h in range(24)], disk * gb),
        }
    else:
        size = 0.5 + (n % 5) * 0.2  # so that no two resources of a type read the same
        series = {
            key: (_day(low * size, high * size, shift + n % 3), None) for key, (low, high) in _BUSY[type_].items()
        }
    specs = {spec.key: spec for spec in metrics.SPECS[type_][1]}
    return [
        Metric(
            key=key,
            label=specs[key].label,
            unit=specs[key].unit,
            low_is_bad=specs[key].low_is_bad,
            latest=points[-1],
            worst=min(points) if specs[key].low_is_bad else max(points),
            points=points,
            capacity=capacity,
        )
        for key, (points, capacity) in series.items()
    ]


def snapshot(now: datetime, group_by_tag: str) -> Snapshot:
    resources = [
        Resource(
            id=id_,
            type=type_,
            name=name,
            account=ACCOUNT,
            region=REGION,
            group=group,
            health=health,
            status=status,
            issue=issue,
            alarms=["shop-db-cpu-high"] if id_ == "shop-db" else [],
            tags={group_by_tag: group} if group else {},
            # Made-up ages, spread out so that sorting by date has something to show.
            created_at=now - timedelta(days=30 + 41 * n, hours=5 * n),
            updated_at=None if type_ in ("alb", "rds") else now - timedelta(days=3 * n, hours=7 * n + 1),
            # Nothing is measured for what is stopped, unused, or of a type with no metrics.
            metrics=_metrics(id_, type_, n, now)
            if type_ in metrics.SPECS and health != "off" and "no activity" not in status
            else [],
        )
        for n, (id_, type_, name, group, health, status, _, issue) in enumerate(_RESOURCES)
    ]
    connections = [
        Connection(source=s, target=t, label=label, inferred=inferred) for s, t, label, inferred in _CONNECTIONS
    ]
    for resource in resources:
        metrics.judge(resource, metrics.DEFAULT_LIMITS)
    return Snapshot(
        collected_at=now,
        demo=True,
        group_by_tag=group_by_tag,
        resources=resources,
        connections=connections,
        cost=_cost(now),
        access=_access(now),
    )


# What happened to the shop over the last three months, so the trend has a story: it grew, a load test came
# and went, and the untagged were tagged one by one.
# days ago, what appeared, what went away, what was given its tag
_LOAD_TEST = [f"load-gen-{n}" for n in range(1, 6)]
# What the shop had before a clean-up two days ago, on the busiest day: some people removed things while others
# added things, so the history shows several authors on one day.
_RETIRED = [("legacy-worker", "ecs"), ("legacy-queue", "sqs"), ("node-3", "ec2"), ("legacy-cron", "ecs")]
_MIXED_DAY = 2
_EVENTS = [
    (83, ["scheduler", "scheduler-queue"], [], []),
    (71, [], [], ["node-1", "node-2"]),
    (64, ["notifications", "notification-events"], [], []),
    (52, [], [], ["checkout-db"]),
    (41, ["load-test"], [], []),
    (24, _LOAD_TEST, [], []),
    (20, [], _LOAD_TEST, []),
    (15, [], [], ["orders-dlq"]),
    (12, ["media", "media-jobs"], [], []),
    (5, [], [], ["search-db"]),
    (_MIXED_DAY, ["jumpbox", "order-worker"], [id_ for id_, _ in _RETIRED], []),
]


def history(now: datetime, group_by_tag: str) -> list[Day]:
    """Made-up days that end at what the demo snapshot shows today."""
    gone = [
        Resource(id=id_, type=type_, name=id_, account=ACCOUNT, region=REGION, health="ok", status="Running")
        for id_, type_ in [*((id_, "ec2") for id_ in _LOAD_TEST), *_RETIRED]
    ]
    appeared = {id_: ago for ago, ids, _, _ in _EVENTS for id_ in ids}
    left = {id_: ago for ago, _, ids, _ in _EVENTS for id_ in ids}
    tagged = {id_: ago for ago, _, _, ids in _EVENTS for id_ in ids}
    ever = [*snapshot(now, group_by_tag).resources, *gone]
    days, before = [], None
    for ago in range(daily.KEEP_DAYS - 1, -1, -1):
        there = [
            r.model_copy(update={"group": None}) if ago > tagged.get(r.id, ago) else r
            for r in ever
            if left.get(r.id, -1) < ago <= appeared.get(r.id, ago)
        ]
        day = daily.summarise((now - timedelta(days=ago)).date(), ACCOUNT, there, before)
        for added, changes in ((True, day.added), (False, day.removed)):
            for change in changes:
                change.by = _who(change.id, added, now - timedelta(days=ago))
                change.looked_up = True
        days.append(day)
        before = daily.known(there)
    return days


# Made-up people and pipelines, so the history shows who made each change: the load tests were run by hand,
# everything else came from the deploy pipeline.
_KIND = {id_: type_ for id_, type_, *_ in _RESOURCES}
_CREATE = {"ecs": "CreateService", "sqs": "CreateQueue", "rds": "CreateDBInstance", "alb": "CreateLoadBalancer"}


# On the mixed day: who did each change and when (UTC). legacy-cron has no author, as when CloudTrail has no
# event for it.
_MIXED = {
    "jumpbox": ("person", "alex@example.com", "Developer", (10, 22)),
    "order-worker": ("role", "terraform-deploy", None, (11, 48)),
    "legacy-worker": ("person", "jordan@example.com", "Admin", (14, 5)),
    "legacy-queue": ("person", "jordan@example.com", "Admin", (14, 9)),
    "node-3": ("service", "autoscaling.amazonaws.com", None, (3, 40)),
}
_DELETE = {"ecs": "DeleteService", "sqs": "DeleteQueue", "ec2": "TerminateInstances"}


def _who(id_: str, added: bool, when: datetime) -> Actor | None:
    at = when.replace(hour=7, minute=12, second=0, microsecond=0)
    if id_ in _MIXED:
        kind, name, via, (hour, minute) = _MIXED[id_]
        type_ = _KIND.get(id_) or dict(_RETIRED)[id_]
        event = _CREATE.get(type_, "RunInstances") if added else _DELETE[type_]
        return Actor(kind=kind, name=name, via=via, at=at.replace(hour=hour, minute=minute), event=event)
    if id_ == "legacy-cron":
        return None
    if id_ in _LOAD_TEST or id_ == "load-test":
        return Actor(
            kind="person",
            name="alex@example.com",
            via="Developer",
            at=at,
            event="RunInstances" if added else "TerminateInstances",
        )
    return Actor(kind="role", name="terraform-deploy", at=at, event=_CREATE.get(_KIND.get(id_, "ec2"), "RunInstances"))
