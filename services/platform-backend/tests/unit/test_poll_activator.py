"""Poll triggers must reach the `poll_source` table the engine's poller reads.

The table, the model and the poller all existed; nothing wrote a row. A polling
workflow published successfully and then never fired — silently, because a
workflow with no schedule looks the same as one whose poll source was never
created.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.definition.schemas import WorkflowJson
from repkate_backend.modules.workflow_service.triggering.poll_activator import (
    MIN_INTERVAL_SEC,
    PollActivator,
)


class _Store:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.kept: list[list[str]] = []
        self.deactivated: list[str] = []

    async def upsert(self, **kw: Any) -> None:
        self.rows.append(kw)

    async def deactivate_missing(
        self, *, account_id: str, workflow_id: str, keep_refs: list[str]
    ) -> None:
        self.kept.append(keep_refs)

    async def deactivate_for_workflow(self, *, account_id: str, workflow_id: str) -> None:
        self.deactivated.append(workflow_id)


def _doc(triggers: list[dict[str, Any]]) -> WorkflowJson:
    return WorkflowJson.model_validate({
        "schemaVersion": "workflow.v1",
        "workflowId": "wf_1",
        "version": "1.0.0",
        "steps": [{"id": "s1", "capabilityRef": "connector.shopify.get_products", "input": {}}],
        "triggers": triggers,
    })


POLL = {
    "id": "t1",
    "capabilityRef": "connector.shopify.new_order",
    "input": {"interval_sec": 300, "dedupe_key_path": "order_id", "connection_id": "conn_1"},
}


@pytest.mark.asyncio
async def test_a_poll_trigger_becomes_a_poll_source() -> None:
    store = _Store()
    await PollActivator(store).activate(
        account_id="acct_1", workflow_id="wf_1", trigger=_doc([POLL]).poll_triggers,
        workflow_json=_doc([POLL]),
    )

    assert len(store.rows) == 1
    row = store.rows[0]
    assert row["capability_ref"] == "connector.shopify.new_order"
    assert row["interval_sec"] == 300
    assert row["dedupe_key_path"] == "order_id"
    assert row["connection_id"] == "conn_1"


@pytest.mark.asyncio
async def test_the_cron_trigger_is_not_a_poll_source() -> None:
    """`scheduler` owns cron; polling it too would run the workflow twice."""
    cron = {
        "id": "t_cron",
        "capabilityRef": "logic.schedule.cron",
        "input": {"cron_expression": "0 9 * * *", "timezone": "Asia/Kolkata"},
    }
    doc = _doc([cron])

    assert doc.poll_triggers == []
    store = _Store()
    await PollActivator(store).activate(
        account_id="a", workflow_id="wf_1", trigger=doc.poll_triggers, workflow_json=doc
    )
    assert store.rows == []


@pytest.mark.asyncio
async def test_a_too_eager_interval_is_clamped_not_rejected() -> None:
    """A 5-second poll is an authoring slip, not a reason to fail the publish —
    but it must not be honoured against someone else's rate limit."""
    trigger = {**POLL, "input": {**POLL["input"], "interval_sec": 5}}
    store = _Store()
    doc = _doc([trigger])

    await PollActivator(store).activate(
        account_id="a", workflow_id="wf_1", trigger=doc.poll_triggers, workflow_json=doc
    )

    assert store.rows[0]["interval_sec"] == MIN_INTERVAL_SEC


@pytest.mark.asyncio
async def test_a_removed_trigger_stops_polling() -> None:
    """Republishing without a trigger must pause its source.

    Otherwise the old row keeps firing runs for a workflow that no longer
    declares it — the worst kind of leftover, because nothing points at it.
    """
    store = _Store()
    doc = _doc([POLL])
    await PollActivator(store).activate(
        account_id="a", workflow_id="wf_1", trigger=doc.poll_triggers, workflow_json=doc
    )

    assert store.kept == [["connector.shopify.new_order"]]


@pytest.mark.asyncio
async def test_no_store_is_not_a_crash() -> None:
    """Local runs without the repository wired must still publish."""
    doc = _doc([POLL])
    await PollActivator(None).activate(
        account_id="a", workflow_id="wf_1", trigger=doc.poll_triggers, workflow_json=doc
    )
