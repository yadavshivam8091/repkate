"""Typed preview of an approved workflow edit."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..types import JsonObject, JsonValue
from .workflow_json import WorkflowDocument


class WorkflowChangeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["add", "remove", "replace", "move", "copy", "test"]
    path: str = Field(..., min_length=1)
    label: str = Field(..., min_length=1, max_length=240)
    before: JsonValue = None
    after: JsonValue = None


class WorkflowChangePreview(BaseModel):
    """Exact workflow revision shown to the user before it is applied."""

    model_config = ConfigDict(extra="forbid")

    base_sha256: str = Field(..., min_length=64, max_length=64)
    workflow_json: WorkflowDocument
    patch: list[JsonObject] = Field(default_factory=list)
    changes: list[WorkflowChangeItem] = Field(default_factory=list)
    summary: str = Field(..., min_length=1, max_length=500)
