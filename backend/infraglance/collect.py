"""Builds a snapshot, once or on a schedule."""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from botocore.exceptions import BotoCoreError, ClientError

from infraglance import aws, demo, health
from infraglance.collectors import COLLECTORS, Collected, Context, Facts
from infraglance.collectors.base import parallel
from infraglance.config import Config
from infraglance.links import LINKERS
from infraglance.models import Connection, Resource, Snapshot
from infraglance.store import Store

log = logging.getLogger("infraglance.collect")


class CollectionFailed(Exception):
    """Nothing could be collected at all, so there is no snapshot worth saving."""


def collect_region(ctx: Context) -> tuple[list[Resource], list[Connection], list[str], list[str]]:
    """Every collector for one account and region, then the links between what they found and the health
    that takes more than one service to judge. Returns resources, connections, unmatched alarms and errors.

    One service failing (a missing permission, say) must not hide the others: it is recorded and the rest count."""
    resources, connections, errors, facts = [], [], [], Facts()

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
    return resources, connections, unmatched_alarms, errors


def collect_once(cfg: Config) -> Snapshot:
    now = datetime.now(UTC)
    if cfg.demo:
        return demo.snapshot(now, cfg.group_by_tag)

    regions, errors = [], []
    for account in cfg.accounts:
        try:
            session = aws.session_for(account)
            account_id = aws.account_id(session)
        except (BotoCoreError, ClientError) as e:
            log.exception("no credentials for account %s", account.name)
            errors.append(f"{account.name}: could not get credentials ({e})")
            continue
        regions += [Context(account.name, account_id, region, cfg.group_by_tag, session) for region in account.regions]

    resources, connections, unmatched_alarms = [], [], []
    for found, links, alarms, failed in parallel(collect_region, regions):  # regions are independent: side by side
        resources += found
        connections += links
        unmatched_alarms += alarms
        errors += failed

    if errors and not resources:
        raise CollectionFailed("; ".join(errors))
    # A connection may point outside what was collected (a queue in another account, say): it cannot be drawn.
    known = {r.id for r in resources}
    connections = [c for c in connections if c.source in known and c.target in known]
    return Snapshot(
        collected_at=now,
        group_by_tag=cfg.group_by_tag,
        resources=resources,
        connections=connections,
        unmatched_alarms=unmatched_alarms,
        errors=errors,
    )


async def run_forever(cfg: Config, store: Store) -> None:
    """Refreshes the stored snapshot every poll interval. A failed run keeps the last good snapshot."""
    while True:
        try:
            snapshot = await asyncio.to_thread(collect_once, cfg)
            await asyncio.to_thread(store.save, snapshot)
            log.info(
                "snapshot saved: %d resources, %d connections, %d errors",
                len(snapshot.resources),
                len(snapshot.connections),
                len(snapshot.errors),
            )
        except Exception:
            log.exception("collection failed; keeping the last snapshot")
        await asyncio.sleep(cfg.poll_interval_minutes * 60)
