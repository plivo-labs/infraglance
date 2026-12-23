"""The snapshot: what the collector writes and the UI reads. One format for every resource type."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

Health = Literal["ok", "warn", "bad", "off"]  # healthy, degraded, down, stopped
Unit = Literal["percent", "count", "bytes", "seconds"]


class Metric(BaseModel):
    """One number CloudWatch keeps about a resource, over the last 24 hours."""

    key: str  # "cpu", "free_memory", ...
    label: str
    unit: Unit
    low_is_bad: bool = False  # True where running out is the worry: free memory, free storage
    latest: float
    worst: float  # the highest reading of the day, or the lowest where low_is_bad
    points: list[float | None]  # one per hour, oldest first, each the worst of its hour; None = no reading
    capacity: float | None = None  # what the number is a part of, in the same unit: free storage's disk size
    limit: float | None = None  # past this the resource counts as degraded; None = not judged
    breached: bool = False  # `worst` went past `limit`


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
    metrics: list[Metric] = []  # how busy it has been; empty for types that are not measured
    created_at: datetime | None = None  # when AWS says it was created
    # The last change AWS keeps a time for, which differs by type: a service's last deployment, an instance's
    # last start, a queue's last settings change. None where AWS keeps none.
    updated_at: datetime | None = None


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
    by_account: dict[str, "Cost"] = {}  # the same figures per account; empty when there is only one


class Login(BaseModel):
    """Something that can sign in to an account or assume a role in it."""

    id: str  # the ARN
    # the root user, an IAM user, people through single sign-on, another AWS account, GitHub Actions,
    # another identity provider, or a role with no limit on who may assume it
    kind: Literal["root", "user", "sso", "account", "github", "federated", "anyone"]
    name: str
    account: str
    via: str  # how it gets in: "Password with MFA, 1 access key", "All of account 111111111111", ...
    admin: bool  # holds AdministratorAccess
    last_used: datetime | None = None
    health: Health
    issues: list[str] = []


class Exposure(BaseModel):
    """One security group rule that admits any address."""

    id: str
    account: str
    region: str
    group_id: str
    group_name: str
    ports: str  # "TCP 5432 (PostgreSQL)", "All ports", ...
    used_by: list[str]  # names of what the group is attached to
    resources: list[str] = []  # Resource.id of those that are in the snapshot
    public: bool  # something using the group has a public address
    health: Health
    issue: str


class Access(BaseModel):
    logins: list[Login]
    service_roles: int  # roles only AWS services may assume; counted, not listed
    service_roles_by_account: dict[str, int] = {}
    exposures: list[Exposure]


class Actor(BaseModel):
    """Who made a change, as CloudTrail recorded it."""

    # a person signed in through single sign-on, an IAM user, the root user, a role (a deploy pipeline, say),
    # or an AWS service acting on its own (auto scaling)
    kind: Literal["person", "user", "root", "role", "service"]
    name: str  # an email, a user or role name, or a service such as "autoscaling.amazonaws.com"
    via: str | None = None  # how a person got in: the single sign-on permission set
    at: datetime
    event: str  # "RunInstances", "DeleteQueue", ...


class Change(BaseModel):
    """A resource that appeared or went away from one day to the next."""

    id: str  # Resource.id
    type: str
    name: str
    by: Actor | None = None
    looked_up: bool = False  # CloudTrail was asked and had nothing; by stays None


class Day(BaseModel):
    """One account's counts on one day. This is the history: the snapshot itself is replaced on every run."""

    day: date  # UTC
    account: str
    resources: int
    untagged: int  # carry no grouping tag
    by_type: dict[str, int]
    by_health: dict[Health, int]
    added: list[Change] = []  # were not there on the day recorded before this one
    removed: list[Change] = []


class Snapshot(BaseModel):
    collected_at: datetime
    demo: bool = False
    group_by_tag: str
    resources: list[Resource]
    connections: list[Connection]
    unmatched_alarms: list[str] = []  # firing alarms that belong to no collected resource
    cost: Cost | None = None  # None = not collected: switched off, or Cost Explorer has not answered yet
    access: Access | None = None  # None = switched off
    errors: list[str] = []  # collectors that failed in this run; their resources are missing
    # Accounts where a resource collector failed, so their counts are short in this run.
    incomplete: list[str] = []
