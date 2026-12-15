from datetime import UTC, date, datetime

from infraglance import collect, config, cost
from infraglance.models import Cost, CostLine

NOW = datetime(2026, 3, 10, 9, 0, tzinfo=UTC)


def amount(value: float) -> dict:
    return {"UnblendedCost": {"Amount": str(value), "Unit": "USD"}}


class FakeCostExplorer:
    """Answers the four requests cost.collect makes, from fixed figures, and remembers what was asked."""

    def __init__(self) -> None:
        self.requests: list[dict] = []

    def get_cost_and_usage(self, **request):
        self.requests.append(request)
        if request["Granularity"] == "DAILY":
            return {"ResultsByTime": [{"TimePeriod": {"Start": "2026-03-09"}, "Total": amount(12.345)}]}
        if request["GroupBy"][0]["Type"] == "TAG":
            feb = [("Service$shop", 100), ("Service$", 40)]
            mar = [("Service$shop", 30), ("Service$search", 5), ("Service$", 10)]
        elif "Filter" in request:
            feb, mar = [("Amazon Simple Storage Service", 40)], [("Amazon Simple Storage Service", 10)]
        else:
            feb = [("Amazon Elastic Compute Cloud - Compute", 100), ("Amazon Simple Storage Service", 40)]
            mar = [("Amazon Elastic Compute Cloud - Compute", 35), ("Amazon Simple Storage Service", 10)]
        if "NextPageToken" not in request:  # the first page holds February and says there is more
            groups, start, token = feb, "2026-02-01", {"NextPageToken": "more"}
        else:
            groups, start, token = mar, "2026-03-01", {}
        return {
            "ResultsByTime": [
                {"TimePeriod": {"Start": start}, "Groups": [{"Keys": [k], "Metrics": amount(v)} for k, v in groups]}
            ],
            **token,
        }


def test_cost_is_split_by_tag_and_by_aws_service():
    ce = FakeCostExplorer()
    got = cost.collect(ce, "Service", NOW)

    assert (got.month_to_date, got.last_month, got.through) == (45, 140, date(2026, 3, 9))
    # Largest first; a resource without the tag is the line named None.
    assert got.by_group == [
        CostLine(name="shop", month_to_date=30, last_month=100),
        CostLine(name=None, month_to_date=10, last_month=40),
        CostLine(name="search", month_to_date=5, last_month=0),
    ]
    assert [line.name for line in got.by_service] == [
        "Amazon Elastic Compute Cloud - Compute",
        "Amazon Simple Storage Service",
    ]
    assert got.untagged_by_service == [CostLine(name="Amazon Simple Storage Service", month_to_date=10, last_month=40)]
    assert [(d.day, d.amount) for d in got.daily] == [(date(2026, 3, 9), 12.35)]

    monthly = [r for r in ce.requests if r["Granularity"] == "MONTHLY"]
    # Last month and this month so far in one range; today is incomplete, so it is left out.
    assert all(r["TimePeriod"] == {"Start": "2026-02-01", "End": "2026-03-10"} for r in monthly)
    assert sum("NextPageToken" in r for r in monthly) == 3, "every grouped query follows its second page"


def test_costs_of_several_accounts_add_up():
    one = cost.collect(FakeCostExplorer(), "Service", NOW)
    both = cost.merge({"dev": one, "prod": one})
    assert (both.month_to_date, both.last_month) == (90, 280)
    assert both.by_group[0] == CostLine(name="shop", month_to_date=60, last_month=200)
    assert both.daily[0].amount == 24.7
    assert both.by_account == {"dev": one, "prod": one}, "each account's own figures stay available"
    assert cost.merge({"dev": one}) is one


def _cfg(**kwargs) -> config.Config:
    return config.Config(accounts=[config.Account(name="dev", regions=["us-east-1"])], **kwargs)


def test_cost_is_reused_until_it_is_old_enough(monkeypatch):
    calls = []
    monkeypatch.setattr(cost, "client", lambda session: FakeCostExplorer())
    monkeypatch.setattr(cost, "collect", lambda ce, tag, now: calls.append(now) or _a_cost(now))
    sessions = {"dev": (object(), "123456789012")}

    first, errors = collect.collect_cost(_cfg(), sessions, None, NOW)
    assert (len(calls), errors) == (1, [])
    again, _ = collect.collect_cost(_cfg(), sessions, first, NOW.replace(hour=20))
    assert again is first and len(calls) == 1, "younger than cost_refresh_hours: not asked again"
    collect.collect_cost(_cfg(), sessions, first, NOW.replace(day=11, hour=10))
    assert len(calls) == 2

    assert collect.collect_cost(_cfg(cost_refresh_hours=0), sessions, None, NOW) == (None, [])
    assert len(calls) == 2, "0 switches cost off"


def test_each_account_keeps_its_own_cost_beside_the_total(monkeypatch):
    monkeypatch.setattr(cost, "client", lambda session: session)
    monkeypatch.setattr(cost, "collect", lambda ce, tag, now: _a_cost(now).model_copy(update={"month_to_date": ce}))
    sessions = {"dev": (1, "111111111111"), "prod": (5, "222222222222")}

    total, errors = collect.collect_cost(_cfg(), sessions, None, NOW)
    assert (total.month_to_date, errors) == (6, [])
    assert {name: c.month_to_date for name, c in total.by_account.items()} == {"dev": 1, "prod": 5}


def test_a_failed_cost_refresh_keeps_the_previous_cost(monkeypatch):
    from botocore.exceptions import ClientError

    def denied(ce, tag, now):
        raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "not allowed"}}, "GetCostAndUsage")

    monkeypatch.setattr(cost, "client", lambda session: None)
    monkeypatch.setattr(cost, "collect", denied)
    old = _a_cost(NOW.replace(day=1))
    kept, errors = collect.collect_cost(_cfg(), {"dev": (object(), "123456789012")}, old, NOW)
    assert kept is old
    assert len(errors) == 1 and errors[0].startswith("dev cost: ")


def _a_cost(now: datetime) -> Cost:
    return Cost(
        collected_at=now,
        through=now.date(),
        month_to_date=1,
        last_month=2,
        by_group=[],
        by_service=[],
        untagged_by_service=[],
        daily=[],
    )


def test_one_reachable_account_of_several_still_has_its_own_cost(monkeypatch):
    """An account that cannot be signed in to has no session. The cost of the others must stay filed by account,
    and must be read again as soon as the missing account is back, not a day later."""
    calls = []
    monkeypatch.setattr(cost, "client", lambda session: session)
    monkeypatch.setattr(
        cost, "collect", lambda ce, tag, now: calls.append(ce) or _a_cost(now).model_copy(update={"month_to_date": ce})
    )
    cfg = config.Config(accounts=[config.Account(name=n, regions=["us-east-1"]) for n in ("dev", "prod")])

    only_prod, errors = collect.collect_cost(cfg, {"prod": (5, "222222222222")}, None, NOW)
    assert (only_prod.month_to_date, errors) == (5, [])
    assert {name: c.month_to_date for name, c in only_prod.by_account.items()} == {"prod": 5}

    both = {"dev": (1, "111111111111"), "prod": (5, "222222222222")}
    total, _ = collect.collect_cost(cfg, both, only_prod, NOW.replace(hour=20))
    assert {name: c.month_to_date for name, c in total.by_account.items()} == {"dev": 1, "prod": 5}

    calls.clear()
    assert collect.collect_cost(cfg, both, total, NOW.replace(hour=21))[0] is total
    assert calls == [], "the same accounts, still fresh: no new request"
