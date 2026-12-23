"""Who added or removed a resource: the CloudTrail event behind each change in the history.

CloudTrail keeps 90 days of management events in every account without a trail being set up, and answers
`LookupEvents` for free. Only resources the history has already seen appear or go away are looked up, so a quiet
day makes no calls at all.

Each service names its resources differently in CloudTrail (an instance ID, a queue URL, a service's name when it
is created and its ARN when it is deleted), so a change is looked up under every name it may carry."""

import json
import logging
from datetime import UTC, date, datetime, time, timedelta

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from infraglance import aws
from infraglance.config import Config
from infraglance.models import Actor, Change

log = logging.getLogger(__name__)

# What creates and what deletes each type. Restores and read replicas create databases too.
CREATED = {
    "ec2": {"RunInstances"},
    "ecs": {"CreateService"},
    "sqs": {"CreateQueue"},
    "rds": {
        "CreateDBInstance",
        "CreateDBInstanceReadReplica",
        "RestoreDBInstanceFromDBSnapshot",
        "RestoreDBInstanceFromS3",
        "RestoreDBInstanceToPointInTime",
    },
    "alb": {"CreateLoadBalancer"},
    "nlb": {"CreateLoadBalancer"},
    "gwlb": {"CreateLoadBalancer"},
}
DELETED = {
    "ec2": {"TerminateInstances"},
    "ecs": {"DeleteService"},
    "sqs": {"DeleteQueue"},
    "rds": {"DeleteDBInstance"},
    "alb": {"DeleteLoadBalancer"},
    "nlb": {"DeleteLoadBalancer"},
    "gwlb": {"DeleteLoadBalancer"},
}

MAX_PER_RUN = 60  # LookupEvents allows 2 calls a second; a day with more changes is finished on later runs
SSO_ROLE = "AWSReservedSSO_"
# Throttling is the usual failure: wait and try again rather than give up on the change.
_RETRIES = BotoConfig(retries={"mode": "adaptive", "max_attempts": 8})


def region(change: Change) -> str | None:
    """The region in the change's ARN; None if its id is not an ARN."""
    parts = change.id.split(":")
    return parts[3] if len(parts) > 5 and parts[0] == "arn" else None


def names(change: Change) -> list[str]:
    """Every name CloudTrail may file the resource under."""
    parts = change.id.split(":")
    if change.type == "ec2":
        return [change.id.rsplit("/", 1)[-1]]  # arn:...:instance/i-0abc -> i-0abc
    if change.type == "sqs" and len(parts) > 5:  # arn:aws:sqs:region:account:name -> the queue's URL
        return [f"https://sqs.{parts[3]}.amazonaws.com/{parts[4]}/{parts[5]}"]
    if change.type == "rds":
        return [change.name]
    return [change.id, change.name]  # services and load balancers: the ARN on some events, the name on others


def actor(event: dict) -> Actor:
    """Who is behind one event of LookupEvents."""
    detail = json.loads(event.get("CloudTrailEvent") or "{}")
    who = detail.get("userIdentity", {})
    kind, issuer = who.get("type"), who.get("sessionContext", {}).get("sessionIssuer", {}).get("userName", "")
    base = {"at": event["EventTime"], "event": event["EventName"]}
    if who.get("invokedBy") and kind in ("AssumedRole", "AWSService"):
        return Actor(kind="service", name=who["invokedBy"], **base)
    if kind == "AssumedRole" and issuer.startswith(SSO_ROLE):
        # AWSReservedSSO_<permission set>_<hash>; the session is named after the person
        permission_set = issuer.removeprefix(SSO_ROLE).rsplit("_", 1)[0]
        return Actor(kind="person", name=event.get("Username") or who.get("arn", "?"), via=permission_set, **base)
    if kind == "AssumedRole":
        return Actor(kind="role", name=issuer or who.get("arn", "?"), **base)
    if kind == "IAMUser":
        return Actor(kind="user", name=who.get("userName") or event.get("Username", "?"), **base)
    if kind == "Root":
        return Actor(kind="root", name="root", **base)
    return Actor(kind="role", name=event.get("Username") or who.get("arn", "?"), **base)


def find(client, change: Change, added: bool, since: datetime) -> Actor | None:
    """The newest event since `since` that created (or deleted) the resource; None if CloudTrail has none."""
    wanted = (CREATED if added else DELETED).get(change.type, set())
    if not wanted:
        return None
    paginator = client.get_paginator("lookup_events")
    found = []
    for name in names(change):
        pages = paginator.paginate(
            LookupAttributes=[{"AttributeKey": "ResourceName", "AttributeValue": name}], StartTime=since
        )
        found += [e for page in pages for e in page.get("Events", []) if e.get("EventName") in wanted]
        if found:
            break
    return actor(max(found, key=lambda e: e["EventTime"])) if found else None


def lookup(cfg: Config, pending: list[tuple[date, str, bool, Change, date]], today: date) -> list[tuple]:
    """Who made each pending change, as (day, account, added, change id, actor or None, final).

    `pending` is (day, account, added, change, since): the change was seen on `day` and was not there on `since`,
    the day recorded before it. `final` is True when an empty answer should stand: the change is from before
    today, so CloudTrail has had its quarter of an hour to catch up. Accounts CloudTrail refuses are skipped."""
    accounts = {a.name: a for a in cfg.accounts}
    sessions: dict[str, boto3.Session | None] = {}
    clients: dict[tuple[str, str], object] = {}
    out = []
    for day, account, added, change, since in pending[:MAX_PER_RUN]:
        where = region(change)
        if account not in accounts or where is None:
            out.append((day, account, added, change.id, None, True))
            continue
        if account not in sessions:
            try:
                sessions[account] = aws.session_for(accounts[account])
            except (BotoCoreError, ClientError):
                log.exception("no credentials to look up changes in account %s", account)
                sessions[account] = None
        if sessions[account] is None:
            continue
        key = (account, where)
        if key not in clients:
            clients[key] = sessions[account].client("cloudtrail", region_name=where, config=_RETRIES)
        start = datetime.combine(since, time(), UTC) - timedelta(hours=1)
        try:
            who = find(clients[key], change, added, start)
        except ClientError as e:
            if e.response["Error"]["Code"] in ("AccessDeniedException", "AccessDenied"):
                log.warning("CloudTrail refused account %s (cloudtrail:LookupEvents is needed); skipping it", account)
                sessions[account] = None
                continue
            log.exception("looking up %s in %s %s failed", change.name, account, where)
            continue
        except BotoCoreError:
            log.exception("looking up %s in %s %s failed", change.name, account, where)
            continue
        out.append((day, account, added, change.id, who, who is not None or day < today))
    return out
