"""Builds a snapshot, once or on a schedule."""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from infraglance import access, aws, changed_by, cost, demo, health, metrics
from infraglance.collectors import COLLECTORS, Collected, Context, Facts
from infraglance.collectors.base import parallel
from infraglance.config import Config
from infraglance.links import LINKERS
from infraglance.models import Access, Connection, Cost, Exposure, Login, Resource, Snapshot
from infraglance.store import Store

log = logging.getLogger("infraglance.collect")


class CollectionFailed(Exception):
    """Nothing could be collected at all, so there is no snapshot worth saving."""


def collect_region(
    ctx: Context, with_access: bool = True, limits: dict[str, float | None] | None = None
) -> tuple[list[Resource], list[Connection], list[str], list[Exposure], list[str], bool]:
    """Every collector for one account and region, then the links between what they found and the health
    that takes more than one service to judge. Returns resources, connections, unmatched alarms, security group
    rules open to the internet, errors, and whether every resource collector answered. `limits` are the metric
    limits to judge by; None leaves metrics unread.

    One service failing (a missing permission, say) must not hide the others: it is recorded and the rest count."""
    resources, connections, errors, facts, complete = [], [], [], Facts(), True

    def run(item: tuple[str, Callable[[Context], Collected]]) -> Collected | str:
        name, collect = item
        try:
            return collect(ctx)
        except (BotoCoreError, ClientError) as e:
            log.exception("collector %s failed in %s %s", name, ctx.account, ctx.region)
            return f"{ctx.account} {ctx.region} {name}: {e}"

    for got in parallel(run, COLLECTORS.items()):
        if isinstance(got, str):
            errors.append(got)
            complete = False
            continue
        resources += got.resources
        connections += got.connections
        facts.merge(got.facts)

    for name, link in LINKERS.items():
        try:
            connections += link(ctx, facts)
        except (BotoCoreError, ClientError) as e:
            log.exception("%s failed in %s %s", name, ctx.account, ctx.region)
            errors.append(f"{ctx.account} {ctx.region} {name}: {e}")

    by_id = {r.id: r for r in resources}
    health.targets(by_id, facts)
    unmatched_alarms = []
    try:
        unmatched_alarms = health.alarms(ctx, by_id, facts)
    except (BotoCoreError, ClientError) as e:
        log.exception("alarms failed in %s %s", ctx.account, ctx.region)
        errors.append(f"{ctx.account} {ctx.region} alarms: {e}")
    if limits is not None:
        try:
            metrics.collect(ctx, resources, facts)
            for resource in resources:
                metrics.judge(resource, limits, facts.not_judged)
        except (BotoCoreError, ClientError) as e:
            log.exception("metrics failed in %s %s", ctx.account, ctx.region)
            errors.append(f"{ctx.account} {ctx.region} metrics: {e}")
    exposures = []
    if with_access:
        try:
            exposures = access.exposure(ctx, by_id, facts)
        except (BotoCoreError, ClientError) as e:
            log.exception("exposure failed in %s %s", ctx.account, ctx.region)
            errors.append(f"{ctx.account} {ctx.region} exposure: {e}")
    return resources, connections, unmatched_alarms, exposures, errors, complete


def collect_logins(
    sessions: dict[str, tuple[boto3.Session, str]], now: datetime
) -> tuple[list[Login], dict[str, int], list[str]]:
    """Every account's logins, how many roles in each account are for AWS services only, and the errors met.
    IAM is not regional, so this runs once per account."""

    def run(item: tuple[str, tuple[boto3.Session, str]]) -> tuple[list[Login], int] | str:
        name, (session, account_id) = item
        try:
            return access.logins(session, name, account_id, now)
        except (BotoCoreError, ClientError) as e:
            log.exception("logins failed for account %s", name)
            return f"{name} logins: {e}"

    got = dict(zip(sessions, parallel(run, sessions.items()), strict=True))
    found = {name: g for name, g in got.items() if not isinstance(g, str)}
    return (
        [login for logins, _ in found.values() for login in logins],
        {name: service_roles for name, (_, service_roles) in found.items()},
        [g for g in got.values() if isinstance(g, str)],
    )


def collect_cost(
    cfg: Config, sessions: dict[str, tuple[boto3.Session, str]], previous: Cost | None, now: datetime
) -> tuple[Cost | None, list[str]]:
    """The accounts' cost and the errors met getting it. Cost Explorer bills per request and its figures move
    about once a day, so the previous answer is reused until it is cost_refresh_hours old.

    If any account fails, the previous answer is kept whole: a total over some of the accounts would mislead.
    An answer that covers other accounts than the ones reachable now (one could not be signed in to last time,
    say) is read again at once, without waiting for it to age."""
    if not cfg.cost_refresh_hours or not sessions:
        return None, []
    several = len(cfg.accounts) > 1
    fresh = previous and now - previous.collected_at < timedelta(hours=cfg.cost_refresh_hours)
    if fresh and (not several or set(previous.by_account) == set(sessions)):
        return previous, []

    def run(item: tuple[str, tuple[boto3.Session, str]]) -> Cost | str:
        name, (session, _) = item
        try:
            return cost.collect(cost.client(session), cfg.group_by_tag, now)
        except (BotoCoreError, ClientError) as e:
            log.exception("cost failed for account %s", name)
            return f"{name} cost: {e}"

    got = dict(zip(sessions, parallel(run, sessions.items()), strict=True))
    errors = [g for g in got.values() if isinstance(g, str)]
    if errors:
        return previous, errors
    return (cost.per_account if several else cost.merge)(
        {name: g for name, g in got.items() if isinstance(g, Cost)}
    ), []


def collect_once(cfg: Config, previous: Snapshot | None = None) -> Snapshot:
    """A fresh snapshot. The previous one is only consulted for its cost, which is refreshed less often."""
    now = datetime.now(UTC)
    if cfg.demo:
        return demo.snapshot(now, cfg.group_by_tag)

    regions, errors, sessions, incomplete = [], [], {}, set()
    for account in cfg.accounts:
        try:
            session = aws.session_for(account)
            account_id = aws.account_id(session)
        except (BotoCoreError, ClientError) as e:
            log.exception("no credentials for account %s", account.name)
            errors.append(f"{account.name}: could not get credentials ({e})")
            incomplete.add(account.name)
            continue
        sessions[account.name] = (session, account_id)
        regions += [Context(account.name, account_id, region, cfg.group_by_tag, session) for region in account.regions]

    resources, connections, unmatched_alarms, exposures = [], [], [], []
    # Regions are independent: side by side.
    limits = metrics.limits(cfg.thresholds) if cfg.metrics else None
    collected = parallel(lambda ctx: collect_region(ctx, cfg.access, limits), regions)
    for ctx, (found, links, alarms, open_rules, failed, complete) in zip(regions, collected, strict=True):
        if not complete:
            incomplete.add(ctx.account)
        resources += found
        connections += links
        unmatched_alarms += alarms
        exposures += open_rules
        errors += failed

    if errors and not resources:
        raise CollectionFailed("; ".join(errors))
    # A connection may point outside what was collected (a queue in another account, say): it cannot be drawn.
    known = {r.id for r in resources}
    connections = [c for c in connections if c.source in known and c.target in known]
    spend, failed = collect_cost(cfg, sessions, previous.cost if previous else None, now)
    errors += failed
    who = None
    if cfg.access:
        logins, service_roles, failed = collect_logins(sessions, now)
        errors += failed
        who = Access(
            logins=logins,
            service_roles=sum(service_roles.values()),
            service_roles_by_account=service_roles,
            exposures=exposures,
        )
    return Snapshot(
        collected_at=now,
        group_by_tag=cfg.group_by_tag,
        resources=resources,
        connections=connections,
        unmatched_alarms=unmatched_alarms,
        cost=spend,
        access=who,
        errors=errors,
        incomplete=sorted(incomplete),
    )


async def run_forever(cfg: Config, store: Store) -> None:
    """Refreshes the stored snapshot every poll interval. A failed run keeps the last good snapshot."""
    while True:
        try:
            previous = await asyncio.to_thread(store.latest)
            snapshot = await asyncio.to_thread(collect_once, cfg, previous)
            await asyncio.to_thread(store.save, snapshot)
            log.info(
                "snapshot saved: %d resources, %d connections, %d errors",
                len(snapshot.resources),
                len(snapshot.connections),
                len(snapshot.errors),
            )
        except Exception:
            log.exception("collection failed; keeping the last snapshot")
        if cfg.changed_by and not cfg.demo:
            try:
                pending = await asyncio.to_thread(store.pending, datetime.now(UTC).date())
                if pending:
                    found = await asyncio.to_thread(changed_by.lookup, cfg, pending, datetime.now(UTC).date())
                    await asyncio.to_thread(store.attribute, found)
                    log.info("looked up who made %d of %d changes", sum(f[4] is not None for f in found), len(pending))
            except Exception:
                log.exception("looking up who made the day's changes failed")
        await asyncio.sleep(cfg.poll_interval_minutes * 60)
