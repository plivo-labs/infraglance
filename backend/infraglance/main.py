"""The web app: the API, the collector as a background task, and the built UI as static files.

Run with: uvicorn infraglance.main:create_app --factory"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from infraglance import __version__, config, demo
from infraglance.collect import run_forever
from infraglance.models import Day, Snapshot
from infraglance.store import Store


def create_app(cfg: config.Config | None = None) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cfg = cfg or config.load()
    store = Store(cfg.data_dir)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        collector = asyncio.create_task(run_forever(cfg, store))
        yield
        collector.cancel()
        with suppress(asyncio.CancelledError):
            await collector

    app = FastAPI(title="Infraglance", version=__version__, lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/meta")
    def meta() -> dict[str, object]:
        return {
            "version": __version__,
            "demo": cfg.demo,
            "poll_interval_minutes": cfg.poll_interval_minutes,
            "group_by_tag": cfg.group_by_tag,
            "accounts": [a.name for a in cfg.accounts],
        }

    @app.get("/api/snapshot")
    def snapshot() -> Snapshot:
        latest = store.latest()
        if latest is None:
            raise HTTPException(503, "No snapshot yet: the first collection is still running.")
        return latest

    @app.get("/api/history")
    def history() -> list[Day]:
        """One row per account per day, oldest first, for as long as history is kept."""
        if cfg.demo:
            return demo.history(datetime.now(UTC), cfg.group_by_tag)
        return store.history()

    ui = Path(os.environ.get("INFRAGLANCE_UI_DIR", "ui"))
    if ui.is_dir():  # the built frontend; absent in backend-only development
        app.mount("/", StaticFiles(directory=ui, html=True), name="ui")
    return app
