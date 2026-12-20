"""Google Calendar native HTTP capabilities."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, Safety

from ...base import capability
from .._http import request_empty, request_object, required_string
from .connection import GoogleCalendarConnection
from .models import (
    CalendarAttendee,
    CalendarEvent,
    CreateEventIn,
    CreateEventOut,
    DeleteEventIn,
    DeleteEventOut,
    GetEventIn,
    GetEventOut,
    ListEventsIn,
    ListEventsOut,
    UpdateEventIn,
    UpdateEventOut,
)


class GoogleCalendarConnector:
    category = "connector"
    name = "google_calendar"
    connection = GoogleCalendarConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create an event in Google Calendar.",
            use_for=["Schedule a meeting, review, or follow-up after workflow work"],
            not_for=["Read calendar availability", "Send a generic notification"],
        ),
        tags=["google", "calendar", "schedule", "event"],
    )
    async def create_event(self, params: CreateEventIn, ctx: Any) -> CreateEventOut:
        body: dict[str, Any] = {
            "summary": params.summary,
            "start": {"dateTime": params.start},
            "end": {"dateTime": params.end},
        }
        if params.description:
            body["description"] = params.description
        if params.attendees:
            body["attendees"] = [item.model_dump() for item in params.attendees]
        value = await request_object(
            ctx,
            "google_calendar",
            ConnectorHttpRequest(
                method="POST",
                path=f"/calendars/{quote(params.calendar_id, safe='')}/events",
                json_body=body,
                side_effecting=True,
            ),
        )
        return CreateEventOut(
            event_id=required_string("google_calendar", value, "id"),
            html_link=value.get("htmlLink") if isinstance(value.get("htmlLink"), str) else None,
            status=value.get("status") if isinstance(value.get("status"), str) else None,
        )

    @capability(
        intent=CapabilityIntent(
            summary="Read one Google Calendar event by its event ID.",
            use_for=["Inspect an event before changing it or using its timing downstream"],
            not_for=["Search an event list", "Create a new event"],
        ),
        tags=["google", "calendar", "event", "read"],
    )
    async def get_event(self, params: GetEventIn, ctx: Any) -> GetEventOut:
        value = await request_object(
            ctx,
            "google_calendar",
            ConnectorHttpRequest(
                method="GET",
                path=(
                    f"/calendars/{quote(params.calendar_id, safe='')}/events/"
                    f"{quote(params.event_id, safe='')}"
                ),
            ),
        )
        return GetEventOut(**_calendar_event(value).model_dump())

    @capability(
        intent=CapabilityIntent(
            summary="List Google Calendar events in an optional time range.",
            use_for=["Find upcoming meetings, appointments, or calendar work to process"],
            not_for=["Update an event", "Check free/busy availability"],
        ),
        tags=["google", "calendar", "event", "list", "read"],
    )
    async def list_events(self, params: ListEventsIn, ctx: Any) -> ListEventsOut:
        query: dict[str, str | int | float | bool | list[str]] = {
            "maxResults": params.max_results,
            "singleEvents": True,
            "orderBy": "startTime",
        }
        if params.time_min is not None:
            query["timeMin"] = params.time_min
        if params.time_max is not None:
            query["timeMax"] = params.time_max
        if params.query is not None:
            query["q"] = params.query
        value = await request_object(
            ctx,
            "google_calendar",
            ConnectorHttpRequest(
                method="GET",
                path=f"/calendars/{quote(params.calendar_id, safe='')}/events",
                query=query,
            ),
        )
        raw_events = value.get("items")
        if not isinstance(raw_events, list):
            raw_events = []
        return ListEventsOut(
            events=[_calendar_event(item) for item in raw_events if isinstance(item, dict)],
            next_page_token=(
                value.get("nextPageToken")
                if isinstance(value.get("nextPageToken"), str)
                else None
            ),
        )

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="medium", requires_approval=False, supports_idempotency=False
        ),
        intent=CapabilityIntent(
            summary="Patch known fields on an existing Google Calendar event.",
            use_for=["Reschedule or amend an event after the workflow has identified it"],
            not_for=["Create an event", "Delete a calendar event"],
        ),
        tags=["google", "calendar", "event", "update"],
    )
    async def update_event(self, params: UpdateEventIn, ctx: Any) -> UpdateEventOut:
        body: dict[str, Any] = {}
        if "summary" in params.model_fields_set:
            body["summary"] = params.summary
        if "description" in params.model_fields_set:
            body["description"] = params.description
        if "attendees" in params.model_fields_set:
            body["attendees"] = (
                [attendee.model_dump() for attendee in params.attendees]
                if params.attendees is not None
                else []
            )
        if "start" in params.model_fields_set:
            body["start"] = {"dateTime": params.start}
        if "end" in params.model_fields_set:
            body["end"] = {"dateTime": params.end}
        value = await request_object(
            ctx,
            "google_calendar",
            ConnectorHttpRequest(
                method="PATCH",
                path=(
                    f"/calendars/{quote(params.calendar_id, safe='')}/events/"
                    f"{quote(params.event_id, safe='')}"
                ),
                json_body=body,
                side_effecting=True,
            ),
        )
        return UpdateEventOut(**_calendar_event(value).model_dump())

    @capability(
        side_effecting=True,
        safety=Safety(
            effect="write", risk="high", requires_approval=True, supports_idempotency=True
        ),
        intent=CapabilityIntent(
            summary="Delete a Google Calendar event by ID.",
            use_for=["Cancel an event after an explicit approved instruction"],
            not_for=["Reschedule or otherwise update an event"],
        ),
        tags=["google", "calendar", "event", "delete"],
    )
    async def delete_event(self, params: DeleteEventIn, ctx: Any) -> DeleteEventOut:
        await request_empty(
            ctx,
            "google_calendar",
            ConnectorHttpRequest(
                method="DELETE",
                path=(
                    f"/calendars/{quote(params.calendar_id, safe='')}/events/"
                    f"{quote(params.event_id, safe='')}"
                ),
                side_effecting=True,
                expected_statuses={204},
            ),
        )
        return DeleteEventOut(event_id=params.event_id)


def _calendar_event(value: dict[str, Any]) -> CalendarEvent:
    start = value.get("start")
    end = value.get("end")
    raw_attendees = value.get("attendees")
    attendees: list[CalendarAttendee] = []
    if isinstance(raw_attendees, list):
        for item in raw_attendees:
            if isinstance(item, dict) and isinstance(item.get("email"), str):
                attendees.append(CalendarAttendee(email=item["email"]))
    return CalendarEvent(
        event_id=required_string("google_calendar", value, "id"),
        summary=value.get("summary") if isinstance(value.get("summary"), str) else None,
        description=(
            value.get("description") if isinstance(value.get("description"), str) else None
        ),
        start=_event_time(start),
        end=_event_time(end),
        html_link=value.get("htmlLink") if isinstance(value.get("htmlLink"), str) else None,
        status=value.get("status") if isinstance(value.get("status"), str) else None,
        attendees=attendees,
    )


def _event_time(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    for field in ("dateTime", "date"):
        candidate = value.get(field)
        if isinstance(candidate, str):
            return candidate
    return None
