from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import pytest

from repkate_backend.core.base import BaseWorker
from repkate_backend.shared.messaging.adapters.memory import InMemoryQueueAdapter
from repkate_backend.shared.messaging.streams import RUNTIME_DEADLETTER


async def wait_for(predicate: Callable[[], bool], *, timeout_sec: float = 1.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout_sec
    while asyncio.get_running_loop().time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("Timed out waiting for condition")


class RecordingWorker(BaseWorker):
    stream = "test:jobs"
    group = "test_group"
    idle_sleep_sec = 0.01
    lease_sec = 1

    def __init__(self, queue: InMemoryQueueAdapter, *, fail_times: int = 0) -> None:
        super().__init__(queue)
        self.fail_times = fail_times
        self.handled: list[dict[str, Any]] = []
        self.attempts = 0

    async def handle(self, message: dict[str, Any]) -> None:
        self.attempts += 1
        self.handled.append(message)
        if self.attempts <= self.fail_times:
            raise RuntimeError("planned failure")


class FlakyClaimQueue(InMemoryQueueAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.claim_calls = 0

    async def claim(
        self, stream: str, group: str, consumer: str, lease_sec: int
    ) -> dict[str, Any] | None:
        self.claim_calls += 1
        if self.claim_calls == 1:
            raise TimeoutError("planned transport timeout")
        return await super().claim(stream, group, consumer, lease_sec)


@pytest.mark.asyncio
async def test_worker_acks_successful_message() -> None:
    queue = InMemoryQueueAdapter()
    await queue.publish("test:jobs", {"runId": "run_123"}, "idem-1")
    worker = RecordingWorker(queue)

    task = asyncio.create_task(worker.run())
    try:
        await wait_for(lambda: len(worker.handled) == 1)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert worker.handled == [{"runId": "run_123"}]
    assert await queue.claim("test:jobs", "test_group", "consumer", 1) is None


@pytest.mark.asyncio
async def test_worker_retries_failed_message_then_acks_success() -> None:
    queue = InMemoryQueueAdapter()
    await queue.publish("test:jobs", {"runId": "run_123"}, "idem-1")
    worker = RecordingWorker(queue, fail_times=1)

    task = asyncio.create_task(worker.run())
    try:
        await wait_for(lambda: worker.attempts == 2)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert worker.handled == [{"runId": "run_123"}, {"runId": "run_123"}]
    assert await queue.claim("test:jobs", "test_group", "consumer", 1) is None


@pytest.mark.asyncio
async def test_worker_recovers_after_queue_claim_timeout() -> None:
    queue = FlakyClaimQueue()
    await queue.publish("test:jobs", {"runId": "run_123"}, "idem-1")
    worker = RecordingWorker(queue)

    task = asyncio.create_task(worker.run())
    try:
        await wait_for(lambda: len(worker.handled) == 1)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert queue.claim_calls >= 2
    assert worker.handled == [{"runId": "run_123"}]


@pytest.mark.asyncio
async def test_worker_deadletters_after_max_attempts() -> None:
    queue = InMemoryQueueAdapter()
    await queue.publish("test:jobs", {"runId": "run_123"}, "idem-1")
    worker = RecordingWorker(queue, fail_times=99)
    worker.max_attempts = 2

    task = asyncio.create_task(worker.run())
    try:
        await wait_for(lambda: worker.attempts == 2)
        await wait_for(lambda: len(queue._streams.get(RUNTIME_DEADLETTER, [])) == 1)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert await queue.claim("test:jobs", "test_group", "consumer", 1) is None
