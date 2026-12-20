"""An agent workflow is the same row with a different `kind`.

Ordinary workflows and agent workflows share the `workflow` table, its versions
and the authoring turn — only the shape of the authored thing differs. That
makes `kind` a discriminator, and a discriminator is only safe if two things
hold: everything already on disk reads as `workflow` without a backfill, and
exactly one place answers "which kind is this turn authoring?".

The session carries its own copy because the classifier has to pick a kind
before a workflow row exists. The precedence test below is the one that matters:
once the row exists, the row is the answer.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.conversation_service_v1.models import Session
from repkate_backend.modules.conversation_service_v1.runtime.state import (
    ClaimedTurn,
    ConversationState,
)
from repkate_backend.modules.conversation_service_v1.services.conversation_service import (
    ConversationService,
)
from repkate_backend.modules.workflow_service.definition.models.workflow import Workflow


class _Auth:
    account_id = "acct_1"
    user_id = "user_1"


class _Repo:
    """Stands in for the row read under the claim's row lock."""

    def __init__(self, claim: ClaimedTurn) -> None:
        self._claim = claim

    async def claim_chat_turn(self, *args: Any, **kwargs: Any) -> ClaimedTurn:
        return self._claim


class _Port:
    def __init__(self, workflow: dict[str, Any] | None) -> None:
        self._workflow = workflow

    async def get_workflow(
        self, workflow_id: str, account_id: str, *, caller: Any
    ) -> dict[str, Any] | None:
        return self._workflow

    async def get_template(self, template_id: str, account_id: str) -> None:
        return None


def _granted(**fields: str) -> ClaimedTurn:
    """A claim the turn was actually granted (`state` is what says so)."""
    return ClaimedTurn(action="granted", state=ConversationState(), **fields)


async def _claim_kind(claim: ClaimedTurn, stored: dict[str, Any] | None) -> str:
    service = ConversationService.__new__(ConversationService)
    service._repo = _Repo(claim)
    service._workflow_port = _Port(stored)
    service._catalog_service = None
    _, context = await service.claim_turn("session_1", _Auth(), "do the thing")
    assert context is not None
    return context.kind


def test_existing_rows_read_as_ordinary_workflows() -> None:
    """No backfill: the column default is what every pre-existing row answers,
    on both tables."""
    for column in (Workflow.__table__.columns["kind"], Session.__table__.columns["kind"]):
        assert not column.nullable
        assert column.server_default.arg == "workflow"


@pytest.mark.asyncio
async def test_kind_survives_the_claim() -> None:
    """A session that has not saved anything yet still knows what it is
    authoring — that is the whole reason the session carries a copy."""
    claim = _granted(kind="agent_workflow")

    assert await _claim_kind(claim, None) == "agent_workflow"


@pytest.mark.asyncio
async def test_the_workflow_wins_once_it_exists() -> None:
    """The decisive one.

    A session can be pointed at a workflow it did not author — opening the chat
    on an existing workflow does exactly that. Trusting the session's stale copy
    would have the agent author the wrong shape into a row that is already the
    other kind.
    """
    claim = _granted(workflow_id="wf_1", kind="workflow")
    stored = {"id": "wf_1", "kind": "agent_workflow", "workflowJson": {"steps": []}}

    assert await _claim_kind(claim, stored) == "agent_workflow"


@pytest.mark.asyncio
async def test_unset_falls_back_to_the_ordinary_workflow() -> None:
    """Being wrong toward `workflow` is the cheaper mistake: a step-by-step
    workflow is inspectable, so the user can see and correct it."""
    assert await _claim_kind(_granted(), None) == "workflow"
