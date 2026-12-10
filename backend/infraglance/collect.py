"""Builds a snapshot, once or on a schedule."""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from botocore.exceptions import BotoCoreError, ClientError

from infraglance import aws, demo
from infraglance.collectors import COLLECTORS, Collected, Context
from infraglance.collectors.base import parallel
from infraglance.config import Config
from infraglance.models import Snapshot
from infraglance.store import Store

log = logging.getLogger("infraglance.collect")


class CollectionFailed(Exception):
    """Nothing could be collected at all, so there is no snapshot worth saving."""


def collect_once(cfg: Config) -> Snapshot:
    now = datetime.now(UTC)
    if cfg.demo:
        return demo.snapshot(now, cfg.group_by_tag)

    resources, connections, errors = [], [], []
    for account in cfg.accounts:
        try:
            session = aws.session_for(account)
            account_id = aws.account_id(session)
        except (BotoCoreError, ClientError) as e:
            log.exception("no credentials for account %s", account.name)
            errors.append(f"{account.name}: could not get credentials ({e})")
            continue
        # Every region and service is independent, so they are read side by side. One service failing (a missing
        # permission, say) must not hide the others: it is recorded and the rest still count.
        jobs = [
            (name, collect, Context(account.name, account_id, region, cfg.group_by_tag, session))
            for region in account.regions
            for name, collect in COLLECTORS.items()
        ]

        def run(job: tuple[str, Callable[[Context], Collected], Context]) -> Collected | str:
            name, collect, ctx = job
            try:
                return collect(ctx)
            except (BotoCoreError, ClientError) as e:
                log.exception("collector %s failed in %s %s", name, ctx.account, ctx.region)
                return f"{ctx.account} {ctx.region} {name}: {e}"

        for got in parallel(run, jobs):
            if isinstance(got, str):
                errors.append(got)
            else:
                resources += got.resources
                connections += got.connections

    if errors and not resources:
        raise CollectionFailed("; ".join(errors))
    return Snapshot(
        collected_at=now, group_by_tag=cfg.group_by_tag, resources=resources, connections=connections, errors=errors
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
