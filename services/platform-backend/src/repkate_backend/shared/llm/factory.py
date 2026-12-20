"""Resolve one three-field LLM configuration into its provider adapter."""

from __future__ import annotations

from typing import Any

from .adapters import (
    AnthropicModelAdapter,
    GeminiModelAdapter,
    OpenAIModelAdapter,
    OpenAIResponsesModelAdapter,
)
from .config import LlmConfig, LlmProvider
from .ports import LlmModelPort

_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
_XAI_BASE_URL = "https://api.x.ai/v1"
_NVIDIA_REASONING_MODEL_MARKERS = (
    "nemotron-3-",
    "reasoning",
    "thinking",
    "gpt-oss",
)


#: Providers whose SDK understands `openai_reasoning_effort`. Anywhere else the
#: setting is meaningless and would be an unknown key on the wire.
_REASONING_EFFORT_PROVIDERS = (
    LlmProvider.OPENAI,
    LlmProvider.OPENAI_RESPONSES,
    LlmProvider.OPENROUTER,
)

#: Only these OpenAI-family model lines accept `reasoning_effort` — gpt-4o/gpt-4.1/
#: gpt-3.5 etc reject it with a 400 ("Unrecognized request argument"). Substring
#: match so this also covers OpenRouter's "openai/o3-mini" style model ids.
_OPENAI_REASONING_MODEL_MARKERS = ("o1", "o3", "o4-mini", "gpt-5")

#: Matches a marker above, but on /v1/chat/completions rejects any reasoning_effort
#: other than "none" once function tools are present — which every agent here sends.
#: Omitting the setting does NOT help: the SDK then applies the model default and the
#: call 400s, so these are forced to "none" instead. Use the OPENAI_RESPONSES provider
#: to run one of these WITH reasoning.
_OPENAI_TOOLS_FORCE_EFFORT_NONE = ("gpt-5.6-luna",)


def supports_reasoning_effort(provider: LlmProvider) -> bool:
    """Whether `reasoning_effort` means anything for this provider."""
    return provider in _REASONING_EFFORT_PROVIDERS


def _reasoning_settings(config: LlmConfig) -> Any | None:
    """`config.reasoning_effort` as provider-appropriate model settings, or None.

    `low` is the measured-best setting for gpt-5-mini across every eval in this repo
    — better AND cheaper AND faster than the provider default, on both the intent
    and the authoring agent (see `Settings.conversation_reasoning_effort`).
    """
    if not config.reasoning_effort or config.provider not in _REASONING_EFFORT_PROVIDERS:
        return None
    model = config.model.lower()
    if not any(marker in model for marker in _OPENAI_REASONING_MODEL_MARKERS):
        return None
    try:
        from pydantic_ai.models.openai import OpenAIChatModelSettings
    except ImportError:  # pragma: no cover - openai extra not installed
        return None
    effort = config.reasoning_effort
    if config.provider is not LlmProvider.OPENAI_RESPONSES and any(
        forced in model for forced in _OPENAI_TOOLS_FORCE_EFFORT_NONE
    ):
        effort = "none"
    return OpenAIChatModelSettings(openai_reasoning_effort=effort)


def resolve_adapter(
    config: LlmConfig,
    *,
    caller: str,
    model_settings: Any | None = None,
) -> LlmModelPort:
    """Return the adapter selected by the config's explicit provider.

    model_settings is optional — an explicit override from the caller. When it is
    omitted and the config carries `reasoning_effort`, that is turned into the
    provider-appropriate settings here, so no caller needs to import
    `OpenAIChatModelSettings` or know which providers support the concept.
    The adapter stores whatever results and exposes it via get_model_settings().
    """
    provider = config.provider
    if model_settings is None:
        model_settings = _reasoning_settings(config)
    if provider in (
        LlmProvider.OPENAI,
        LlmProvider.OPENROUTER,
        LlmProvider.NVIDIA,
    ):
        base_url = {
            LlmProvider.OPENROUTER: _OPENROUTER_BASE_URL,
            LlmProvider.NVIDIA: _NVIDIA_BASE_URL,
        }.get(provider)
        return OpenAIModelAdapter(
            caller=caller,
            bare_model=config.model,
            api_key=config.api_key,
            base_url=base_url,
            supports_reasoning=(
                provider == LlmProvider.NVIDIA
                and any(
                    marker in config.model.lower()
                    for marker in _NVIDIA_REASONING_MODEL_MARKERS
                )
            ),
            original_model=config.model_id,
            model_settings=model_settings,
        )
    if provider == LlmProvider.OPENAI_RESPONSES:
        return OpenAIResponsesModelAdapter(
            caller=caller,
            bare_model=config.model,
            api_key=config.api_key,
            original_model=config.model_id,
            model_settings=model_settings,
        )
    if provider == LlmProvider.GROK:
        return OpenAIModelAdapter(
            caller=caller,
            bare_model=config.model,
            api_key=config.api_key,
            base_url=_XAI_BASE_URL,
            original_model=config.model_id,
            model_settings=model_settings,
        )
    if provider == LlmProvider.ANTHROPIC:
        return AnthropicModelAdapter(
            caller=caller,
            bare_model=config.model,
            api_key=config.api_key,
            model_settings=model_settings,
        )
    if provider == LlmProvider.GEMINI:
        return GeminiModelAdapter(
            caller=caller,
            bare_model=config.model,
            api_key=config.api_key,
            model_settings=model_settings,
        )
    raise AssertionError(f"Unhandled LLM provider: {provider}")
