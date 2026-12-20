"""Application lifespan: startup and shutdown orchestration. Configures logging on startup, launches module workers, and cancels them on"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from repkate_backend.core.config import get_settings
from repkate_backend.core.logging import configure_logging, get_logger

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage startup/shutdown for the application."""
    configure_logging(get_settings())
    log = get_logger("lifespan")

    modules = getattr(app.state, "modules", [])
    worker_count = sum(len(m.workers()) for m in modules)
    log.info("startup", modules=len(modules), workers_available=worker_count)

    for module in modules:
        await module.startup()

    workers = [worker for module in modules for worker in module.workers()]
    tasks = [asyncio.create_task(worker.run()) for worker in workers]

    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        for module in reversed(modules):
            await module.shutdown()
        log.info("shutdown")
