"""The pipeline behind `POST /workflows/operations`: resolve a starting document, apply the batch, validate, save. One function, so create-from-"""


from __future__ import annotations

from copy import deepcopy
from typing import Any

from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.workflow_service.authoring import (
    OperationsFailed,
    apply_identity,
)
from repkate_backend.modules.workflow_service.catalog.service import CapabilityCatalogService
from repkate_backend.modules.workflow_service.definition.schemas import WorkflowDocument
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    Change,
    Problem,
    WorkflowOperationsRequest,
    WorkflowOperationsResponse,
)
from repkate_backend.modules.workflow_service.kinds import WorkflowKind
from repkate_backend.shared.interactions import ClarificationItem, from_missing_param

from .document import load as load_document
from .document import migrate
from .ports import WorkflowPort

#: Mapping-error codes that never block a SAVE — they block publish, and each
#: becomes a question the user can answer.
#:
#:   required_missing — a required field with no mapping at all
#:   unknown_step     — a mapping that points at a step that no longer exists,
#:                      which is what deleting a referenced step produces. The
#:                      draft still saves and the field is asked for again;
#:                      rejecting the batch would strand the user with an edit
#:                      they cannot complete.
_SOFT_CODES = frozenset({"required_missing", "unknown_step"})


class WorkflowNotFound(Exception):
    """`workflow_id` doesn't resolve for this account. The router turns this into
    a 404 — kept as an exception rather than a response `status` because it
    means the request named nothing real, not that an operation failed."""


class TemplateNotFound(Exception):
    """`template_id` doesn't resolve for this account. See `WorkflowNotFound`."""


async def run_workflow_operations(
    body: WorkflowOperationsRequest,
    *,
    caller: AuthClaims,
    workflow: WorkflowPort,
    catalog: CapabilityCatalogService,
    kind: WorkflowKind,
) -> WorkflowOperationsResponse:
    """Resolve a starting document, apply the batch, validate, save.

    `kind` is how both grammars reuse this pipeline: the sequence is identical,
    only what a batch MEANS differs. It is resolved once by the caller — the
    route or the authoring tool — and passed in, so this function never asks
    what kind of document it holds and the two grammars still meet nowhere.
    """
    document, base_document, current_version_id = await _resolve_starting_document(
        body, caller=caller, workflow=workflow, blank=kind.blank()
    )

    if body.workflow_id and body.base_version_id != current_version_id:
        return WorkflowOperationsResponse(
            status="conflict",
            workflow_id=body.workflow_id,
            current_version_id=current_version_id,
        )

    apply_identity(document, base_document, name_hint=body.name or "")

    try:
        document = kind.apply(document, body.operations)
    except OperationsFailed as exc:
        return WorkflowOperationsResponse(
            status="rejected",
            workflow_id=body.workflow_id,
            problems=[
                Problem(
                    step_id="", field="", code="operation_failed",
                    message=f"operation {exc.failure.index} ({exc.failure.op}): "
                    f"{exc.failure.error}",
                )
            ],
        )

    # Catalog-owned facts the author never writes, stamped BEFORE validation and
    # before the preview so the plan card shows what will really happen.
    document = await kind.derive(document, catalog)

    result = await catalog.validate_workflow(document)
    hard = [error for error in result.errors if error.code not in _SOFT_CODES]
    if hard:
        return WorkflowOperationsResponse(
            status="rejected",
            workflow_id=body.workflow_id,
            # The operations APPLIED cleanly; it was validation that said no. The
            # resulting document is what a caller needs to explain the rejection
            # (which step ids actually exist), so it is not withheld here.
            workflow_json=document,
            problems=[
                Problem(step_id=e.op_id, field=e.where, code=e.code, message=e.message)
                for e in hard
            ],
        )
    soft = [e for e in result.errors if e.code in _SOFT_CODES]
    missing = [
        _missing_item(e, await _schema_property(e, document, catalog)) for e in soft
    ]

    if body.dry_run:
        return WorkflowOperationsResponse(
            status="preview",
            workflow_id=body.workflow_id,
            current_version_id=current_version_id,
            workflow_json=document,
            changes=_changes(body),
            missing=missing,
        )

    saved = await _persist(document, body, caller=caller, workflow=workflow)
    return WorkflowOperationsResponse(
        status="applied",
        created=not body.workflow_id,
        workflow_id=str(getattr(saved, "id", body.workflow_id)),
        version_id=str(getattr(saved, "draft_version_id", None) or ""),
        workflow_json=document,
        changes=_changes(body),
        missing=missing,
    )


async def _resolve_starting_document(
    body: WorkflowOperationsRequest,
    *,
    caller: AuthClaims,
    workflow: WorkflowPort,
    blank: dict[str, Any],
) -> tuple[dict[str, Any], WorkflowDocument | None, str | None]:
    """The document operations run against, the base for `apply_identity`, and
    the version the edit is expected to be based on (for the conflict check).
    Only an EDIT has a base — create always starts identity fresh, from a
    template or blank."""
    if body.workflow_id:
        existing = await workflow.get_workflow(body.workflow_id, caller.account_id, caller=caller)
        if existing is None:
            raise WorkflowNotFound(body.workflow_id)
        stored_json = existing.get("workflowJson") if isinstance(existing, dict) else None
        if not stored_json:
            # A workflow row with no version at all — every create_draft mints
            # one, so this means the row is corrupt. NEVER treat it as blank:
            # that would re-mint the document's identity slug on what the
            # caller believes is an edit, and look like the workflow was wiped.
            raise RuntimeError(f"workflow {body.workflow_id!r} has no version to edit")
        base = load_document(stored_json)
        # The version the caller's plan was built ON: its draft when it has one,
        # otherwise the live version it is about to branch from.
        #
        # This used to read `draftVersionId` alone, which made the FIRST edit of
        # any live workflow impossible: there is no draft yet, so the comparison
        # below was `<active id> != None` — always a conflict — while the request
        # schema requires `base_version_id`. Between them, every possible request
        # was refused, and the client (which sends `draft ?? active`, correctly)
        # got a 200 carrying "conflict" and quietly saved nothing.
        current_version_id = (
            (existing.get("draftVersionId") or existing.get("activeVersionId"))
            if isinstance(existing, dict)
            else None
        )
        # The RAW document, migrated — not a model round-trip, which would inject
        # every default into the stored JSON and change its content hash on an
        # edit that altered nothing.
        return migrate(deepcopy(stored_json)), base, current_version_id

    if body.template_id:
        template = await workflow.get_template(body.template_id, caller.account_id)
        if template is None:
            raise TemplateNotFound(body.template_id)
        return migrate(deepcopy(template["workflowJson"])), None, None

    return deepcopy(blank), None, None


async def _persist(
    document: dict[str, Any],
    body: WorkflowOperationsRequest,
    *,
    caller: AuthClaims,
    workflow: WorkflowPort,
) -> Any:
    config = {"workflowJson": document}
    if body.workflow_id:
        return await workflow.update_config(
            account_id=caller.account_id, workflow_id=body.workflow_id, config=config,
        )
    return await workflow.create_draft(
        account_id=caller.account_id,
        user_id=caller.user_id,
        name=document.get("name") or body.name or "Untitled Workflow",
        config=config,
        template_id=body.template_id,
    )


async def _schema_property(
    error: Any, document: dict[str, Any], catalog: CapabilityCatalogService,
) -> dict[str, Any]:
    """The capability schema property behind a `required_missing` error.

    Delegates: the publish gate resolves the same property for the same error,
    and two lookups would eventually word the same blank two ways.
    """
    return await catalog.schema_property(
        document, op_id=error.op_id, field=error.where.removeprefix("params.")
    )


def _missing_item(error: Any, prop: dict[str, Any]) -> ClarificationItem:
    """A `required_missing` mapping error as a render-ready clarification.

    The wording lives in `shared/interactions/requirements.py`, because the
    publish gate and the app's setup page have to ask the identical question.
    """
    return from_missing_param(
        op_id=error.op_id, field=error.where.removeprefix("params."), schema_property=prop
    )


def _changes(body: WorkflowOperationsRequest) -> list[Change]:
    return [
        Change(index=index, op=operation.op, label=_label(operation))
        for index, operation in enumerate(body.operations)
    ]


def _label(operation: Any) -> str:
    name = getattr(operation, "name", None)
    step_id = getattr(operation, "step_id", None)
    return f"{operation.op}: {name or step_id or ''}".strip(": ")
