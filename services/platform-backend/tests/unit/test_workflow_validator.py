"""Validator tests: catalog connection state wins over request-only readiness."""

from __future__ import annotations

import pytest

from repkate_backend.modules.workflow_service.catalog.capabilities.connections import (
    provider_matches,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import (
    CapabilityStatus,
    ConnectHint,
    ConnectionAssessment,
)
from repkate_backend.modules.workflow_service.definition.schemas import (
    ContinueWorkflowOrchestrationRequest,
    WorkflowJson,
)
from repkate_backend.modules.workflow_service.orchestration.readiness import ReadinessChecker


class FakeReadiness:
    def __init__(self, refs: set[str]) -> None:
        self._refs = refs

    async def assess_connections(
        self,
        account_id: str,
        provider_refs: set[str],
        workflow_id: str | None = None,
        additional_refs: set[str] | None = None,
    ) -> dict[str, ConnectionAssessment]:
        refs = self._refs | set(additional_refs or set())
        return {
            provider_ref: ConnectionAssessment(
                provider_ref=provider_ref,
                label=provider_ref,
                requires_connection=True,
                available=True,
                status=(
                    CapabilityStatus.connected
                    if provider_matches(provider_ref, refs)
                    else CapabilityStatus.needs_connect
                ),
                connect=(
                    None
                    if provider_matches(provider_ref, refs)
                    else ConnectHint(provider_ref=provider_ref)
                ),
            )
            for provider_ref in provider_refs
        }


def _workflow_needing_gst() -> WorkflowJson:
    return WorkflowJson.model_validate(
        {
            "schemaVersion": "workflow.v1",
            "workflowId": "wf",
            "version": "1.0.0",
            "steps": [
                {
                    "id": "login",
                    "kind": "browser",
                    "substeps": [
                        {
                            "id": "login",
                            "type": "browser.ensure_login",
                            "portal": "gst",
                            "required_refs": ["profile_ref:gst"],
                        }
                    ],
                }
            ],
        }
    )


@pytest.mark.asyncio
async def test_stored_ref_makes_it_ready_even_with_no_request_refs() -> None:
    """The edit-bug fix: edit passes available=None, but the GST profile is
    already connected, so validation must be ready."""
    validator = ReadinessChecker(FakeReadiness({"profile_ref:gst"}))

    result = await validator.validate(_workflow_needing_gst(), "acct", available=None)

    assert result.ready is True
    assert result.missing == []


@pytest.mark.asyncio
async def test_missing_when_not_connected_and_not_in_request() -> None:
    validator = ReadinessChecker(FakeReadiness(set()))

    result = await validator.validate(_workflow_needing_gst(), "acct", available=None)

    assert result.ready is False
    assert any(req.key == "portal_ref:gst" for req in result.missing)


@pytest.mark.asyncio
async def test_request_supplied_ref_still_satisfies() -> None:
    """A ref provided in the request (not yet stored) also counts."""
    validator = ReadinessChecker(FakeReadiness(set()))
    available = ContinueWorkflowOrchestrationRequest(profile_refs=["profile_ref:gst"])

    result = await validator.validate(_workflow_needing_gst(), "acct", available=available)

    assert result.ready is True


@pytest.mark.asyncio
async def test_no_readiness_provider_falls_back_to_request_only() -> None:
    validator = ReadinessChecker(FakeReadiness(set()))

    result = await validator.validate(_workflow_needing_gst(), "acct", available=None)

    assert result.ready is False  # nothing connected, nothing in request


def _workflow_needing_connector() -> WorkflowJson:
    return WorkflowJson.model_validate(
        {
            "schemaVersion": "workflow.v1",
            "workflowId": "wf",
            "version": "1.0.0",
            "steps": [
                {
                    "id": "notify",
                    "kind": "connector",
                    "substeps": [
                        {
                            "id": "send",
                            "type": "connector.send_message",
                            "connector_ref": "integration_ref:whatsapp",
                            "required_refs": [
                                "credential_ref:whatsapp",
                                "integration_ref:whatsapp",
                            ],
                        }
                    ],
                }
            ],
        }
    )


@pytest.mark.asyncio
async def test_stored_credential_and_integration_refs_satisfy_connector() -> None:
    """Creds: a connector's credential_ref + integration_ref are satisfied from
    the account's stored connection state (vault + integrations)."""
    validator = ReadinessChecker(
        FakeReadiness({"credential_ref:whatsapp", "integration_ref:whatsapp"})
    )

    result = await validator.validate(_workflow_needing_connector(), "acct", available=None)

    assert result.ready is True
    assert result.missing == []


@pytest.mark.asyncio
async def test_any_connected_ref_satisfies_the_provider() -> None:
    """A provider is one connection unit, not separate integration/credential gates."""
    validator = ReadinessChecker(FakeReadiness({"integration_ref:whatsapp"}))

    result = await validator.validate(_workflow_needing_connector(), "acct", available=None)

    assert result.ready is True
    assert result.missing == []
    assert [req.key for req in result.satisfied] == ["connector_ref:whatsapp"]


def _workflow_with_manifest() -> WorkflowJson:
    """A workflow carrying a requirements manifest: one eager + one runtime (OTP)."""
    return WorkflowJson.model_validate(
        {
            "schemaVersion": "workflow.v1",
            "workflowId": "wf",
            "version": "1.0.0",
            "steps": [
                {
                    "id": "notify",
                    "kind": "connector",
                    "substeps": [
                        {"id": "s", "type": "connector.send_message",
                         "connector_ref": "integration_ref:whatsapp"}
                    ],
                }
            ],
            "requirements": [
                {"ref": "credential_ref:whatsapp", "kind": "credential", "resolve_at": "provision"},
                {"ref": "otp:gst", "kind": "otp", "resolve_at": "runtime"},
            ],
        }
    )


@pytest.mark.asyncio
async def test_runtime_requirements_do_not_gate_provisioning() -> None:
    """OTP (resolve_at=runtime) must NOT block provisioning, even unsatisfied."""
    validator = ReadinessChecker(FakeReadiness({"credential_ref:whatsapp"}))

    result = await validator.validate(_workflow_with_manifest(), "acct", available=None)

    assert result.ready is True
    assert all(req.key != "otp:gst" for req in result.missing)


@pytest.mark.asyncio
async def test_eager_requirement_still_gates_runtime_never() -> None:
    validator = ReadinessChecker(FakeReadiness(set()))

    result = await validator.validate(_workflow_with_manifest(), "acct", available=None)

    assert result.ready is False
    missing_keys = {req.key for req in result.missing}
    assert "connector_ref:whatsapp" in missing_keys  # eager provider gates
    assert "otp:gst" not in missing_keys  # runtime never gates
