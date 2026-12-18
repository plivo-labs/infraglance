"""How busy each resource has been over the last day, read from CloudWatch.

A resource's own state says whether it is up. These numbers say whether it is coping: a database can be
"available" while its processor is pinned. Each number can carry a limit, and going past it degrades the resource.

To cover another resource type, add it to SPECS."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from infraglance import health
from infraglance.collectors.base import Context, Facts
from infraglance.models import Metric, Resource, Unit

HOURS = 24
_PERIOD = 300  # seconds per reading: the finest CloudWatch keeps for free
_QUERIES_PER_CALL = 500  # GetMetricData's maximum


@dataclass(frozen=True)
class Spec:
    key: str  # short name, unique within a resource type; "rds.cpu" names its limit in the config
    label: str
    unit: Unit
    namespace: str
    name: str  # the CloudWatch metric
    stat: str
    low_is_bad: bool = False  # free memory, free storage: the worry is the lowest reading, not the highest
    limit: float | None = None  # degrade past this; None = show the number and judge nothing
    limit_is_share: bool = False  # the limit is a percentage of the resource's capacity, not an absolute value


# resource type -> (the CloudWatch dimensions naming one resource, the metrics to read for it)
SPECS: dict[str, tuple[Callable[[Resource], dict[str, str]], tuple[Spec, ...]]] = {
    "rds": (
        lambda r: {"DBInstanceIdentifier": r.name},
        (
            # The highest minute, not the average: a peak averaged over five minutes reads about half as high.
            Spec("cpu", "CPU", "percent", "AWS/RDS", "CPUUtilization", "Maximum", limit=80),
            Spec("connections", "Connections", "count", "AWS/RDS", "DatabaseConnections", "Maximum"),
            Spec("free_memory", "Free memory", "bytes", "AWS/RDS", "FreeableMemory", "Minimum", True, 2**30),
            Spec("free_storage", "Free storage", "bytes", "AWS/RDS", "FreeStorageSpace", "Minimum", True, 10, True),
            Spec("replica_lag", "Replica lag", "seconds", "AWS/RDS", "ReplicaLag", "Maximum"),
        ),
    ),
}

DEFAULT_LIMITS: dict[str, float | None] = {
    f"{type_}.{spec.key}": spec.limit for type_, (_, specs) in SPECS.items() for spec in specs
}


def limits(overrides: dict[str, float | None]) -> dict[str, float | None]:
    """The limits in force: the defaults with the config's own on top. A limit set to null is never judged."""
    if unknown := sorted(set(overrides) - set(DEFAULT_LIMITS)):
        raise ValueError(f"unknown thresholds: {', '.join(unknown)}; known: {', '.join(sorted(DEFAULT_LIMITS))}")
    return DEFAULT_LIMITS | overrides


def show(value: float, unit: Unit) -> str:
    if unit == "percent":
        return f"{value:.0f}%"
    if unit == "seconds":
        return f"{value:.0f} s"
    if unit == "bytes":
        gb = value / 2**30
        if 0 < gb < 1:
            return f"{value / 2**20:.0f} MB"
        return f"{gb:.0f} GB" if gb >= 10 else f"{gb:.1f}".removesuffix(".0") + " GB"
    return f"{value:,.0f}"


def _metric(spec: Spec, readings: list[tuple[datetime, float]], start: datetime, capacity: float | None) -> Metric:
    readings.sort()
    worst_of = min if spec.low_is_bad else max
    hours: list[list[float]] = [[] for _ in range(HOURS)]
    for at, value in readings:
        hours[min(HOURS - 1, max(0, int((at - start).total_seconds() // 3600)))].append(value)
    return Metric(
        key=spec.key,
        label=spec.label,
        unit=spec.unit,
        low_is_bad=spec.low_is_bad,
        latest=readings[-1][1],
        worst=worst_of(value for _, value in readings),
        points=[worst_of(values) if values else None for values in hours],
        capacity=capacity,
    )


def judge(resource: Resource, limits: dict[str, float | None]) -> None:
    """Marks each metric that went past its limit in the last day, and degrades the resource for it."""
    for m in resource.metrics:
        limit = limits.get(f"{resource.type}.{m.key}")
        spec = next(s for s in SPECS[resource.type][1] if s.key == m.key)
        if limit is None or (spec.limit_is_share and not m.capacity):
            continue
        m.limit = limit * m.capacity / 100 if spec.limit_is_share else limit
        m.breached = m.worst < m.limit if m.low_is_bad else m.worst > m.limit
        if m.breached:
            worst = show(m.worst, m.unit)
            if spec.limit_is_share:
                worst += f" ({m.worst / m.capacity:.0%} of {show(m.capacity, m.unit)})"
            said = f"dropped to {worst}" if m.low_is_bad else f"peaked at {worst}"
            health.worsen(resource, "warn", f"{m.label} {said} in the last {HOURS} hours")


def collect(ctx: Context, resources: Iterable[Resource], facts: Facts, now: datetime | None = None) -> None:
    """Fills in `metrics` on every resource of a type in SPECS. A metric CloudWatch has no readings for (free
    storage on Aurora, replica lag on a primary, anything on a stopped instance) is left out."""
    end = now or datetime.now(UTC)
    start = end - timedelta(hours=HOURS)
    asked: list[tuple[Resource, Spec, dict[str, str]]] = [
        (r, spec, SPECS[r.type][0](r)) for r in resources if r.type in SPECS for spec in SPECS[r.type][1]
    ]
    if not asked:
        return
    cloudwatch = ctx.client("cloudwatch")
    readings: dict[int, list[tuple[datetime, float]]] = {}
    for offset in range(0, len(asked), _QUERIES_PER_CALL):
        queries = [
            {
                "Id": f"m{offset + i}",
                "MetricStat": {
                    "Metric": {
                        "Namespace": spec.namespace,
                        "MetricName": spec.name,
                        "Dimensions": [{"Name": k, "Value": v} for k, v in dimensions.items()],
                    },
                    "Period": _PERIOD,
                    "Stat": spec.stat,
                },
            }
            for i, (_, spec, dimensions) in enumerate(asked[offset : offset + _QUERIES_PER_CALL])
        ]
        pages = cloudwatch.get_paginator("get_metric_data").paginate(
            MetricDataQueries=queries, StartTime=start, EndTime=end
        )
        for page in pages:  # a long answer comes in parts, any query's readings spread over several
            for result in page["MetricDataResults"]:
                readings.setdefault(int(result["Id"][1:]), []).extend(
                    zip(result["Timestamps"], result["Values"], strict=True)
                )

    for n, (resource, spec, _) in enumerate(asked):
        if got := readings.get(n):
            resource.metrics.append(_metric(spec, got, start, facts.capacity.get((resource.id, spec.key))))
