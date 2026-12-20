"""Google Calendar provider manifest."""

from repkate_contracts import ProviderManifest

from .connection import GoogleCalendarConnection

PROVIDER = ProviderManifest(
    name="google_calendar",
    display_name="Google Calendar",
    category="connector",
    runner="native",
    connection=GoogleCalendarConnection().to_spec(),
    protocols={"request_response"},
    capability_modules=("capabilities",),
    icon_url="https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/googlecalendar.svg",
    base_url="https://www.googleapis.com/calendar/v3",
    allowed_hosts=("www.googleapis.com",),
)
