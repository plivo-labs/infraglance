"""Load balancers (application, network and gateway), with their target groups and target health."""

from infraglance.collectors.base import Collected, Context, batches, parallel, tag_dict
from infraglance.models import Health

_TYPE = {"application": "alb", "network": "nlb", "gateway": "gwlb"}
_HEALTH: dict[str, Health] = {"active": "ok", "provisioning": "warn", "active_impaired": "warn", "failed": "bad"}


def collect(ctx: Context) -> Collected:
    elb = ctx.client("elbv2")
    balancers = list(elb.get_paginator("describe_load_balancers").paginate().search("LoadBalancers[]"))

    tags: dict[str, dict[str, str]] = {}
    for arns in batches([b["LoadBalancerArn"] for b in balancers], 20):  # describe_tags takes at most 20
        for described in elb.describe_tags(ResourceArns=arns)["TagDescriptions"]:
            tags[described["ResourceArn"]] = tag_dict(described.get("Tags"))

    out = Collected()
    for b in balancers:
        state = b["State"]["Code"]
        scheme = b.get("Scheme", "")  # gateway load balancers have no scheme
        label = state.replace("_", " ").capitalize()
        arn = b["LoadBalancerArn"]
        out.facts.alarm_targets["LoadBalancer", arn.split(":loadbalancer/")[-1]] = arn
        out.resources.append(
            ctx.resource(
                id=arn,
                type=_TYPE.get(b["Type"], b["Type"]),
                name=b["LoadBalancerName"],
                health=_HEALTH.get(state, "warn"),
                status=f"{label} · {scheme}" if scheme else label,
                tags=tags.get(arn, {}),
                details={"scheme": scheme, "dns_name": b.get("DNSName", ""), "vpc": b.get("VpcId", "")},
                created_at=b.get("CreatedTime"),
            )
        )

    # Only target groups a load balancer forwards to matter: the rest receive no traffic.
    groups = [
        g
        for g in elb.get_paginator("describe_target_groups").paginate().search("TargetGroups[]")
        if g["LoadBalancerArns"]
    ]

    def states(group: dict) -> list[tuple[str, str]]:
        found = elb.describe_target_health(TargetGroupArn=group["TargetGroupArn"])["TargetHealthDescriptions"]
        return [(t["Target"]["Id"], t["TargetHealth"]["State"]) for t in found]

    for g, found in zip(groups, parallel(states, groups), strict=True):  # one call per target group
        out.facts.target_group_balancers[g["TargetGroupArn"]] = g["LoadBalancerArns"]
        out.facts.target_group_types[g["TargetGroupArn"]] = g["TargetType"]
        out.facts.target_states[g["TargetGroupArn"]] = found
    return out
