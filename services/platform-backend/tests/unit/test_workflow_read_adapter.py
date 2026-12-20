"""WorkflowAdapter: backs GET /workflows/{id} from the module's own repos."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.user_service.models import MemberRole
from repkate_backend.modules.workflow_service.definition.workflow_adapter import WorkflowAdapter


class FakeWorkflowRepo:
    def __init__(self, rows: dict[str, Any]) -> None:
        self.rows = rows

    async def get(self, workflow_id: str, account_id: str) -> Any:
        wf = self.rows.get(workflow_id)
        return wf if wf is not None and wf.account_id == account_id else None


class FakeVersionRepo:
    def __init__(self, rows: dict[str, Any]) -> None:
        self.rows = rows

    async def get(self, version_id: str) -> Any:
        return self.rows.get(version_id)


def _caller() -> AuthClaims:
    return AuthClaims(
        user_id="usr_1",
        account_id="acct_1",
        membership_id="mbr_1",
        role_key=MemberRole.owner.value,
        permissions=frozenset({"workflow:create"}),
    )


def _wf(**kw: Any) -> Any:
    base: dict[str, Any] = {
        "id": "wf_1",
        "account_id": "acct_1",
        "name": "My Workflow",
        "kind": "workflow",
        "status": "active",
        "workflow_template_id": None,
        "active_version_id": "wfv_1",
        "draft_version_id": None,
        "resource_refs": ["credential_ref:whatsapp"],
    }
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.mark.asyncio
async def test_returns_identity_plus_active_version_workflow_json() -> None:
    workflows = FakeWorkflowRepo({"wf_1": _wf()})
    versions = FakeVersionRepo(
        {"wfv_1": SimpleNamespace(version="1.0.0", workflow_json={"steps": []})}
    )
    adapter = WorkflowAdapter(workflows, versions)  # type: ignore[arg-type]

    result = await adapter.get_workflow("wf_1", "acct_1", caller=_caller())

    assert result is not None
    assert result["id"] == "wf_1"
    assert result["status"] == "active"
    assert result["version"] == "1.0.0"
    assert result["workflowJson"] == {"steps": []}
    assert result["resourceRefs"] == ["credential_ref:whatsapp"]


@pytest.mark.asyncio
async def test_returns_none_when_not_found() -> None:
    adapter = WorkflowAdapter(FakeWorkflowRepo({}), FakeVersionRepo({}))  # type: ignore[arg-type]

    assert await adapter.get_workflow("missing", "acct_1", caller=_caller()) is None


@pytest.mark.asyncio
async def test_returns_none_when_wrong_account() -> None:
    workflows = FakeWorkflowRepo({"wf_1": _wf(account_id="acct_other")})
    adapter = WorkflowAdapter(workflows, FakeVersionRepo({}))  # type: ignore[arg-type]

    assert await adapter.get_workflow("wf_1", "acct_1", caller=_caller()) is None


@pytest.mark.asyncio
async def test_workflow_json_none_when_no_active_version() -> None:
    workflows = FakeWorkflowRepo({"wf_1": _wf(active_version_id=None)})
    adapter = WorkflowAdapter(workflows, FakeVersionRepo({}))  # type: ignore[arg-type]

    result = await adapter.get_workflow("wf_1", "acct_1", caller=_caller())

    assert result is not None
    assert result["workflowJson"] is None
    assert result["version"] is None
