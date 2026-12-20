#!/usr/bin/env python3
"""Golden smoke test for the generated google_calendar connector.

Loads the generated package under the real ``repkate_capabilities.connectors``
namespace (so relative imports resolve exactly as they would after merge),
injects a fake ConnectorHttpPort that records requests, and asserts the
requests + parsed outputs. Run from repkate-core/capabilities:

    uv run python ../tools/piece-importer/test_generated.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

GENERATED = Path(__file__).parent / "generated" / "google_calendar"
PKG = "repkate_capabilities.connectors.google_calendar"


def _load_generated() -> object:
    import repkate_capabilities.connectors  # noqa: F401 — parent must exist first

    spec = importlib.util.spec_from_file_location(
        PKG, GENERATED / "__init__.py", submodule_search_locations=[str(GENERATED)]
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[PKG] = module
    spec.loader.exec_module(module)
    return module


class FakeHttp:
    """Records every request; returns canned provider responses."""

    def __init__(self, body: dict) -> None:
        self.body = body
        self.requests: list = []

    async def request(self, provider, request, *, run_id):
        self.requests.append((provider, request))
        return SimpleNamespace(status=200, body=self.body)


async def main() -> None:
    module = _load_generated()
    connector = module.GoogleCalendarConnector()
    models = sys.modules[f"{PKG}.models"]

    # ── golden: create event ────────────────────────────────────────────────
    http = FakeHttp(
        {"id": "evt_123", "htmlLink": "https://cal/evt_123", "status": "confirmed",
         "hangoutLink": "https://meet.google.com/abc"}
    )
    ctx = SimpleNamespace(run_id="run_test_1", connector_http=http)
    params = models.CreateGoogleCalendarEventIn(
        calendar_id="primary",
        title="GSTR-3B review with CA",
        start_date_time="2026-07-18T11:00:00+05:30",
        send_notifications="all",
        attendees=["ca@astertax.in"],
        create_meet_link=True,
    )
    out = await connector.create_google_calendar_event(params, ctx)

    provider, req = http.requests[0]
    assert provider == "google_calendar"
    assert req.method == "POST"
    assert req.path == "/calendar/v3/calendars/primary/events", req.path
    assert req.side_effecting is True
    assert req.query["sendUpdates"] == "all"
    assert req.query["conferenceDataVersion"] == 1
    body = req.json_body
    assert body["summary"] == "GSTR-3B review with CA"
    assert body["start"] == {"dateTime": "2026-07-18T11:00:00+05:30"}
    # piece parity: end defaults to start + 30 minutes
    assert body["end"] == {"dateTime": "2026-07-18T11:30:00+05:30"}, body["end"]
    assert body["attendees"] == [{"email": "ca@astertax.in"}]
    assert body["conferenceData"]["createRequest"]["requestId"] == "run_test_1-meet"
    assert out.event_id == "evt_123" and out.meet_link == "https://meet.google.com/abc"
    print("PASS create_google_calendar_event — request + parsing golden checks")

    # ── golden: get events ──────────────────────────────────────────────────
    http = FakeHttp(
        {"items": [
            {"id": "e1", "summary": "Filing due", "status": "confirmed",
             "start": {"dateTime": "2026-07-18T11:00:00+05:30"},
             "end": {"date": "2026-07-18"}, "htmlLink": "https://cal/e1"},
            {"notAnEvent": True},
        ]}
    )
    ctx = SimpleNamespace(run_id="run_test_2", connector_http=http)
    params = models.GoogleCalendarGetEventsIn(
        calendar_id="team@astertax.in",
        event_types=["default"],
        search="filing",
        start_date="2026-07-01T00:00:00Z",
        single_events=True,
    )
    out = await connector.google_calendar_get_events(params, ctx)

    provider, req = http.requests[0]
    assert req.method == "GET"
    assert req.path == "/calendar/v3/calendars/team%40astertax.in/events", req.path
    assert req.query["q"] == "filing"
    assert req.query["timeMin"] == "2026-07-01T00:00:00Z"
    assert req.query["orderBy"] == "startTime"
    assert req.query["eventTypes"] == ["default"]
    assert req.side_effecting is False
    assert len(out.events) == 1
    event = out.events[0]
    assert event.id == "e1" and event.start == "2026-07-18T11:00:00+05:30"
    assert event.end == "2026-07-18"  # all-day fallback flattened
    print("PASS google_calendar_get_events — request + parsing golden checks")

    # ── synthetic gate stays fail-closed without the opt-in ─────────────────
    ctx = SimpleNamespace(run_id="run_test_3", connector_http=None)
    try:
        await connector.create_google_calendar_event(params_create_min(models), ctx)
        raise AssertionError("expected fail-closed RuntimeError")
    except RuntimeError:
        print("PASS fail-closed without connector_http (no synthetic opt-in)")

    # ── decorator metadata is scanner-ready ─────────────────────────────────
    fn = type(connector).create_google_calendar_event
    assert getattr(fn, "__rk_capability__", False)
    assert fn.__rk_side_effecting__ is True
    assert fn.__rk_in__ is models.CreateGoogleCalendarEventIn
    print("PASS @capability metadata present (catalog scanner will pick it up)")


def params_create_min(models):
    return models.CreateGoogleCalendarEventIn(
        calendar_id="primary", title="t",
        start_date_time="2026-07-18T11:00:00+05:30", send_notifications="none",
    )


if __name__ == "__main__":
    asyncio.run(main())
