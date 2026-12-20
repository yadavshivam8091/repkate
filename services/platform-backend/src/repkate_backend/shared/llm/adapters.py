"""Concrete LlmModelPort adapters — one per provider. Construction logic (SDK imports, client wiring) lives here, not in the factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import merge_model_settings

from repkate_backend.core.logging import get_logger

from .ports import LlmModelPort

log = get_logger(__name__)


@dataclass
class OpenAIModelAdapter:
    """OpenAI + any OpenAI-compatible gateway (OpenRouter, local proxies)."""

    caller: str
    bare_model: str          # model name without provider prefix, used for the wire call
    api_key: str | None
    base_url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    supports_reasoning: bool = False
    #: Optional model-level settings (e.g. OpenAIChatModelSettings with reasoning_effort).
    model_settings: Any | None = field(default=None, repr=False)
    #: Original prefixed model string (e.g. "openrouter:nvidia/...") — used only for
    #: logging so logs say "openrouter:..." not "openai:..." for OpenRouter models.
    original_model: str = ""
    _cached: Any = field(default=None, init=False, repr=False)

    @property
    def model_id(self) -> str:
        return self.original_model or f"openai:{self.bare_model}"

    def get_model_settings(self) -> Any | None:
        return self.model_settings

    def get_model(self) -> Any:
        if self._cached is not None:
            return self._cached
        if not self.api_key:
            log.warning("llm_adapter_no_key", extra={"caller": self.caller, "model": self.model_id})
            return self.model_id
        try:
            from openai import AsyncOpenAI
            from pydantic_ai.models.openai import OpenAIChatModel
            from pydantic_ai.providers.openai import OpenAIProvider

            from repkate_backend.core.config import get_settings

            client_kwargs: dict[str, Any] = {
                "api_key": self.api_key,
                "timeout": get_settings().llm_request_timeout_sec,
            }
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            if self.headers:
                client_kwargs["default_headers"] = self.headers
            client = AsyncOpenAI(**client_kwargs)
            self._cached = OpenAIChatModel(
                self.bare_model, provider=OpenAIProvider(openai_client=client)
            )
        except Exception:
            log.exception(
                "llm_adapter_build_failed", extra={"caller": self.caller, "model": self.model_id}
            )
            self._cached = self.model_id
        return self._cached


@dataclass
class OpenAIResponsesModelAdapter:
    """OpenAI Responses API adapter for reasoning-capable OpenAI models."""

    caller: str
    bare_model: str          # model name without provider prefix, used for the wire call
    api_key: str | None
    base_url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    supports_reasoning: bool = True
    #: Optional model-level settings.
    model_settings: Any | None = field(default=None, repr=False)
    #: Original prefixed model string (e.g. "openai_responses:o3-mini") — used only
    #: for logging so logs keep the opt-in Responses API prefix.
    original_model: str = ""
    _cached: Any = field(default=None, init=False, repr=False)

    @property
    def model_id(self) -> str:
        return self.original_model or f"openai_responses:{self.bare_model}"

    def get_model_settings(self) -> Any | None:
        return self.model_settings

    def get_model(self) -> Any:
        if self._cached is not None:
            return self._cached
        if not self.api_key:
            log.warning("llm_adapter_no_key", extra={"caller": self.caller, "model": self.model_id})
            return self.model_id
        try:
            from openai import AsyncOpenAI
            from pydantic_ai.models.openai import (
                OpenAIResponsesModel,
                OpenAIResponsesModelSettings,
            )
            from pydantic_ai.providers.openai import OpenAIProvider

            from repkate_backend.core.config import get_settings

            client_kwargs: dict[str, Any] = {
                "api_key": self.api_key,
                "timeout": get_settings().llm_request_timeout_sec,
            }
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            if self.headers:
                client_kwargs["default_headers"] = self.headers
            client = AsyncOpenAI(**client_kwargs)
            self._cached = OpenAIResponsesModel(
                self.bare_model,
                provider=OpenAIProvider(openai_client=client),
                settings=OpenAIResponsesModelSettings(openai_reasoning_summary="auto"),
            )
        except Exception:
            log.exception(
                "llm_adapter_build_failed", extra={"caller": self.caller, "model": self.model_id}
            )
            self._cached = self.model_id
        return self._cached


@dataclass
class AnthropicModelAdapter:
    caller: str
    bare_model: str
    api_key: str | None
    model_settings: Any | None = field(default=None, repr=False)
    _cached: Any = field(default=None, init=False, repr=False)

    @property
    def model_id(self) -> str:
        return f"anthropic:{self.bare_model}"

    def get_model_settings(self) -> Any | None:
        return self.model_settings

    def get_model(self) -> Any:
        if self._cached is not None:
            return self._cached
        if not self.api_key:
            log.warning("llm_adapter_no_key", extra={"caller": self.caller, "model": self.model_id})
            return self.model_id
        try:
            from pydantic_ai.models.anthropic import AnthropicModel
            from pydantic_ai.providers.anthropic import AnthropicProvider

            self._cached = AnthropicModel(
                self.bare_model, provider=AnthropicProvider(api_key=self.api_key)
            )
        except Exception:
            log.exception(
                "llm_adapter_build_failed", extra={"caller": self.caller, "model": self.model_id}
            )
            self._cached = self.model_id
        return self._cached


@dataclass
class GeminiModelAdapter:
    caller: str
    bare_model: str
    api_key: str | None
    model_settings: Any | None = field(default=None, repr=False)
    _cached: Any = field(default=None, init=False, repr=False)

    @property
    def model_id(self) -> str:
        return f"gemini:{self.bare_model}"

    def get_model_settings(self) -> Any | None:
        return self.model_settings

    def get_model(self) -> Any:
        if self._cached is not None:
            return self._cached
        if not self.api_key:
            log.warning("llm_adapter_no_key", extra={"caller": self.caller, "model": self.model_id})
            return self.model_id
        try:
            from pydantic_ai.models.google import GoogleModel
            from pydantic_ai.providers.google import GoogleProvider

            self._cached = GoogleModel(
                self.bare_model, provider=GoogleProvider(api_key=self.api_key)
            )
        except Exception:
            log.exception(
                "llm_adapter_build_failed", extra={"caller": self.caller, "model": self.model_id}
            )
            self._cached = self.model_id
        return self._cached


class _OwnSettings(WrapperModel):
    """A model that brings its own settings to every request, so two models behind
    one fallback never get each other's (a reasoning effort the other rejects)."""

    def __init__(self, port: LlmModelPort) -> None:
        super().__init__(port.get_model())
        self._own = port.get_model_settings()

    async def request(self, messages: Any, model_settings: Any, model_request_parameters: Any) -> Any:
        return await super().request(
            messages, merge_model_settings(self._own, model_settings), model_request_parameters,
        )

    @asynccontextmanager
    async def request_stream(
        self, messages: Any, model_settings: Any, model_request_parameters: Any, run_context: Any = None,
    ) -> AsyncIterator[Any]:
        async with super().request_stream(
            messages, merge_model_settings(self._own, model_settings),
            model_request_parameters, run_context,
        ) as response:
            yield response


@dataclass
class AgentModelAdapter:
    """One agent's model: a per-call timeout, and a second model tried when it fails."""

    primary: LlmModelPort
    fallback: LlmModelPort | None = None
    timeout_sec: float | None = None

    @property
    def model_id(self) -> str:
        return self.primary.model_id

    def get_model(self) -> Any:
        if self.fallback is None:
            return self.primary.get_model()
        return FallbackModel(_OwnSettings(self.primary), _OwnSettings(self.fallback))

    def get_model_settings(self) -> Any | None:
        # Behind a fallback each model carries its own settings; only the timeout is shared.
        settings = {} if self.fallback else dict(self.primary.get_model_settings() or {})
        if self.timeout_sec:
            settings["timeout"] = self.timeout_sec
        return settings or None
