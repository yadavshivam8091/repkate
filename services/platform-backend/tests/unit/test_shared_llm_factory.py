from __future__ import annotations

from typing import Any

from repkate_backend.core.config import get_settings
from repkate_backend.shared.llm import LlmConfig, LlmProvider, resolve_adapter
from repkate_backend.shared.llm.adapters import OpenAIModelAdapter, OpenAIResponsesModelAdapter
from repkate_backend.shared.llm.ports import LlmModelPort


def test_llm_config_has_only_provider_model_and_api_key() -> None:
    config = LlmConfig(provider="open_router", model="nvidia/model:free", api_key="key")

    assert config.provider == LlmProvider.OPENROUTER
    assert config.model == "nvidia/model:free"
    assert config.api_key == "key"
    assert config.model_id == "openrouter:nvidia/model:free"


def test_resolve_adapter_builds_openai_responses_adapter() -> None:
    adapter = resolve_adapter(
        LlmConfig(
            provider="openai_responses",
            model="o3-mini",
            api_key="sk-test",
        ),
        caller="conversation",
    )

    assert isinstance(adapter, OpenAIResponsesModelAdapter)
    assert isinstance(adapter, LlmModelPort)
    assert adapter.caller == "conversation"
    assert adapter.bare_model == "o3-mini"
    assert adapter.api_key == "sk-test"
    assert adapter.base_url is None
    assert adapter.headers == {}
    assert adapter.original_model == "openai_responses:o3-mini"
    assert adapter.model_id == "openai_responses:o3-mini"


def test_resolve_adapter_builds_nvidia_openai_compatible_adapter() -> None:
    adapter = resolve_adapter(
        LlmConfig(
            provider="nvidia_nim",
            model="nvidia/nemotron-3-super-120b-a12b",
            api_key="nvapi-test",
        ),
        caller="composer",
    )

    assert isinstance(adapter, OpenAIModelAdapter)
    assert adapter.caller == "composer"
    assert adapter.bare_model == "nvidia/nemotron-3-super-120b-a12b"
    assert adapter.base_url == "https://integrate.api.nvidia.com/v1"
    assert adapter.model_id == "nvidia:nvidia/nemotron-3-super-120b-a12b"
    assert adapter.supports_reasoning is True


def test_openai_responses_adapter_uses_constructor_settings(monkeypatch: Any) -> None:
    import openai
    import pydantic_ai.models.openai as openai_models
    import pydantic_ai.providers.openai as openai_providers

    created: dict[str, Any] = {}

    class FakeAsyncOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            created["client"] = self
            created["client_kwargs"] = kwargs

    class FakeOpenAIProvider:
        def __init__(self, *, openai_client: Any) -> None:
            created["provider_client"] = openai_client

    class FakeOpenAIResponsesModel:
        def __init__(
            self,
            model_name: str,
            *,
            provider: Any,
            profile: Any | None = None,
            settings: Any | None = None,
        ) -> None:
            created["model_name"] = model_name
            created["provider"] = provider
            created["profile"] = profile
            created["settings"] = settings

    monkeypatch.setattr(openai, "AsyncOpenAI", FakeAsyncOpenAI)
    monkeypatch.setattr(openai_models, "OpenAIResponsesModel", FakeOpenAIResponsesModel)
    monkeypatch.setattr(openai_providers, "OpenAIProvider", FakeOpenAIProvider)

    adapter = OpenAIResponsesModelAdapter(
        caller="conversation",
        bare_model="o3-mini",
        api_key="sk-test",
        base_url="https://example.test/v1",
        headers={"X-Test": "1"},
        original_model="openai_responses:o3-mini",
    )

    model = adapter.get_model()

    assert isinstance(model, FakeOpenAIResponsesModel)
    assert adapter.get_model() is model
    assert created["client_kwargs"] == {
        "api_key": "sk-test",
        "base_url": "https://example.test/v1",
        "default_headers": {"X-Test": "1"},
        "timeout": get_settings().llm_request_timeout_sec,
    }
    assert created["provider_client"] is created["client"]
    assert created["model_name"] == "o3-mini"
    assert created["settings"] == {"openai_reasoning_summary": "auto"}
