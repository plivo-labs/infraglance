"""How busy each resource has been over the last day, read from CloudWatch.

A resource's own state says whether it is up. These numbers say whether it is coping: a database can be
"available" while its processor is pinned. Each number can carry a limit, and going past it degrades the resource.

To cover another resource type, add it to SPECS."""

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from infraglance import health
from infraglance.collectors.base import Context, Facts
from infraglance.models import Metric, Resource, Unit

HOURS = 24
_PERIOD = 300  # seconds per reading: the finest CloudWatch keeps for free
_QUERIES_PER_CALL = 500  # GetMetricData's maximum
_ENOUGH = 100  # an hour with fewer requests than this says nothing about the share of them that failed


@dataclass(frozen=True)
class Spec:
    key: str  # short name, unique within a resource type; "rds.cpu" names its limit in the config
    label: str
    unit: Unit
    namespace: str
    names: str | tuple[str, ...]  # the CloudWatch metric; several are added together
    stat: str
    low_is_bad: bool = False  # free memory, free storage: the worry is the lowest reading, not the highest
    limit: float | None = None  # degrade past this; None = show the number and judge nothing
    limit_is_share: bool = False  # the limit is a percentage of the resource's capacity, not an absolute value
    per_minute: bool = False  # a count per reading (requests, bytes), shown as a rate per minute
    share_of: str | None = None  # shown hour by hour as a percentage of this other metric: errors of requests


# The highest minute, not the average: a peak averaged over five minutes reads about half as high.
_PEAK = "Maximum"
_ALB, _NLB = "AWS/ApplicationELB", "AWS/NetworkELB"


def _balancer(r: Resource) -> dict[str, str]:
    return {"LoadBalancer": r.id.split(":loadbalancer/")[-1]}  # "app/name/0123456789abcdef"


# resource type -> (the CloudWatch dimensions naming one resource, the metrics to read for it)
SPECS: dict[str, tuple[Callable[[Resource], dict[str, str]], tuple[Spec, ...]]] = {
    "rds": (
        lambda r: {"DBInstanceIdentifier": r.name},
        (
            Spec("cpu", "CPU", "percent", "AWS/RDS", "CPUUtilization", _PEAK, limit=80),
            Spec("connections", "Connections", "count", "AWS/RDS", "DatabaseConnections", "Maximum"),
            Spec("free_memory", "Free memory", "bytes", "AWS/RDS", "FreeableMemory", "Minimum", True, 2**30),
            Spec("free_storage", "Free storage", "bytes", "AWS/RDS", "FreeStorageSpace", "Minimum", True, 10, True),
            Spec("replica_lag", "Replica lag", "seconds", "AWS/RDS", "ReplicaLag", "Maximum"),
        ),
    ),
    "sqs": (
        lambda r: {"QueueName": r.name},
        (
            Spec("waiting", "Messages waiting", "count", "AWS/SQS", "ApproximateNumberOfMessagesVisible", "Maximum"),
            # A message nobody has taken for an hour means the consumer is stuck or cannot keep up.
            Spec(
                "oldest_message",
                "Oldest message",
                "seconds",
                "AWS/SQS",
                "ApproximateAgeOfOldestMessage",
                "Maximum",
                limit=3600,
            ),
        ),
    ),
    "alb": (
        _balancer,
        (
            Spec("requests", "Requests / min", "count", _ALB, "RequestCount", "Sum", per_minute=True),
            # Both the load balancer's own 5xx (no healthy target, timeout) and the ones its targets answer with.
            Spec(
                "errors",
                "5xx errors",
                "percent",
                _ALB,
                ("HTTPCode_ELB_5XX_Count", "HTTPCode_Target_5XX_Count"),
                "Sum",
                limit=1,
                share_of="requests",
            ),
            Spec("response_time", "Response time (p95)", "seconds", _ALB, "TargetResponseTime", "p95"),
        ),
    ),
    "nlb": (
        _balancer,
        (
            Spec("connections", "Active connections", "count", _NLB, "ActiveFlowCount", "Maximum"),
            Spec("new_connections", "New connections / min", "count", _NLB, "NewFlowCount", "Sum", per_minute=True),
        ),
    ),
    # A service's CPU and memory are a share of what its tasks reserved, so they can pass 100.
    "ecs": (
        lambda r: {"ClusterName": r.details.get("cluster", ""), "ServiceName": r.name},
        (
            Spec("cpu", "CPU of reserved", "percent", "AWS/ECS", "CPUUtilization", _PEAK),
            Spec("memory", "Memory of reserved", "percent", "AWS/ECS", "MemoryUtilization", "Maximum"),
        ),
    ),
    "ec2": (
        lambda r: {"InstanceId": r.details.get("instance_id", "")},
        (
            Spec("cpu", "CPU", "percent", "AWS/EC2", "CPUUtilization", _PEAK),
            Spec("network_in", "Network in / min", "bytes", "AWS/EC2", "NetworkIn", "Sum", per_minute=True),
            Spec("network_out", "Network out / min", "bytes", "AWS/EC2", "NetworkOut", "Sum", per_minute=True),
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
        return f"{value:.0f}%" if value >= 10 or value == 0 else f"{value:.1f}".removesuffix(".0") + "%"
    if unit == "seconds":
        for size, name in ((86400, "day"), (3600, "hour"), (60, "min")):
            if value >= size:
                n = f"{value / size:.1f}".removesuffix(".0")
                return f"{n} {name}" if n == "1" or name == "min" else f"{n} {name}s"
        return f"{value:.0f} s" if value >= 1 or value == 0 else f"{value * 1000:.0f} ms"
    if unit == "bytes":
        gb = value / 2**30
        if 0 < gb < 1:
            return f"{value / 2**20:.0f} MB" if value >= 2**20 else f"{value / 2**10:.0f} KB"
        return f"{gb:.0f} GB" if gb >= 10 else f"{gb:.1f}".removesuffix(".0") + " GB"
    return f"{value:,.0f}"


def _hours(readings: dict[datetime, float], start: datetime) -> list[list[float]]:
    """The readings of each hour since `start`, in time order."""
    hours: list[list[float]] = [[] for _ in range(HOURS)]
    for at in sorted(readings):
        hours[min(HOURS - 1, max(0, int((at - start).total_seconds() // 3600)))].append(readings[at])
    return hours


def _metric(spec: Spec, points: list[float | None], latest: float, capacity: float | None = None) -> Metric:
    known = [p for p in points if p is not None]
    return Metric(
        key=spec.key,
        label=spec.label,
        unit=spec.unit,
        low_is_bad=spec.low_is_bad,
        latest=latest,
        worst=min(known) if spec.low_is_bad else max(known),
        points=points,
        capacity=capacity,
    )


def _plain(spec: Spec, readings: dict[datetime, float], start: datetime, capacity: float | None) -> Metric:
    scale = 60 / _PERIOD if spec.per_minute else 1
    worst_of = min if spec.low_is_bad else max
    points = [worst_of(values) * scale if values else None for values in _hours(readings, start)]
    return _metric(spec, points, readings[max(readings)] * scale, capacity)


def _share(spec: Spec, part: dict[datetime, float], whole: dict[datetime, float], start: datetime) -> Metric | None:
    """`part` as a percentage of `whole`, hour by hour: a handful of requests in five minutes, one of them
    failing, would read as a 20% error rate. Hours too quiet to say anything are left empty."""
    points: list[float | None] = [
        100 * sum(parts) / sum(wholes) if sum(wholes) >= _ENOUGH else None
        for parts, wholes in zip(
            _hours({at: part.get(at, 0) for at in whole}, start), _hours(whole, start), strict=True
        )
    ]
    known = [p for p in points if p is not None]
    return _metric(spec, points, known[-1]) if known else None


def judge(resource: Resource, limits: dict[str, float | None], exempt: Collection[tuple[str, str]] = ()) -> None:
    """Marks each metric that went past its limit in the last day, and degrades the resource for it.
    `exempt` names the (resource id, metric key) pairs that are shown but never judged."""
    for m in resource.metrics:
        limit = limits.get(f"{resource.type}.{m.key}")
        spec = next(s for s in SPECS[resource.type][1] if s.key == m.key)
        if limit is None or (resource.id, m.key) in exempt or (spec.limit_is_share and not m.capacity):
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
    storage on Aurora, replica lag on a primary, a queue nobody has used for hours) is left out.

    A stopped resource is not asked about: it has nothing to report, and every metric asked for is billed."""
    end = now or datetime.now(UTC)
    start = end - timedelta(hours=HOURS)
    measured = [r for r in resources if r.type in SPECS and r.health != "off"]
    # One query per CloudWatch metric: a spec that adds several together asks for each.
    asked: list[tuple[int, Spec, str, dict[str, str]]] = [
        (n, spec, name, SPECS[r.type][0](r))
        for n, r in enumerate(measured)
        for spec in SPECS[r.type][1]
        for name in ((spec.names,) if isinstance(spec.names, str) else spec.names)
    ]
    if not asked:
        return
    cloudwatch = ctx.client("cloudwatch")
    answers: dict[int, list[tuple[datetime, float]]] = {}
    for offset in range(0, len(asked), _QUERIES_PER_CALL):
        queries = [
            {
                "Id": f"m{offset + i}",
                "MetricStat": {
                    "Metric": {
                        "Namespace": spec.namespace,
                        "MetricName": name,
                        "Dimensions": [{"Name": k, "Value": v} for k, v in dimensions.items()],
                    },
                    "Period": _PERIOD,
                    "Stat": spec.stat,
                },
            }
            for i, (_, spec, name, dimensions) in enumerate(asked[offset : offset + _QUERIES_PER_CALL])
        ]
        pages = cloudwatch.get_paginator("get_metric_data").paginate(
            MetricDataQueries=queries, StartTime=start, EndTime=end
        )
        for page in pages:  # a long answer comes in parts, any query's readings spread over several
            for result in page["MetricDataResults"]:
                answers.setdefault(int(result["Id"][1:]), []).extend(
                    zip(result["Timestamps"], result["Values"], strict=True)
                )

    # (resource, metric key) -> its readings by time, the metrics a spec adds together already summed
    readings: dict[tuple[int, str], dict[datetime, float]] = {}
    for i, (n, spec, _, _) in enumerate(asked):
        series = readings.setdefault((n, spec.key), {})
        for at, value in answers.get(i, []):
            series[at] = series.get(at, 0) + value

    for n, resource in enumerate(measured):
        for spec in SPECS[resource.type][1]:
            got = readings.get((n, spec.key), {})
            if spec.share_of:
                whole = readings.get((n, spec.share_of), {})
                metric = _share(spec, got, whole, start) if whole else None
            else:
                metric = _plain(spec, got, start, facts.capacity.get((resource.id, spec.key))) if got else None
            if metric:
                resource.metrics.append(metric)
