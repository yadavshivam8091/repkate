"""Wire shapes for the notification bell."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class NotificationOut(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: str
    kind: str
    severity: str
    title: str
    body: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    #: >1 means this item stands for several occurrences of the same cause.
    occurrence_count: int
    last_occurred_at: datetime
    read_at: datetime | None = None
    expires_at: datetime | None = None


class NotificationFeedOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[NotificationOut]
    #: Drives the badge; counts unread across ALL severities, not just this page.
    unread_count: int


class MarkReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Omit to mark the whole account's feed read.
    notification_ids: list[str] | None = Field(default=None)


class MarkReadOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    marked: int
