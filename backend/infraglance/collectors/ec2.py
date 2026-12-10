"""EC2 instances. Terminated instances are left out: AWS lists them for about an hour after they are gone."""

from infraglance.collectors.base import Collected, Context, tag_dict
from infraglance.models import Health

_HEALTH: dict[str, Health] = {
    "running": "ok",
    "pending": "warn",
    "shutting-down": "warn",
    "stopping": "off",
    "stopped": "off",
}


def collect(ctx: Context) -> Collected:
    ec2 = ctx.client("ec2")
    # Status checks exist for running instances only. "impaired" means AWS itself sees the instance failing.
    failing = {
        s["InstanceId"]: [
            name
            for name, key in (("instance", "InstanceStatus"), ("system", "SystemStatus"))
            if s[key]["Status"] == "impaired"
        ]
        for s in ec2.get_paginator("describe_instance_status").paginate().search("InstanceStatuses[]")
    }
    out = Collected()
    for i in ec2.get_paginator("describe_instances").paginate().search("Reservations[].Instances[]"):
        state = i["State"]["Name"]
        if state == "terminated":
            continue
        tags = tag_dict(i.get("Tags"))
        arn = f"arn:aws:ec2:{ctx.region}:{ctx.account_id}:instance/{i['InstanceId']}"
        out.facts.instances[i["InstanceId"]] = arn
        out.facts.alarm_targets["InstanceId", i["InstanceId"]] = arn
        checks = failing.get(i["InstanceId"], [])
        out.facts.security_groups[arn] = [g["GroupId"] for g in i.get("SecurityGroups", [])]
        out.resources.append(
            ctx.resource(
                id=arn,
                type="ec2",
                name=tags.get("Name") or i["InstanceId"],
                health="bad" if checks else _HEALTH.get(state, "warn"),
                status=f"{state.capitalize()} · {i['InstanceType']}",
                issue=f"Failing the {' and '.join(checks)} status check" if checks else None,
                tags=tags,
                details={
                    "instance_id": i["InstanceId"],
                    "instance_type": i["InstanceType"],
                    "private_ip": i.get("PrivateIpAddress", ""),
                    "public_ip": i.get("PublicIpAddress", ""),
                    "vpc": i.get("VpcId", ""),
                },
            )
        )
    return out
