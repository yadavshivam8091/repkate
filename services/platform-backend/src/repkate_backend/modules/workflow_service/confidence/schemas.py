"""Confidence signal — the one generic event every producer emits. The service is domain-agnostic: a producer maps its own outcome (browser"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConfidenceSignal(BaseModel):
    model_config = ConfigDict(extra="ignore")

    namespace: str = Field(..., min_length=1, max_length=80)
    subject_key: str = Field(..., min_length=1, max_length=500)
    success: bool
    weight: float = Field(default=1.0, ge=0.0, le=100.0)
    source: str = Field(default="", max_length=80)
    dimensions: dict[str, Any] = Field(default_factory=dict)
    account_id: str | None = Field(default=None, max_length=80)
