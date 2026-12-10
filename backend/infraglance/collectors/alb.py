"""Load balancers (application, network and gateway)."""

from infraglance.collectors.base import Collected, Context, batches, tag_dict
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
        out.resources.append(
            ctx.resource(
                id=b["LoadBalancerArn"],
                type=_TYPE.get(b["Type"], b["Type"]),
                name=b["LoadBalancerName"],
                health=_HEALTH.get(state, "warn"),
                status=f"{label} · {scheme}" if scheme else label,
                tags=tags.get(b["LoadBalancerArn"], {}),
                details={"scheme": scheme, "dns_name": b.get("DNSName", ""), "vpc": b.get("VpcId", "")},
            )
        )
    return out
