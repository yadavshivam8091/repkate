"""The app author's `pieces` and `templates` ports, as the chat provides them.

A part is built by the author its kind names, on a context of its own — never
the app's — so one part's document or save can't leak into the next.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from repkate_backend.modules.workflow_service.kinds import resolve_row_kind

from ...agents.app_author.ports import PieceResult
from ...agents.authoring import AuthorInput, AuthorOutput, DocumentAuthor
from ...agents.contract import CardAnswer
from ...runtime.context import AgentContext
from ..template_setup import resume_template_plan
from . import kind as kind_adapter
from .workflow_author import ports_of

if TYPE_CHECKING:
    from ...agents.events import TurnStream
    from ..orchestrator import Orchestrator


def _piece_context(turn: AgentContext, *, stream: TurnStream | None = None) -> AgentContext:
    """A fresh workflow context for one part, made as the same person."""
    return AgentContext(
        auth=turn.auth,
        conversation_id=turn.conversation_id,
        message_id=turn.message_id,
        scope="workflow",
        user_timezone=turn.user_timezone,
        ports=turn.ports,
        stream=stream or turn.stream,
    )


def _options_of(items: list[Any]) -> list[str]:
    return [str(o) for item in items for o in (getattr(item, "options", None) or [])]


def _said(context: AgentContext) -> str:
    return str((context.agent_outputs.get("result") or {}).get("text") or "")


class ChatPieceBuilder:
    """Builds a part with the document author its kind names, through that
    author's own contract."""

    def __init__(self, orchestrator: Orchestrator, turn: AgentContext) -> None:
        self._orchestrator = orchestrator
        self._turn = turn

    def _author(self, name: str) -> DocumentAuthor | None:
        agent = self._orchestrator.agents.get(name)
        return DocumentAuthor(agent) if agent is not None else None

    async def _run(self, author: DocumentAuthor, input: AuthorInput) -> AsyncIterator[Any]:
        async for item in author.run(
            input, ports_of(self._turn), auth=self._turn.auth, stream=self._turn.stream,
        ):
            yield item

    async def propose(self, brief: str, *, stream: TurnStream) -> PieceResult:
        # The one place the kind question is asked: a piece that needs run-time
        # judgement becomes an assistant, everything else a step-by-step workflow.
        kind = await kind_adapter.classify(
            self._orchestrator.kind_classifier, brief, trace_id=self._turn.conversation_id,
        )
        entry = resolve_row_kind(kind)
        author = self._author(entry.authoring_agent)
        if author is None:
            return PieceResult(outcome="refused")
        # A new document from the brief alone: no history, no bound workflow.
        output = await author.propose(
            AuthorInput(
                request=brief, timezone=self._turn.user_timezone,
                trace_id=self._turn.conversation_id, message_id=self._turn.message_id,
            ),
            ports_of(self._turn), auth=self._turn.auth, stream=stream,
        )
        waiting = {
            "agent": entry.authoring_agent, "tool": entry.authoring_tool, "description": brief,
        }
        if output.card_call:
            return PieceResult(
                outcome="card", call=output.card_call, preview=output.card_preview,
                waiting=waiting,
            )
        if output.question:
            return PieceResult(
                outcome="question", items=output.question,
                waiting={**waiting, "options": _options_of(output.question)},
            )
        return PieceResult(outcome="refused", text=output.reply or "unknown")

    async def apply(self, waiting: dict[str, Any], answer: dict[str, Any]) -> AsyncIterator[Any]:
        agent, tool = str(waiting.get("agent") or ""), str(waiting.get("tool") or "")
        author = self._author(agent) if tool else None
        output = AuthorOutput()
        if author is not None:
            # The call was made from its brief, not from the user's last line
            # ("Airtable", "Approve & build"): replaying the answer word as the
            # request had the builder, on a refused save, ask "what would you
            # like to automate with Google Sheets?".
            input = AuthorInput(
                waiting={
                    "tool_call_id": waiting.get("tool_call_id"),
                    "operations": waiting.get("operations") or [],
                    "description": waiting.get("description") or waiting.get("user_message"),
                    "tool": tool,
                },
                answer=CardAnswer(
                    card_id=str(answer.get("tool_call_id") or waiting.get("tool_call_id") or ""),
                    approved=bool(answer.get("approved")),
                    operations=list(answer.get("operations") or []),
                    reason=str(answer.get("reason") or ""),
                ),
                timezone=self._turn.user_timezone, trace_id=self._turn.conversation_id,
                message_id=self._turn.message_id,
            )
            async for item in self._run(author, input):
                if isinstance(item, AuthorOutput):
                    output = item
                else:
                    yield item
        if output.saved:
            yield PieceResult(
                outcome="saved", saved=output.saved, resolution=output.resolved, text=output.reply,
            )
        elif output.card_call:
            # Proposed again (a value was refused): it still resumes on the same
            # builder with the same brief, so the caller keeps the marker it has.
            yield PieceResult(
                outcome="card", call=output.card_call, preview=output.card_preview,
                resolution=output.resolved, text=output.reply,
            )
        elif not answer.get("approved"):
            yield PieceResult(outcome="declined", resolution=output.resolved, text=output.reply)
        else:
            yield PieceResult(outcome="refused", resolution=output.resolved, text=output.reply)

    async def answer(self, waiting: dict[str, Any], text: str) -> AsyncIterator[Any]:
        author = self._author(str(waiting.get("agent") or ""))
        if author is None:
            yield PieceResult(outcome="refused")
            return
        brief = f"{waiting['description']}\n\nThe user answered your question: {text}"
        output = AuthorOutput()
        async for item in self._run(author, AuthorInput(
            request=brief, timezone=self._turn.user_timezone,
            trace_id=self._turn.conversation_id, message_id=self._turn.message_id,
        )):
            if isinstance(item, AuthorOutput):
                output = item
            else:
                yield item
        marker = {"agent": waiting["agent"], "tool": waiting["tool"], "description": brief}
        if output.card_call:
            yield PieceResult(
                outcome="card", call=output.card_call, preview=output.card_preview,
                waiting=marker,
            )
        elif output.question:
            yield PieceResult(
                outcome="question", items=output.question,
                waiting={**marker, "options": _options_of(output.question)},
            )
        else:
            yield PieceResult(outcome="refused", text=output.reply)


class ChatTemplates:
    def __init__(self, turn: AgentContext) -> None:
        self._turn = turn

    async def apply(self, waiting: dict[str, Any], answer: dict[str, Any]) -> AsyncIterator[Any]:
        context = _piece_context(self._turn)
        async for event in resume_template_plan(context, waiting, answer):
            yield event
        outputs = context.agent_outputs
        resolution = outputs.get("plan_resolution")
        if saved := outputs.get("saved_workflow"):
            yield PieceResult(
                outcome="saved", saved=saved, resolution=resolution, text=_said(context),
            )
        elif not answer.get("approved"):
            yield PieceResult(outcome="declined", resolution=resolution, text=_said(context))
        else:
            # Rejected: nothing saved, and the card stays approvable.
            yield PieceResult(outcome="refused", text=_said(context))
