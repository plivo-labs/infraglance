"""Who can get into an account, and what in it can be reached from the internet.

Logins are read from IAM: the root user, IAM users and their keys, and every role that something other than an
AWS service may assume (people through single sign-on, other AWS accounts, GitHub and other identity providers).
Exposure is read from EC2: security group rules open to any address, and whether what uses them has a public
address."""

import csv
import io
import re
import time
from datetime import datetime, timedelta
from typing import Any

import boto3
from botocore.config import Config as BotoConfig

from infraglance.collectors.base import Context, Facts, parallel
from infraglance.models import Exposure, Health, Login, Resource

_BOTO = BotoConfig(retries={"mode": "standard", "total_max_attempts": 5}, connect_timeout=5, read_timeout=20)
_ADMIN = "arn:aws:iam::aws:policy/AdministratorAccess"
STALE = timedelta(days=90)  # a key this old should be rotated; a login unused this long is probably not needed

WEB = {80, 443}
SENSITIVE = {
    22: "SSH",
    23: "Telnet",
    1433: "SQL Server",
    3306: "MySQL",
    3389: "Remote Desktop",
    5432: "PostgreSQL",
    6379: "Redis",
    9200: "Elasticsearch",
    11211: "Memcached",
    27017: "MongoDB",
}


def _days(since: datetime, now: datetime) -> int:
    return (now - since).days


def _when(value: str) -> datetime | None:
    """A credential report cell: a timestamp, or N/A, no_information or not_supported."""
    return datetime.fromisoformat(value) if value[:1].isdigit() else None


def _credential_report(iam: Any) -> list[dict[str, str]]:
    """One row per user, the root user included. IAM builds the report on request and keeps it for four hours."""
    for _ in range(15):
        if iam.generate_credential_report()["State"] == "COMPLETE":
            break
        time.sleep(1)
    content = iam.get_credential_report()["Content"]
    return list(csv.DictReader(io.StringIO(content.decode())))


def _user_login(row: dict[str, str], account: str, admin: bool, now: datetime) -> Login:
    root = row["user"] == "<root_account>"
    password = row["password_enabled"] == "true" or root
    mfa = row["mfa_active"] == "true"
    keys = [n for n in ("1", "2") if row[f"access_key_{n}_active"] == "true"]
    used = [_when(row["password_last_used"])] + [_when(row[f"access_key_{n}_last_used_date"]) for n in keys]
    last_used = max((u for u in used if u), default=None)

    bad, warn = [], []
    if password and not mfa:
        bad.append("Signs in with a password and no second factor (MFA)")
    if root and keys:
        bad.append("The root user has an access key")
    for n in keys:
        rotated = _when(row[f"access_key_{n}_last_rotated"])
        if rotated and now - rotated > STALE:
            warn.append(f"Access key is {_days(rotated, now)} days old")
    if not root and (keys or password) and (last_used is None or now - last_used > STALE):
        warn.append("Not used in the last 90 days" if last_used else "No use on record")

    how = ["password" + (" with MFA" if mfa else "")] if password else []
    how += [f"{len(keys)} access key{'s' if len(keys) > 1 else ''}"] if keys else []
    return Login(
        id=row["arn"],
        kind="root" if root else "user",
        name="Root user" if root else row["user"],
        account=account,
        via=(text[:1].upper() + text[1:]) if (text := ", ".join(how)) else "No password or active key",
        admin=admin or root,
        last_used=last_used,
        health="bad" if bad else "warn" if warn else "ok" if how else "off",
        issues=bad + warn,
    )


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else [value]


def _trust(role: dict, account_id: str) -> tuple[str, list[str]] | None:
    """Who may assume a role, as (kind, descriptions), or None when only AWS services may.

    The kind is the widest door the role has: anyone, then another account, then an identity provider."""
    kinds: dict[str, list[str]] = {}
    for statement in _as_list(role["AssumeRolePolicyDocument"].get("Statement", [])):
        if statement.get("Effect") != "Allow":
            continue
        principal = statement.get("Principal", {})
        conditions = statement.get("Condition", {})
        if principal == "*" or principal.get("AWS") == "*":
            kind = "account" if conditions else "anyone"
            kinds.setdefault(kind, []).append("Any AWS account" + (", with conditions" if conditions else ""))
            continue
        for arn in _as_list(principal.get("AWS", [])):
            owner = arn.split(":")[4] if arn.startswith("arn:") else arn
            what = "whole account" if arn.endswith(":root") or not arn.startswith("arn:") else arn.split("/")[-1]
            where = "this account" if owner == account_id else f"account {owner}"
            kinds.setdefault("account", []).append(f"{what} in {where}".replace("whole account in ", "All of "))
        for provider in _as_list(principal.get("Federated", [])):
            if "/aws-reserved/sso.amazonaws.com/" in role["Arn"] or ":saml-provider/AWSSSO_" in provider:
                kinds.setdefault("sso", []).append("AWS single sign-on")
            elif provider.endswith("token.actions.githubusercontent.com"):
                subjects = [
                    s
                    for test in conditions.values()
                    for key, value in test.items()
                    if key.endswith(":sub")
                    for s in _as_list(value)
                ]
                kinds.setdefault("github", []).extend(subjects or ["Any GitHub repository"])
                if not subjects:
                    kinds.setdefault("anyone", []).append("Any GitHub repository")
            else:
                kinds.setdefault("federated", []).append(provider.split("/", 1)[-1])
    for kind in ("anyone", "account", "github", "federated", "sso"):
        if kind in kinds:
            return kind, list(dict.fromkeys(kinds[kind]))
    return None


def _role_login(iam: Any, role: dict, kind: str, who: list[str], account: str, now: datetime) -> Login:
    name = role["RoleName"]
    attached = (
        iam.get_paginator("list_attached_role_policies").paginate(RoleName=name).search("AttachedPolicies[].PolicyArn")
    )
    admin = _ADMIN in list(attached)
    last_used = iam.get_role(RoleName=name)["Role"].get("RoleLastUsed", {}).get("LastUsedDate")  # not in list_roles
    outside = kind == "account" and any("this account" not in w for w in who)

    bad, warn = [], []
    if kind == "anyone":
        bad.append("Can be assumed by anyone: the trust policy sets no limit")
    if admin and outside:
        warn.append("Another AWS account has administrator access")
    if kind != "sso" and now - role["CreateDate"] > STALE and (last_used is None or now - last_used > STALE):
        warn.append("Not used in the last 90 days" if last_used else "No use on record")

    if kind == "sso":  # AWSReservedSSO_<permission set>_<id>
        name = re.sub(r"^AWSReservedSSO_(.*)_[0-9a-f]{16}$", r"\1", name)
    shown = who[:2] + ([f"and {len(who) - 2} more"] if len(who) > 2 else [])
    return Login(
        id=role["Arn"],
        kind=kind,
        name=name,
        account=account,
        via=", ".join(shown),
        admin=admin,
        last_used=last_used,
        health="bad" if bad else "warn" if warn else "ok",
        issues=bad + warn,
    )


def logins(session: boto3.Session, account: str, account_id: str, now: datetime) -> tuple[list[Login], int]:
    """Everything that can sign in to or assume a role in one account, and how many roles are for AWS services only."""
    iam = session.client("iam", config=_BOTO)

    def user_is_admin(row: dict[str, str]) -> bool:
        if row["user"] == "<root_account>":
            return True
        pages = iam.get_paginator("list_attached_user_policies").paginate(UserName=row["user"])
        return _ADMIN in list(pages.search("AttachedPolicies[].PolicyArn"))

    rows = _credential_report(iam)
    found = [
        _user_login(row, account, admin, now) for row, admin in zip(rows, parallel(user_is_admin, rows), strict=True)
    ]

    roles = list(iam.get_paginator("list_roles").paginate().search("Roles[]"))
    open_roles = [(role, trust) for role in roles if (trust := _trust(role, account_id))]
    found += parallel(lambda item: _role_login(iam, item[0], *item[1], account, now), open_roles)
    return found, len(roles) - len(open_roles)


def _ports(rule: dict) -> tuple[str, set[int]]:
    """A rule's ports as text, and the well-known ports among them."""
    if rule["IpProtocol"] == "-1":
        return "All ports", WEB | set(SENSITIVE)
    low, high = rule.get("FromPort"), rule.get("ToPort")
    if low is None or rule["IpProtocol"] not in ("tcp", "udp"):
        return rule["IpProtocol"].upper(), set()
    text = f"{rule['IpProtocol'].upper()} {low}" + (f"–{high}" if high != low else "")
    return text, {p for p in WEB | set(SENSITIVE) if low <= p <= high}


def exposure(ctx: Context, resources: dict[str, Resource], facts: Facts) -> list[Exposure]:
    """Every security group rule that admits any address, with what uses the group and whether that is public."""
    ec2 = ctx.client("ec2")
    balancers = {r.id.split(":loadbalancer/")[-1]: r for r in resources.values() if ":loadbalancer/" in r.id}
    users: dict[str, list[tuple[str, str | None, bool, bool]]] = {}  # group -> (name, resource id, public, balancer)
    for nic in ec2.get_paginator("describe_network_interfaces").paginate().search("NetworkInterfaces[]"):
        public = bool(nic.get("Association", {}).get("PublicIp"))
        instance = facts.instances.get(nic.get("Attachment", {}).get("InstanceId", ""))
        balancer = balancers.get(nic.get("Description", "").removeprefix("ELB "))
        owner = resources.get(instance) if instance else balancer
        name = owner.name if owner else nic.get("Description") or nic["NetworkInterfaceId"]
        is_balancer = bool(balancer) or nic.get("Description", "").startswith("ELB ")
        for group in nic.get("Groups", []):
            users.setdefault(group["GroupId"], []).append((name, owner.id if owner else None, public, is_balancer))

    found = []
    for group in ec2.get_paginator("describe_security_groups").paginate().search("SecurityGroups[]"):
        for n, rule in enumerate(group.get("IpPermissions", [])):
            sources = [r["CidrIp"] for r in rule.get("IpRanges", [])] + [
                r["CidrIpv6"] for r in rule.get("Ipv6Ranges", [])
            ]
            if not {"0.0.0.0/0", "::/0"} & set(sources):
                continue
            ports, known = _ports(rule)
            using = users.get(group["GroupId"], [])
            names = list(dict.fromkeys(name for name, *_ in using))
            public = any(is_public for _, _, is_public, _ in using)
            only_balancers = all(is_balancer for *_, is_balancer in using)
            sensitive = ", ".join(SENSITIVE[p] for p in sorted(known - WEB))
            health, issue = _judge(bool(using), public, only_balancers, ports, known, sensitive)
            found.append(
                Exposure(
                    id=f"{group['GroupId']}/{n}",
                    account=ctx.account,
                    region=ctx.region,
                    group_id=group["GroupId"],
                    group_name=group.get("GroupName", group["GroupId"]),
                    ports=ports + (f" ({sensitive})" if sensitive and ports != "All ports" else ""),
                    used_by=names,
                    resources=list(dict.fromkeys(rid for _, rid, _, _ in using if rid)),
                    public=public,
                    health=health,
                    issue=issue,
                )
            )
    return found


def _judge(
    used: bool, public: bool, only_balancers: bool, ports: str, known: set[int], sensitive: str
) -> tuple[Health, str]:
    """How worrying one open rule is. Open to the world only matters if something with a public address uses it."""
    if not used:
        return "off", "Nothing uses this security group"
    web_only = bool(known) and known <= WEB and ports != "All ports"
    if not public:
        if sensitive:
            return "warn", f"{sensitive} is open to any address; nothing using it has a public address today"
        return "ok", "Open to any address, but nothing using it has a public address"
    if web_only and only_balancers:
        return "ok", "Web traffic to a load balancer, as expected"
    if sensitive and not only_balancers:
        return "bad", f"{sensitive} is reachable from the internet"
    if web_only:
        return "warn", "Web port reachable from the internet directly on an instance, not through a load balancer"
    return "warn", f"{ports} is reachable from the internet"
