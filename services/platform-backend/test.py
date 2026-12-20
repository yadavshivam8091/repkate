"""Publish one hardcoded runtime smoke command.

Run from this repo:

    uv run python test.py

The runtime worker is configured with BACKEND_CLIENT=memory, so workflow_json is
served from repkate-runtime-control-plane/repkate_runtime/clients/memory_backend.py.
This script only starts a run by publishing to Redis.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as redis


REDIS_URL = "redis://localhost:6379/0"
QUEUE_KEY_PREFIX = "repkate-runtime:local"
COMMAND_CHANNEL = "workflow:wf_demo:commands"
STREAM_KEY = f"{QUEUE_KEY_PREFIX}:stream:{COMMAND_CHANNEL}"

ACCOUNT_ID = "acct_01KW7MPCETNQ3EBVJPCD1QNG0R"
WORKFLOW_ID = "wf_demo"
WORKER_ID = "worker_demo"

RUN_ID = f"run_smoke_{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
EXECUTION_ID = f"exec_{RUN_ID}"
TRACE_ID = f"trace_{RUN_ID}"


class RuntimeSmokePublisher:
    def __init__(self) -> None:
        self._redis = redis.from_url(REDIS_URL, decode_responses=False)

    async def run(self) -> None:
        try:
            message_id = await self._publish_run_command()
        finally:
            await self._redis.aclose()
        print(f"published stream={STREAM_KEY} id={message_id} runId={RUN_ID}")

    async def _publish_run_command(self) -> str:
        payload: dict[str, Any] = {
            "kind": "start_run",
            "eventId": f"evt_{RUN_ID}",
            "idempotencyKey": f"idem_{RUN_ID}",
            "accountId": ACCOUNT_ID,
            "workflowId": WORKFLOW_ID,
            "workerId": WORKER_ID,
            "runId": RUN_ID,
            "executionId": EXECUTION_ID,
            "traceId": TRACE_ID,
            "workflowPackageRef": "",
            "inputJson": {
                "source": "backend_test_py",
                "message": "runtime smoke test using memory backend workflow json",
                "createdAt": datetime.now(UTC).isoformat(),
            },
        }
        message_id = await self._redis.xadd(
            STREAM_KEY,
            {
                b"payload": json.dumps(payload, separators=(",", ":"), sort_keys=True).encode(
                    "utf-8"
                ),
                b"attempt": b"1",
            },
        )
        return message_id.decode("utf-8") if isinstance(message_id, bytes) else message_id


async def main() -> None:
    await RuntimeSmokePublisher().run()


if __name__ == "__main__":
    asyncio.run(main())
