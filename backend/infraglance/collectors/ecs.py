"""ECS services, across every cluster."""

from infraglance.collectors.base import Collected, Context, batches, parallel, tag_dict
from infraglance.models import Health


def _health(running: int, desired: int) -> Health:
    if desired == 0:
        return "off"
    if running >= desired:
        return "ok"
    return "bad" if running == 0 else "warn"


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
                out.facts.target_groups[s["serviceArn"]] = target_groups
            out.resources.append(
                ctx.resource(
                    id=s["serviceArn"],
                    type="ecs",
                    name=s["serviceName"],
                    health=_health(running, desired),
                    status=f"{running} of {desired} tasks running",
                    tags=tag_dict(s.get("tags"), "key", "value"),
                    details={"cluster": s["clusterArn"].rsplit("/", 1)[-1], "launch_type": s.get("launchType", "")},
                )
            )
    return out
