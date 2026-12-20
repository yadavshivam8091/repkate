"""readiness.outstanding() upgrades a step's missing text-input question to a
live dropdown when capability_read has options — and leaves it a text box
whenever the resolver has nothing to offer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import (
    CapabilityStatus,
    ConnectionAssessment,
)
from repkate_backend.modules.workflow_service.definition.schemas import WorkflowJson
from repkate_backend.modules.workflow_service.orchestration.readiness import ReadinessChecker

_BASE: dict[str, Any] = {
    "schemaVersion": "workflow.v1",
    "workflowId": "wf_test",
    "name": "Test workflow",
    "version": "1.0.0",
    "requirements": [],
    "steps": [
        {
            "id": "s0",
            "kind": "connector",
            "capabilityRef": "connector.slack.slack_post_message",
            "substeps": [{"id": "s0", "type": "connector.action"}],
        }
    ],
}


class _NoConnectionsNeeded:
    async def assess_connections(
        self,
        account_id: str,
        provider_refs: set[str],
        workflow_id: str | None = None,
        additional_refs: set[str] | None = None,
    ) -> dict[str, ConnectionAssessment]:
        return {
            ref: ConnectionAssessment(
                provider_ref=ref,
                label=ref,
                requires_connection=True,
                available=True,
                status=CapabilityStatus.connected,
                connect=None,
            )
            for ref in provider_refs
        }


@dataclass(slots=True)
class _MissingParamError:
    code: str
    where: str
    op_id: str


class _FakeDeployCatalog:
    def __init__(self, errors: list[_MissingParamError]) -> None:
        self._errors = errors

    async def require_deployable(self, workflow: WorkflowJson) -> None:
        return None

    async def connection_requirements_for(
        self, capability_refs: set[str]
    ) -> list[dict[str, object]]:
        return []

    async def deploy_check(self, workflow: WorkflowJson) -> Any:
        class _Result:
            errors = self._errors

        return _Result()

    async def schema_property(
        self, workflow: WorkflowJson, *, op_id: str, field: str
    ) -> dict[str, Any]:
        return {"description": f"Which {field}?"}


class _FakeCapabilityRead:
    def __init__(self, options: list[str] | None) -> None:
        self._options = options
        self.calls: list[tuple[str, str]] = []

    async def options_for(
        self, capability_ref: str, field: str, *, account_id: str
    ) -> list[str] | None:
        self.calls.append((capability_ref, field))
        return self._options


def _wf() -> WorkflowJson:
    return WorkflowJson.model_validate(_BASE)


@pytest.mark.asyncio
async def test_a_missing_param_becomes_a_dropdown_when_options_exist() -> None:
    catalog = _FakeDeployCatalog([_MissingParamError("required_missing", "params.channel", "s0")])
    capability_read = _FakeCapabilityRead(["C0123ABCD", "C0456EFGH"])
    checker = ReadinessChecker(
        _NoConnectionsNeeded(), deploy_catalog=catalog, capability_read=capability_read
    )

    items = await checker.outstanding(_wf(), "acct_1")

    assert len(items) == 1
    assert items[0].input_type == "dropdown"
    assert items[0].options == ["C0123ABCD", "C0456EFGH"]
    assert capability_read.calls == [("connector.slack.slack_post_message", "channel")]


@pytest.mark.asyncio
async def test_stays_a_text_box_when_the_resolver_has_nothing() -> None:
    catalog = _FakeDeployCatalog([_MissingParamError("required_missing", "params.channel", "s0")])
    capability_read = _FakeCapabilityRead(None)
    checker = ReadinessChecker(
        _NoConnectionsNeeded(), deploy_catalog=catalog, capability_read=capability_read
    )

    items = await checker.outstanding(_wf(), "acct_1")

    assert len(items) == 1
    assert items[0].input_type == "text_input"
    assert items[0].options == []


@pytest.mark.asyncio
async def test_stays_a_text_box_when_no_resolver_is_wired() -> None:
    catalog = _FakeDeployCatalog([_MissingParamError("required_missing", "params.channel", "s0")])
    checker = ReadinessChecker(_NoConnectionsNeeded(), deploy_catalog=catalog)

    items = await checker.outstanding(_wf(), "acct_1")

    assert len(items) == 1
    assert items[0].input_type == "text_input"
