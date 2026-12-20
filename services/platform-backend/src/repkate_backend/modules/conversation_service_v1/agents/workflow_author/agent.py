"""Turns the user's words into typed operations applied by one tool."""


from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent as PydanticAgent
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.exceptions import ApprovalRequired
from pydantic_ai.tools import DeferredToolRequests

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.authoring import Operation
from repkate_backend.modules.workflow_service.definition.operations_service import (
    run_workflow_operations,
)
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    WorkflowOperationsRequest,
    WorkflowOperationsResponse,
)
from repkate_backend.modules.workflow_service.kinds import WORKFLOW
from repkate_backend.shared.interactions import ClarificationItem

if TYPE_CHECKING:
    from repkate_backend.modules.workflow_service.definition.ports import (
        WorkflowPort as DefinitionWorkflowPort,
    )
from ..authoring.contract import VERSION
from ..authoring.deps import AuthorDeps
from ..authoring.saving import record_saved, register_brief_reply_validator, saved_this_turn
from ..events import ProgressStatus, ProgressStep
from ..kit import capabilities
from ..limits import DEFAULT_LIMITS, Limits
from ..toolbox import capability_tools

log = get_logger(__name__)

_PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8").strip()

#: The run's output: a short text reply, or the paused tool call awaiting the
#: user's approval. Declaring DeferredToolRequests is what allows the pause.
AuthoringOutput = str | DeferredToolRequests


class AskUserQuestion(BaseModel):
    """One structural question for the `ask_user` tool."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=120)
    question: str = Field(min_length=1, max_length=300)
    #: Real choices — catalog provider names, verified by the tool body. At
    #: least two, because a question with fewer isn't a choice: it is a VALUE,
    #: and values are collected on the review card, never here. The user can
    #: always type their own answer too, so the list needn't be exhaustive.
    options: list[str] = Field(min_length=2, max_length=12)


class WorkflowAuthoringAgent:

    #: Its one mutation, the call a card's answer resumes.
    apply_tool = "apply_workflow_operations"

    @staticmethod
    def intent_type() -> str:
        return "workflow_authoring"

    def __init__(self, model_provider: Any, limits: Limits = DEFAULT_LIMITS) -> None:
        self.limits = limits
        self._agent = PydanticAgent[AuthorDeps, AuthoringOutput](
            model_provider.get_model(),
            name="Workflow composer Agent",
            output_type=[str, DeferredToolRequests],
            system_prompt=_PROMPT,
            model_settings=model_provider.get_model_settings(),
            #: Bounds the ModelRetry loop: a batch the model can't fix in two
            #: corrections becomes an honest turn failure, never a bad save.
            retries=2,
            capabilities=capabilities("workflow_author", version=VERSION, prompt=_PROMPT, limits=limits),
        )
        capability_tools.register(self._agent)
        self._register_apply_tool(self._agent)
        self._register_ask_tool(self._agent)
        self._register_instructions(self._agent)
        register_brief_reply_validator(self._agent)

    @property
    def agent(self) -> PydanticAgent[AuthorDeps, AuthoringOutput]:
        return self._agent

    # ── Prompt: the user's raw words, nothing another agent wrote ──

    def build_prompt(self, context: AuthorDeps, state: Any) -> str:
        return context.user_message

    # ── Instructions: rendered fresh every run, never stored in history ──

    @staticmethod
    def _register_instructions(agent: PydanticAgent[AuthorDeps, AuthoringOutput]) -> None:
        @agent.instructions
        def current_document(ctx: RunContext[AuthorDeps]) -> str:
            if ctx.deps.workflow_json:
                return (
                    "Current workflow document — your operations edit THIS; every "
                    "step id in it is stable and addressable:\n"
                    + json.dumps(ctx.deps.workflow_json, indent=2)
                )
            return "No workflow exists yet. Your operations author a new one from scratch."

        @agent.instructions
        def user_timezone(ctx: RunContext[AuthorDeps]) -> str:
            """A directive, not a fact: stated as a fact the model ignored it and
            wrote America/New_York for an Asia/Kolkata user (live session)."""
            return (
                f"The user's timezone is {ctx.deps.user_timezone}. Every schedule "
                "trigger MUST use exactly this zone (set the trigger's timezone "
                "input to it when the capability declares one), and every time you "
                "suggest is in this zone — unless the user themselves named a "
                "different one. Never default to any other zone."
            )

    # ── The one mutation: validate -> approval gate -> write ──

    @staticmethod
    def _register_apply_tool(agent: PydanticAgent[AuthorDeps, AuthoringOutput]) -> None:
        @agent.tool
        async def apply_workflow_operations(
            ctx: RunContext[AuthorDeps], operations: list[Operation],
        ) -> str:
            """Apply authoring operations to the workflow and save the draft.

            Call this ONCE with the complete batch for the user's request. The
            user reviews and approves it before it is saved; missing values are
            collected from them afterwards — never block on an unknown value,
            just leave that input field out.
            """
            deps = ctx.deps
            if already := saved_this_turn(deps, ctx.tool_call_approved):
                return already
            if (
                not deps.workflow_id
                and not ctx.tool_call_approved
                and not any(getattr(op, "op", "") == "rename_workflow" for op in operations)
            ):
                # Enforced, not hoped for: live, a piece built inside an app was
                # saved as "New Workflow", and every later sentence about it had
                # to say that name.
                raise ModelRetry(
                    "a new workflow needs a name — add a `rename_workflow` operation with "
                    "a short name in the user's own words (\"Evening open requests email\"), "
                    "then call again with the complete batch."
                )
            vendors = await _model_vendors_in(deps, operations)
            if vendors and not ctx.tool_call_approved:
                # Enforced, not hoped for: live it built "AI triage" on Mistral
                # despite the prompt (see AI_VENDOR_PROVIDERS).
                raise ModelRetry(
                    f"operations rejected — {', '.join(vendors)} is a third-party model "
                    "vendor and not available here. Summarising, classifying, judging "
                    "or drafting content is a platform `agent.*` capability: "
                    "search_providers in the `agent` category and use that instead."
                )
            preview = await _run_operations(deps, operations, dry_run=True)
            if preview.status != "preview":
                problems = "; ".join(p.message for p in preview.problems[:5])
                if ctx.tool_call_approved:
                    log.warning(
                        "workflow_save_refused",
                        conversation_id=deps.conversation_id,
                        problems=problems,
                    )
                    return f"Couldn't apply your edits: {problems}. Nothing was saved."
                raise ModelRetry(
                    f"operations rejected — fix and call again: {problems}"
                    + _reference_hint(preview.workflow_json)
                )

            if not ctx.tool_call_approved:
                deps.agent_outputs["pending_preview"] = {
                    "changes": [change.model_dump() for change in preview.changes],
                    "missing": [item.model_dump() for item in preview.missing],
                    "workflow_json": preview.workflow_json,
                }
                raise ApprovalRequired

            response = await _run_operations(deps, operations, dry_run=False)
            if response.status != "applied":
                problems = "; ".join(p.message for p in response.problems[:5])
                log.warning(
                    "workflow_save_refused",
                    conversation_id=deps.conversation_id,
                    problems=problems,
                )
                return f"Couldn't save the workflow: {problems}. Nothing was saved."
            return record_saved(deps, response)

    # ── Structural questions: one card, then the turn ends ──

    @staticmethod
    def _register_ask_tool(agent: PydanticAgent[AuthorDeps, AuthoringOutput]) -> None:
        @agent.tool
        async def ask_user(
            ctx: RunContext[AuthorDeps], questions: list[AskUserQuestion],
        ) -> str:
            """Ask the user the STRUCTURAL questions a plan cannot be built
            without — which app holds the data, where the result should go.

            ONE call per request, carrying EVERY capability you cannot pick
            yet. Go through everything the workflow must DO and ask about each
            one whose capability is still unknown, all in this call. Never ask
            about one capability now and another next turn.

            Every option must be an APP from the catalog (as returned by
            `search_providers`) — the tool verifies each one and rejects the
            call otherwise. Values (emails, ids, names) are never asked here;
            the review card collects them. Do not call
            `apply_workflow_operations` in the same turn — build the plan next
            turn from the answers.
            """
            # Verified, not trusted: live, the model asked for recipient_email
            # and a sender address through this form, and offered "use Eden AI"
            # as a choice. An option that is not a catalog provider means the
            # question is not a capability choice — the only kind allowed here.
            if ctx.deps.one_question_per_turn and len(questions) > 1:
                # An app conversation asks ONE question per turn (its rule, and
                # its cards are single-question): the most important first.
                raise ModelRetry(
                    "ask_user rejected — this conversation asks one question at a time. "
                    "Ask the single most important one now; you can ask the next "
                    "after the answer."
                )
            unknown = await _unresolved_options(ctx.deps, questions)
            if unknown:
                raise ModelRetry(
                    "ask_user rejected — these options are not catalog providers: "
                    f"{', '.join(sorted(unknown))}. Options must be app names from "
                    "`search_providers` results. Plain values (emails, ids, names) "
                    "are never asked in chat — leave those inputs empty and the "
                    "review card collects them. Re-ask with provider options only, "
                    "or build the plan if no capability choice remains."
                )
            log.info(
                "authoring_asked_user",
                conversation_id=ctx.deps.conversation_id,
                keys=[q.key for q in questions],
            )
            ctx.deps.agent_outputs["clarification"] = {
                "items": [
                    ClarificationItem(
                        key=q.key,
                        question=q.question,
                        # Chips plus a type-your-own box: the option we didn't
                        # list has to stay answerable.
                        input_type="combobox" if q.options else "text_input",
                        options=q.options,
                    )
                    for q in questions
                ]
            }
            return (
                "The questions are now on screen as a form. End your turn with ONE "
                "short sentence inviting the user to answer — do not repeat the "
                "questions as text, and do not call any other tool this turn."
            )

    # ── Result ──

    def apply_result(self, context: AuthorDeps, output: Any) -> None:
        if isinstance(output, DeferredToolRequests):
            # Paused awaiting approval — the card runtime (next phase) renders
            # `pending_preview` and resumes with ToolApproved/ToolDenied.
            context.agent_outputs["pending_approval"] = [
                {
                    "tool_call_id": call.tool_call_id,
                    "tool_name": call.tool_name,
                    "args": call.args_as_dict(),
                }
                for call in output.approvals
            ]
        elif isinstance(output, str) and output.strip():
            context.agent_outputs["result"] = {"text": output}


async def _model_vendors_in(deps: AuthorDeps, operations: list[Operation]) -> list[str]:
    """Providers in this batch the catalog groups as third-party model
    vendors — refused before the dry-run (see capability_tools)."""
    port = deps.ports.capability if deps.ports else None
    check = getattr(port, "is_model_vendor_ref", None)
    if check is None:
        return []
    found: set[str] = set()
    for op in operations:
        ref = str(getattr(op, "capability_ref", "") or "")
        if ref and await check(ref):
            found.add(capability_tools.provider_of(ref))
    return sorted(found)


async def _unresolved_options(
    deps: AuthorDeps, questions: list[AskUserQuestion],
) -> set[str]:
    """Options that do not name a catalog provider.

    Searched per option through the same `search_providers` the model uses, and
    matched on provider name/display name — so "Flipkart Seller" resolves while
    "Use Eden AI to summarize the order records" (a sentence, not an app) and
    fake options dressing up a value question do not.
    """
    if deps.ports is None:
        return set()
    unknown: set[str] = set()
    for question in questions:
        for option in question.options:
            wanted = option.strip().lower()
            hits = await deps.ports.capability.search_providers(option)
            names = {
                str(hit.get("provider", "")).replace("_", " ").lower()
                for hit in hits or []
            } | {str(hit.get("display_name", "")).lower() for hit in hits or []}
            if wanted not in names:
                unknown.add(option)
    return unknown


def _reference_hint(document: dict[str, Any]) -> str:
    """What the rejected document actually offers to reference.

    A bad `{{$.steps.x…}}` reports only "references a step that does not exist",
    which names the mistake but not the fix — the model then guesses, and burns
    the retry budget doing it (live: it kept aiming at the TRIGGER's id). Listing
    the real ids, and saying plainly that triggers are not among them, turns the
    retry into a correction.
    """
    ids = [
        str(node["id"])
        for node in document.get("steps") or []
        if isinstance(node, dict) and node.get("id")
    ]
    trigger_ids = [
        str(node["id"])
        for node in document.get("triggers") or []
        if isinstance(node, dict) and node.get("id")
    ]
    hints: list[str] = []
    if ids:
        hints.append(
            "Referenceable steps, and the ONLY valid ids in {{$.steps.<id>.output…}}: "
            + ", ".join(ids)
            + "."
        )
    if trigger_ids:
        hints.append(
            f"Triggers ({', '.join(trigger_ids)}) are NOT referenceable — nothing "
            "can read a trigger's payload. To use what fired the workflow, add a "
            "step that reads it and reference THAT step instead."
        )
    return ("\n" + " ".join(hints)) if hints else ""


async def _run_operations(
    deps: AuthorDeps, operations: list[Operation], *, dry_run: bool,
) -> WorkflowOperationsResponse:
    """The shared pipeline, addressed as this session's document: edit the bound
    workflow, else instantiate the origin template, else create from blank."""
    if deps.ports is None or deps.auth is None:
        raise RuntimeError("authoring tool called without ports/auth wired")
    body = WorkflowOperationsRequest(
        workflow_id=deps.workflow_id or None,
        template_id=None if deps.workflow_id else (deps.origin_template_id or None),
        base_version_id=(deps.draft_version_id or None) if deps.workflow_id else None,
        client_request_id=deps.message_id or f"chat_{uuid.uuid4().hex[:12]}",
        dry_run=dry_run,
        operations=operations,
    )
    # Narrative from where the truth lives. Propose turn: the dry-run IS
    # "creating your plan". Approve turn (a card_response is being resumed):
    # the real write is "building your workflow", the validation inside it is
    # "checking everything fits".
    resuming = deps.resuming
    if dry_run:
        if not resuming:
            deps.stream.progress(ProgressStep.CREATING_PLAN, ProgressStatus.ACTIVE)
    else:
        deps.stream.progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.ACTIVE)
    response = await run_workflow_operations(
        body,
        caller=deps.auth,
        # The chat-side port protocol is a narrower view of the same adapter
        # (WorkflowAdapter) that satisfies the definition-side protocol.
        workflow=cast("DefinitionWorkflowPort", deps.ports.workflow),
        catalog=deps.ports.catalog,
        kind=WORKFLOW,
    )
    if not dry_run:
        deps.stream.progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.DONE)
        deps.stream.progress(ProgressStep.VALIDATING_WORKFLOW, ProgressStatus.DONE)
    return response
