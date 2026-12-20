"""Typed Google Calendar action contracts."""

from pydantic import BaseModel, Field, model_validator


class CalendarAttendee(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class CreateEventIn(BaseModel):
    summary: str = Field(min_length=1, max_length=1024)
    start: str = Field(min_length=10, description="RFC 3339 date-time")
    end: str = Field(min_length=10, description="RFC 3339 date-time")
    calendar_id: str = Field(default="primary", min_length=1)
    description: str | None = Field(default=None, max_length=8192)
    attendees: list[CalendarAttendee] = Field(default_factory=list)


class CreateEventOut(BaseModel):
    event_id: str
    html_link: str | None = None
    status: str | None = None


class CalendarEvent(BaseModel):
    """The stable event fields workflows can safely consume."""

    event_id: str
    summary: str | None = None
    description: str | None = None
    start: str | None = None
    end: str | None = None
    html_link: str | None = None
    status: str | None = None
    attendees: list[CalendarAttendee] = Field(default_factory=list)


class GetEventIn(BaseModel):
    event_id: str = Field(min_length=1)
    calendar_id: str = Field(default="primary", min_length=1)


class GetEventOut(CalendarEvent):
    pass


class ListEventsIn(BaseModel):
    calendar_id: str = Field(default="primary", min_length=1)
    time_min: str | None = Field(default=None, min_length=20, max_length=64)
    time_max: str | None = Field(default=None, min_length=20, max_length=64)
    query: str | None = Field(default=None, min_length=1, max_length=1_000)
    max_results: int = Field(default=20, ge=1, le=250)

    @model_validator(mode="after")
    def _valid_time_window(self) -> "ListEventsIn":
        if (
            self.time_min is not None
            and self.time_max is not None
            and self.time_min >= self.time_max
        ):
            raise ValueError("time_min must be earlier than time_max")
        return self


class ListEventsOut(BaseModel):
    events: list[CalendarEvent]
    next_page_token: str | None = None


class UpdateEventIn(BaseModel):
    event_id: str = Field(min_length=1)
    calendar_id: str = Field(default="primary", min_length=1)
    summary: str | None = Field(default=None, min_length=1, max_length=1_024)
    start: str | None = Field(default=None, min_length=10, max_length=64)
    end: str | None = Field(default=None, min_length=10, max_length=64)
    description: str | None = Field(default=None, max_length=8_192)
    attendees: list[CalendarAttendee] | None = None

    @model_validator(mode="after")
    def _updates_at_least_one_event_field(self) -> "UpdateEventIn":
        editable = {"summary", "start", "end", "description", "attendees"}
        if not editable.intersection(self.model_fields_set):
            raise ValueError("update_event requires at least one changed event field")
        return self


class UpdateEventOut(CalendarEvent):
    pass


class DeleteEventIn(BaseModel):
    event_id: str = Field(min_length=1)
    calendar_id: str = Field(default="primary", min_length=1)


class DeleteEventOut(BaseModel):
    event_id: str
    deleted: bool = True
