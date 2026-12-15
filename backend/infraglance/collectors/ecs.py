"""ECS services, across every cluster."""

import re

from infraglance.collectors.base import Collected, Context, batches, parallel, tag_dict
from infraglance.models import Health


def _health(running: int, desired: int) -> Health:
    if desired == 0:
        return "off"
    if running >= desired:
        return "ok"
    return "bad" if running == 0 else "warn"


def _why(service: dict) -> str | None:
    """ECS records why it could not start tasks in the service's events, newest first, as
    "(service name) was unable to place a task because ...". The service name and the closing pointer to the
    AWS docs are dropped: neither says what went wrong."""
    events = service.get("events") or []
    if not events:
        return None
    message = re.sub(r"^\(service [^)]*\) ", "", events[0]["message"])
    message = re.sub(r"\s*For more information, see .*$", "", message)
    return message[:1].upper() + message[1:]


def collect(ctx: Context) -> Collected:
    ecs = ctx.client("ecs")
    clusters = list(ecs.get_paginator("list_clusters").paginate().search("clusterArns[]"))

    def service_batches(cluster_arn: str) -> list[tuple[str, list[str]]]:
        arns = list(ecs.get_paginator("list_services").paginate(cluster=cluster_arn).search("serviceArns[]"))
        return [(cluster_arn, batch) for batch in batches(arns, 10)]  # describe_services takes at most 10

    def describe(job: tuple[str, list[str]]) -> list[dict]:
        cluster_arn, arns = job
        return ecs.describe_services(cluster=cluster_arn, services=arns, include=["TAGS"])["services"]

    # describe_services answers slowly (it carries each service's recent events), so the calls run side by side.
    jobs = [job for found in parallel(service_batches, clusters) for job in found]
    out = Collected()
    for services in parallel(describe, jobs):
        for s in services:
            running, desired = s["runningCount"], s["desiredCount"]
            target_groups = [lb["targetGroupArn"] for lb in s.get("loadBalancers", []) if lb.get("targetGroupArn")]
            if target_groups:
                out.facts.service_target_groups[s["serviceArn"]] = target_groups
            cluster = s["clusterArn"].rsplit("/", 1)[-1]
            out.facts.alarm_targets["Service", f"{cluster}/{s['serviceName']}"] = s["serviceArn"]
            out.resources.append(
                ctx.resource(
                    id=s["serviceArn"],
                    type="ecs",
                    name=s["serviceName"],
                    health=_health(running, desired),
                    status=f"{running} of {desired} tasks running",
                    issue=_why(s) if running < desired else None,
                    tags=tag_dict(s.get("tags"), "key", "value"),
                    details={"cluster": cluster, "launch_type": s.get("launchType", "")},
                    created_at=s.get("createdAt"),
                    updated_at=max(
                        (d["updatedAt"] for d in s.get("deployments", []) if d.get("updatedAt")), default=None
                    ),
                )
            )
    return out
