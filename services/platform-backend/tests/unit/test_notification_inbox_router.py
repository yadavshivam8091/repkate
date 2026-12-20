"""End-to-end through the real HTTP layer: router → InboxService → JSON.

Catches the wiring a service-level test cannot — route decorators, the
`app.state` lookup, response shaping, and the account guard.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from repkate_backend.modules.notification_service.inbox.repository import InboxRepository
from repkate_backend.modules.notification_service.inbox.router import router
from repkate_backend.modules.notification_service.inbox.service import InboxService
from repkate_backend.modules.user_service.dependencies import AuthClaims, get_current_user

_CALLER = AuthClaims(user_id="usr_1", account_id="acct_1")


class _FakeRepo(InboxRepository):
    """Same surface as the real repository, list-backed."""

    def __init__(self) -> None:  # noqa: D107 — deliberately skips the DB base __init__
        self.rows: list[object] = []

    async def add_or_collapse(self, **kwargs: object) -> object:
        row = type("Row", (), {"occurrence_count": 1, "read_at": None, **kwargs})()
        row.id = f"inbx_{len(self.rows)}"
        row.last_occurred_at = __import__("datetime").datetime.now(__import__("datetime").UTC)
        self.rows.append(row)
        return row

    async def list_feed(self, account_id, *, severity=None, unread_only=False, limit=50, offset=0):
        rows = [r for r in self.rows if r.account_id == account_id]
        if severity is not None:
            rows = [r for r in rows if r.severity == severity]
        if unread_only:
            rows = [r for r in rows if r.read_at is None]
        return rows[offset : offset + limit]

    async def unread_count(self, account_id) -> int:
        return len([r for r in self.rows if r.account_id == account_id and r.read_at is None])

    async def mark_read(self, account_id, notification_ids) -> int:
        import datetime

        marked = 0
        for row in self.rows:
            if row.account_id != account_id or row.read_at is not None:
                continue
            if notification_ids is not None and row.id not in notification_ids:
                continue
            row.read_at = datetime.datetime.now(datetime.UTC)
            marked += 1
        return marked


def _client() -> tuple[TestClient, InboxService]:
    service = InboxService(_FakeRepo())
    app = FastAPI()
    app.state._notification_inbox_service = service
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: _CALLER
    return TestClient(app), service


@pytest.mark.asyncio
async def test_the_bell_returns_what_was_notified() -> None:
    client, service = _client()
    await service.notify(
        account_id="acct_1", kind="run.failed", title="Invoice sync failed", entity_id="wf_1"
    )

    response = client.get("/api/v1/notifications/inbox/acct_1")

    assert response.status_code == 200
    body = response.json()
    assert body["unread_count"] == 1
    assert body["items"][0]["title"] == "Invoice sync failed"
    assert body["items"][0]["severity"] == "failure"


@pytest.mark.asyncio
async def test_severity_filter_drives_the_panel_tabs() -> None:
    client, service = _client()
    await service.notify(account_id="acct_1", kind="run.failed", title="broke", entity_id="a")
    await service.notify(account_id="acct_1", kind="hitl.approval", title="approve me")

    alerts = client.get(
        "/api/v1/notifications/inbox/acct_1", params={"severity": "action_required"}
    ).json()

    assert [item["title"] for item in alerts["items"]] == ["approve me"]
    # The badge counts everything unread, not just the filtered tab.
    assert alerts["unread_count"] == 2


@pytest.mark.asyncio
async def test_mark_all_read_clears_the_badge() -> None:
    client, service = _client()
    await service.notify(account_id="acct_1", kind="run.failed", title="broke", entity_id="a")

    marked = client.post("/api/v1/notifications/inbox/acct_1/read", json={}).json()
    after = client.get("/api/v1/notifications/inbox/acct_1").json()

    assert marked["marked"] == 1
    assert after["unread_count"] == 0


def test_another_accounts_feed_is_refused() -> None:
    client, _ = _client()

    assert client.get("/api/v1/notifications/inbox/acct_other").status_code == 403
