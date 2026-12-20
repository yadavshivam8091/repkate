"""One trace span per agent run (agents/kit.py): the agent, its contract and prompt
versions, the chat turn it served, and its tokens and cost."""

from __future__ import annotations

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.instrumented import InstrumentationSettings
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RequestUsage
from tests.fakes import FakeModelProvider

from repkate_backend.modules.conversation_service_v1.agents.information import (
    Information,
    InformationAgent,
    InformationInput,
    InformationPorts,
)
from repkate_backend.modules.conversation_service_v1.agents.kit import run_cost


@pytest.fixture
def spans():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    Agent.instrument_all(InstrumentationSettings(tracer_provider=provider))
    try:
        yield exporter
    finally:
        Agent.instrument_all(False)


async def test_each_run_has_one_span_naming_the_agent_and_the_turn(spans):
    agent = Information(InformationAgent(FakeModelProvider(
        TestModel(call_tools=[], custom_output_text="You have two workflows."),
    )))
    items = [item async for item in agent.run(
        InformationInput(request="how many workflows?", trace_id="conv_1"), InformationPorts(),
    )]
    assert items[-1].reply == "You have two workflows."

    [span] = [s for s in spans.get_finished_spans() if s.name == "agent information"]
    attributes = dict(span.attributes)
    assert attributes["agent"] == "information"
    assert attributes["agent.version"] == "1"
    assert len(attributes["agent.prompt_version"]) == 12
    assert attributes["trace_id"] == "conv_1"
    assert attributes["usage.requests"] == 1 and attributes["usage.input_tokens"] > 0


def test_a_runs_cost_is_priced_only_when_every_model_has_a_price():
    priced = ModelResponse(
        parts=[TextPart("x")], model_name="gpt-4o-mini", provider_name="openai",
        usage=RequestUsage(input_tokens=1000, output_tokens=100),
    )
    assert run_cost([priced]) == pytest.approx(0.00021)
    assert run_cost([priced, ModelResponse(parts=[TextPart("y")], model_name="test")]) is None
