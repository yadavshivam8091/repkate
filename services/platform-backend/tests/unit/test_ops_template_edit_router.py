"""End-to-end through the real HTTP layer for the ops template editor.

Two things worth proving, and neither is provable below the router: that an
`ops_viewer` cannot rewrite what every customer reads (the GETs on this router
admit viewers, so the write needs its own guard), and that editing text leaves
the STRUCTURE untouched — `capabilityRef`, `input` references, `when`, `next` and
`on_failure` are proved by the mapping validator at publish, and an admin form
that could disturb them would route around that proof.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from repkate_backend.core.exceptions import register_exception_handlers
from repkate_backend.modules.user_service.dependencies import AuthClaims, get_current_user
from repkate_backend.modules.workflow_service.definition.ops_templates_router import router
from repkate_backend.modules.workflow_service.definition.templates_router import (
    get_template_repository,
)

_CALLER = AuthClaims(user_id="usr_ops", account_id="acct_1")

_DOCUMENT: dict[str, Any] = {
    "schemaVersion": "workflow.v1",
    "workflowId": "tmpl_demo",
    "version": "1.0.0",
    "name": "Old Name",
    "inputs": [{"name": "report_to", "type": "string", "required": True, "label": "Old label"}],
    "steps": [
        {
            "id": "s_read",
            "capabilityRef": "connector.tally.payables",
            "name": "Old step name",
            "purpose": "Old purpose",
            "input": {"company": "{{$.inputs.tally_company}}"},
            "next": "s_send",
            "on_failure": {"strategy": "fail", "notify": True},
        },
        {
            "id": "s_send",
            "capabilityRef": "connector.gmail.send_email",
            "name": "Email it",
            "input": {
                "receiver": ["{{$.inputs.report_to}}"],
                "subject": "Old subject",
                "body": "Old body with {{$.steps.s_read.output.bills}} inside",
            },
            "when": {"ref": "steps.s_read.output.ok", "equals": True},
            "on_failure": {"strategy": "skip", "notify": True},
        },
    ],
    "output": {"bills": "{{$.steps.s_read.output.bills}}"},
}


class _Row:
    def __init__(self) -> None:
        self.id = "tpl_1"
        self.name = "Old Name"
        self.slug = "demo"
        self.status = "active"
        self.category = "accounting"
        self.kind = "workflow"
        self.tags: list[str] = []
        self.is_featured = False
        self.estimated_time = "2 min"
        self.created_at = None
        self.description = "Old description"
        # deepcopy, or one test's edit leaks into the next through the module-level
        # literal — which would make these pass or fail depending on their order.
        self.workflow_json = deepcopy(_DOCUMENT)
        self.metadata_json: dict[str, Any] = {"description": "Old description", "visible": True}


class _FakeRepo:
    def __init__(self) -> None:
        self.row = _Row()

    async def get_any(self, template_id: str) -> _Row | None:
        return self.row if template_id == self.row.id else None

    async def replace_content(self, template_id, *, workflow_json, metadata_json) -> _Row:
        self.row.workflow_json = workflow_json
        self.row.metadata_json = metadata_json
        self.row.name = workflow_json.get("name", self.row.name)
        self.row.description = metadata_json.get("description", self.row.description)
        return self.row


class _FakeAuth:
    def __init__(self, role: str | None) -> None:
        self.role = role

    async def get_platform_role(self, user_id: str) -> str | None:
        return self.role

    async def is_platform_super_admin(self, user_id: str) -> bool:
        return self.role == "super_admin"


def _client(role: str | None) -> tuple[TestClient, _FakeRepo]:
    app = FastAPI()
    app.include_router(router)
    # The same handlers `main.py` installs, so a refused edit is a 403 here exactly
    # as it is in production rather than an unhandled exception.
    register_exception_handlers(app)
    repo = _FakeRepo()
    app.dependency_overrides[get_current_user] = lambda: _CALLER
    app.dependency_overrides[get_template_repository] = lambda: repo
    # `get_auth_service` reads `app.state`, not a Depends, so it is stubbed there —
    # overriding it as a dependency silently does nothing.
    app.state._auth_service = _FakeAuth(role)
    return TestClient(app), repo


@pytest.mark.parametrize("role", ["ops_viewer", "ops_member"])
def test_a_viewer_cannot_rewrite_what_customers_read(role: str) -> None:
    client, repo = _client(role)
    response = client.patch("/api/v1/ops/templates/tpl_1", json={"name": "Hijacked"})
    assert response.status_code == 403, response.text
    assert repo.row.workflow_json["name"] == "Old Name"


def test_an_ops_admin_can_edit_every_kind_of_text() -> None:
    client, repo = _client("ops_admin")
    response = client.patch(
        "/api/v1/ops/templates/tpl_1",
        json={
            "name": "New Name",
            "description": "New description",
            "outcome": "New outcome",
            "visible": False,
            "steps": [
                {"id": "s_read", "name": "New step name", "purpose": "New purpose"},
                {"id": "s_send", "subject": "New subject", "body": "New body"},
            ],
            "inputs": [{"name": "report_to", "label": "New label", "description": "New help"}],
        },
    )
    assert response.status_code == 200, response.text

    document = repo.row.workflow_json
    metadata = repo.row.metadata_json
    assert document["name"] == "New Name"
    assert metadata["description"] == "New description"
    assert metadata["outcome"] == "New outcome"
    assert metadata["visible"] is False

    read, send = document["steps"]
    assert read["name"] == "New step name"
    assert read["purpose"] == "New purpose"
    assert send["input"]["subject"] == "New subject"
    assert send["input"]["body"] == "New body"
    assert document["inputs"][0]["label"] == "New label"
    assert document["inputs"][0]["description"] == "New help"


def test_editing_text_cannot_disturb_the_structure() -> None:
    """The whole reason this endpoint is text-only. If any of these move, a
    template can be published that the mapping validator never saw."""
    client, repo = _client("super_admin")
    client.patch(
        "/api/v1/ops/templates/tpl_1",
        json={
            "name": "New Name",
            "steps": [{"id": "s_send", "body": "Rewritten"}],
        },
    )
    read, send = repo.row.workflow_json["steps"]
    assert read["capabilityRef"] == "connector.tally.payables"
    assert read["input"] == {"company": "{{$.inputs.tally_company}}"}
    assert read["next"] == "s_send"
    assert send["capabilityRef"] == "connector.gmail.send_email"
    assert send["when"] == {"ref": "steps.s_read.output.ok", "equals": True}
    assert send["on_failure"] == {"strategy": "skip", "notify": True}
    assert send["input"]["receiver"] == ["{{$.inputs.report_to}}"]
    assert repo.row.workflow_json["output"] == {"bills": "{{$.steps.s_read.output.bills}}"}


def test_a_step_without_a_body_does_not_gain_one() -> None:
    """`s_read` is a read step; an editor offering it a message body would be
    inventing a field the capability does not have."""
    client, repo = _client("super_admin")
    client.patch(
        "/api/v1/ops/templates/tpl_1",
        json={"steps": [{"id": "s_read", "body": "should be ignored"}]},
    )
    read = repo.row.workflow_json["steps"][0]
    assert "body" not in read["input"]


def test_an_unknown_field_is_refused_rather_than_ignored() -> None:
    client, _ = _client("super_admin")
    response = client.patch(
        "/api/v1/ops/templates/tpl_1", json={"steps": [{"id": "s_read", "capabilityRef": "x.y.z"}]}
    )
    assert response.status_code == 422
