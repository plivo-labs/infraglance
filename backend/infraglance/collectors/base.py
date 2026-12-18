"""What every collector is given and what it returns."""

import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.config import Config as BotoConfig

from infraglance.models import Connection, Health, Resource

_BOTO = BotoConfig(retries={"mode": "standard", "total_max_attempts": 5}, connect_timeout=5, read_timeout=20)

_CLIENT_LOCK = threading.Lock()


@dataclass(frozen=True)
class Context:
    account: str  # the account's name in the config
    account_id: str
    region: str
    group_by_tag: str
    session: boto3.Session

    def client(self, service: str) -> Any:
        # Clients may be shared between threads once made, but a Session is not safe to make them from concurrently.
        with _CLIENT_LOCK:
            return self.session.client(service, region_name=self.region, config=_BOTO)

    def resource(
        self,
        *,
        id: str,
        type: str,
        name: str,
        health: Health,
        status: str,
        tags: dict[str, str],
        details: dict[str, str] | None = None,
        issue: str | None = None,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> Resource:
        """A Resource with the account, region and group filled in."""
        return Resource(
            id=id,
            type=type,
            name=name,
            account=self.account,
            region=self.region,
            group=_tag(tags, self.group_by_tag),
            health=health,
            status=status,
            issue=issue,
            tags=tags,
            details=details or {},
            # AWS answers some services in the machine's own zone; one zone keeps every time comparable.
            created_at=created_at and created_at.astimezone(UTC),
            updated_at=updated_at and updated_at.astimezone(UTC),
        )


@dataclass
class Facts:
    """What collectors learn that is only useful for linking resources of different services, or for judging
    their health together (see links.py and health.py)."""

    service_target_groups: dict[str, list[str]] = field(default_factory=dict)  # ECS service id -> target group ARNs
    target_group_balancers: dict[str, list[str]] = field(default_factory=dict)  # target group ARN -> load balancers
    target_group_types: dict[str, str] = field(default_factory=dict)  # target group ARN -> instance | ip | lambda
    target_states: dict[str, list[tuple[str, str]]] = field(default_factory=dict)  # target group -> (target, state)
    instances: dict[str, str] = field(default_factory=dict)  # EC2 instance id -> resource id
    security_groups: dict[str, list[str]] = field(default_factory=dict)  # resource id -> the groups it is in
    databases: dict[str, tuple[list[str], int]] = field(default_factory=dict)  # resource id -> (its groups, port)
    # (dimension, value) of a CloudWatch metric -> the resource it describes, e.g. ("QueueName", "jobs")
    alarm_targets: dict[tuple[str, str], str] = field(default_factory=dict)
    # (resource id, metric key) -> what that metric is a part of, in its unit: a database's disk size in bytes
    capacity: dict[tuple[str, str], float] = field(default_factory=dict)
    # (resource id, metric key) pairs whose limit does not apply: a dead-letter queue's messages are old by design
    not_judged: set[tuple[str, str]] = field(default_factory=set)

    def merge(self, other: "Facts") -> None:
        for name in self.__dataclass_fields__:
            getattr(self, name).update(getattr(other, name))


@dataclass
class Collected:
    resources: list[Resource] = field(default_factory=list)
    connections: list[Connection] = field(default_factory=list)
    facts: Facts = field(default_factory=Facts)


def tag_dict(tags: list[dict[str, str]] | None, key: str = "Key", value: str = "Value") -> dict[str, str]:
    """AWS returns tags as a list of pairs, under different key names per service."""
    return {t[key]: t.get(value, "") for t in tags or []}


def batches(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def parallel[T, R](fn: Callable[[T], R], items: Iterable[T], workers: int = 8) -> list[R]:
    """fn over items on a few threads, results in input order. AWS calls are slow and independent, and boto3
    clients are safe to share between threads. The first exception is raised, as in a plain loop."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, items))


def _tag(tags: dict[str, str], key: str) -> str | None:
    """The tag's value. AWS tag keys are case sensitive, and teams end up with service, Service and SERVICE on
    different resources: the exact key wins, then the same key in any other casing."""
    if tags.get(key):
        return tags[key]
    return next((value for name, value in tags.items() if name.lower() == key.lower() and value), None)
