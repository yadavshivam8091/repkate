"""The kind is classified once, on the first authoring turn, and never again.

Before this the `kind` column had no writer at all — every session was
`workflow` by server default and `agent_workflow` was unreachable from chat. The
branch guarded here is the whole feature: classify only when nothing has already
answered the question, because the authoring agent, its operation grammar and
the stored document are all chosen from this one value.
"""

from __future__ import annotations

import pytest
from tests.fakes import FakeModelProvider

from repkate_backend.modules.conversation_service_v1.runtime.state import ClaimedTurn
from repkate_backend.modules.conversation_service_v1.services.conversation_service import (
    ConversationService,
)


class _StubClassifier:
    """Records that it ran, and always says the non-default thing — so a test
    asserting `workflow` is proving the classifier was SKIPPED, not that it
    happened to agree with the fallback."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def classify(self, message: str, *, conversation_id: str = "") -> str:
        self.calls.append(message)
        return "agent_workflow"


async def _kind(claim: ClaimedTurn, stored: dict | None = None) -> tuple[str, list[str]]:
    classifier = _StubClassifier()
    service = ConversationService(None, kind_classifier=classifier)  # type: ignore[arg-type]
    kind = await service._turn_kind(claim, stored, "chase my unpaid invoices", "session_1")
    return kind, classifier.calls


@pytest.mark.asyncio
async def test_first_turn_of_a_fresh_session_is_classified():
    kind, calls = await _kind(ClaimedTurn(action="granted"))
    assert kind == "agent_workflow"
    assert calls == ["chase my unpaid invoices"]


@pytest.mark.asyncio
async def test_bound_session_reads_the_workflow_row_instead():
    kind, calls = await _kind(
        ClaimedTurn(action="granted", workflow_id="wf_1", kind="agent_workflow"),
        {"kind": "workflow"},
    )
    # The ROW wins over the session's own copy — and no second opinion is asked.
    assert kind == "workflow"
    assert calls == []


@pytest.mark.asyncio
async def test_template_session_keeps_the_template_kind():
    kind, calls = await _kind(ClaimedTurn(action="granted", origin_template_id="tpl_1"))
    assert kind == "workflow"
    assert calls == []


@pytest.mark.asyncio
async def test_second_turn_does_not_reclassify():
    kind, calls = await _kind(
        ClaimedTurn(action="granted", kind="workflow", agent_history=[{"role": "user"}])
    )
    assert kind == "workflow"
    assert calls == []


@pytest.mark.asyncio
async def test_missing_classifier_falls_back_rather_than_crashing():
    service = ConversationService(None)  # type: ignore[arg-type]
    assert await service._turn_kind(ClaimedTurn(action="granted"), None, "x", "s1") == "workflow"


# ── The decision is a majority of votes, and a lost vote leans `workflow` ──


def _voting_classifier(decisions: list[tuple[str, str]]):
    """A KindClassifier whose model answers each vote from `decisions`
    (kind, unlistable_part), in whatever order the concurrent votes land."""
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    from repkate_backend.modules.conversation_service_v1.agents.kind.agent import (  # noqa: E501
        KindClassifier,
    )

    queue = list(decisions)

    def respond(messages, info):
        kind, part = queue.pop(0)
        return ModelResponse(parts=[ToolCallPart(
            tool_name=info.output_tools[0].name,
            args={"kind": kind, "unlistable_part": part},
        )])

    return KindClassifier(FakeModelProvider(FunctionModel(respond)))


async def test_two_agent_votes_of_three_make_an_agent():
    classifier = _voting_classifier([
        ("agent", "decides for itself"), ("workflow", ""), ("agent", "decides for itself"),
    ])
    assert await classifier.classify("an assistant that decides for itself") == "agent_workflow"


async def test_one_agent_vote_of_three_stays_a_workflow():
    classifier = _voting_classifier([("agent", "decides"), ("workflow", ""), ("workflow", "")])
    assert await classifier.classify("draft a reply to each review") == "workflow"


async def test_an_agent_vote_without_a_named_part_does_not_count():
    classifier = _voting_classifier([("agent", ""), ("agent", ""), ("agent", "the open part")])
    assert await classifier.classify("something open-ended") == "workflow"
