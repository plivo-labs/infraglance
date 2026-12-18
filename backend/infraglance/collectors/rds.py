"""RDS database instances (Aurora instances included)."""

from infraglance.collectors.base import Collected, Context, tag_dict
from infraglance.models import Health

_OFF = {"stopped", "stopping"}
_BAD = {
    "failed",
    "storage-full",
    "inaccessible-encryption-credentials",
    "incompatible-network",
    "incompatible-parameters",
    "incompatible-restore",
    "restore-error",
}


def _health(status: str) -> Health:
    if status == "available":
        return "ok"
    if status in _OFF:
        return "off"
    return "bad" if status in _BAD else "warn"  # anything else is a transition: backing-up, modifying, ...


def collect(ctx: Context) -> Collected:
    rds = ctx.client("rds")
    out = Collected()
    for db in rds.get_paginator("describe_db_instances").paginate().search("DBInstances[]"):
        status = db["DBInstanceStatus"]
        out.facts.alarm_targets["DBInstanceIdentifier", db["DBInstanceIdentifier"]] = db["DBInstanceArn"]
        # Aurora keeps its storage with the cluster, not the instance, and has no free-storage reading to size.
        if (size := db.get("AllocatedStorage")) and not db["Engine"].startswith("aurora"):
            out.facts.capacity[db["DBInstanceArn"], "free_storage"] = size * 2**30  # reported in GiB
        engine = f"{db['Engine']} {db.get('EngineVersion', '')}".strip()
        if port := db.get("Endpoint", {}).get("Port"):  # no endpoint yet while the instance is being created
            groups = [g["VpcSecurityGroupId"] for g in db.get("VpcSecurityGroups", [])]
            out.facts.databases[db["DBInstanceArn"]] = (groups, port)
        out.resources.append(
            ctx.resource(
                id=db["DBInstanceArn"],
                type="rds",
                name=db["DBInstanceIdentifier"],
                health=_health(status),
                status=f"{status.replace('-', ' ').capitalize()} · {engine} · {db['DBInstanceClass']}",
                tags=tag_dict(db.get("TagList")),
                details={
                    "engine": engine,
                    "instance_class": db["DBInstanceClass"],
                    "multi_az": str(db.get("MultiAZ", False)).lower(),
                    "publicly_accessible": str(db.get("PubliclyAccessible", False)).lower(),
                    "endpoint": db.get("Endpoint", {}).get("Address", ""),
                },
                created_at=db.get("InstanceCreateTime"),
            )
        )
    return out
