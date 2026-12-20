"""WorkflowAccessReader: live home for authz's workflow access reads."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.definition.access_reader import WorkflowAccessReader
from repkate_backend.modules.workflow_service.definition.models import (
    WorkflowAccessLevel,
    WorkflowVisibility,
)


class FakeWorkflowRepo:
    def __init__(self, rows: dict[str, Any]) -> None:
        self.rows = rows

    async def get(self, workflow_id: str, account_id: str) -> Any:
        wf = self.rows.get(workflow_id)
        return wf if wf is not None and wf.account_id == account_id else None


class FakeAccessRepo:
    def __init__(self, levels: dict[tuple[str, str], WorkflowAccessLevel]) -> None:
        self.levels = levels

    async def get_access_level(
        self, workflow_id: str, membership_id: str
    ) -> WorkflowAccessLevel | None:
        return self.levels.get((workflow_id, membership_id))


@pytest.mark.asyncio
async def test_get_by_id_returns_workflow_with_visibility() -> None:
    wf = SimpleNamespace(
        id="wf_1",
        account_id="acct_1",
        created_by_user_id="usr_1",
        visibility=WorkflowVisibility.account,
    )
    reader = WorkflowAccessReader(FakeWorkflowRepo({"wf_1": wf}), FakeAccessRepo({}))  # type: ignore[arg-type]

    got = await reader.get_by_id("wf_1", account_id="acct_1")

    assert got is not None
    assert got.visibility == WorkflowVisibility.account
    assert got.created_by_user_id == "usr_1"


@pytest.mark.asyncio
async def test_get_by_id_scoped_to_account() -> None:
    wf = SimpleNamespace(id="wf_1", account_id="acct_other")
    reader = WorkflowAccessReader(FakeWorkflowRepo({"wf_1": wf}), FakeAccessRepo({}))  # type: ignore[arg-type]

    assert await reader.get_by_id("wf_1", account_id="acct_1") is None


@pytest.mark.asyncio
async def test_get_access_level_lookup() -> None:
    reader = WorkflowAccessReader(
        FakeWorkflowRepo({}),  # type: ignore[arg-type]
        FakeAccessRepo({("wf_1", "mbr_1"): WorkflowAccessLevel.editor}),
    )

    assert await reader.get_access_level("wf_1", "mbr_1") == WorkflowAccessLevel.editor
    assert await reader.get_access_level("wf_1", "mbr_x") is None
