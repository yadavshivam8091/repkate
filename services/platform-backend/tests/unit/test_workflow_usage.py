"""Reverse-lookup usage service + resource_refs derivation (delete-warning basis)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.definition.usage_service import WorkflowUsageService
from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
    _resource_refs,
)


class FakeWorkflowRepo:
    """In-memory repo with JSONB-containment semantics for resource_refs."""

    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows

    async def find_by_resource_ref(self, account_id: str, ref: str) -> list[Any]:
        return [
            w
            for w in self.rows
            if w.account_id == account_id and ref in w.resource_refs and w.status != "archived"
        ]


def _wf(id: str, refs: list[str], status: str = "active") -> Any:
    return SimpleNamespace(id=id, name=id, account_id="acct", status=status, resource_refs=refs)


@pytest.mark.asyncio
async def test_workflows_using_finds_dependents() -> None:
    repo = FakeWorkflowRepo(
        [
            _wf("wf_1", ["credential_ref:whatsapp", "portal:gst"]),
            _wf("wf_2", ["connector:gmail"]),
            _wf("wf_3", ["credential_ref:whatsapp"]),
            _wf("wf_old", ["credential_ref:whatsapp"], status="archived"),  # excluded
        ]
    )
    service = WorkflowUsageService(repo)  # type: ignore[arg-type]

    using = await service.workflows_using("acct", "credential_ref:whatsapp")

    assert {w["workflow_id"] for w in using} == {"wf_1", "wf_3"}  # wf_old archived → excluded


def test_resource_refs_flattens_requirements_and_tools() -> None:
    workflow_json = {
        "requirements": [
            {"ref": "credential_ref:whatsapp", "kind": "credential", "resolve_at": "provision"},
            {"ref": "profile_ref:gst", "kind": "profile", "resolve_at": "provision"},
        ],
        "steps": [
            {
                "kind": "browser",
                "tool": {"type": "portal", "name": "gst"},
                "substeps": [{"type": "browser.portal_action"}],
            },
            {
                "kind": "connector",
                "tool": {"type": "connector", "name": "whatsapp"},
                "substeps": [{"type": "connector.send_message"}],
            },
        ],
    }
    refs = _resource_refs(workflow_json)
    assert "credential_ref:whatsapp" in refs
    assert "profile_ref:gst" in refs
    assert "portal:gst" in refs
    assert "connector:whatsapp" in refs
    assert "capability:browser.portal_action" in refs
