"""A document author as one independent agent: an input in, live events and an
output out. `run` streams (a chat turn); `propose` is quiet, for an agent that
calls a document author from inside one of its own tools."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.tools import DeferredToolResults, ToolApproved, ToolDenied

from .. import leg as legs
from ..contract import CardAnswer
from ..events import TurnStream
from ..limits import usage_of
from ..toolbox.policy import guarded
from .contract import AuthorInput, AuthorOutput
from .deps import AuthorDeps, AuthorPorts


class DocumentAuthor:
    def __init__(self, agent: Any) -> None:
        #: A workflow or agent author: its pydantic agent, prompt-builder,
        #: result-mapper, and the name of its one apply tool.
        self.agent = agent

    def _deps(
        self, input: AuthorInput, ports: AuthorPorts, auth: Any, stream: TurnStream | None,
    ) -> AuthorDeps:
        return AuthorDeps(
            ports=guarded(ports),
            auth=auth,
            user_message=input.request,
            workflow_id=input.workflow_id,
            draft_version_id=input.version_id,
            origin_template_id=input.template_id,
            workflow_json=dict(input.document),
            user_timezone=input.timezone,
            one_question_per_turn=input.one_question_per_turn,
            resuming=input.answer is not None,
            message_history=list(input.history),
            stream=stream or TurnStream(),
            conversation_id=input.trace_id,
            message_id=input.message_id,
        )

    async def run(
        self,
        input: AuthorInput,
        ports: AuthorPorts,
        *,
        auth: Any = None,
        stream: TurnStream | None = None,
    ) -> AsyncIterator[Any]:
        """Live events while it works, then its `AuthorOutput` last."""
        deps = self._deps(input, ports, auth, stream)
        if input.answer is not None and input.waiting:
            events = self._resume(deps, input.waiting, input.answer)
        else:
            events = legs.stream_agent_leg(self.agent, deps, None, carries_history=True)
        try:
            async for event in events:
                yield event
        except Exception:
            # A save made before the failure still happened: hand it back.
            yield _output(deps)
            raise
        yield _output(deps)

    async def propose(
        self,
        input: AuthorInput,
        ports: AuthorPorts,
        *,
        auth: Any = None,
        stream: TurnStream | None = None,
    ) -> AuthorOutput:
        """One quiet run: what it reports from inside stays on `stream` for the
        caller's own run to show."""
        deps = self._deps(input, ports, auth, stream)
        history = {"message_history": deps.message_history} if deps.message_history else {}
        result = await self.agent.agent.run(
            input.request, deps=deps, usage_limits=usage_of(self.agent), **history,
        )
        self.agent.apply_result(deps, result.output)
        return _output(deps)

    async def _resume(
        self, deps: AuthorDeps, waiting: dict[str, Any], answer: CardAnswer,
    ) -> AsyncIterator[Any]:
        """Continue its paused apply call with the card's answer.

        Approved → the tool re-validates and performs the real save, with the
        card's answers riding `ToolApproved(override_args)`. Denied → the tool
        never runs and the model acknowledges. The pause was never a suspended
        run — only the card and its record — so the continuation rebuilds the
        two-message history the deferred call needs: what it was asked, then
        the paused call.
        """
        call_id = str(waiting["tool_call_id"])
        operations = answer.operations or waiting.get("operations") or []
        if answer.approved:
            reply: ToolApproved | ToolDenied = ToolApproved(
                override_args={"operations": operations},
            )
        else:
            reply = ToolDenied(answer.reason or "The user declined the plan.")
        deps.agent_outputs["plan_resolution"] = {
            "tool_call_id": call_id,
            "status": "answered" if answer.approved else "declined",
            # The ANSWERED operations: the persisted card still holds the
            # original proposal, and without these it renders empty fields.
            "operations": operations if answer.approved else None,
        }
        asked_for = str(waiting.get("description") or waiting.get("user_message") or "")
        tool = str(waiting.get("tool") or getattr(self.agent, "apply_tool", ""))
        history: list[ModelMessage] = [
            ModelRequest(parts=[UserPromptPart(content=asked_for)]),
            # The EDITED operations, not the originally proposed ones: the model
            # narrates its reply from this call's args, and showing it the
            # pre-answer batch made it claim card-answered values were missing.
            ModelResponse(parts=[ToolCallPart(
                tool_name=tool, args={"operations": operations}, tool_call_id=call_id,
            )]),
        ]
        results = DeferredToolResults(approvals={call_id: reply})
        async for event in legs.stream_agent_leg(self.agent, deps, None, resume=(history, results)):
            yield event


def _output(deps: AuthorDeps) -> AuthorOutput:
    outputs = deps.agent_outputs
    pending = outputs.get("pending_approval") or []
    return AuthorOutput(
        reply=str((outputs.get("result") or {}).get("text") or ""),
        card_call=pending[0] if pending else None,
        card_preview=outputs.get("pending_preview") if pending else None,
        question=(outputs.get("clarification") or {}).get("items"),
        saved=outputs.get("saved_workflow"),
        resolved=outputs.get("plan_resolution"),
    )
