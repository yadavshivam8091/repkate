"""Tests for the shared workflow readiness validator (Step 2 — extracted module)."""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.capabilities.connections import (
    provider_matches,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import (
    CapabilityStatus,
    ConnectHint,
    ConnectionAssessment,
)
from repkate_backend.modules.workflow_service.definition.models import Workflow, WorkflowVersion
from repkate_backend.modules.workflow_service.definition.schemas import WorkflowJson
from repkate_backend.modules.workflow_service.orchestration.readiness import ReadinessChecker

_BASE: dict[str, Any] = {
    "schemaVersion": "workflow.v1",
    "workflowId": "wf_test",
    "name": "Test workflow",
    "version": "1.0.0",
    "steps": [{"id": "s", "kind": "human", "substeps": [{"id": "s", "type": "human.approval"}]}],
}


def _wf(requirements: list[dict[str, Any]] | None = None) -> WorkflowJson:
    data = dict(_BASE)
    if requirements is not None:
        data["requirements"] = requirements
    return WorkflowJson.model_validate(data)


def test_workflow_rejects_version_suffix_in_catalog_capability_ref() -> None:
    data = dict(_BASE)
    data["steps"] = [
        {
            "id": "notify",
            "capabilityRef": "connector.slack.send_message@v1",
            "category": "connector",
            "provider": "slack",
            "action": "send_message",
        }
    ]

    with pytest.raises(ValueError, match="category.provider.action"):
        WorkflowJson.model_validate(data)


class _FakeReadiness:
    def __init__(self, refs: set[str] | None = None) -> None:
        self._refs = set(refs or set())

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


@pytest.mark.asyncio
async def test_readiness_ready_when_connected() -> None:
    checker = ReadinessChecker(_FakeReadiness({"credential_ref:whatsapp"}))
    wf = _wf([{"ref": "credential_ref:whatsapp", "kind": "credential", "resolve_at": "provision"}])
    result = await checker.check(wf, "acct_1")
    assert result.ready is True
    assert result.missing == []
    assert [r.key for r in result.satisfied] == ["connector_ref:whatsapp"]
    assert result.satisfied[0].type == "provider"
    assert result.connections[0].status == CapabilityStatus.connected
    assert result.connections[0].requirement_refs == ("credential_ref:whatsapp",)


@pytest.mark.asyncio
async def test_readiness_missing_when_not_connected() -> None:
    checker = ReadinessChecker(_FakeReadiness(set()))
    wf = _wf([{"ref": "credential_ref:whatsapp", "kind": "credential", "resolve_at": "provision"}])
    result = await checker.check(wf, "acct_1")
    assert result.ready is False
    assert [r.key for r in result.missing] == ["connector_ref:whatsapp"]
    assert result.connections[0].blocks_provisioning is True
    assert result.connections[0].required_at == "provision"


@pytest.mark.asyncio
async def test_readiness_ignores_runtime_requirements() -> None:
    """runtime (lazy) requirements (e.g. OTP) resolve just-in-time, not at the gate."""
    checker = ReadinessChecker(_FakeReadiness(set()))
    wf = _wf([{"ref": "otp:bank", "kind": "otp", "resolve_at": "runtime"}])
    result = await checker.check(wf, "acct_1")
    assert result.ready is True
    assert result.missing == []
    assert result.connections == []


@pytest.mark.asyncio
async def test_runtime_provider_does_not_block_provisioning() -> None:
    checker = ReadinessChecker(_FakeReadiness(set()))
    wf = _wf(
        [
            {
                "ref": "credential_ref:gst",
                "kind": "credential",
                "provider_ref": "portal_ref:gst",
                "required": True,
                "resolve_at": "runtime",
            }
        ]
    )

    result = await checker.check(wf, "acct_1")

    assert result.ready is True
    assert result.missing == []
    assert result.connections[0].blocks_provisioning is False
    assert result.connections[0].required_at == "runtime"


@pytest.mark.asyncio
async def test_optional_provider_does_not_block_provisioning() -> None:
    checker = ReadinessChecker(_FakeReadiness(set()))
    wf = _wf(
        [
            {
                "ref": "credential_ref:slack",
                "kind": "credential",
                "required": False,
                "resolve_at": "provision",
            }
        ]
    )

    result = await checker.check(wf, "acct_1")

    assert result.ready is True
    assert result.missing == []
    assert result.connections[0].blocks_provisioning is False
    assert result.connections[0].required_at == "optional"


@pytest.mark.asyncio
async def test_provider_requirements_are_deduplicated() -> None:
    checker = ReadinessChecker(_FakeReadiness(set()))
    wf = _wf(
        [
            {
                "ref": "profile_ref:gst",
                "kind": "profile",
                "provider_ref": "portal_ref:gst",
                "required": True,
                "resolve_at": "provision",
            },
            {
                "ref": "credential_ref:gst",
                "kind": "credential",
                "provider_ref": "portal_ref:gst",
                "required": True,
                "resolve_at": "provision",
            },
        ]
    )

    result = await checker.check(wf, "acct_1")

    assert [item.key for item in result.missing] == ["portal_ref:gst"]


@pytest.mark.asyncio
async def test_scheduled_workflow_requires_defaults_for_required_runtime_inputs() -> None:
    checker = ReadinessChecker(_FakeReadiness(set()))
    wf = WorkflowJson.model_validate(
        {
            **_BASE,
            "inputs": [
                {"name": "channel", "required": True, "label": "Slack channel"},
                {"name": "message", "required": True, "default": "Daily update"},
            ],
            "requirements": [
                {"ref": "input:channel", "kind": "input", "resolve_at": "runtime"},
                {"ref": "input:message", "kind": "input", "resolve_at": "runtime"},
            ],
            "scheduler": {"cron_expression": "0 9 * * 1-5", "timezone": "America/New_York"},
        }
    )

    result = await checker.check(wf, "acct_1")

    assert result.ready is False
    assert [item.key for item in result.missing] == ["channel"]
    assert result.missing[0].field_type == "string"
    assert result.missing[0].schedule_default is True
    assert result.missing[0].label == "Slack channel"
    assert [item.key for item in result.satisfied] == ["message"]


def test_scheduler_inputs_merge_only_declared_non_empty_values() -> None:
    workflow = WorkflowJson.model_validate(
        {
            **_BASE,
            "inputs": [
                {"name": "channel", "required": True},
                {"name": "message", "required": True},
            ],
            "scheduler": {
                "cron_expression": "0 9 * * 1-5",
                "input_json": {"channel": "old-channel"},
            },
        }
    )

    updated = workflow.with_scheduler_inputs(
        {
            "channel": "general",
            "message": "Daily status check",
            "unknown": "ignored",
            "empty": "",
        }
    )

    assert updated.scheduler is not None
    assert updated.scheduler.input_json == {
        "channel": "general",
        "message": "Daily status check",
    }


@pytest.mark.asyncio
async def test_scheduled_workflow_accepts_explicit_scheduler_inputs() -> None:
    checker = ReadinessChecker(_FakeReadiness(set()))
    wf = WorkflowJson.model_validate(
        {
            **_BASE,
            "inputs": [{"name": "channel", "required": True}],
            "requirements": [{"ref": "input:channel", "kind": "input", "resolve_at": "runtime"}],
            "scheduler": {
                "cron_expression": "0 9 * * 1-5",
                "input_json": {"channel": "#operations"},
            },
        }
    )

    result = await checker.check(wf, "acct_1")

    assert result.ready is True
    assert [item.key for item in result.satisfied] == ["channel"]


@pytest.mark.asyncio
async def test_on_demand_fallback_inputs_do_not_block_publish() -> None:
    checker = ReadinessChecker(_FakeReadiness(set()))
    workflow = WorkflowJson.model_validate(
        {
            **_BASE,
            "inputs": [{"name": "message", "required": True}],
        }
    )

    result = await checker.check(workflow, "acct_1")

    assert result.ready is True
    assert result.missing == []


class _FakeWorkflows:
    def __init__(self, workflow: Workflow | None) -> None:
        self._w = workflow

    async def get(self, workflow_id: str, account_id: str) -> Workflow | None:
        if self._w is None:
            return None
        if self._w.id == workflow_id and self._w.account_id == account_id:
            return self._w
        return None


class _FakeVersions:
    def __init__(self, versions: list[WorkflowVersion]) -> None:
        self._v = {v.id: v for v in versions}

    async def get(self, version_id: str) -> WorkflowVersion | None:
        return self._v.get(version_id)


@pytest.mark.asyncio
async def test_check_workflow_prefers_draft_over_live() -> None:
    """The endpoint checks the pending DRAFT (what you're about to deploy), not live."""
    draft = WorkflowVersion(
        id="wv_draft",
        workflow_id="wf_1",
        version=2,
        status="draft",
        workflow_json={
            **_BASE,
            "requirements": [
                {"ref": "credential_ref:gst", "kind": "credential", "resolve_at": "provision"}
            ],
        },
    )
    live = WorkflowVersion(
        id="wv_live", workflow_id="wf_1", version=1, status="active", workflow_json=dict(_BASE)
    )
    workflow = Workflow(
        id="wf_1",
        account_id="acct_1",
        created_by_user_id="usr_1",
        name="W",
        draft_version_id="wv_draft",
        active_version_id="wv_live",
    )
    svc = ReadinessChecker(
        _FakeReadiness(set()),
        workflows=_FakeWorkflows(workflow),  # type: ignore[arg-type]
        versions=_FakeVersions([draft, live]),  # type: ignore[arg-type]
    )
    result = await svc.check_workflow("wf_1", account_id="acct_1")
    # draft has a missing requirement → not ready (proves DRAFT was checked, not live).
    assert result is not None and result.ready is False
    assert [r.key for r in result.missing] == ["connector_ref:gst"]


@pytest.mark.asyncio
async def test_check_workflow_unknown_returns_none() -> None:
    svc = ReadinessChecker(
        _FakeReadiness(set()),
        workflows=_FakeWorkflows(None),  # type: ignore[arg-type]
        versions=_FakeVersions([]),  # type: ignore[arg-type]
    )
    assert await svc.check_workflow("wf_missing", account_id="acct_1") is None


class _FakeCatalog:
    """Stands in for the runtime catalog. Returns the same manifest-entry shape
    `RuntimeCatalogService.connection_requirements_for` does — the one derivation
    both the save path and readiness consume."""

    def __init__(self, mapping: dict[str, str] | None = None) -> None:
        self.mapping = mapping or {}
        self.asked: set[str] = set()

    async def require_deployable(self, workflow, *, target_image_ref: str) -> None:
        return None

    async def connection_requirements_for(
        self, capability_refs: set[str]
    ) -> list[dict[str, object]]:
        self.asked = set(capability_refs)
        providers = sorted(
            {self.mapping[ref] for ref in capability_refs if ref in self.mapping}
        )
        return [
            {
                "ref": f"credential_ref:{p.partition(':')[2]}",
                "kind": "credential",
                "provider_ref": p,
                "required": True,
                "resolve_at": "provision",
            }
            for p in providers
        ]


def _wf_steps(*capability_refs: str) -> WorkflowJson:
    """A document as the chat agent authors one: real capabilityRefs, and an EMPTY
    requirements manifest (the agent has no reason to emit one)."""
    return WorkflowJson.model_validate(
        {
            **_BASE,
            "requirements": [],
            "steps": [
                {
                    "id": f"s{i}",
                    "kind": "connector",
                    "capabilityRef": ref,
                    "substeps": [{"id": f"s{i}", "type": "connector.action"}],
                }
                for i, ref in enumerate(capability_refs)
            ],
        }
    )


@pytest.mark.asyncio
async def test_unconnected_capability_blocks_publish_without_a_manifest() -> None:
    """The wf_01KYFY34 bug: a Gmail workflow reported ready=True with zero
    connections checked, because the document carried no `requirements` and no
    step `requiredRefs` — so publishing succeeded onto a runtime that could not
    authenticate. The capability refs are enough to know better."""
    catalog = _FakeCatalog({"connector.gmail.read": "connector_ref:gmail"})
    checker = ReadinessChecker(_FakeReadiness(set()), deploy_catalog=catalog)

    result = await checker.check(_wf_steps("connector.gmail.read"), "acct_1")

    assert result.ready is False
    assert [r.key for r in result.missing] == ["connector_ref:gmail"]
    assert catalog.asked == {"connector.gmail.read"}


@pytest.mark.asyncio
async def test_connected_capability_passes_without_a_manifest() -> None:
    catalog = _FakeCatalog({"connector.gmail.read": "connector_ref:gmail"})
    checker = ReadinessChecker(_FakeReadiness({"credential_ref:gmail"}), deploy_catalog=catalog)

    result = await checker.check(_wf_steps("connector.gmail.read"), "acct_1")

    assert result.ready is True


@pytest.mark.asyncio
async def test_capabilities_needing_no_connection_do_not_block() -> None:
    """logic/transform/human steps must not invent a connection requirement."""
    catalog = _FakeCatalog({})
    checker = ReadinessChecker(_FakeReadiness(set()), deploy_catalog=catalog)

    result = await checker.check(_wf_steps("logic.condition.evaluate"), "acct_1")

    assert result.ready is True


@pytest.mark.asyncio
async def test_an_explicit_manifest_still_wins() -> None:
    """A document that states its requirements is trusted as-is — the catalog
    fallback exists only for documents that state nothing."""
    catalog = _FakeCatalog({"connector.gmail.read": "connector_ref:gmail"})
    checker = ReadinessChecker(_FakeReadiness({"credential_ref:whatsapp"}), deploy_catalog=catalog)
    wf = _wf([{"ref": "credential_ref:whatsapp", "kind": "credential", "resolve_at": "provision"}])

    result = await checker.check(wf, "acct_1")

    assert result.ready is True
    assert catalog.asked == set()  # never consulted


def test_template_preview_derives_connectors_without_provider_ref() -> None:
    """Seeded templates carry `ref`+`kind` but no `provider_ref`, so reading
    `provider_ref` alone showed every template as needing zero connectors."""
    from repkate_backend.modules.workflow_service.definition.schemas.responses import (
        _workflow_required_connectors,
    )

    doc = {
        "requirements": [
            {"ref": "credential_ref:gst", "kind": "credential", "resolve_at": "provision"},
            {"ref": "profile_ref:gst", "kind": "profile", "resolve_at": "provision"},
            # not a connection, and not optional-but-required — neither is a connector
            {"ref": "input:sales_file", "kind": "input", "resolve_at": "runtime"},
            {"ref": "credential_ref:slack", "kind": "credential", "required": False},
        ]
    }

    assert _workflow_required_connectors(doc) == ["gst"]


@pytest.mark.asyncio
async def test_creating_from_a_template_stamps_its_lineage() -> None:
    """Found live (2026-08-15): `template_id` reached `_persist` but never
    `create_draft`, so a workflow made from a template could never be traced
    back to it. `ProductAppInstaller.template_of` and
    `ProductAppWorkflowSource.template_app_spec` both key off this column — a
    silent no-op there means gallery re-share and every frozen app spec never
    fire for a single workflow.
    """
    from repkate_backend.modules.user_service.dependencies import AuthClaims
    from repkate_backend.modules.workflow_service.definition.operations_service import (
        run_workflow_operations,
    )
    from repkate_backend.modules.workflow_service.definition.schemas.operations import (
        WorkflowOperationsRequest,
    )
    from repkate_backend.modules.workflow_service.kinds import (
        WORKFLOW,
    )

    class _RecordingPort:
        def __init__(self) -> None:
            self.create_draft_calls: list[dict[str, Any]] = []

        async def get_template(self, template_id: str, account_id: str) -> dict[str, Any]:
            return {"workflowJson": {
                "schemaVersion": "workflow.v1", "workflowId": "wf", "version": "1.0",
                "name": "T", "steps": [], "inputs": [],
            }}

        async def create_draft(self, *, account_id, user_id, name, config, template_id=None):
            self.create_draft_calls.append({"template_id": template_id})
            from types import SimpleNamespace
            return SimpleNamespace(id="wf_new", name=name, draft_version_id="v1")

        async def get_workflow(self, workflow_id, account_id, *, caller):
            return None

    class _CleanCatalog:
        async def validate_workflow(self, document: dict[str, Any]) -> Any:
            from types import SimpleNamespace
            return SimpleNamespace(errors=[])

    port = _RecordingPort()
    await run_workflow_operations(
        WorkflowOperationsRequest(
            template_id="wftpl_gst", client_request_id="test_lineage_0001", operations=[],
        ),
        caller=AuthClaims(user_id="u1", account_id="a1"),
        workflow=port,  # type: ignore[arg-type]
        catalog=_CleanCatalog(),  # type: ignore[arg-type]
        kind=WORKFLOW,
    )

    assert port.create_draft_calls == [{"template_id": "wftpl_gst"}]


@pytest.mark.asyncio
async def test_save_stamps_connection_requirements_from_the_catalog() -> None:
    """The cure, not the backstop: the document becomes self-describing at save,
    so previews and resource-refs get the same answer readiness does — instead of
    each reader re-deriving (which is how they drifted apart)."""
    from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
        WorkflowAdapter,
    )

    adapter = WorkflowAdapter(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        catalog=_FakeCatalog({"connector.gmail.read": "connector_ref:gmail"}),
    )
    doc = {
        "steps": [{"id": "s0", "capabilityRef": "connector.gmail.read"}],
        # an entry the catalog can't know must survive untouched
        "requirements": [{"ref": "input:file", "kind": "input", "resolve_at": "runtime"}],
    }

    stamped = await adapter._stamp_connection_requirements(doc)

    refs = [(r["ref"], r.get("provider_ref")) for r in stamped["requirements"]]
    assert ("input:file", None) in refs
    assert ("credential_ref:gmail", "connector_ref:gmail") in refs


@pytest.mark.asyncio
async def test_save_does_not_duplicate_an_already_declared_provider() -> None:
    from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
        WorkflowAdapter,
    )

    adapter = WorkflowAdapter(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        catalog=_FakeCatalog({"connector.gmail.read": "connector_ref:gmail"}),
    )
    doc = {
        "steps": [{"id": "s0", "capabilityRef": "connector.gmail.read"}],
        "requirements": [
            {"ref": "credential_ref:gmail", "kind": "credential",
             "provider_ref": "connector_ref:gmail", "resolve_at": "provision"}
        ],
    }

    stamped = await adapter._stamp_connection_requirements(doc)

    assert len(stamped["requirements"]) == 1


@pytest.mark.asyncio
async def test_removing_a_step_drops_the_connector_nothing_else_needs() -> None:
    """Found live (2026-08-15): deleting the only step that used Google Drive
    left `requirements` still demanding it — publish asked to connect an account
    nothing in the workflow referenced anymore. `existing + added` never shrinks;
    this is the reconciliation that lets it.
    """
    from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
        WorkflowAdapter,
    )

    adapter = WorkflowAdapter(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        catalog=_FakeCatalog({"connector.gmail.read": "connector_ref:gmail"}),
    )
    # `steps` no longer has the drive step — this is the document AFTER
    # `remove_step`, exactly what the save path receives.
    doc = {
        "steps": [{"id": "s0", "capabilityRef": "connector.gmail.read"}],
        "requirements": [
            {"ref": "credential_ref:gmail", "kind": "credential",
             "provider_ref": "connector_ref:gmail", "resolve_at": "provision"},
            {"ref": "credential_ref:google_drive", "kind": "credential",
             "provider_ref": "connector_ref:google_drive", "resolve_at": "provision"},
        ],
    }

    stamped = await adapter._stamp_connection_requirements(doc)

    providers = {r.get("provider_ref") for r in stamped["requirements"]}
    assert providers == {"connector_ref:gmail"}


@pytest.mark.asyncio
async def test_swapping_a_step_s_capability_adds_the_new_connector() -> None:
    """The other half of the same fix: `replace_step` onto a different provider
    must be DISCOVERED, not just have its old requirement survive."""
    from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
        WorkflowAdapter,
    )

    adapter = WorkflowAdapter(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        catalog=_FakeCatalog({"connector.slack.send_channel_message": "connector_ref:slack"}),
    )
    # Was Gmail; the step now reads Slack, but the stale Gmail entry is still here.
    doc = {
        "steps": [{"id": "s0", "capabilityRef": "connector.slack.send_channel_message"}],
        "requirements": [
            {"ref": "credential_ref:gmail", "kind": "credential",
             "provider_ref": "connector_ref:gmail", "resolve_at": "provision"},
        ],
    }

    stamped = await adapter._stamp_connection_requirements(doc)

    providers = {r.get("provider_ref") for r in stamped["requirements"]}
    assert providers == {"connector_ref:slack"}


@pytest.mark.asyncio
async def test_a_requirement_the_catalog_cannot_derive_survives_pruning() -> None:
    """`input`/`otp`/`approval` kinds have no `provider_ref` to reconcile against
    — they must never be treated as stale just because they cannot be re-derived."""
    from repkate_backend.modules.workflow_service.definition.workflow_adapter import (
        WorkflowAdapter,
    )

    adapter = WorkflowAdapter(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        catalog=_FakeCatalog({"connector.gmail.read": "connector_ref:gmail"}),
    )
    doc = {
        "steps": [{"id": "s0", "capabilityRef": "connector.gmail.read"}],
        "requirements": [
            {"ref": "input:sales_file", "kind": "input", "resolve_at": "runtime"},
        ],
    }

    stamped = await adapter._stamp_connection_requirements(doc)

    refs = {r["ref"] for r in stamped["requirements"]}
    assert "input:sales_file" in refs
