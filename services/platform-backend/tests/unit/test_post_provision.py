"""Post-provision steps: trigger activation and its undo.

Generic over `TRIGGER_ACTIVATORS`, not hardcoded to the scheduler — a second
trigger type should be a registry entry and nothing else.
"""

from __future__ import annotations

import pytest

from repkate_backend.modules.workflow_service.definition.schemas import WorkflowJson
from repkate_backend.modules.workflow_service.orchestration.activation import PostProvision

_BASE = {
    "schemaVersion": "workflow.v1",
    "workflowId": "wf_1",
    "version": "1.0.0",
    "name": "W",
    "steps": [
        {"id": "s", "kind": "human", "substeps": [{"id": "s", "type": "human.approval"}]}
    ],
}


def _doc(**over) -> WorkflowJson:
    return WorkflowJson.model_validate({**_BASE, **over})


class _Activator:
    def __init__(self, *, fail_undo: bool = False) -> None:
        self.activated: list[str] = []
        self.cancelled: list[str] = []
        self._fail_undo = fail_undo

    async def activate(self, *, account_id, workflow_id, trigger, workflow_json):
        self.activated.append(workflow_id)

    async def cancel_schedules_for_workflow(self, *, account_id, workflow_id):
        if self._fail_undo:
            raise RuntimeError("scheduler unreachable")
        self.cancelled.append(workflow_id)


_SCHEDULE = {"cron_expression": "0 7 * * *", "timezone": "UTC"}


def test_declares_triggers_is_false_without_one() -> None:
    """Lets the caller skip the step entirely rather than emit one that does nothing."""
    post = PostProvision({"scheduler": _Activator()})  # type: ignore[dict-item]
    assert post.declares_triggers(_doc()) is False
    assert post.declares_triggers(_doc(scheduler=_SCHEDULE)) is True


@pytest.mark.asyncio
async def test_run_activates_only_declared_triggers() -> None:
    activator = _Activator()
    post = PostProvision({"scheduler": activator})  # type: ignore[dict-item]

    await post.run(account_id="acct_1", workflow_id="wf_1", workflow_json=_doc())
    assert activator.activated == []

    await post.run(
        account_id="acct_1", workflow_id="wf_1", workflow_json=_doc(scheduler=_SCHEDULE)
    )
    assert activator.activated == ["wf_1"]


@pytest.mark.asyncio
async def test_undo_is_best_effort_across_activators() -> None:
    """One failing activator must not strand the others: the caller is already on a
    failure path, so stopping early leaves MORE behind, not less."""
    broken, working = _Activator(fail_undo=True), _Activator()
    post = PostProvision({"scheduler": broken, "webhook": working})  # type: ignore[dict-item]

    await post.undo(account_id="acct_1", workflow_id="wf_1")

    assert working.cancelled == ["wf_1"]
