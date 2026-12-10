"""The snapshot: what the collector writes and the UI reads. One format for every resource type."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Health = Literal["ok", "warn", "bad", "off"]  # healthy, degraded, down, stopped


class Resource(BaseModel):
    id: str  # unique within a snapshot; the ARN for real resources
    type: str  # "alb", "ec2", "ecs", "rds", "sqs", ...
    name: str
    account: str
    region: str
    group: str | None = None  # value of the configured grouping tag; None = not tagged
    health: Health
    status: str  # one human-readable line, e.g. "2 of 2 tasks running"
    issue: str | None = None  # why it is not healthy, when it is not
    alarms: list[str] = []  # names of the CloudWatch alarms firing for it
    cost_mtd: float | None = None  # month to date, USD; None = unknown
    tags: dict[str, str] = {}
    details: dict[str, str] = {}  # facts specific to the type: instance type, engine, cluster, ...


class Connection(BaseModel):
    source: str  # Resource.id
    target: str  # Resource.id
    label: str  # e.g. "routes traffic to"
    inferred: bool = False  # True: deduced from permissions or config, not observed directly


class Snapshot(BaseModel):
    collected_at: datetime
    demo: bool = False
    group_by_tag: str
    resources: list[Resource]
    connections: list[Connection]
    unmatched_alarms: list[str] = []  # firing alarms that belong to no collected resource
    errors: list[str] = []  # collectors that failed in this run; their resources are missing
