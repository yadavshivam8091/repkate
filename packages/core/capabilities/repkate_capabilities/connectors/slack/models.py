"""Typed Slack capability inputs and outputs."""

from pydantic import BaseModel, Field


class SendMessageIn(BaseModel):
    channel: str = Field(min_length=1)
    message: str = Field(min_length=1)


class SendMessageOut(BaseModel):
    ts: str
    channel: str


class ReadMessagesIn(BaseModel):
    channel: str = Field(min_length=1)
    limit: int = Field(default=20, ge=1, le=200)


class SlackMessage(BaseModel):
    ts: str
    text: str
    user: str | None = None


class ReadMessagesOut(BaseModel):
    messages: list[SlackMessage] = Field(default_factory=list)
