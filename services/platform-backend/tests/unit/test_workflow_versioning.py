"""Unit tests for immutable workflow versioning + lineage (#9)."""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.definition.models import Workflow, WorkflowVersion
from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
    WorkflowAdapter,
)


class _FakeWorkflows:
    def __init__(self) -> None:
        self.rows: dict[str, Workflow] = {}

    async def get(self, workflow_id: str, account_id: str) -> Workflow | None:
        return self.rows.get(workflow_id)

    async def create(self, workflow: Workflow) -> Workflow:
        self.rows[workflow.id] = workflow
        return workflow

    async def update(self, workflow_id: str, account_id: str, **fields: Any) -> Workflow | None:
        row = self.rows.get(workflow_id)
        if row is None:
            return None
        for key, value in fields.items():
            setattr(row, key, value)
        return row


class _FakeVersions:
    def __init__(self) -> None:
        self.rows: dict[str, WorkflowVersion] = {}

    async def create(self, version: WorkflowVersion) -> WorkflowVersion:
        self.rows[version.id] = version
        return version

    async def get(self, version_id: str) -> WorkflowVersion | None:
        return self.rows.get(version_id)

    async def update(self, version_id: str, **fields: Any) -> WorkflowVersion | None:
        row = self.rows.get(version_id)
        if row is None:
            return None
        for key, value in fields.items():
            setattr(row, key, value)
        return row


def _cfg(steps: list[dict[str, Any]]) -> dict[str, Any]:
    return {"workflowJson": {"name": "W", "steps": steps}}


async def _make() -> tuple[WorkflowAdapter, _FakeWorkflows, _FakeVersions, str]:
    workflows, versions = _FakeWorkflows(), _FakeVersions()
    adapter = WorkflowAdapter(workflows, versions)  # type: ignore[arg-type]
    wf = await adapter.create_draft(
        account_id="acct", user_id="usr", name="W", config=_cfg([{"id": "s1"}])
    )
    return adapter, workflows, versions, wf.id


@pytest.mark.asyncio
async def test_create_draft_seeds_v1_with_hash() -> None:
    _adapter, workflows, versions, wid = await _make()
    assert len(versions.rows) == 1
    v1 = next(iter(versions.rows.values()))
    assert v1.version == 1
    assert v1.parent_version_id is None
    assert v1.content_sha256  # non-empty hash
    # v1 is the DRAFT (coexistence); a workflow is live only after deploy.
    assert workflows.rows[wid].draft_version_id == v1.id
    assert workflows.rows[wid].active_version_id is None


@pytest.mark.asyncio
async def test_edit_mutates_draft_in_place() -> None:
    """Authoring is mutable: editing updates the single draft row in place (no per-edit
    version history) — immutable history accrues only at deploy."""
    adapter, workflows, versions, wid = await _make()
    v1 = next(iter(versions.rows.values()))
    v1_hash = v1.content_sha256

    await adapter.update_config(
        account_id="acct", workflow_id=wid, config=_cfg([{"id": "s1"}, {"id": "s2"}])
    )

    assert len(versions.rows) == 1  # mutated in place — no new row
    assert workflows.rows[wid].draft_version_id == v1.id  # same draft
    assert v1.workflow_json == {"name": "W", "steps": [{"id": "s1"}, {"id": "s2"}]}
    assert v1.content_sha256 != v1_hash  # content changed


@pytest.mark.asyncio
async def test_edit_synchronizes_workflow_identity_name() -> None:
    adapter, workflows, _versions, wid = await _make()

    await adapter.update_config(
        account_id="acct",
        workflow_id=wid,
        config={"workflowJson": {"name": "Monthly Validation", "steps": [{"id": "s1"}]}},
    )

    assert workflows.rows[wid].name == "Monthly Validation"


@pytest.mark.asyncio
async def test_no_op_edit_creates_no_new_version() -> None:
    adapter, workflows, versions, wid = await _make()
    draft_before = workflows.rows[wid].draft_version_id

    # Same json (e.g. AwaitingInputNode re-saving) → dedup on the hash, no new row.
    await adapter.update_config(account_id="acct", workflow_id=wid, config=_cfg([{"id": "s1"}]))

    assert len(versions.rows) == 1
    assert workflows.rows[wid].draft_version_id == draft_before


@pytest.mark.asyncio
async def test_deploy_promotes_draft_to_live() -> None:
    """Deploy (status='active') promotes the draft → live: active_version_id points at it,
    the draft pointer clears, and the version status flips to 'active'."""
    adapter, workflows, versions, wid = await _make()
    v1_id = workflows.rows[wid].draft_version_id
    assert v1_id is not None

    await adapter.update_config(
        account_id="acct", workflow_id=wid, config=_cfg([{"id": "s1"}]), status="active"
    )

    wf = workflows.rows[wid]
    assert wf.active_version_id == v1_id
    assert wf.draft_version_id is None
    assert wf.status == "active"
    assert versions.rows[v1_id].status == "active"


@pytest.mark.asyncio
async def test_edit_live_branches_draft_then_deploy_supersedes() -> None:
    """Editing a LIVE workflow branches a new draft (live keeps running); deploying it
    promotes the draft and supersedes the previous live version."""
    adapter, workflows, versions, wid = await _make()
    # Deploy v1 → live.
    await adapter.update_config(
        account_id="acct", workflow_id=wid, config=_cfg([{"id": "s1"}]), status="active"
    )
    live_id = workflows.rows[wid].active_version_id

    # Edit the live flow → a new DRAFT (live untouched, still active).
    await adapter.update_config(
        account_id="acct", workflow_id=wid, config=_cfg([{"id": "s1"}, {"id": "s2"}])
    )
    wf = workflows.rows[wid]
    assert wf.active_version_id == live_id  # live keeps running
    draft_id = wf.draft_version_id
    assert draft_id is not None and draft_id != live_id
    assert versions.rows[draft_id].parent_version_id == live_id  # branched from live

    # Deploy the draft → it becomes live, old live → superseded.
    await adapter.update_config(
        account_id="acct",
        workflow_id=wid,
        config=_cfg([{"id": "s1"}, {"id": "s2"}]),
        status="active",
    )
    wf = workflows.rows[wid]
    assert wf.active_version_id == draft_id
    assert wf.draft_version_id is None
    assert versions.rows[live_id].status == "superseded"
    assert versions.rows[draft_id].status == "active"


@pytest.mark.asyncio
async def test_restore_version_clones_into_draft() -> None:
    """Restoring a previous version clones its json into a new (mutable) draft."""
    adapter, workflows, versions, wid = await _make()
    # Deploy v1 (steps=[s1]) → live.
    await adapter.update_config(
        account_id="acct", workflow_id=wid, config=_cfg([{"id": "s1"}]), status="active"
    )
    v1_id = workflows.rows[wid].active_version_id
    assert v1_id is not None
    # Edit → draft, deploy → v2 live, v1 superseded.
    await adapter.update_config(
        account_id="acct", workflow_id=wid, config=_cfg([{"id": "s1"}, {"id": "s2"}])
    )
    await adapter.update_config(
        account_id="acct",
        workflow_id=wid,
        config=_cfg([{"id": "s1"}, {"id": "s2"}]),
        status="active",
    )
    assert versions.rows[v1_id].status == "superseded"

    # Restore v1 → a fresh draft carrying v1's content.
    result = await adapter.restore_version(
        account_id="acct", workflow_id=wid, from_version_id=v1_id
    )
    assert result is not None
    draft_id = workflows.rows[wid].draft_version_id
    assert draft_id is not None and draft_id != v1_id
    assert versions.rows[draft_id].workflow_json == {"name": "W", "steps": [{"id": "s1"}]}


@pytest.mark.asyncio
async def test_restore_unknown_version_returns_none() -> None:
    adapter, _workflows, _versions, wid = await _make()
    assert (
        await adapter.restore_version(
            account_id="acct", workflow_id=wid, from_version_id="missing"
        )
        is None
    )


def test_workflow_badge_derivation() -> None:
    from repkate_backend.modules.workflow_service.definition.schemas.responses import (
        workflow_badge,
    )

    assert workflow_badge(status="active", active_version_id="a", draft_version_id=None) == "live"
    assert (
        workflow_badge(status="active", active_version_id="a", draft_version_id="d")
        == "live_editing"
    )
    assert workflow_badge(status="draft", active_version_id=None, draft_version_id="d") == "draft"
    assert (
        workflow_badge(status="archived", active_version_id="a", draft_version_id=None)
        == "archived"
    )
