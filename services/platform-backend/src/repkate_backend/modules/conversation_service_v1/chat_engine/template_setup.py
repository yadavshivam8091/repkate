"""Deterministic template setup — the plan card without a model. A template's blanks are statically known (its declared workflow inputs), so"""


from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any, cast

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.definition.operations_service import (
    TemplateNotFound,
    run_workflow_operations,
)
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    WorkflowOperationsRequest,
    WorkflowOperationsResponse,
)
from repkate_backend.modules.workflow_service.definition.template_plan import (
    setup_plan,
    template_changes,
)
from repkate_backend.modules.workflow_service.kinds import WORKFLOW

from ..agents.events import ProgressStatus, ProgressStep, Say, progress

if TYPE_CHECKING:
    from ..runtime.context import AgentContext

log = get_logger(__name__)

#: Turn-metadata key that marks a template-setup request.
TEMPLATE_SETUP_KEY = "template_setup"


def template_setup_id(context: AgentContext) -> str:
    return str(context.metadata.get(TEMPLATE_SETUP_KEY) or "")


async def template_setup_events(context: AgentContext) -> AsyncIterator[Any]:
    """The propose turn: dry-run the template, stash the same
    `pending_approval`/`pending_preview` outputs the authoring agent stashes —
    the runtime's card emission and state transition then apply unchanged."""
    template_id = template_setup_id(context)
    if context.workflow_id:
        # The session is sticky-bound to a workflow; a template can't replace it.
        yield _answer(context, (
            "This chat is already working on a workflow. Open the template from "
            "the Templates page and it will get its own chat."
        ))
        return

    yield progress(ProgressStep.CREATING_PLAN, ProgressStatus.ACTIVE)
    try:
        preview = await _run(context, template_id, [], dry_run=True)
    except TemplateNotFound:
        yield progress(ProgressStep.CREATING_PLAN, ProgressStatus.DONE)
        yield _answer(context, (
            "I couldn't open that template — it doesn't seem to exist anymore. "
            "Pick another one, or tell me what you'd like to build."
        ))
        return
    if preview.status != "preview":
        yield progress(ProgressStep.CREATING_PLAN, ProgressStatus.DONE)
        yield _answer(context, f"I couldn't open that template — {_why(preview)}.")
        return

    operations, questions = setup_plan(preview.workflow_json or {})
    # Validate the ACTUAL batch the card will approve — if the round-trip is
    # broken, it fails here at propose time, never on the user's approve.
    preview = await _run(context, template_id, operations, dry_run=True)
    if preview.status != "preview":
        yield progress(ProgressStep.CREATING_PLAN, ProgressStatus.DONE)
        yield _answer(context, f"I couldn't open that template — {_why(preview)}.")
        return

    document = preview.workflow_json or {}
    context.agent_outputs["pending_approval"] = [{
        "tool_call_id": f"tpl_{uuid.uuid4().hex[:12]}",
        "tool_name": "apply_workflow_operations",
        "args": {"operations": operations},
    }]
    context.agent_outputs["pending_preview"] = {
        "changes": template_changes(document),
        "missing": [item.model_dump() for item in questions]
        + [item.model_dump() for item in preview.missing],
        "workflow_json": document,
    }
    context.agent_outputs["pending_template_id"] = template_id
    log.info(
        "template_setup_proposed",
        conversation_id=context.conversation_id,
        template_id=template_id,
        questions=len(questions),
    )
    yield progress(ProgressStep.CREATING_PLAN, ProgressStatus.DONE)
    name = document.get("name") or "This template"
    yield _answer(context, (
        f"Here's what '{name}' sets up — fill in the blanks and approve to create it."
    ))


async def resume_template_plan(
    context: AgentContext, pending: dict[str, Any], response: dict[str, Any],
) -> AsyncIterator[Any]:
    """The approve turn: apply the card's (edited) operations for real. The
    caller (`_resume_turn_events`) already brackets this with the
    building-workflow progress and emits open_panel + the execution offer."""
    call_id = str(pending.get("tool_call_id") or "")
    operations = response.get("operations") or pending.get("operations") or []
    if not response.get("approved"):
        context.agent_outputs["plan_resolution"] = {
            "tool_call_id": call_id, "status": "declined",
        }
        yield _answer(context, (
            "No problem — nothing was created. Pick another template or tell me "
            "what you'd like to build."
        ))
        return

    result = await _run(
        context, str(pending.get("template_id") or ""), operations, dry_run=False,
    )
    if result.status != "applied":
        # Said plainly, logged precisely. Live, the validator's own words
        # ("transform.jsonata.apply declares no input field 'row'") reached the
        # user. The card is NOT resolved: it stays on screen, approvable again
        # once the value is fixed, instead of being wiped.
        log.warning(
            "template_setup_apply_rejected",
            conversation_id=context.conversation_id,
            template_id=pending.get("template_id"),
            problems=[p.message for p in result.problems[:5]],
        )
        yield _answer(context, (
            "I couldn't set that up — one of the values doesn't fit where it was "
            "meant to go. Nothing was saved. Check the highlighted fields and "
            "approve again."
        ))
        return

    context.agent_outputs["plan_resolution"] = {
        "tool_call_id": call_id, "status": "answered", "operations": operations,
    }

    context.workflow_id = result.workflow_id or context.workflow_id
    context.draft_version_id = result.version_id or context.draft_version_id
    name = (result.workflow_json or {}).get("name") or "workflow"
    context.agent_outputs["saved_workflow"] = {
        "workflow_id": context.workflow_id,
        "version_id": result.version_id or None,
        "name": name,
    }
    log.info(
        "template_setup_applied",
        conversation_id=context.conversation_id,
        workflow_id=context.workflow_id,
        version_id=result.version_id,
    )
    yield progress(ProgressStep.VALIDATING_WORKFLOW, ProgressStatus.DONE)
    # What the save MEANS is the subject's call (see `subjects/`): the app
    # subject attaches the piece INTO the app through the app-create machinery
    # itself; the workflow subject saved a draft and says so.
    yield _answer(context, await context.subject.template_saved_reply(context, name))


async def attach_saved_to_app(context: AgentContext) -> Say | None:
    """The post-save hook, dispatched on the session's subject (`subjects/`):
    the workflow subject runs the cross-rail bridge — a session that BELONGS
    to an app attaches the workflow it just saved back to that app — and the
    app subject does nothing here (its attach rides the template resume).
    Kept under the bridge's historical name; the behavior lives on the subject.
    """
    return await context.subject.on_saved(context)


async def _run(
    context: AgentContext,
    template_id: str,
    operations: list[Any],
    *,
    dry_run: bool,
) -> WorkflowOperationsResponse:
    if context.ports is None or context.auth is None:
        raise RuntimeError("template setup called without ports/auth wired")
    body = WorkflowOperationsRequest(
        workflow_id=None,
        template_id=template_id or None,
        client_request_id=context.message_id or f"tpl_{uuid.uuid4().hex[:12]}",
        dry_run=dry_run,
        operations=operations,
    )
    return await run_workflow_operations(
        body,
        caller=context.auth,
        workflow=cast("Any", context.ports.workflow),
        catalog=context.ports.catalog,
        kind=WORKFLOW,
    )


def _why(response: WorkflowOperationsResponse) -> str:
    return "; ".join(p.message for p in response.problems[:3]) or "it didn't validate"


def _answer(context: AgentContext, text: str) -> Say:
    """Record the turn's reply and speak it — the deterministic path's version
    of a model's final text."""
    context.agent_outputs["result"] = {"text": text}
    return Say(text)
