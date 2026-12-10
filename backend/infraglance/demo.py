"""Sample data for demo mode: a small made-up shop, so the UI can be tried without an AWS account."""

from datetime import datetime

from infraglance.models import Connection, Resource, Snapshot

ACCOUNT, REGION = "demo", "us-east-1"

# id, type, name, group, health, status, cost month-to-date, issue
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
    ("shop-db", "rds", "shop-db", "storefront", "warn", "Available · 1 alarm firing", 540, "1 alarm firing: shop-db-cpu-high"),
    ("search-db", "rds", "search-db", "search", "ok", "Available", 322, None),
    ("checkout-db", "rds", "checkout-db", "checkout", "ok", "Available", 240, None),
    ("cache", "redis", "shared-cache", "shared", "ok", "Available · 2 nodes", 96, None),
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
    ("storefront", "cache", "allowed to connect on port 6379", True),
    ("storefront", "orders-queue", "sends messages to", True),
    ("search", "search-db", "allowed to connect on port 5432", True),
    ("search", "cache", "allowed to connect on port 6379", True),
    ("checkout", "checkout-db", "allowed to connect on port 5432", True),
    ("notifications", "shop-db", "allowed to connect on port 5432", True),
    ("notifications", "notification-events", "sends messages to", True),
    ("scheduler", "scheduler-queue", "sends messages to", True),
    ("scheduler", "cache", "allowed to connect on port 6379", True),
    ("media", "media-jobs", "sends messages to", True),
    ("order-worker", "orders-queue", "reads messages from", True),
    ("order-worker", "shop-db", "allowed to connect on port 5432", True),
    ("orders-queue", "orders-dlq", "failed messages go to", False),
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
            cost_mtd=cost,
            alarms=["shop-db-cpu-high"] if id_ == "shop-db" else [],
            tags={group_by_tag: group} if group else {},
        )
        for id_, type_, name, group, health, status, cost, issue in _RESOURCES
    ]
    connections = [
        Connection(source=s, target=t, label=label, inferred=inferred) for s, t, label, inferred in _CONNECTIONS
    ]
    return Snapshot(
        collected_at=now, demo=True, group_by_tag=group_by_tag, resources=resources, connections=connections
    )
