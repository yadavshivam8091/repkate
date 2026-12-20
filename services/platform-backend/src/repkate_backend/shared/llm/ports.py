"""Shared LLM port — the contract callers depend on."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LlmModelPort(Protocol):
    """Returns a pydantic-ai–compatible model object (or model string).

    Callers (PydanticAiPlanner, chat engine, etc.) depend on this port only —
    never on a concrete adapter or provider SDK class.
    """

    @property
    def model_id(self) -> str:
        """Human-readable model identifier for logging (e.g. 'openrouter:nvidia/...')."""
        ...

    def get_model(self) -> Any:
        """Return the resolved pydantic-ai model (object or prefixed string)."""
        ...

    def get_model_settings(self) -> Any | None:
        """Return optional model settings (e.g. OpenAIChatModelSettings with reasoning_effort)."""
        ...
