"""Connections between resources of different services, built after every collector in a region has run.

A connection is either wired in AWS configuration (a load balancer's targets) or inferred from what is allowed
(a security group rule). Inferred ones are marked, because being allowed to connect is not proof of traffic."""

from collections.abc import Callable

from infraglance.collectors.base import Context, Facts
from infraglance.models import Connection


def load_balancers(_ctx: Context, facts: Facts) -> list[Connection]:
    """Load balancer -> the ECS services, or else the instances, behind its target groups."""
    service_of = {tg: service for service, tgs in facts.service_target_groups.items() for tg in tgs}
    pairs = set()
    for tg, balancers in facts.target_group_balancers.items():
        if tg in service_of:
            # An ECS service registers its tasks itself, so the service is the target. Listing the instances its
            # tasks happen to run on would only add noise.
            targets = [service_of[tg]]
        elif facts.target_group_types.get(tg) == "instance":
            targets = [facts.instances[t] for t, _ in facts.target_states.get(tg, []) if t in facts.instances]
        else:
            targets = []
        pairs |= {(lb, t) for lb in balancers for t in targets}
    return [Connection(source=lb, target=t, label="routes traffic to") for lb, t in sorted(pairs)]


def security_groups(ctx: Context, facts: Facts) -> list[Connection]:
    """Resource -> database, when the database's security group admits the resource's group on the database port.

    Rules that admit an address range (a whole VPC, say) are not followed: they do not name who connects."""
    group_ids = sorted({g for groups, _ in facts.databases.values() for g in groups})
    if not group_ids:
        return []
    rules = {
        g["GroupId"]: g["IpPermissions"]
        for g in ctx.client("ec2").describe_security_groups(GroupIds=group_ids)["SecurityGroups"]
    }

    def admitted(db_groups: list[str], port: int) -> set[str]:
        return {
            pair["GroupId"]
            for group in db_groups
            for rule in rules.get(group, [])
            if rule["IpProtocol"] == "-1" or rule.get("FromPort", 0) <= port <= rule.get("ToPort", 65535)
            for pair in rule.get("UserIdGroupPairs", [])
        }

    out = []
    for db, (db_groups, port) in facts.databases.items():
        allowed = admitted(db_groups, port)
        out += [
            Connection(source=resource, target=db, label=f"allowed to connect on port {port}", inferred=True)
            for resource, groups in facts.security_groups.items()
            if resource != db and allowed.intersection(groups)
        ]
    return out


LINKERS: dict[str, Callable[[Context, Facts], list[Connection]]] = {
    "load balancer links": load_balancers,
    "security group links": security_groups,
}
