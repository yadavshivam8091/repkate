"""Archiving a workflow an app section still reads from is refused, not silent."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.definition.exceptions import (
    WorkflowInUseByAppError,
)
from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
    WorkflowAdapter,
)


class FakeWorkflowRepo:
    def __init__(self) -> None:
        self.updated: list[tuple[str, str, str]] = []

    async def update(self, workflow_id: str, account_id: str, **values: Any) -> Any:
        self.updated.append((workflow_id, account_id, str(values.get("status"))))
        return SimpleNamespace(id=workflow_id)


class FakeAppSections:
    """Stands in for `WorkflowAppService.sections_using_workflow`."""

    def __init__(self, rows: list[tuple[str, str, str]]) -> None:
        self.rows = rows
        self.asked: list[tuple[str, str]] = []

    async def sections_using_workflow(
        self, workflow_id: str, account_id: str
    ) -> list[tuple[str, str, str]]:
        self.asked.append((workflow_id, account_id))
        return self.rows


def _adapter(workflows: FakeWorkflowRepo, sections: Any) -> WorkflowAdapter:
    return WorkflowAdapter(
        workflows,
        SimpleNamespace(),
        app_sections_provider=(lambda: sections),
    )


@pytest.mark.asyncio
async def test_archives_when_no_section_uses_it() -> None:
    workflows = FakeWorkflowRepo()
    sections = FakeAppSections([])
    adapter = _adapter(workflows, sections)

    await adapter.archive(account_id="acc_1", workflow_id="wf_1", caller=SimpleNamespace())

    assert workflows.updated == [("wf_1", "acc_1", "archived")]
    assert sections.asked == [("wf_1", "acc_1")]


@pytest.mark.asyncio
async def test_refuses_and_names_the_sections() -> None:
    workflows = FakeWorkflowRepo()
    sections = FakeAppSections(
        [
            ("sec_1", "Open requests", "Service Requests"),
            ("sec_2", "Overdue", "Billing"),
        ]
    )
    adapter = _adapter(workflows, sections)

    with pytest.raises(WorkflowInUseByAppError) as excinfo:
        await adapter.archive(
            account_id="acc_1", workflow_id="wf_1", caller=SimpleNamespace()
        )

    message = str(excinfo.value)
    assert "2 sections" in message
    assert "'Open requests' in 'Service Requests'" in message
    assert "'Overdue' in 'Billing'" in message
    # The refusal has to be total: a partial archive is the failure it prevents.
    assert workflows.updated == []


@pytest.mark.asyncio
async def test_skips_the_check_when_nothing_is_wired() -> None:
    """Product App registers after this module, so the provider can return None.

    Skipping beats guessing: reading "not wired" as "nothing uses it" would
    archive a workflow that sections do read from.
    """
    workflows = FakeWorkflowRepo()
    adapter = _adapter(workflows, None)

    await adapter.archive(account_id="acc_1", workflow_id="wf_1", caller=SimpleNamespace())

    assert workflows.updated == [("wf_1", "acc_1", "archived")]
