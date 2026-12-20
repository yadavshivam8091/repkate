"""The information agent's contract: a question in, an answer out. Read-only."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

VERSION = "1"


class InformationInput(BaseModel):
    #: What the person asked.
    request: str = ""
    #: What the caller already understood of it (an intent's fields), if anything.
    intent: dict[str, Any] = Field(default_factory=dict)
    #: Logs only.
    trace_id: str = ""


class InformationOutput(BaseModel):
    reply: str = ""
