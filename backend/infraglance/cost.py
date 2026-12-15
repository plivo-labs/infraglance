"""What the accounts cost, from AWS Cost Explorer: this month so far and all of last month.

Cost Explorer bills per request and its figures change about once a day, so cost is refreshed on its own slow
schedule (cost_refresh_hours) and not with every snapshot. It knows cost per tag value and per AWS service, not
per individual resource."""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

import boto3
from botocore.config import Config as BotoConfig

from infraglance.models import Cost, CostLine, DayCost

_BOTO = BotoConfig(retries={"mode": "standard", "total_max_attempts": 5}, connect_timeout=5, read_timeout=30)
_METRIC = "UnblendedCost"
_DAYS = 30  # length of the daily trend


def client(session: boto3.Session) -> Any:
    return session.client("ce", region_name="us-east-1", config=_BOTO)  # Cost Explorer has one endpoint


def _pages(ce: Any, **request: Any) -> list[dict]:
    """Every time bucket of one query. Cost Explorer has no paginator; it hands back a token while there is more."""
    buckets: list[dict] = []
    while True:
        response = ce.get_cost_and_usage(Metrics=[_METRIC], **request)
        buckets += response["ResultsByTime"]
        if not response.get("NextPageToken"):
            return buckets
        request["NextPageToken"] = response["NextPageToken"]


def _lines(ce: Any, start: date, end: date, this_month: date, group_by: dict, tag: str | None = None, **extra: Any):
    """Cost per group over [start, end), split into last month and this month so far."""
    amounts: dict[str | None, list[float]] = defaultdict(lambda: [0.0, 0.0])  # name -> [last month, month to date]
    period = {"Start": start.isoformat(), "End": end.isoformat()}
    for bucket in _pages(ce, TimePeriod=period, Granularity="MONTHLY", GroupBy=[group_by], **extra):
        column = 1 if bucket["TimePeriod"]["Start"] == this_month.isoformat() else 0
        for group in bucket["Groups"]:
            name: str | None = group["Keys"][0]
            if tag is not None:  # tag groups arrive as "TagKey$value"; an empty value means the tag is absent
                name = name.removeprefix(f"{tag}$") or None
            amounts[name][column] += float(group["Metrics"][_METRIC]["Amount"])
    lines = [CostLine(name=n, last_month=round(a[0], 2), month_to_date=round(a[1], 2)) for n, a in amounts.items()]
    return sorted(
        (line for line in lines if line.last_month or line.month_to_date),
        key=lambda line: (-max(line.month_to_date, line.last_month), line.name or ""),
    )


def collect(ce: Any, group_by_tag: str, now: datetime) -> Cost:
    """One account's cost. Four requests: by tag, by AWS service, the untagged part by AWS service, and by day."""
    today = now.astimezone(UTC).date()  # Cost Explorer works in UTC days; today is still incomplete and left out
    this_month = today.replace(day=1)
    last_month = (this_month - timedelta(days=1)).replace(day=1)
    by_tag = {"Type": "TAG", "Key": group_by_tag}
    by_service = {"Type": "DIMENSION", "Key": "SERVICE"}
    untagged = {"Tags": {"Key": group_by_tag, "MatchOptions": ["ABSENT"]}}

    services = _lines(ce, last_month, today, this_month, by_service)
    trend_start = today - timedelta(days=_DAYS)
    trend = _pages(ce, TimePeriod={"Start": trend_start.isoformat(), "End": today.isoformat()}, Granularity="DAILY")
    return Cost(
        collected_at=now,
        through=today - timedelta(days=1),
        month_to_date=round(sum(line.month_to_date for line in services), 2),
        last_month=round(sum(line.last_month for line in services), 2),
        by_group=_lines(ce, last_month, today, this_month, by_tag, tag=group_by_tag),
        by_service=services,
        untagged_by_service=_lines(ce, last_month, today, this_month, by_service, Filter=untagged),
        daily=[
            DayCost(
                day=date.fromisoformat(b["TimePeriod"]["Start"]), amount=round(float(b["Total"][_METRIC]["Amount"]), 2)
            )
            for b in trend
        ],
    )


def _sum_lines(groups: list[list[CostLine]]) -> list[CostLine]:
    total: dict[str | None, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for lines in groups:
        for line in lines:
            total[line.name][0] += line.last_month
            total[line.name][1] += line.month_to_date
    return sorted(
        (CostLine(name=n, last_month=round(a[0], 2), month_to_date=round(a[1], 2)) for n, a in total.items()),
        key=lambda line: (-max(line.month_to_date, line.last_month), line.name or ""),
    )


def merge(by_account: dict[str, Cost]) -> Cost:
    """Several accounts' cost as one: the same tag value or AWS service in two accounts is one line.
    Each account's own figures are kept beside the total."""
    costs = list(by_account.values())
    if len(costs) == 1:
        return costs[0]
    return _total(by_account)


def per_account(by_account: dict[str, Cost]) -> Cost:
    """Like merge, but the figures stay filed under their account even when only one account answered.
    For a dashboard set up to read several accounts, so that choosing one of them still finds its cost."""
    return _total(by_account)


def _total(by_account: dict[str, Cost]) -> Cost:
    costs = list(by_account.values())
    days: dict[date, float] = defaultdict(float)
    for cost in costs:
        for d in cost.daily:
            days[d.day] += d.amount
    return Cost(
        collected_at=min(c.collected_at for c in costs),
        through=min(c.through for c in costs),
        month_to_date=round(sum(c.month_to_date for c in costs), 2),
        last_month=round(sum(c.last_month for c in costs), 2),
        by_group=_sum_lines([c.by_group for c in costs]),
        by_service=_sum_lines([c.by_service for c in costs]),
        untagged_by_service=_sum_lines([c.untagged_by_service for c in costs]),
        daily=[DayCost(day=day, amount=round(amount, 2)) for day, amount in sorted(days.items())],
        by_account=by_account,
    )
