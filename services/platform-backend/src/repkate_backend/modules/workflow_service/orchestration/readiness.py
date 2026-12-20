"""Deterministic workflow readiness checker (shared). Checks workflow policy against account-specific connection assessments owned by"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import ValidationError

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.catalog.capabilities import (
    CapabilityConnectionPort,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.connections import (
    is_connection_requirement_kind,
    provider_ref_for,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import (
    CapabilityStatus,
)
from repkate_backend.modules.workflow_service.catalog.capability_read import (
    CapabilityReadResolver,
)
from repkate_backend.modules.workflow_service.definition.repositories import (
    WorkflowRepository,
    WorkflowVersionRepository,
)
from repkate_backend.modules.workflow_service.definition.schemas import (
    AgentSpec,
    ContinueWorkflowOrchestrationRequest,
    WorkflowDocument,
    WorkflowRequirement,
    WorkflowStep,
)
from repkate_backend.modules.workflow_service.kinds import parse
from repkate_backend.shared.interactions import (
    ClarificationItem,
    from_connection,
    from_declared_input,
    from_missing_param,
    in_answer_order,
)

from .readiness_types import ConnectionRequirement, ReadinessResult, Requirement

log = get_logger(__name__)

#: Deploy-check codes a PERSON can resolve by typing a value — the same set the
#: operations pipeline treats as soft. A mapping pointing at a deleted step
#: (`unknown_step`) is a blank like any other: the field needs a value again.
_ANSWERABLE_CODES = frozenset({"required_missing", "unknown_step"})


class DeployCatalogPort(Protocol):
    async def require_deployable(self, workflow: dict[str, Any]) -> None: ...

    async def connection_requirements_for(
        self, capability_refs: set[str]
    ) -> list[dict[str, object]]: ...

    async def deploy_check(self, workflow: dict[str, Any]) -> Any: ...

    async def schema_property(
        self, workflow: dict[str, Any], *, op_id: str, field: str
    ) -> dict[str, Any]: ...


class ReadinessChecker:
    """The one readiness check: are this workflow's connections and inputs in place?

    Serves both callers. `check_workflow` loads a stored workflow for
    ``GET /workflows/{id}/readiness`` (the pre-publish preview); `check` takes a
    document the deploy pipeline already holds. They MUST agree — a preview that
    says ready and a deploy that then refuses is the worst outcome — which is why
    it is one class and not two.

    `deploy_catalog` is the extra gate publishing needs: every capability the
    document names must actually exist and be enabled in the catalog. Absent for
    the preview, where that gate doesn't apply.
    """

    def __init__(
        self,
        connections: CapabilityConnectionPort,
        *,
        workflows: WorkflowRepository | None = None,
        versions: WorkflowVersionRepository | None = None,
        deploy_catalog: DeployCatalogPort | None = None,
        capability_read: CapabilityReadResolver | None = None,
    ) -> None:
        self._connections = connections
        self._workflows = workflows
        self._versions = versions
        self._deploy_catalog = deploy_catalog
        #: Absent in tests and any caller that hasn't wired it — every question
        #: then simply stays a text box, never an error.
        self._capability_read = capability_read

    async def check(
        self,
        workflow_json: WorkflowDocument,
        account_id: str,
        workflow_id: str | None = None,
        available: ContinueWorkflowOrchestrationRequest | None = None,
    ) -> ReadinessResult:
        available = available or ContinueWorkflowOrchestrationRequest()
        request_refs = {
            *available.profile_refs,
            *available.credential_refs,
            *available.integration_refs,
        }
        available_inputs = set(available.inputs)
        missing: list[Requirement] = []
        satisfied: list[Requirement] = []

        # A scheduled run has no user present to supply lazy runtime inputs. Block
        # publishing unless every required workflow input has either a workflow
        # default or an explicit scheduler input value. On-demand workflows keep
        # resolving these inputs at run time as before.
        scheduled_missing = {
            input_spec.name: input_spec for input_spec in workflow_json.missing_scheduled_inputs()
        }
        scheduled_values = workflow_json.resolved_scheduler_input_json() or {}
        scheduled_satisfied: set[str] = set()
        for input_spec in workflow_json.inputs:
            if not input_spec.required:
                continue
            req = Requirement(
                type="input",
                key=input_spec.name,
                label=input_spec.label or _humanize_input_name(input_spec.name),
                field_type=input_spec.type,
                schedule_default=input_spec.name in scheduled_missing,
            )
            if input_spec.name in scheduled_missing:
                missing.append(req)
            elif (
                workflow_json.scheduler is not None
                and scheduled_values.get(input_spec.name) is not None
            ):
                satisfied.append(req)
                scheduled_satisfied.add(input_spec.name)

        if not workflow_json.requirements:
            # Fallback for a workflow built without a manifest (e.g. hand-made).
            for input_spec in workflow_json.inputs:
                if workflow_json.scheduler is None:
                    continue
                if input_spec.name in scheduled_missing or input_spec.name in scheduled_satisfied:
                    continue
                if input_spec.required and input_spec.name not in available_inputs:
                    missing.append(
                        Requirement(
                            type="input",
                            key=input_spec.name,
                            label=input_spec.label or _humanize_input_name(input_spec.name),
                        )
                    )
        missing.extend(_agent_gaps(workflow_json))
        policies = await self._connection_policies(workflow_json)
        assessments = await self._connections.assess_connections(
            account_id,
            set(policies),
            workflow_id,
            request_refs,
        )
        connections: list[ConnectionRequirement] = []
        for provider_ref, policy in policies.items():
            assessment = assessments[provider_ref]
            connected = assessment.status == CapabilityStatus.connected
            needs_connection = (
                policy.required
                and assessment.requires_connection
                and not connected
            )
            blocks_provisioning = needs_connection and policy.resolve_at == "provision"
            connection = ConnectionRequirement(
                key=provider_ref,
                provider_ref=provider_ref,
                requirement_refs=tuple(sorted(policy.requirement_refs)),
                label=policy.label or assessment.label,
                required=policy.required,
                resolve_at=policy.resolve_at,
                required_at=_required_at(policy.required, policy.resolve_at),
                status=assessment.status,
                requires_connection=assessment.requires_connection,
                available=assessment.available,
                connected=connected,
                needs_connection=needs_connection,
                blocks_provisioning=blocks_provisioning,
                connect=assessment.connect,
            )
            connections.append(connection)

            if not policy.required or policy.resolve_at != "provision":
                continue
            requirement = Requirement(
                type="provider",
                key=provider_ref,
                label=connection.label,
                provider_ref=provider_ref,
                required=True,
                resolve_at="provision",
                capability=policy.capability,
                portal=policy.portal,
                connector=policy.connector,
            )
            if connected:
                satisfied.append(requirement)
            else:
                missing.append(requirement)

        result = ReadinessResult(
            ready=not missing,
            missing=missing,
            satisfied=satisfied,
            connections=connections,
        )
        log.info(
            "workflow_readiness_checked",
            account_id=account_id,
            workflow_id=workflow_id,
            ready=result.ready,
            request_refs=len(request_refs),
            connections=len(connections),
            satisfied=len(satisfied),
            missing=len(missing),
            missing_keys=[req.key for req in missing],
        )
        return result


    async def validate(
        self,
        workflow_json: WorkflowDocument,
        account_id: str,
        workflow_id: str | None = None,
        available: ContinueWorkflowOrchestrationRequest | None = None,
    ) -> ReadinessResult:
        """Readiness for the deploy pipeline, plus the catalog gate publishing needs.

        `require_deployable` raises when the catalog can't run something the
        document names — a hard stop, not a "not ready", because no user action
        fixes it.
        """
        if self._deploy_catalog is not None:
            await self._deploy_catalog.require_deployable(_raw(workflow_json))
        return await self.check(workflow_json, account_id, workflow_id, available)

    async def outstanding(
        self,
        workflow_json: WorkflowDocument,
        account_id: str,
        workflow_id: str | None = None,
    ) -> list[ClarificationItem]:
        """Everything a person must supply before this can go live, as questions.

        The three blockers are found by two different checkers — connections and
        declared blanks by `check`, step parameters by the deploy-check — and
        publishing enforces BOTH. Reporting only the first is why a workflow
        could read "ready" and then refuse to publish; this is the honest answer.
        """
        result = await self.check(workflow_json, account_id, workflow_id)
        document = workflow_json.model_dump(mode="json")
        specs = {
            str(spec.get("name")): spec
            for spec in (document.get("inputs") or [])
            if isinstance(spec, dict) and spec.get("name")
        }
        items = [
            from_connection(key=requirement.key, label=requirement.label)
            if requirement.type == "provider"
            # Blanks and agent gaps ask the same way: a name and the words
            # whoever declared it wrote. Keyed on the type that IS a connection
            # rather than on everything that isn't, so a new requirement type
            # can never inherit "Connect …" by accident.
            else from_declared_input(
                requirement.key, specs.get(requirement.key) or {"label": requirement.label}
            )
            for requirement in result.missing
        ]
        items += await self._missing_params(workflow_json, account_id, document)
        return in_answer_order(items)

    async def _missing_params(
        self, workflow_json: WorkflowDocument, account_id: str, document: dict[str, Any]
    ) -> list[ClarificationItem]:
        """Step parameters the deploy-check will refuse on. Best-effort: a
        catalog that cannot answer must not turn a preview into an error."""
        if self._deploy_catalog is None:
            return []
        try:
            errors = (await self._deploy_catalog.deploy_check(_raw(workflow_json))).errors
        except Exception:  # noqa: BLE001 — a preview never fails on the checker
            log.warning("readiness_param_check_failed")
            return []
        items: list[ClarificationItem] = []
        for error in errors:
            if getattr(error, "code", "") not in _ANSWERABLE_CODES:
                continue
            field = str(getattr(error, "where", "")).removeprefix("params.")
            op_id = str(getattr(error, "op_id", ""))
            prop = await self._deploy_catalog.schema_property(
                document, op_id=op_id, field=field
            )
            item = from_missing_param(op_id=op_id, field=field, schema_property=prop)
            item = await self._with_live_options(item, document, op_id, field, account_id)
            items.append(item)
        return items

    async def _with_live_options(
        self,
        item: ClarificationItem,
        document: dict[str, Any],
        op_id: str,
        field: str,
        account_id: str,
    ) -> ClarificationItem:
        """Upgrade a text box to a real dropdown when this field's options come
        from the account's own connected data — "Which Slack channel?" instead
        of a blind text input. No-op (returns `item` unchanged) whenever there
        is no registry entry, no connection, or the lookup fails; that is the
        resolver's own contract, not a decision made here."""
        if self._capability_read is None:
            return item
        capability_ref = _capability_ref_of(document, op_id)
        if capability_ref is None:
            return item
        options = await self._capability_read.options_for(
            capability_ref, field, account_id=account_id
        )
        if not options:
            return item
        return item.model_copy(update={"input_type": "dropdown", "options": options})

    async def _connection_policies(
        self, workflow_json: WorkflowDocument
    ) -> dict[str, _ConnectionPolicy]:
        """What must be connected before this workflow can run.

        Prefers what the document states. When it states nothing — which is every
        document authored before the save path started stamping the manifest — the
        catalog derives it from each step's `capabilityRef`, and the SAME parser
        handles the result, so a derived requirement and a declared one can't be
        read differently.

        Without this, a Gmail workflow reported `ready=True` with zero connections
        checked, and publishing succeeded onto a runtime that couldn't authenticate.
        """
        stated = _connection_policies(workflow_json)
        if stated or self._deploy_catalog is None:
            return stated

        capability_refs = {
            step.capability_ref for step in _steps(workflow_json) if step.capability_ref
        }
        # A granted tool is a capability ref like any other, so an agent's
        # connections (and the inputs they imply) fall out of the same
        # derivation — there is nothing agent-specific to add here.
        agent = _agent(workflow_json)
        if agent is not None:
            capability_refs |= {tool.capability_ref for tool in agent.tools}
        try:
            entries = await self._deploy_catalog.connection_requirements_for(capability_refs)
        except Exception as exc:  # noqa: BLE001 - never let a catalog blip pass a deploy
            log.warning("connection_requirements_lookup_failed", error=str(exc))
            raise
        if not entries:
            return {}
        derived = workflow_json.model_copy(
            update={"requirements": [WorkflowRequirement.model_validate(e) for e in entries]}
        )
        return _connection_policies(derived)

    async def check_workflow(
        self, workflow_id: str, *, account_id: str
    ) -> ReadinessResult | None:
        """Readiness of a STORED workflow — powers the pre-publish preview.

        Prefers the in-progress draft (what you're about to publish) over the live
        version. Any state that isn't deployable — no version, empty document,
        unparseable JSON — is simply "not ready", never a 500 on a UI poll.
        """
        assert self._workflows is not None and self._versions is not None
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None
        version_id = workflow.draft_version_id or workflow.active_version_id
        if version_id is None:
            return ReadinessResult(ready=False)
        version = await self._versions.get(version_id)
        if version is None or not version.workflow_json:
            return ReadinessResult(ready=False)
        try:
            _, workflow_json = parse(version.workflow_json)
        except ValidationError:
            return ReadinessResult(ready=False)
        return await self.check(workflow_json, account_id, workflow_id)

    async def outstanding_for_workflow(
        self, workflow_id: str, *, account_id: str
    ) -> list[ClarificationItem]:
        """`outstanding` for a STORED workflow — what the preview should show."""
        assert self._workflows is not None and self._versions is not None
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return []
        version_id = workflow.draft_version_id or workflow.active_version_id
        if version_id is None:
            return []
        version = await self._versions.get(version_id)
        if version is None or not version.workflow_json:
            return []
        try:
            _, workflow_json = parse(version.workflow_json)
        except ValidationError:
            return []
        return await self.outstanding(workflow_json, account_id, workflow_id)


@dataclass(slots=True)
class _ConnectionPolicy:
    provider_ref: str
    label: str | None
    required: bool
    resolve_at: str
    capability: str | None = None
    portal: str | None = None
    connector: str | None = None
    requirement_refs: set[str] = field(default_factory=set)


def _connection_policies(workflow_json: WorkflowDocument) -> dict[str, _ConnectionPolicy]:
    """Connection policies stated BY THE DOCUMENT (manifest, else step refs).

    Returns empty for an LLM-authored document, which carries neither — see
    `ReadinessChecker._connection_policies` for the catalog-derived fallback.
    """
    providers: dict[str, _ConnectionPolicy] = {}
    if workflow_json.requirements:
        for requirement in workflow_json.requirements:
            if not is_connection_requirement_kind(requirement.kind):
                continue
            provider_ref = requirement.provider_ref or provider_ref_for(
                requirement.ref, requirement.kind
            )
            if provider_ref is None:
                continue
            _merge_connection_policy(
                providers,
                provider_ref=provider_ref,
                requirement_ref=requirement.ref,
                label=requirement.label,
                required=requirement.required,
                resolve_at=requirement.resolve_at,
            )
        return providers

    # Manifest-less workflows are accepted at this boundary for hand-authored
    # imports. They receive the same normalized provider policy before the
    # catalog performs any connection decision.
    for step in _steps(workflow_json):
        for ref in step.required_refs:
            _append_fallback_connection_policy(
                providers,
                ref=ref,
                category=step.category or step.kind,
                provider=step.provider,
                capability=step.capability_ref,
            )
        for substep in step.substeps:
            for ref in substep.required_refs:
                _append_fallback_connection_policy(
                    providers,
                    ref=ref,
                    category=step.category or step.kind,
                    provider=(
                        substep.portal
                        or substep.connector
                        or _ref_value(substep.connector_ref)
                    ),
                    capability=substep.type,
                )
    return providers


def _ref_type(ref: str) -> str:
    return ref.split(":", 1)[0] if ":" in ref else "ref"


def _ref_value(ref: str | None) -> str | None:
    if not ref:
        return None
    return ref.partition(":")[2] or ref


def _append_fallback_connection_policy(
    policies: dict[str, _ConnectionPolicy],
    *,
    ref: str,
    category: str | None,
    provider: str | None,
    capability: str | None,
) -> None:
    kind = _ref_type(ref)
    if not is_connection_requirement_kind(kind):
        return
    provider_ref = provider_ref_for(ref, kind, category=category, provider=provider)
    if provider_ref is None:
        return
    _merge_connection_policy(
        policies,
        provider_ref=provider_ref,
        requirement_ref=ref,
        label=None,
        required=True,
        resolve_at="provision",
        capability=capability,
        portal=provider if category == "browser" else None,
        connector=provider if category in {"connector", "mcp"} else None,
    )


def _merge_connection_policy(
    policies: dict[str, _ConnectionPolicy],
    *,
    provider_ref: str,
    requirement_ref: str,
    label: str | None,
    required: bool,
    resolve_at: str,
    capability: str | None = None,
    portal: str | None = None,
    connector: str | None = None,
) -> None:
    current = policies.get(provider_ref)
    if current is None:
        policies[provider_ref] = _ConnectionPolicy(
            provider_ref=provider_ref,
            label=label,
            required=required,
            resolve_at=resolve_at,
            capability=capability,
            portal=portal,
            connector=connector,
            requirement_refs={requirement_ref},
        )
        return

    current.requirement_refs.add(requirement_ref)
    if _policy_rank(required, resolve_at) <= _policy_rank(
        current.required, current.resolve_at
    ):
        return
    current.label = label or current.label
    current.required = required
    current.resolve_at = resolve_at
    current.capability = capability or current.capability
    current.portal = portal or current.portal
    current.connector = connector or current.connector


def _policy_rank(required: bool, resolve_at: str) -> int:
    if not required:
        return 1
    return 3 if resolve_at == "provision" else 2


def _required_at(required: bool, resolve_at: str) -> str:
    if not required:
        return "optional"
    return resolve_at


def _raw(workflow_json: WorkflowDocument) -> dict[str, Any]:
    """The document as the validator reads it — aliased, JSON-mode.

    `by_alias` is not optional: the pointer fields serialize as `then`/`else`,
    and lowering them under their python names would silently drop every branch.
    """
    return workflow_json.model_dump(mode="json", by_alias=True)


def _steps(workflow_json: WorkflowDocument) -> list[WorkflowStep]:
    """The document's steps, or none — an agent workflow has no `steps` field.

    Two attribute reads rather than a kind lookup: readiness treats both kinds
    identically everywhere else, and the kind is resolved (once) further out.
    """
    return getattr(workflow_json, "steps", [])


def _agent(workflow_json: WorkflowDocument) -> AgentSpec | None:
    """The document's agent block, or None — see `_steps`."""
    return getattr(workflow_json, "agent", None)


def _agent_gaps(workflow_json: WorkflowDocument) -> list[Requirement]:
    """The two things only an agent can be missing.

    Everything else it needs — connections, values — is derived from its granted
    tools by the machinery above, exactly as for a workflow's steps. These two
    have no capability behind them to derive from: an agent with no instructions
    has nothing to do, and one with no trigger will never be asked to do it.
    """
    agent = _agent(workflow_json)
    if agent is None:
        return []
    gaps: list[Requirement] = []
    if not agent.instructions.strip():
        gaps.append(
            Requirement(
                type="agent",
                key="instructions",
                label="What this assistant should do",
                field_type="string",
            )
        )
    if not workflow_json.triggers:
        gaps.append(
            Requirement(type="agent", key="trigger", label="When this assistant should run")
        )
    return gaps


def _humanize_input_name(name: str) -> str:
    return name.replace("_", " ").strip().capitalize() or name


def _capability_ref_of(document: dict[str, Any], op_id: str) -> str | None:
    """The capability a step or trigger id names — the registry key for live
    options, since a step's own id (`s3`, `slack_post_message`) is whatever the
    author called it, never something a fixed mapping can key on."""
    for node in [*(document.get("steps") or []), *(document.get("triggers") or [])]:
        if isinstance(node, dict) and node.get("id") == op_id:
            ref = node.get("capabilityRef") or node.get("capability_ref")
            return str(ref) if ref else None
    return None
