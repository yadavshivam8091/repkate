"""The worker on task queue `agent`.

One queue of its own, not the engine's: a model call takes seconds to minutes, and
sharing a queue with connector steps would let a slow agent starve ordinary runs.
"""

from __future__ import annotations

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from . import config
from .activities import ALL
from .workflow import AgentRunWorkflow

log = logging.getLogger(__name__)


async def main() -> None:
    client = await Client.connect(config.TEMPORAL_ADDRESS, namespace=config.TEMPORAL_NAMESPACE)
    log.info("agent worker starting on task queue %r", config.TASK_QUEUE)
    async with Worker(
        client,
        task_queue=config.TASK_QUEUE,
        workflows=[AgentRunWorkflow],
        activities=ALL,
    ):
        await asyncio.Future()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
