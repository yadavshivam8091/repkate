"""Typed configuration shared by every backend LLM caller."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LlmProvider(StrEnum):
    OPENAI = "openai"
    OPENAI_RESPONSES = "openai_responses"
    OPENROUTER = "openrouter"
    NVIDIA = "nvidia"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    GROK = "grok"


class LlmConfig(BaseModel):
    """The complete configurable surface for one LLM consumer."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    provider: LlmProvider
    model: str = Field(min_length=1)
    api_key: str | None = Field(default=None, repr=False)
    #: OpenAI reasoning effort ("minimal"/"low"/"medium"/"high"). Lives here rather
    #: than at each call site so one consumer's model + effort travel together, and
    #: `resolve_adapter` can turn it into provider-appropriate model settings.
    #: Ignored by non-OpenAI providers, where the concept doesn't exist.
    reasoning_effort: str | None = None

    @field_validator("provider", mode="before")
    @classmethod
    def normalize_provider(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        aliases = {
            "open_router": "openrouter",
            "nim": "nvidia",
            "nvidia_nim": "nvidia",
            "google": "gemini",
            "google_genai": "gemini",
            "claude": "anthropic",
            "xai": "grok",
            "x_ai": "grok",
        }
        normalized = value.strip().lower()
        return aliases.get(normalized, normalized)

    @property
    def model_id(self) -> str:
        return f"{self.provider.value}:{self.model}"
