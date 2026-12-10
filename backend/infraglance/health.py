"""Health that needs more than one service's view: target health behind load balancers, and CloudWatch alarms.

Each resource starts with the health its own collector gave it. The checks here can only make it worse, and say
why in `issue`. A stopped resource stays stopped: nothing is expected of it."""

from infraglance.collectors.base import Context, Facts
from infraglance.models import Health, Resource

_RANK: dict[Health, int] = {"ok": 0, "warn": 1, "bad": 2}


def worsen(resource: Resource, health: Health, issue: str) -> None:
    if resource.health == "off":
        return
    if _RANK[health] > _RANK[resource.health]:
        resource.health = health
    resource.issue = f"{resource.issue} · {issue}" if resource.issue else issue


def _counts(facts: Facts, target_groups: list[str]) -> tuple[int, int]:
    """(healthy, judged) targets. Targets that are draining, starting, or have no health check are not judged."""
    states = [state for tg in target_groups for _, state in facts.target_states.get(tg, [])]
    healthy = states.count("healthy")
    return healthy, healthy + states.count("unhealthy")


def targets(resources: dict[str, Resource], facts: Facts) -> None:
    """A service can have all its tasks running and still fail every load balancer health check."""
    for service, target_groups in facts.service_target_groups.items():
        healthy, judged = _counts(facts, target_groups)
        if service not in resources or judged == 0:
            continue
        resources[service].details["targets_healthy"] = f"{healthy} of {judged}"
        if healthy == 0:
            worsen(resources[service], "bad", "No healthy targets behind the load balancer")
        elif healthy < judged:
            worsen(
                resources[service], "warn", f"Only {healthy} of {judged} targets pass the load balancer health check"
            )

    by_balancer: dict[str, list[str]] = {}
    for tg, balancers in facts.target_group_balancers.items():
        for lb in balancers:
            by_balancer.setdefault(lb, []).append(tg)
    for lb, target_groups in by_balancer.items():
        if lb not in resources:
            continue
        judged = [c for c in (_counts(facts, [tg]) for tg in target_groups) if c[1] > 0]  # groups with live targets
        dead = sum(1 for healthy, _ in judged if healthy == 0)
        resources[lb].details["target_groups"] = f"{len(target_groups)} ({len(judged) - dead} healthy, {dead} failing)"
        if judged and dead == len(judged):
            worsen(resources[lb], "bad", "No target group has a healthy target")
        elif dead:
            worsen(resources[lb], "warn", f"{dead} of {len(judged)} target groups have no healthy target")


def _dimensions(alarm: dict) -> dict[str, str]:
    """An alarm's metric dimensions, wherever they are: on the alarm, or inside a metric-math expression."""
    found = list(alarm.get("Dimensions", []))
    for query in alarm.get("Metrics", []):
        found += query.get("MetricStat", {}).get("Metric", {}).get("Dimensions", [])
    return {d["Name"]: d["Value"] for d in found}


def _is_scaling_signal(alarm: dict) -> bool:
    """Auto scaling drives itself with alarms: its "low" alarm fires whenever load is light, which is normal.
    An alarm whose only actions are scaling policies says nothing about health."""
    actions = alarm.get("AlarmActions", [])
    return bool(actions) and all(":autoscaling:" in action for action in actions)


def _target(dimensions: dict[str, str], facts: Facts, target_group_owner: dict[str, str]) -> str | None:
    """The resource an alarm is about, most specific first."""
    if {"ClusterName", "ServiceName"} <= dimensions.keys():
        return facts.alarm_targets.get(("Service", f"{dimensions['ClusterName']}/{dimensions['ServiceName']}"))
    if "TargetGroup" in dimensions and dimensions["TargetGroup"] in target_group_owner:
        return target_group_owner[dimensions["TargetGroup"]]
    for name in ("InstanceId", "DBInstanceIdentifier", "QueueName", "LoadBalancer"):
        if name in dimensions and (name, dimensions[name]) in facts.alarm_targets:
            return facts.alarm_targets[name, dimensions[name]]
    return None


def alarms(ctx: Context, resources: dict[str, Resource], facts: Facts) -> list[str]:
    """Attaches every firing CloudWatch alarm to the resource it watches. Returns the names of those that match
    no collected resource (a Lambda function, an account-wide metric, a composite alarm). Alarms that only
    drive auto scaling are left out altogether."""
    service_of = {tg: service for service, tgs in facts.service_target_groups.items() for tg in tgs}
    # A target group's alarm belongs to the service behind it, or else to its load balancer.
    target_group_owner = {
        tg.rsplit(":", 1)[-1]: service_of.get(tg, balancers[0])
        for tg, balancers in facts.target_group_balancers.items()
    }
    pages = (
        ctx.client("cloudwatch")
        .get_paginator("describe_alarms")
        .paginate(StateValue="ALARM", AlarmTypes=["MetricAlarm", "CompositeAlarm"])
    )
    unmatched = []
    for page in pages:
        for alarm in page.get("MetricAlarms", []):
            if _is_scaling_signal(alarm):
                continue
            target = _target(_dimensions(alarm), facts, target_group_owner)
            if target in resources:
                resources[target].alarms.append(alarm["AlarmName"])
            else:
                unmatched.append(alarm["AlarmName"])
        unmatched += [a["AlarmName"] for a in page.get("CompositeAlarms", [])]

    for resource in resources.values():
        if n := len(resource.alarms):
            resource.alarms.sort()
            worsen(resource, "warn", f"{n} alarm{'' if n == 1 else 's'} firing: {', '.join(resource.alarms)}")
    return sorted(unmatched)
