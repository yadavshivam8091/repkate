"""The publish → design hook.

Two things must hold, and both are about a publish that already succeeded:
the sections backed by that workflow get queued (once per publish, not once
ever), and a broken subscriber cannot turn a live workflow into a failed one.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_app_service.spec.worker import WorkflowPublishedAdapter
from repkate_backend.modules.workflow_service.orchestration.service import (
    WorkflowLifecycleService,
)


class FakeQueue:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any], str]] = []

    async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
        self.published.append((stream, message, idempotency_key))
        return "msg_1"


class FakeRepo:
    async def sections_for_workflow(self, workflow_id: str) -> list[tuple[str, str, str]]:
        return [("pasec_1", "acc_1", "Filings"), ("pasec_2", "acc_2", "Invoices")]


async def test_every_section_backed_by_the_workflow_is_queued() -> None:
    queue = FakeQueue()
    adapter = WorkflowPublishedAdapter(queue, FakeRepo())  # type: ignore[arg-type]

    await adapter.workflow_published(
        account_id="acc_1", workflow_id="wf_1", workflow_version_id="wfv_9"
    )

    assert [message["section_id"] for _, message, _ in queue.published] == ["pasec_1", "pasec_2"]
    # The section's own account wins: one workflow can back sections in several.
    assert queue.published[1][1]["account_id"] == "acc_2"
    assert queue.published[0][1]["section_name"] == "Filings"


async def test_a_republish_is_not_deduped_as_a_retry() -> None:
    queue = FakeQueue()
    adapter = WorkflowPublishedAdapter(queue, FakeRepo())  # type: ignore[arg-type]

    await adapter.workflow_published(
        account_id="acc_1", workflow_id="wf_1", workflow_version_id="wfv_9"
    )
    await adapter.workflow_published(
        account_id="acc_1", workflow_id="wf_1", workflow_version_id="wfv_10"
    )

    keys = [key for _, _, key in queue.published]
    assert keys[0] == "design:pasec_1:wfv_9"
    # Same section, new version — a different key, or the second publish would
    # be swallowed as a duplicate and the app would keep the stale spec.
    assert keys[2] == "design:pasec_1:wfv_10"
    assert len(set(keys)) == 4


class BrokenSubscriber:
    async def workflow_published(self, **_: object) -> None:
        raise RuntimeError("queue is down")


async def test_a_broken_subscriber_never_fails_a_completed_publish() -> None:
    service = WorkflowLifecycleService(
        readiness=object(),  # type: ignore[arg-type]
        post_provision=object(),  # type: ignore[arg-type]
        workflows=object(),  # type: ignore[arg-type]
    )
    service.set_published(BrokenSubscriber())

    # The workflow is live by the time this runs; raising here would report the
    # opposite of what happened.
    await service._announce("acc_1", "wf_1", "wfv_9")  # noqa: SLF001
