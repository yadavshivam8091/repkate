"""The plan a template proposes — deterministic, no model.

A template's blanks are statically known (its declared workflow inputs), and
its structure is already decided, so the plan is a transcription plus a list of
questions. Nothing is reasoned about; the same template always produces the
same plan.

It lives here, not in chat, because chat is only one of the surfaces that shows
it: opening a template directly and installing an app both need the identical
plan with no conversation in the picture. Chat wraps this; it does not own it.

The plan is what the card RENDERS. What gets applied is the template document
plus whatever the user changed — re-applying this transcription onto the
template it came from is a no-op by construction.
"""

from __future__ import annotations

import uuid
from typing import Any

from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.shared.interactions import ClarificationItem, from_declared_input


def setup_plan(
    document: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[ClarificationItem]]:
    """The card's operations describe the WHOLE template so the wizard walks
    every part of it, one section each:

      * every trigger  → `add_trigger` (replace_existing) — editing the card's
        schedule replaces the template's, never stacks a second one
      * every step     → `replace_step` with the SAME capability and its current
        input — id and position never move, so re-applying is lossless and the
        user's edits land in place
      * every declared input → `set_workflow_input` (defaults prefilled), plus
        one question per input still without a value
    """
    operations: list[dict[str, Any]] = []
    questions: list[ClarificationItem] = []
    for trigger in document.get("triggers") or []:
        if not isinstance(trigger, dict) or not trigger.get("capabilityRef"):
            continue
        operations.append({
            "op": "add_trigger",
            "capability_ref": str(trigger["capabilityRef"]),
            "input": dict(trigger.get("input") or {}),
            "replace_existing": True,
        })
    for step in document.get("steps") or []:
        if not isinstance(step, dict) or not (step.get("id") and step.get("capabilityRef")):
            continue
        operations.append({
            "op": "replace_step",
            "step_id": str(step["id"]),
            "capability_ref": str(step["capabilityRef"]),
            "name": step.get("name") or None,
            "input": dict(step.get("input") or {}),
        })
    for spec in document.get("inputs") or []:
        if not isinstance(spec, dict) or not spec.get("name"):
            continue
        name = str(spec["name"])
        default = spec.get("default")
        operations.append({"op": "set_workflow_input", "name": name, "value": default})
        if default in (None, ""):
            questions.append(from_declared_input(name, spec))
    return operations, questions


def creation_plan(
    document: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[ClarificationItem]]:
    """The same transcription, for a workflow that does not exist yet.

    `setup_plan` describes a TEMPLATE: the document is already the starting
    point, so its steps are `replace_step` — same ids, same positions, lossless
    to re-apply. Copying a workflow that was never a template has no starting
    point at all, so the steps have to be ADDED, in order, keeping their ids.

    Keeping the ids is the whole reason `add_step` grew a `step_id`: a real
    workflow's later steps read `{{$.steps.s4.output.summary}}`, and so does
    the app's transformer. Re-ided steps would produce a copy that validates
    and then resolves nothing.
    """
    operations: list[dict[str, Any]] = []
    questions: list[ClarificationItem] = []
    # Declarations FIRST: the steps below reference `{{$.inputs.x}}`, and the
    # `set_workflow_input` at the end refuses to write into an input nothing
    # declared — which is how this failed on its first real workflow.
    for spec in document.get("inputs") or []:
        if not isinstance(spec, dict) or not spec.get("name"):
            continue
        operations.append({
            "op": "declare_workflow_input",
            "name": str(spec["name"]),
            "type": str(spec.get("type") or "string"),
            "kind": spec.get("kind"),
            "required": bool(spec.get("required", True)),
            "label": spec.get("label"),
            "description": spec.get("description"),
            "default": spec.get("default"),
        })
    for trigger in document.get("triggers") or []:
        if not isinstance(trigger, dict) or not trigger.get("capabilityRef"):
            continue
        operations.append({
            "op": "add_trigger",
            "capability_ref": str(trigger["capabilityRef"]),
            "input": dict(trigger.get("input") or {}),
            "replace_existing": True,
        })
    for step in document.get("steps") or []:
        if not isinstance(step, dict) or not (step.get("id") and step.get("capabilityRef")):
            continue
        operations.append({
            "op": "add_step",
            "placement": "append",
            "step_id": str(step["id"]),
            "capability_ref": str(step["capabilityRef"]),
            "name": step.get("name") or None,
            "input": dict(step.get("input") or {}),
        })
    # The card's answerable slots, in the same shape the template path uses —
    # so one card renderer, one answer format, whichever plan produced it.
    for spec in document.get("inputs") or []:
        if not isinstance(spec, dict) or not spec.get("name"):
            continue
        name = str(spec["name"])
        default = spec.get("default")
        operations.append({"op": "set_workflow_input", "name": name, "value": default})
        if default in (None, ""):
            questions.append(from_declared_input(name, spec))
    return operations, questions


async def build_card(
    template_id: str, *, caller: AuthClaims, workflow: Any, catalog: Any
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[ClarificationItem]] | None:
    """`(operations, changes, missing)` for a template — the card, without chat.

    Two dry runs, deliberately, and in this order: the first fetches the
    document, the second validates the ACTUAL batch the card will submit. A
    broken round-trip then fails here, when the plan is being built, rather than
    on the user's approve.

    `missing` has two origins that read identically: blanks the template
    declared, and required step parameters the validator found.

    None when the template does not validate at all — the caller decides what to
    say about that.
    """
    from ..kinds import WORKFLOW
    from .operations_service import run_workflow_operations
    from .schemas.operations import WorkflowOperationsRequest

    async def dry_run(operations: list[dict[str, Any]]) -> Any:
        return await run_workflow_operations(
            WorkflowOperationsRequest(
                template_id=template_id,
                client_request_id=f"card_{uuid.uuid4().hex[:12]}",
                dry_run=True,
                operations=operations,  # type: ignore[arg-type]  # validated by the model
            ),
            caller=caller,
            workflow=workflow,
            catalog=catalog,
            kind=WORKFLOW,
        )

    preview = await dry_run([])
    if preview.status != "preview":
        return None
    document = preview.workflow_json or {}
    operations, questions = setup_plan(document)
    preview = await dry_run(operations)
    if preview.status != "preview":
        return None
    return (
        operations,
        template_changes(preview.workflow_json or document),
        [*questions, *preview.missing],
    )


async def build_card_from_document(
    document: dict[str, Any],
    *,
    caller: AuthClaims,
    workflow: Any,
    catalog: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[ClarificationItem]] | None:
    """`(operations, changes, missing)` for a workflow that has no template.

    Publishing an app to the gallery does not mint a template, so a section
    whose workflow was built in the builder (the normal way) had no card at
    all: the setup page showed "can't be copied", Install stayed disabled, and
    with no operations there were no steps and no connector logos either.

    One dry run, not two: there is no template document to fetch first — the
    plan IS the document, so the only question is whether it applies.
    """
    from ..kinds import WORKFLOW
    from .operations_service import run_workflow_operations
    from .schemas.operations import WorkflowOperationsRequest

    operations, questions = creation_plan(document)
    if not operations:
        return None
    preview = await run_workflow_operations(
        WorkflowOperationsRequest(
            client_request_id=f"card_{uuid.uuid4().hex[:12]}",
            dry_run=True,
            operations=operations,  # type: ignore[arg-type]  # validated by the model
        ),
        caller=caller,
        workflow=workflow,
        catalog=catalog,
        kind=WORKFLOW,
    )
    if preview.status != "preview":
        return None
    return (
        operations,
        template_changes(preview.workflow_json or document),
        [*questions, *preview.missing],
    )


def template_changes(document: dict[str, Any]) -> list[dict[str, Any]]:
    """What the template will create, as change rows — the card's summary."""
    rows: list[dict[str, Any]] = []
    for kind, nodes in (("add_trigger", document.get("triggers")),
                        ("add_step", document.get("steps"))):
        for node in nodes or []:
            if isinstance(node, dict):
                label = str(node.get("name") or node.get("id") or kind)
                rows.append({"index": len(rows), "op": kind, "label": f"{kind}: {label}"})
    return rows
