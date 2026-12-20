"""A turn that authors a workflow binds it to the session.

Without this the session's `workflow_id` stays empty and every later turn
authors against nothing (a rename produced a fresh document instead of editing).
"""

from __future__ import annotations

import pytest

from repkate_backend.modules.conversation_service_v1.runtime.context import AgentContext
from repkate_backend.modules.conversation_service_v1.runtime.state import ConversationState
from repkate_backend.modules.conversation_service_v1.services.conversation_service import (
    ConversationService,
)


class _RecordingRepo:
    def __init__(self) -> None:
        self.kwargs: dict = {}

    async def complete_chat_turn(self, session_id, message_row, **kwargs):
        self.kwargs = kwargs
        return message_row

    marked: dict[str, str] = {}

    async def mark_plan_parts(self, session_id, statuses):
        self.marked = statuses


async def _complete(agent_outputs: dict) -> dict:
    repo = _RecordingRepo()
    service = ConversationService(repo)  # type: ignore[arg-type]
    context = AgentContext(conversation_id="session_1", agent_outputs=agent_outputs)
    await service.complete_turn_from_context("session_1", context, ConversationState())
    return repo.kwargs


@pytest.mark.asyncio
async def test_authored_workflow_binds_session_and_titles_it():
    kwargs = await _complete(
        {"saved_workflow": {"workflow_id": "wf_1", "version_id": "v1", "name": "Email Workflow"}}
    )
    assert kwargs["workflow_id"] == "wf_1"
    assert kwargs["workflow_name"] == "Email Workflow"


@pytest.mark.asyncio
async def test_turn_without_authoring_leaves_binding_alone():
    kwargs = await _complete({"result": {"text": "hi"}})
    assert kwargs["workflow_id"] is None
    assert kwargs["workflow_name"] is None


@pytest.mark.asyncio
async def test_the_plan_card_ticks_parts_as_the_build_moves():
    """The card the person pressed Build on becomes the build's checklist: the
    plan's built and skipped parts, and "building" for the part whose card is
    now on screen."""
    repo = _RecordingRepo()
    service = ConversationService(repo)  # type: ignore[arg-type]
    context = AgentContext(conversation_id="session_1", agent_outputs={
        "building_part": "Friday dues email",
        "pending_approval": [{"tool_call_id": "c3", "tool_name": "apply", "args": {}}],
    }, plan={"app": "Dues", "items": [
        {"name": "Invoice list", "status": "built"},
        {"name": "Overdue reminders", "status": "skipped"},
        {"name": "Friday dues email", "status": "building"},
        {"name": "Weekly digest", "status": "todo"},
    ]})
    await service.complete_turn_from_context("session_1", context, ConversationState())
    assert repo.marked == {
        "Invoice list": "built",
        "Overdue reminders": "skipped",
        "Friday dues email": "building",
    }

    # A turn whose part neither landed a card nor attached marks nothing new
    # for it — "building" is only ever the part actually on screen.
    repo = _RecordingRepo()
    service = ConversationService(repo)  # type: ignore[arg-type]
    context = AgentContext(
        conversation_id="session_1", agent_outputs={"building_part": "X"},
        plan={"app": "Dues", "items": [{"name": "X", "status": "building"}]},
    )
    await service.complete_turn_from_context("session_1", context, ConversationState())
    assert repo.marked == {}
