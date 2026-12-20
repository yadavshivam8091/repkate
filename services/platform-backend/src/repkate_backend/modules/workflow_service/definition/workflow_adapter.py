"""Workflow adapter — read, list, version history, author (draft), delete. Backs ``WorkflowPort``. The one place that reads/writes ``workflow`` +"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError as PydanticValidationError

from repkate_backend.common.ids import new_id
from repkate_backend.common.pagination import Page
from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import get_logger
from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.workflow_service.catalog.capabilities.connections import (
    is_connection_requirement_kind,
)
from repkate_backend.shared.streaming.state_sync import content_sha256

from ..kinds import parse, resolve
from .exceptions import WorkflowInUseByAppError
from .models import Workflow, WorkflowVersion
from .repositories import WorkflowRepository, WorkflowVersionRepository
from .schemas import WorkflowListItemOut, WorkflowVersionOut
from .types import JsonObject

log = get_logger(__name__)


class WorkflowAdapter(BaseService):
    def __init__(
        self,
        workflows: WorkflowRepository,
        versions: WorkflowVersionRepository,
        catalog: Any | None = None,
        templates: Any | None = None,
        app_sections_provider: Any | None = None,
    ) -> None:
        self._workflows = workflows
        self._versions = versions
        # Only needed by archive, to refuse one that app sections still feed off.
        # A PROVIDER, not the service: this module registers before Product App
        # does, so resolving eagerly would capture None and disable the guard
        # for the process's whole life — the exact silent failure it exists to
        # prevent. Resolved per call instead, when both are up.
        self._app_sections_provider = app_sections_provider
        # Only needed by validate_workflow (authoring). Callers that just read or
        # write drafts — e.g. the orchestration graph — leave it None.
        self._catalog = catalog
        # Only needed by get_template (authoring from a template). Same reasoning.
        self._templates = templates

    # ── Read ──

    async def get_workflow(
        self,
        workflow_id: str,
        account_id: str,
        *,
        caller: AuthClaims,
    ) -> JsonObject | None:
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            log.info("workflow_read_not_found", workflow_id=workflow_id, account_id=account_id)
            return None
        # Show the in-progress draft (what the user edits/deploys) when present; else
        # the live version. So a never-deployed (draft-only) workflow is still readable.
        version_id = workflow.draft_version_id or workflow.active_version_id
        version = await self._versions.get(version_id) if version_id else None
        return {
            "id": workflow.id,
            "accountId": workflow.account_id,
            "name": workflow.name,
            "kind": workflow.kind,
            "status": workflow.status,
            "workflowTemplateId": workflow.workflow_template_id,
            "activeVersionId": workflow.active_version_id,
            "draftVersionId": workflow.draft_version_id,
            "resourceRefs": workflow.resource_refs,
            "version": version.version if version is not None else None,
            "workflowJson": version.workflow_json if version is not None else None,
        }

    async def get_template(self, template_id: str, account_id: str) -> JsonObject | None:
        """A curated template's document, shaped like ``get_workflow``'s.

        Deliberately the same envelope: the authoring turn treats "the document I
        am working on" identically whether it came from the user's draft or from
        a template, so the only thing that differs upstream is which loader ran.

        ``templates`` is optional on this adapter — callers that never author
        (the orchestration graph) leave it None, exactly as ``catalog`` is.
        """
        if self._templates is None:
            return None
        template = await self._templates.get_for_account(template_id, account_id)
        if template is None:
            log.info("template_read_not_found", template_id=template_id, account_id=account_id)
            return None
        return {
            "id": template.id,
            "name": template.name,
            "description": template.description,
            "category": template.category,
            # No workflow exists yet — these are the fields a draft would carry,
            # left null so a reader cannot mistake a template for a saved workflow.
            "workflowTemplateId": template.id,
            "activeVersionId": None,
            "draftVersionId": None,
            "version": template.version,
            "workflowJson": template.workflow_json,
        }

    async def search_templates(self, query: str, account_id: str) -> list[dict[str, Any]]:
        """Receipts for the templates that plausibly do what ``query`` says —
        id, name, one line. The document stays behind ``get_template``, so a
        search can never drag a whole workflow into a conversation."""
        if self._templates is None:
            return []
        rows = await self._templates.search_for_account(account_id, query)
        return [
            {"template_id": row.id, "name": row.name, "one_line": row.description or ""}
            for row in rows
        ]

    async def list_workflows(
        self,
        account_id: str,
        *,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> Page[WorkflowListItemOut]:
        """The account's workflows with a derived state badge (draft/live/live_editing)."""
        rows = await self._workflows.list_by_account(
            account_id, status=status, limit=limit, cursor=cursor
        )
        items = [WorkflowListItemOut.from_workflow(w) for w in rows]
        # Keyset: hand back the last row's created_at as the next cursor (full page only).
        next_cursor = rows[-1].created_at.isoformat() if len(rows) == limit else None
        return Page(items=items, next_cursor=next_cursor)

    async def list_versions(
        self, workflow_id: str, account_id: str
    ) -> list[WorkflowVersionOut] | None:
        """Version history (newest first); None when the workflow isn't found."""
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None
        versions = await self._versions.list_for_workflow(workflow_id)
        return [WorkflowVersionOut.model_validate(v) for v in versions]

    async def get_version(
        self, workflow_id: str, version_id: str, account_id: str
    ) -> JsonObject | None:
        """A specific version's full ``workflow_json`` (read-only); None if not found."""
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None
        version = await self._versions.get(version_id)
        if version is None or version.workflow_id != workflow_id:
            return None
        return {
            "id": version.id,
            "workflowId": version.workflow_id,
            "version": version.version,
            "status": version.status,
            "parentVersionId": version.parent_version_id,
            "contentSha256": version.content_sha256,
            "workflowJson": version.workflow_json,
        }

    # ── Validate ──

    async def validate_workflow(self, workflow_json: dict[str, Any]) -> list[str]:
        """Deterministic catalog + mapping validation of an authored document.

        No LLM: the catalog owns "does this capability exist for this account" and
        the shared mapping validator owns "do these params/refs typecheck". Shape
        errors (a document that isn't even ``workflow.v1``) come back as one error
        rather than raising, so an authoring caller can hand them to a retry.
        """
        if self._catalog is None:
            raise RuntimeError("WorkflowAdapter was built without a catalog; cannot validate")
        try:
            parse(workflow_json)
        except PydanticValidationError as exc:
            return [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        result = await self._catalog.validate_workflow(workflow_json)
        return [str(error) for error in result.errors]

    # ── Author (draft) ──

    async def create_draft(
        self,
        *,
        account_id: str,
        user_id: str,
        name: str,
        config: dict[str, Any],
        template_id: str | None = None,
    ) -> Workflow:
        workflow_json = _workflow_json(config)
        # Same stamps `_save_draft` applies. Without them a workflow created here
        # — a template instantiation, say — carries no requirements manifest and
        # no catalog output shapes, so readiness and previews read it differently
        # from an identical workflow that happened to be saved via an edit.
        workflow_json = await self._stamp_connection_requirements(workflow_json)
        workflow_json = await self._stamp_step_outputs(workflow_json)
        workflow = await self._workflows.create(
            Workflow(
                id=new_id("workflow"),
                account_id=account_id,
                created_by_user_id=user_id,
                name=name,
                # Derived from the document's `schemaVersion` rather than passed
                # in: the row and the document it points at must agree, and the
                # chat turn asks the ROW which author it is talking to. Deriving
                # it here means every create path — chat, template, app install —
                # stamps it the same.
                kind=resolve(workflow_json).row_kind,
                status="draft",
                resource_refs=_resource_refs(workflow_json),
                # Found live (2026-08-15): never stamped, so a workflow made
                # from a template could never be traced back to it —
                # `ProductAppInstaller.template_of` and
                # `ProductAppWorkflowSource.template_app_spec` both key off
                # this, so re-sharing a built app and frozen specs both
                # silently no-opped for every workflow ever created here.
                workflow_template_id=template_id,
            )
        )
        version = await self._versions.create(
            WorkflowVersion(
                id=new_id("workflow_version"),
                workflow_id=workflow.id,
                version=1,
                status="draft",
                created_by_user_id=user_id,
                parent_version_id=None,
                content_sha256=content_sha256(workflow_json),
                workflow_json=workflow_json,
            )
        )
        # Point the DRAFT pointer at v1; ``active_version_id`` stays NULL until the first
        # deploy promotes a draft to LIVE.
        updated = await self._workflows.update(
            workflow.id, account_id, draft_version_id=version.id
        )
        return updated or workflow

    async def update_config(
        self,
        *,
        account_id: str,
        workflow_id: str,
        config: dict[str, Any],
        status: str | None = None,
    ) -> Workflow | None:
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None
        workflow_json = _workflow_json(config)
        # status="active" is the deploy COMMIT → promote the draft to live; everything
        # else is an authoring write to the draft (the live version is untouched).
        if status == "active":
            return await self._promote(workflow, account_id, workflow_id, workflow_json)
        return await self._save_draft(workflow, account_id, workflow_id, workflow_json)

    async def set_status(
        self, *, account_id: str, workflow_id: str, status: str
    ) -> Workflow | None:
        """Status column only — no version written, no draft touched."""
        return await self._workflows.update(workflow_id, account_id, status=status)

    async def _stamp_connection_requirements(
        self, workflow_json: dict[str, Any]
    ) -> dict[str, Any]:
        """Write the connection requirements the catalog derives from the steps.

        An authored document declares `capabilityRef` and nothing else — an LLM has
        no reason to also emit a `requirements` manifest, and it shouldn't: the
        mapping from capability to provider is catalog data, not a judgement.
        Deriving it once here, at the single write chokepoint, keeps the document
        self-describing for every reader (previews, resource refs) instead of each
        one re-deriving — which is exactly how readiness and template previews
        drifted apart.

        Reconciled both ways, not just appended to: a connection-kind entry whose
        provider no longer matches any current step is dropped (its step was
        removed or swapped away from it), and a newly needed one is added. Entries
        the catalog can't derive (`input`, `otp`, `approval` — no `provider_ref` to
        check) are preserved untouched regardless, since pruning them isn't this
        function's call to make.
        """
        if self._catalog is None:
            return workflow_json
        derive = getattr(self._catalog, "connection_requirements_for", None)
        if derive is None:
            return workflow_json

        steps = workflow_json.get("steps") or []
        refs = {
            ref
            for step in steps
            if isinstance(step, dict) and (ref := _capability_ref_of(step))
        }
        # An agent's connections come from what it may CALL, not from its single
        # step: a granted tool is a capability ref like any other. Collected here
        # rather than anywhere else because this reconciliation drops connection
        # entries no current ref explains — miss them and every save wipes them.
        agent = workflow_json.get("agent")
        tools = agent.get("tools") or [] if isinstance(agent, dict) else []
        refs |= {
            str(tool["capability_ref"])
            for tool in tools
            if isinstance(tool, dict) and tool.get("capability_ref")
        }
        if not refs:
            return workflow_json
        try:
            required = await derive(refs)
        except Exception as exc:  # noqa: BLE001 - metadata must not fail a save
            log.warning("connection_requirements_stamp_failed", error=str(exc))
            return workflow_json

        existing = [r for r in (workflow_json.get("requirements") or []) if isinstance(r, dict)]
        # A connection-kind entry is exactly what `derive()` would say for the
        # steps present RIGHT NOW — so one whose provider is no longer in that
        # set belongs to a step that was removed or swapped away from it. Drop
        # it; keeping it would block publish on an account nothing uses anymore
        # (found live: removing the only step needing Google Drive left the
        # requirement behind, asking to connect it forever).
        #
        # Entries the catalog can't derive (`input`, `otp`, `approval`) are not
        # this function's to prune — they carry no `provider_ref` to check
        # against, and untouched is the documented contract for them.
        current_providers = {entry["provider_ref"] for entry in required}
        kept = [
            r
            for r in existing
            if not is_connection_requirement_kind(str(r.get("kind") or ""))
            or r.get("provider_ref") in current_providers
        ]
        seen = {r.get("provider_ref") for r in kept if r.get("provider_ref")}
        added = [entry for entry in required if entry["provider_ref"] not in seen]
        if kept == existing and not added:
            return workflow_json
        return {**workflow_json, "requirements": [*kept, *added]}

    async def _stamp_step_outputs(self, workflow_json: dict[str, Any]) -> dict[str, Any]:
        """Write catalog-owned output shapes and versions onto workflow steps.

        Same reasoning as the requirements stamp, one step down: what a step produces
        is catalog fact. Authored values are overwritten rather than merged — a stale
        or invented field is worse than none, because downstream steps reference it
        and it validates.
        """
        if self._catalog is None:
            return workflow_json
        derive_outputs = getattr(self._catalog, "output_fields_for", None)
        derive_versions = getattr(self._catalog, "capability_versions_for", None)
        if derive_outputs is None and derive_versions is None:
            return workflow_json

        steps = [s for s in (workflow_json.get("steps") or []) if isinstance(s, dict)]
        refs = {ref for step in steps if (ref := _capability_ref_of(step))}
        if not refs:
            return workflow_json
        by_ref: dict[str, dict[str, str]] = {}
        versions: dict[str, str] = {}
        if derive_outputs is not None:
            try:
                by_ref = await derive_outputs(refs)
            except Exception as exc:  # noqa: BLE001 - metadata must not fail a save
                log.warning("step_outputs_stamp_failed", error=str(exc))
        if derive_versions is not None:
            try:
                versions = await derive_versions(refs)
            except Exception as exc:  # noqa: BLE001 - metadata must not fail a save
                log.warning("step_versions_stamp_failed", error=str(exc))

        stamped = []
        for step in steps:
            ref = _capability_ref_of(step)
            if ref is None:
                stamped.append(step)
                continue
            updated = dict(step)
            if ref in by_ref:
                updated["output"] = by_ref[ref]
            if ref in versions:
                updated["capabilityVersion"] = versions[ref]
            stamped.append(updated)
        return {**workflow_json, "steps": stamped}

    async def _save_draft(
        self,
        workflow: Workflow,
        account_id: str,
        workflow_id: str,
        workflow_json: dict[str, Any],
    ) -> Workflow | None:
        """Authoring write — the draft is MUTABLE (max one per workflow).

        Edits update the single draft row **in place** (no per-edit history; dedup on
        the hash skips a no-op). A draft is *minted* only when none exists — branched
        from the live version (or fresh v1). Immutable history accrues only at deploy
        (``_promote`` freezes the running version, later superseded). The live
        ``active_version_id`` is never touched here (coexistence)."""
        workflow_json = await self._stamp_connection_requirements(workflow_json)
        workflow_json = await self._stamp_step_outputs(workflow_json)
        new_hash = content_sha256(workflow_json)
        current = (
            await self._versions.get(workflow.draft_version_id)
            if workflow.draft_version_id is not None
            else None
        )
        new_draft_id: str | None = None
        if current is not None:
            # Mutate the existing draft in place (skip a no-op edit — dedup on the hash).
            if current.content_sha256 != new_hash:
                await self._versions.update(
                    current.id, workflow_json=workflow_json, content_sha256=new_hash
                )
        else:
            # No pending draft → branch a new one from the live version (or fresh v1).
            base = (
                await self._versions.get(workflow.active_version_id)
                if workflow.active_version_id is not None
                else None
            )
            created = await self._versions.create(
                WorkflowVersion(
                    id=new_id("workflow_version"),
                    workflow_id=workflow_id,
                    version=(base.version + 1) if base is not None else 1,
                    status="draft",
                    parent_version_id=base.id if base is not None else None,
                    content_sha256=new_hash,
                    workflow_json=workflow_json,
                )
            )
            new_draft_id = created.id
        fields: dict[str, Any] = {
            "resource_refs": _resource_refs(workflow_json),
            "name": _workflow_name(workflow_json, fallback=workflow.name),
        }
        if new_draft_id is not None:
            fields["draft_version_id"] = new_draft_id
        # A live workflow stays "active" while a new draft is authored; otherwise "draft".
        fields["status"] = "active" if workflow.active_version_id is not None else "draft"
        return await self._workflows.update(workflow_id, account_id, **fields)

    async def _promote(
        self,
        workflow: Workflow,
        account_id: str,
        workflow_id: str,
        workflow_json: dict[str, Any],
    ) -> Workflow | None:
        """Deploy commit: promote the pending draft → LIVE, demote the old live →
        superseded, and clear the draft pointer (forward-only history)."""
        draft = (
            await self._versions.get(workflow.draft_version_id)
            if workflow.draft_version_id is not None
            else None
        )
        if draft is None:
            # Nothing pending to promote (e.g. redeploy with no changes). Keep the live
            # version; seed a first version only if the workflow has none yet.
            if workflow.active_version_id is not None:
                return await self._workflows.update(
                    workflow_id,
                    account_id,
                    status="active",
                    name=_workflow_name(workflow_json, fallback=workflow.name),
                    resource_refs=_resource_refs(workflow_json),
                )
            created = await self._versions.create(
                WorkflowVersion(
                    id=new_id("workflow_version"),
                    workflow_id=workflow_id,
                    version=1,
                    status="active",
                    parent_version_id=None,
                    content_sha256=content_sha256(workflow_json),
                    workflow_json=workflow_json,
                )
            )
            return await self._workflows.update(
                workflow_id,
                account_id,
                active_version_id=created.id,
                status="active",
                name=_workflow_name(workflow_json, fallback=workflow.name),
                resource_refs=_resource_refs(workflow_json),
            )
        # An EMPTY draft is never promoted over a live version.
        #
        # These exist: `update_config` used to treat any status other than
        # "active" as a draft save, so pausing a workflow wrote `{}` as version
        # N+1. That is fixed at the source (`set_status`), but the rows it left
        # behind are still on disk, and promoting one would replace a working
        # automation with nothing — silently, since publishing reports success.
        # It also makes a live workflow read as "Live · editing" forever.
        if not (draft.workflow_json or {}).get("steps"):
            log.warning(
                "empty_draft_not_promoted",
                workflow_id=workflow_id,
                draft_version_id=draft.id,
            )
            await self._versions.update(draft.id, status="superseded")
            return await self._workflows.update(
                workflow_id,
                account_id,
                draft_version_id=None,
                status="active",
            )

        # Demote the outgoing live version, promote the draft.
        if workflow.active_version_id is not None and workflow.active_version_id != draft.id:
            await self._versions.update(workflow.active_version_id, status="superseded")
        await self._versions.update(draft.id, status="active")
        return await self._workflows.update(
            workflow_id,
            account_id,
            active_version_id=draft.id,
            draft_version_id=None,
            status="active",
            name=_workflow_name(workflow_json, fallback=workflow.name),
            resource_refs=_resource_refs(workflow_json),
        )

    async def get_workflow_pointers(
        self, *, account_id: str, workflow_id: str
    ) -> tuple[str | None, str | None]:
        """Return ``(draft_version_id, active_version_id)`` without loading the full JSON."""
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None, None
        return workflow.draft_version_id, workflow.active_version_id

    async def get_config(self, *, account_id: str, workflow_id: str) -> dict[str, Any]:
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            raise ValueError(f"Workflow not found: {workflow_id}")
        # Prefer the in-progress draft (what you're authoring/deploying); else the live.
        version_id = workflow.draft_version_id or workflow.active_version_id
        workflow_json: dict[str, Any] = {}
        if version_id is not None:
            version = await self._versions.get(version_id)
            if version is not None:
                workflow_json = dict(version.workflow_json or {})
        return {"workflowJson": workflow_json}

    async def restore_version(
        self, *, account_id: str, workflow_id: str, from_version_id: str
    ) -> Workflow | None:
        """Restore a previous version: clone its ``workflow_json`` into the draft
        (mutating the current draft, or branching one). Forward-only — the restored
        content becomes a draft to author/deploy; history is untouched. Returns None if
        the version is unknown or doesn't belong to the workflow."""
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None
        version = await self._versions.get(from_version_id)
        if version is None or version.workflow_id != workflow_id:
            return None
        return await self._save_draft(
            workflow, account_id, workflow_id, dict(version.workflow_json or {})
        )

    async def archive(self, *, account_id: str, workflow_id: str, caller: AuthClaims) -> None:
        """Refuses while app sections still read from this workflow.

        A workflow is never hard-deleted, so nothing cascades — but a section
        whose feed is archived keeps rendering with no way to know why. Naming
        the sections is what makes the refusal actionable.
        """
        sections = self._app_sections_provider() if self._app_sections_provider else None
        if sections is not None:
            in_use = await sections.sections_using_workflow(workflow_id, account_id)
            if in_use:
                where = ", ".join(
                    f"{section_name!r} in {app_name!r}" for _, section_name, app_name in in_use
                )
                raise WorkflowInUseByAppError(
                    f"Used by {len(in_use)} "
                    f"{'section' if len(in_use) == 1 else 'sections'}: {where}. "
                    "Remove those first."
                )
        await self._workflows.update(workflow_id, account_id, status="archived")


def _capability_ref_of(step: dict[str, Any]) -> str | None:
    """A step's capability ref under either spelling (wire camelCase or field name)."""
    ref = step.get("capabilityRef") or step.get("capability_ref")
    return ref if isinstance(ref, str) else None


def _workflow_json(config: dict[str, Any]) -> dict[str, Any]:
    raw = config.get("workflowJson")
    return dict(raw) if isinstance(raw, dict) else {}


def _workflow_name(workflow_json: dict[str, Any], *, fallback: str) -> str:
    name = str(workflow_json.get("name") or "").strip()
    return name or fallback


def _resource_refs(workflow_json: dict[str, Any]) -> list[str]:
    """Flat refs/tools of a workflow for the reverse-lookup index."""
    refs: set[str] = set()
    for requirement in workflow_json.get("requirements") or []:
        ref = requirement.get("ref") if isinstance(requirement, dict) else None
        if ref:
            refs.add(str(ref))
    for step in workflow_json.get("steps") or []:
        capability_ref = step.get("capabilityRef") or step.get("capability_ref")
        category = step.get("category")
        provider = step.get("provider")
        if capability_ref:
            refs.add(f"capability:{capability_ref}")
        if category in {"connector", "mcp"} and provider:
            refs.add(f"connector:{provider}")
        elif category == "browser" and provider:
            refs.add(f"portal:{provider}")
        tool = step.get("tool") or {}
        name = tool.get("name")
        if tool.get("type") == "portal" and name:
            refs.add(f"portal:{name}")
        elif tool.get("type") == "connector" and name:
            refs.add(f"connector:{name}")
        for substep in step.get("substeps") or []:
            if substep.get("type"):
                refs.add(f"capability:{substep['type']}")
    return sorted(refs)
