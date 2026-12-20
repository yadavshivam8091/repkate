import pytest

from repkate_backend.core.config import Settings


def test_conversation_engine_backend_defaults_to_fallback_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Isolate from the developer's .env / shell (which set conversation_engine_v1
    # locally) — this asserts the CODE default, not the machine's config.
    monkeypatch.delenv("CONVERSATION_ENGINE_BACKEND", raising=False)
    settings = Settings(_env_file=None)
    assert settings.conversation_engine_backend == "fallback_engine"


def test_conversation_engine_backend_normalizes_legacy_aliases() -> None:
    assert (
        Settings(conversation_engine_backend="fake").conversation_engine_backend
        == "fallback_engine"
    )
    assert (
        Settings(conversation_engine_backend="fake_engine").conversation_engine_backend
        == "fallback_engine"
    )
    assert (
        Settings(conversation_engine_backend="langgraph").conversation_engine_backend
        == "conversation_engine_v1"
    )


def test_conversation_engine_backend_normalizes_requested_v1_name() -> None:
    assert (
        Settings(conversation_engine_backend="conversion_engine_v1").conversation_engine_backend
        == "conversation_engine_v1"
    )


def test_conversation_llm_provider_normalizes_aliases() -> None:
    openrouter = Settings(
        _env_file=None,
        conversation_llm={"provider": "open_router", "model": "provider/model"},
    )
    gemini = Settings(
        _env_file=None,
        conversation_llm={"provider": "google", "model": "gemini-2.5-pro"},
    )

    assert openrouter.conversation_llm.provider == "openrouter"
    assert gemini.conversation_llm.provider == "gemini"


def test_conversation_reasoning_effort_reaches_the_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`conversation_reasoning_effort` must arrive as provider model settings.

    It previously existed in config, documented with its own eval result, and was
    read by NOTHING — so every chat agent silently ran at the provider default,
    which measured worse AND slower AND more expensive on three separate suites.
    This pins the whole path: Settings -> LlmConfig -> resolve_adapter -> settings.
    """
    from repkate_backend.shared.llm import resolve_adapter

    monkeypatch.setenv("CONVERSATION_LLM__PROVIDER", "openai")
    monkeypatch.setenv("CONVERSATION_LLM__MODEL", "gpt-5-mini")
    monkeypatch.setenv("CONVERSATION_LLM__API_KEY", "k")

    settings = Settings(_env_file=None)
    assert settings.conversation_reasoning_effort == "low"
    assert settings.conversation_llm.reasoning_effort == "low"

    provider = resolve_adapter(settings.conversation_llm, caller="test")
    assert provider.get_model_settings() == {"openai_reasoning_effort": "low"}


def test_explicit_llm_reasoning_effort_wins_over_the_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The dedicated field is a convenient default, not an override."""
    monkeypatch.setenv("CONVERSATION_LLM__PROVIDER", "openai")
    monkeypatch.setenv("CONVERSATION_LLM__MODEL", "gpt-5-mini")
    monkeypatch.setenv("CONVERSATION_LLM__REASONING_EFFORT", "high")
    monkeypatch.setenv("CONVERSATION_REASONING_EFFORT", "low")

    settings = Settings(_env_file=None)
    assert settings.conversation_llm.reasoning_effort == "high"


def test_llm_settings_load_from_three_nested_environment_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONVERSATION_LLM__PROVIDER", "anthropic")
    monkeypatch.setenv("CONVERSATION_LLM__MODEL", "claude-sonnet-4-5")
    monkeypatch.setenv("CONVERSATION_LLM__API_KEY", "conversation-key")
    monkeypatch.setenv("COMPOSER_LLM__PROVIDER", "openai")
    monkeypatch.setenv("COMPOSER_LLM__MODEL", "gpt-4.1")
    monkeypatch.setenv("COMPOSER_LLM__API_KEY", "composer-key")

    settings = Settings(_env_file=None)

    assert settings.conversation_llm.model_dump() == {
        "provider": "anthropic",
        "model": "claude-sonnet-4-5",
        "api_key": "conversation-key",
        # Stays None for Anthropic: reasoning effort is an OpenAI concept, so
        # `Settings._apply_conversation_reasoning_effort` deliberately skips
        # providers that have no such setting rather than carrying a dead field.
        "reasoning_effort": None,
    }
    assert settings.composer_llm.model_dump() == {
        "provider": "openai",
        "model": "gpt-4.1",
        "api_key": "composer-key",
        # Only `conversation_llm` gets the conversation effort default; the composer
        # has its own config and is untouched by it.
        "reasoning_effort": None,
    }
