"""Collectors: one module per AWS service, each returning resources and connections in the snapshot format.

To add a resource type, write a module with a `collect(ctx) -> Collected` function and add it to COLLECTORS."""

from collections.abc import Callable

from infraglance.collectors import alb, ec2, ecs, rds, sqs
from infraglance.collectors.base import Collected, Context, Facts

COLLECTORS: dict[str, Callable[[Context], Collected]] = {
    "alb": alb.collect,
    "ec2": ec2.collect,
    "ecs": ecs.collect,
    "rds": rds.collect,
    "sqs": sqs.collect,
}

__all__ = ["COLLECTORS", "Collected", "Context", "Facts"]
