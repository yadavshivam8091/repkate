"""Each chat agent's model settings: its own model or the default, a timeout, and
a fallback that carries its own settings."""

from __future__ import annotations

import pytest
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import FunctionModel
from tests.fakes import FakeModelProvider

from repkate_backend.core.config import ChatAgentSettings, get_settings
from repkate_backend.modules.conversation_service_v1 import module
from repkate_backend.shared.llm import AgentModelAdapter, LlmConfig


def test_without_a_fallback_the_timeout_joins_the_models_own_settings():
    adapter = AgentModelAdapter(
        FakeModelProvider("test", {"openai_reasoning_effort": "low"}), timeout_sec=15,
    )
    assert adapter.get_model() == "test"
    assert adapter.get_model_settings() == {"openai_reasoning_effort": "low", "timeout": 15}


async def test_a_failing_model_falls_back_and_each_keeps_its_own_settings():
    seen = {}

    def down(messages, info):
        raise ModelAPIError(model_name="primary", message="provider down")

    def answer(messages, info):
        seen.update(info.model_settings or {})
        return ModelResponse(parts=[TextPart("from the fallback")])

    adapter = AgentModelAdapter(
        FakeModelProvider(FunctionModel(down), {"openai_reasoning_effort": "low"}),
        fallback=FakeModelProvider(FunctionModel(answer), {"temperature": 0.2}),
        timeout_sec=15,
    )
    assert isinstance(adapter.get_model(), FallbackModel)
    agent = Agent(adapter.get_model(), model_settings=adapter.get_model_settings())
    result = await agent.run("hello")
    assert result.output == "from the fallback"
    assert seen == {"temperature": 0.2, "timeout": 15}, "never the other model's settings"


def test_an_agents_own_settings_override_the_chat_defaults():
    own = LlmConfig(provider="openai", model="gpt-4.1-mini", api_key="k")
    settings = get_settings().model_copy(update={
        "conversation_agents": {"intent": ChatAgentSettings(llm=own, requests=5, timeout_sec=9)},
    })
    assert module._model(settings, "intent").model_id == "openai:gpt-4.1-mini"
    assert module._model(settings, "intent").get_model_settings()["timeout"] == 9
    assert module._limits(settings, "intent").requests == 5
    assert module._limits(settings, "information").requests == settings.conversation_request_limit
    assert module._model(settings, "app_authoring").model_id == settings.authoring_llm.model_id


def test_a_misspelled_agent_fails_at_boot():
    settings = get_settings().model_copy(update={
        "conversation_agents": {"app_author": ChatAgentSettings(requests=40)},
    })
    with pytest.raises(ValueError, match="app_author"):
        module.ConversationServiceV1Module(settings, session_factory=None)
