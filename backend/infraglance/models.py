"""The snapshot: what the collector writes and the UI reads. One format for every resource type."""

from datetime import date, datetime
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
    tags: dict[str, str] = {}
    details: dict[str, str] = {}  # facts specific to the type: instance type, engine, cluster, ...


class Connection(BaseModel):
    source: str  # Resource.id
    target: str  # Resource.id
    label: str  # e.g. "routes traffic to"
    inferred: bool = False  # True: deduced from permissions or config, not observed directly


class CostLine(BaseModel):
    name: str | None  # a value of the grouping tag, or an AWS service; None = carries no grouping tag
    month_to_date: float  # USD
    last_month: float  # USD, the whole previous month


class DayCost(BaseModel):
    day: date
    amount: float  # USD


class Cost(BaseModel):
    """What the accounts cost. AWS reports cost per tag value and per AWS service, not per resource."""

    collected_at: datetime  # cost is refreshed far less often than the rest of the snapshot
    through: date  # last complete day included in month_to_date
    month_to_date: float
    last_month: float
    by_group: list[CostLine]  # per value of the grouping tag
    by_service: list[CostLine]  # per AWS service
    untagged_by_service: list[CostLine]  # the part with no grouping tag, per AWS service
    daily: list[DayCost]  # the last 30 complete days, oldest first


class Snapshot(BaseModel):
    collected_at: datetime
    demo: bool = False
    group_by_tag: str
    resources: list[Resource]
    connections: list[Connection]
    unmatched_alarms: list[str] = []  # firing alarms that belong to no collected resource
    cost: Cost | None = None  # None = not collected: switched off, or Cost Explorer has not answered yet
    errors: list[str] = []  # collectors that failed in this run; their resources are missing
