"""Typed WhatsApp capability inputs and outputs."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SendTextIn(BaseModel):
    recipient: str = Field(pattern=r"^\+?[1-9][0-9]{7,14}$")
    message: str = Field(min_length=1, max_length=4096)
    preview_url: bool = False


class SendTemplateIn(BaseModel):
    recipient: str = Field(pattern=r"^\+?[1-9][0-9]{7,14}$")
    template_name: str = Field(min_length=1, max_length=512)
    language_code: str = Field(default="en", min_length=2, max_length=10)
    components: list[dict[str, Any]] = Field(default_factory=list, max_length=20)


class SendMessageOut(BaseModel):
    message_id: str
    recipient: str
    status: str = "accepted"
