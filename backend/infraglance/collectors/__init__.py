"""Collectors: one module per AWS service, each returning resources and connections in the snapshot format.

To add a resource type, write a module with a `collect(ctx)` function and append it to COLLECTORS."""

from dataclasses import dataclass, field
from typing import Protocol

from infraglance.config import Account
from infraglance.models import Connection, Resource


@dataclass(frozen=True)
class Context:
    account: Account
    region: str
    group_by_tag: str


@dataclass
class Collected:
    resources: list[Resource] = field(default_factory=list)
    connections: list[Connection] = field(default_factory=list)


class Collector(Protocol):
    def collect(self, ctx: Context) -> Collected: ...


COLLECTORS: list[Collector] = []
