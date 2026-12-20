"""`workflow_template.kind` — derived from the document, and filterable.

The column exists so a caller can ask for one kind without reading 166
documents. What it must never be is a second, authorable opinion about what a
template is: the document's `schemaVersion` decides, always.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from repkate_backend.modules.user_service.dependencies import AuthClaims, get_current_user
from repkate_backend.modules.workflow_service.definition.models import WorkflowTemplate
from repkate_backend.modules.workflow_service.definition.repositories import (
    WorkflowTemplateRepository,
)
from repkate_backend.modules.workflow_service.definition.templates_router import (
    get_template_repository,
    router,
)

_CALLER = AuthClaims(user_id="usr_1", account_id="acct_1")

_WORKFLOW_DOC: dict[str, Any] = {"schemaVersion": "workflow.v1", "steps": []}
_AGENT_DOC: dict[str, Any] = {"schemaVersion": "agent_workflow.v1", "agent": {}}


def _template(slug: str, document: dict[str, Any], **over: Any) -> WorkflowTemplate:
    row = WorkflowTemplate(
        id=f"wftpl_{slug}",
        slug=slug,
        name=slug,
        description=None,
        status="active",
        source="curated",
        version="1.0.0",
        workflow_json=document,
        metadata_json={},
        portals_json={},
        account_id=None,
        **over,
    )
    row.created_at = datetime(2026, 8, 19, tzinfo=UTC)
    return row


# ── Derived, never authored ──


def test_a_document_without_a_schema_version_is_an_ordinary_workflow() -> None:
    """All 166 seeded rows predate `kind`; the column default has to match them."""
    assert _template("legacy", {"steps": []}).kind == "workflow"
    assert _template("plain", _WORKFLOW_DOC).kind == "workflow"


def test_an_agent_document_stamps_the_agent_kind() -> None:
    assert _template("assistant", _AGENT_DOC).kind == "agent_workflow"


def test_kind_cannot_be_authored_to_disagree_with_the_document() -> None:
    # Whichever order the two are assigned in, and however hard a caller insists.
    assert _template("a", _AGENT_DOC, kind="workflow").kind == "agent_workflow"
    row = _template("b", _WORKFLOW_DOC)
    row.kind = "agent_workflow"
    assert row.kind == "workflow"
    # And replacing the document restamps it, which is what the ops editor does.
    row.workflow_json = _AGENT_DOC
    assert row.kind == "agent_workflow"


# ── Filterable ──


def test_the_visible_predicate_filters_on_the_kind_column() -> None:
    """Not on `metadata_json`: the column is the point of the column."""
    clauses = WorkflowTemplateRepository._visible(
        "acct_1", category=None, kind="agent_workflow", featured=None
    )
    assert any("workflow_template.kind = " in str(clause) for clause in clauses)
    unfiltered = WorkflowTemplateRepository._visible(
        "acct_1", category=None, kind=None, featured=None
    )
    assert not any("workflow_template.kind" in str(clause) for clause in unfiltered)


class _FakeRepo:
    """Enough of the repository to prove the query param reaches the filter."""

    def __init__(self) -> None:
        self.rows = [_template("payables", _WORKFLOW_DOC), _template("triage", _AGENT_DOC)]

    def _matching(self, kind: str | None) -> list[WorkflowTemplate]:
        return [row for row in self.rows if kind is None or row.kind == kind]

    async def list_for_account(
        self,
        account_id: str,
        *,
        category: str | None = None,
        kind: str | None = None,
        featured: bool | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> list[WorkflowTemplate]:
        return self._matching(kind)

    async def count_for_filters(
        self,
        account_id: str,
        *,
        category: str | None = None,
        kind: str | None = None,
        featured: bool | None = None,
    ) -> int:
        return len(self._matching(kind))


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: _CALLER
    app.dependency_overrides[get_template_repository] = _FakeRepo
    return TestClient(app)


def test_the_list_filter_returns_only_the_requested_kind() -> None:
    client = _client()
    body = client.get("/api/v1/templates", params={"kind": "agent_workflow"}).json()
    assert [item["slug"] for item in body["items"]] == ["triage"]
    assert body["total"] == 1
    body = client.get("/api/v1/templates").json()
    assert [item["kind"] for item in body["items"]] == ["workflow", "agent_workflow"]
