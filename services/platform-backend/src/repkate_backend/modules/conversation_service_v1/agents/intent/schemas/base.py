"""BaseIntent — shared fields across all intent schemas. Every intent schema inherits from BaseIntent. The `intent` field is the discriminator"""


from __future__ import annotations

from pydantic import BaseModel, Field

from repkate_backend.shared.interactions import ClarificationItem

__all__ = ["BaseIntent", "ClarificationItem"]


class BaseIntent(BaseModel):
    """Shared base for all intent schemas — eliminates duplication."""

    # Discriminator — each subclass overrides with a Literal
    intent: str = ""

    # Whether the intent is fully resolved. False → emitter shows clarifications.
    ready: bool = False

    # Items the user still needs to provide. Empty when ready=True.
    clarifications: list[ClarificationItem] = Field(default_factory=list)
