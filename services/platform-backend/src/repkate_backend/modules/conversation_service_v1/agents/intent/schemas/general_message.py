"""GeneralMessageIntent — conversation that asks for no work at all."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .base import BaseIntent


class GeneralMessageIntent(BaseIntent):
    """Greetings, thanks, "who are you", "what can you do". `reply` is emitted as
    the assistant message and nothing routes onward."""

    intent: Literal["general_message"] = "general_message"
    reply: str = Field(min_length=1, max_length=2000)
    #: Nothing is pending — the turn is complete once `reply` is shown.
    ready: bool = True
