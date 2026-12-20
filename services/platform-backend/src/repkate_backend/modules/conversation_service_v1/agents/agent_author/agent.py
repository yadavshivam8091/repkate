"""Authors an ASSISTANT: the same turn shape, a different grammar.

A separate agent rather than a branch inside the workflow author, because the
two write different documents through different endpoints and share only the
approval gate. Registered like any other agent; the orchestrator picks it on the
turn's `kind`, which was resolved once at claim time.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from pydantic_ai import Agent as PydanticAgent
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.exceptions import ApprovalRequired
from pydantic_ai.tools import DeferredToolRequests

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.agentic_workflow.operations import AgentOperation
from repkate_backend.modules.workflow_service.agentic_workflow.service import (
    AgentWorkflowOperationsRequest,
    run_agent_workflow_operations,
)
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    WorkflowOperationsResponse,
)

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

#: A short text reply, or the paused tool call awaiting approval — same contract
#: as the workflow author's, because the card runtime driving both is one path.
AuthoringOutput = str | DeferredToolRequests


class AgentWorkflowAuthoringAgent:

    #: Its one mutation, the call a card's answer resumes.
    apply_tool = "apply_agent_operations"

    @staticmethod
    def intent_type() -> str:
        return "agent_workflow_authoring"

    def __init__(self, model_provider: Any, limits: Limits = DEFAULT_LIMITS) -> None:
        self.limits = limits
        self._agent = PydanticAgent[AuthorDeps, AuthoringOutput](
            model_provider.get_model(),
            name="Assistant composer Agent",
            output_type=[str, DeferredToolRequests],
            system_prompt=_PROMPT,
            model_settings=model_provider.get_model_settings(),
            retries=2,
            capabilities=capabilities("agent_author", version=VERSION, prompt=_PROMPT, limits=limits),
        )
        capability_tools.register(self._agent)
        self._register_apply_tool(self._agent)
        self._register_instructions(self._agent)
        register_brief_reply_validator(self._agent)

    @property
    def agent(self) -> PydanticAgent[AuthorDeps, AuthoringOutput]:
        return self._agent

    def build_prompt(self, context: AuthorDeps, state: Any) -> str:
        return context.user_message

    @staticmethod
    def _register_instructions(agent: PydanticAgent[AuthorDeps, AuthoringOutput]) -> None:
        @agent.instructions
        def current_document(ctx: RunContext[AuthorDeps]) -> str:
            if ctx.deps.workflow_json:
                return (
                    "The assistant as it stands — your operations edit THIS:\n"
                    + json.dumps(ctx.deps.workflow_json, indent=2)
                )
            return "Nothing is set up yet. Your operations create it from scratch."

        @agent.instructions
        def user_timezone(ctx: RunContext[AuthorDeps]) -> str:
            """A directive, not a fact — stated as a fact the model writes its
            own zone (the same regression the workflow author hit live)."""
            return (
                f"The user's timezone is {ctx.deps.user_timezone}. Every time you "
                "set or suggest is in this zone unless the user named another. "
                "Never default to any other zone."
            )

    @staticmethod
    def _register_apply_tool(agent: PydanticAgent[AuthorDeps, AuthoringOutput]) -> None:
        @agent.tool
        async def apply_agent_operations(
            ctx: RunContext[AuthorDeps], operations: list[AgentOperation],
        ) -> str:
            """Apply authoring operations to the assistant and save the draft.

            Call this ONCE with the complete batch for the user's request. The
            user reviews and approves it before it is saved; values they still
            owe are collected afterwards — never block on an unknown value.
            """
            deps = ctx.deps
            if already := saved_this_turn(deps, ctx.tool_call_approved):
                return already
            if (
                not deps.workflow_id
                and not ctx.tool_call_approved
                and not any(getattr(op, "op", "") == "rename_workflow" for op in operations)
            ):
                # Enforced, not hoped for: live, every new assistant was saved
                # as "New Assistant" (probe scenario 14).
                raise ModelRetry(
                    "a new assistant needs a name — add a `rename_workflow` operation "
                    "with a short name in the user's own words, then call again with "
                    "the complete batch."
                )
            preview = await _run_operations(deps, operations, dry_run=True)
            if preview.status != "preview":
                problems = "; ".join(p.message for p in preview.problems[:5])
                if ctx.tool_call_approved:
                    return f"Couldn't apply your changes: {problems}. Nothing was saved."
                raise ModelRetry(f"operations rejected — fix and call again: {problems}")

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
                return f"Couldn't save it: {problems}. Nothing was saved."
            return record_saved(deps, response)

    def apply_result(self, context: AuthorDeps, output: Any) -> None:
        if isinstance(output, DeferredToolRequests):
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


async def _run_operations(
    deps: AuthorDeps, operations: list[AgentOperation], *, dry_run: bool,
) -> WorkflowOperationsResponse:
    """The agent endpoint's pipeline, addressed as this session's document."""
    if deps.ports is None or deps.auth is None:
        raise RuntimeError("authoring tool called without ports/auth wired")
    body = AgentWorkflowOperationsRequest(
        workflow_id=deps.workflow_id or None,
        base_version_id=(deps.draft_version_id or None) if deps.workflow_id else None,
        client_request_id=deps.message_id or f"chat_{uuid.uuid4().hex[:12]}",
        dry_run=dry_run,
        operations=operations,
    )
    resuming = deps.resuming
    if dry_run:
        if not resuming:
            deps.stream.progress(ProgressStep.CREATING_PLAN, ProgressStatus.ACTIVE)
    else:
        deps.stream.progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.ACTIVE)
    response = await run_agent_workflow_operations(
        body,
        caller=deps.auth,
        workflow=cast("DefinitionWorkflowPort", deps.ports.workflow),
        catalog=deps.ports.catalog,
    )
    if not dry_run:
        deps.stream.progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.DONE)
        deps.stream.progress(ProgressStep.VALIDATING_WORKFLOW, ProgressStatus.DONE)
    return response
