"""Typed Microsoft Teams action contracts."""

from pydantic import BaseModel, Field


class SendChannelMessageIn(BaseModel):
    team_id: str = Field(min_length=1)
    channel_id: str = Field(min_length=1)
    content: str = Field(min_length=1, max_length=28_000)


class SendChannelMessageOut(BaseModel):
    message_id: str
    created_at: str | None = None
