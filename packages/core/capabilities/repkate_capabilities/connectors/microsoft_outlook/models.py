"""Typed Outlook action contracts."""

from pydantic import BaseModel, Field


class SendMailIn(BaseModel):
    to: list[str] = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=1, max_length=998)
    body: str = Field(min_length=1, max_length=200_000)
    body_content_type: str = Field(default="HTML", pattern="^(HTML|Text)$")
    cc: list[str] = Field(default_factory=list, max_length=100)


class SendMailOut(BaseModel):
    accepted: bool = True
