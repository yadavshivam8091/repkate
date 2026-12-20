"""The shape every chat agent has, so one leg runner (`leg.py`) drives them all:
a pydantic-ai Agent built once, a prompt-builder, and a result-mapper. Typed on
any deps object — each agent brings its own."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from pydantic_ai import Agent


class TargetAgent(Protocol):
    @staticmethod
    def intent_type() -> str:
        """Registry key — matches the intent schema's discriminator value."""
        ...

    @property
    def agent(self) -> Agent[Any, Any]: ...

    def build_prompt(self, context: Any, state: Any) -> str: ...

    def apply_result(self, context: Any, output: Any) -> None: ...


class CardAnswer(BaseModel):
    """The person's answer to a card an agent showed."""

    card_id: str
    approved: bool
    #: The card's answers, folded into its operations.
    operations: list[dict[str, Any]] = Field(default_factory=list)
    reason: str = ""
