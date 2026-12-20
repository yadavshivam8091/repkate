"""Every agent runs on its own: its input in, its output out — no chat, no
session, no chat state. (The app author's whole build is in test_app_author_plan.)"""

from __future__ import annotations

from typing import Any

from pydantic_ai.models.test import TestModel
from tests.fakes import FakeModelProvider

from repkate_backend.modules.conversation_service_v1.agents.authoring import (
    AuthorInput,
    AuthorOutput,
    AuthorPorts,
    DocumentAuthor,
)
from repkate_backend.modules.conversation_service_v1.agents.information import (
    Information,
    InformationAgent,
    InformationInput,
    InformationOutput,
    InformationPorts,
)
from repkate_backend.modules.conversation_service_v1.agents.intent import (
    Intent,
    IntentAgent,
    IntentInput,
    IntentOutput,
)


async def _last(events) -> Any:
    items = [item async for item in events]
    return items[-1]


async def test_the_intent_agent_runs_alone():
    model = TestModel(
        call_tools=[],
        custom_output_args={"intent": "workflow_authoring", "ready": False,
                            "operation": "create", "goal": "email me new leads"},
    )
    output = await _last(Intent(IntentAgent(FakeModelProvider(model))).run(
        IntentInput(request="email me new leads", facts="No workflow exists yet."),
    ))
    assert isinstance(output, IntentOutput)
    assert output.intent_type == "workflow_authoring"
    assert output.fields["ready"] is True, "the router never blocks"


async def test_the_information_agent_runs_alone():
    model = TestModel(call_tools=[], custom_output_text="You have two workflows.")
    output = await _last(Information(InformationAgent(FakeModelProvider(model))).run(
        InformationInput(request="how many workflows do I have?"), InformationPorts(),
    ))
    assert isinstance(output, InformationOutput)
    assert output.reply == "You have two workflows."


class _Stub:
    """A document author's shape: a pydantic agent and a result-mapper."""

    apply_tool = "apply_workflow_operations"

    def __init__(self, text: str) -> None:
        from pydantic_ai import Agent

        self.agent = Agent(TestModel(call_tools=[], custom_output_text=text))

    def build_prompt(self, context, state) -> str:
        return context.user_message

    def apply_result(self, context, output) -> None:
        context.agent_outputs["result"] = {"text": output}


async def test_a_document_author_runs_alone():
    author = DocumentAuthor(_Stub("I need one more detail first."))
    streamed = await _last(author.run(AuthorInput(request="build me a digest"), AuthorPorts()))
    quiet = await author.propose(AuthorInput(request="build me a digest"), AuthorPorts())
    for output in (streamed, quiet):
        assert isinstance(output, AuthorOutput)
        assert output.reply == "I need one more detail first."
        assert output.card_call is None and output.saved is None
