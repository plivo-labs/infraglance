"""Builds a snapshot, once or on a schedule."""

import asyncio
import logging
from datetime import UTC, datetime

from infraglance import demo
from infraglance.collectors import COLLECTORS, Context
from infraglance.config import Config
from infraglance.models import Snapshot
from infraglance.store import Store

log = logging.getLogger("infraglance.collect")


def collect_once(cfg: Config) -> Snapshot:
    now = datetime.now(UTC)
    if cfg.demo:
        return demo.snapshot(now, cfg.group_by_tag)
    resources, connections = [], []
    for account in cfg.accounts:
        for region in account.regions:
            ctx = Context(account=account, region=region, group_by_tag=cfg.group_by_tag)
            for collector in COLLECTORS:
                got = collector.collect(ctx)
                resources += got.resources
                connections += got.connections
    return Snapshot(collected_at=now, group_by_tag=cfg.group_by_tag, resources=resources, connections=connections)


async def run_forever(cfg: Config, store: Store) -> None:
    """Refreshes the stored snapshot every poll interval. A failed run keeps the last good snapshot."""
    while True:
        try:
            snapshot = await asyncio.to_thread(collect_once, cfg)
            await asyncio.to_thread(store.save, snapshot)
            log.info("snapshot saved: %d resources, %d connections", len(snapshot.resources), len(snapshot.connections))
        except Exception:
            log.exception("collection failed; keeping the last snapshot")
        await asyncio.sleep(cfg.poll_interval_minutes * 60)
