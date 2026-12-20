"""Through the real HTTP layer: /records, /sources and /records/{ref}/history.

A store that refuses answers with a plain sentence and an empty page, never a
500; a run-projected section computes counts and series over its runs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from repkate_backend.core.exceptions import register_exception_handlers
from repkate_backend.modules.user_service.dependencies import AuthClaims, get_current_user
from repkate_backend.modules.workflow_app_service.router import router
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService
from repkate_backend.modules.workflow_app_service.spec.contracts import StoreLocation
from repkate_backend.modules.workflow_app_service.store.ports import StoreRow, StoreUnavailable

_CALLER = AuthClaims(user_id="usr_1", account_id="acct_1")

SPEC = {
    "grammar": "app.v1",
    "archetype": "tracker",
    "entity_label": "Lead",
    "collection": {
        "variant": "table",
        "columns": [
            {"name": "subject", "label": "Lead", "kind": "subject"},
            {"name": "owner", "label": "Owner", "kind": "person"},
            {"name": "amount", "label": "Amount", "kind": "currency"},
        ],
    },
    "sources": {
        "rows": {"kind": "records", "where": [{"kind": "eq", "field": "owner", "value": {"$state": "/filters/owner"}}]},
        "open": {"kind": "aggregate", "where": [{"kind": "eq", "field": "stage", "value": "New"}]},
        "value": {"kind": "aggregate", "fn": "sum", "field": "amount"},
        "trend": {"kind": "series", "by": "updated", "period": "day"},
        "by_owner": {"kind": "groups", "by": "owner"},
    },
}
RUN_LENS = {
    "out": {
        "subject": "{{$.inputs.lead}}",
        "stages": [{"step": "add", "stage": "new", "label": "New"}, {"step": "close", "stage": "won", "label": "Won"}],
        "fields": {"owner": "{{$.inputs.owner}}", "amount": "{{$.inputs.amount}}"},
    },
    "in": {"actions": {}},
}
STORE_LENS = {
    **RUN_LENS,
    "store": {
        "location": {"connector": "google_sheets", "params": {"spreadsheet_id": "1abc", "sheet_id": "0"}},
        "key": "Lead",
        "columns": {"owner": "Owner", "amount": "Amount"},
        "stage": "Stage",
    },
}


def _run(i: int, lead: str, owner: str, amount: int, *, closed: bool = False) -> Any:
    at = datetime(2026, 8, 30, 9, tzinfo=UTC) + timedelta(days=i)
    steps = {"add": {"status": "completed", "at": at.isoformat()}}
    if closed:
        steps["close"] = {"status": "completed", "at": (at + timedelta(hours=1)).isoformat()}
    return SimpleNamespace(
        run_id=f"run_{i}", status="completed", inputs={"lead": lead, "owner": owner, "amount": amount},
        outputs={}, step_status=steps, started_at=at, finished_at=at,
    )


RUNS = [_run(0, "Asha", "Priya", 1000), _run(3, "Ravi", "Karan", 500, closed=True), _run(4, "Asha", "Priya", 1000, closed=True)]


class FakeRepo:
    def __init__(self, lens: dict[str, Any], runs: list[Any] | None = None) -> None:
        self._lens, self._runs = lens, runs or []

    async def get_app(self, app_id: str, account_id: str) -> Any:
        return SimpleNamespace(id=app_id, account_id=account_id, spec={})

    async def get_section(self, section_id: str, app_id: str) -> Any:
        return SimpleNamespace(id=section_id, name="Leads", spec=SPEC) if section_id == "pasec_1" else None

    async def list_sections(self, app_id: str) -> list[tuple[Any, str | None]]:
        return [(await self.get_section("pasec_1", app_id), "wf_1")]

    async def transformer_for(self, section_id: str) -> Any:
        return SimpleNamespace(transform=self._lens)

    async def section_workflow_ids(self, section_id: str) -> list[str]:
        return ["wf_1"]

    async def section_runs(self, workflow_ids: list[str], *, limit: int, before: Any = None) -> Any:
        newest = sorted(self._runs, key=lambda r: r.started_at, reverse=True)
        return newest[:limit], len(self._runs), 0

    async def section_run(self, run_id: str, *, workflow_ids: list[str], account_id: str) -> Any:
        return next((r for r in self._runs if r.run_id == run_id), None)


class FakeStore:
    def __init__(self, rows: list[StoreRow] | None = None, *, fail: str | None = None) -> None:
        self._rows, self._fail = rows or [], fail

    async def list_rows(self, location: StoreLocation, *, account_id: str, cursor: str | None, limit: int) -> Any:
        if self._fail:
            raise StoreUnavailable(self._fail)
        return self._rows, None

    async def key_stable(self, store: str) -> bool:
        return False

    async def get_row(self, location: StoreLocation, key: str, *, account_id: str) -> StoreRow | None:
        if self._fail:
            raise StoreUnavailable(self._fail)
        return next((r for r in self._rows if r.key == key), None)


def _client(repo: FakeRepo, store: FakeStore | None = None) -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)
    app.state._workflow_app_service = WorkflowAppService(repo, store=store)  # type: ignore[arg-type]
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: _CALLER
    return TestClient(app, raise_server_exceptions=False)


def test_a_store_that_refuses_gives_a_plain_error_and_empty_results_not_a_500() -> None:
    client = _client(FakeRepo(STORE_LENS), FakeStore(fail="Google Sheets didn't answer"))

    records = client.get("/api/v1/apps/papp_1/sections/pasec_1/records")
    assert records.status_code == 200
    assert records.json() == {"rows": [], "next_cursor": None, "error": "Google Sheets didn't answer"}

    sources = client.get("/api/v1/apps/papp_1/sources", params={"names": "open,trend,nope", "section": "pasec_1"})
    assert sources.status_code == 200
    body = sources.json()["sources"]
    assert body["open"] == {"kind": "aggregate", "value": None, "series": None, "groups": None, "rows": None, "next_cursor": None, "text": None, "error": "Google Sheets didn't answer"}
    assert body["trend"]["error"] == "Google Sheets didn't answer"
    assert body["nope"]["error"] == "No source named 'nope'"

    history = client.get("/api/v1/apps/papp_1/records/2/history", params={"section": "pasec_1"})
    assert history.status_code == 200
    assert history.json() == {"events": [], "error": "Google Sheets didn't answer"}


def test_store_records_filter_by_state_server_side() -> None:
    rows = [
        StoreRow(key="2", fields={"Lead": "Asha", "Owner": "Priya", "Amount": "₹1,000", "Stage": "New"}),
        StoreRow(key="3", fields={"Lead": "Ravi", "Owner": "Karan", "Amount": "500", "Stage": "Won"}),
    ]
    client = _client(FakeRepo(STORE_LENS), FakeStore(rows))

    everyone = client.get("/api/v1/apps/papp_1/sections/pasec_1/records").json()
    assert [r["subject"] for r in everyone["rows"]] == ["Asha", "Ravi"]
    assert everyone["error"] == "/filters/owner isn't set", "reported, nothing hidden"

    priya = client.get("/api/v1/apps/papp_1/sections/pasec_1/records", params={"state": '{"/filters/owner": "priya"}'}).json()
    assert [r["subject"] for r in priya["rows"]] == ["Asha"] and priya["error"] is None
    assert priya["rows"][0]["ref"] == "2", "the store row key is the ref"

    sources = client.get("/api/v1/apps/papp_1/sources", params={"names": "open,value,by_owner", "section": "pasec_1"}).json()["sources"]
    assert sources["open"]["value"] == 1 and sources["value"]["value"] == 1500
    assert [(g["key"], g["value"]) for g in sources["by_owner"]["groups"]] == [("Karan", 1), ("Priya", 1)]


def test_run_projected_sources_compute_counts_and_series_over_runs() -> None:
    client = _client(FakeRepo(RUN_LENS, RUNS))

    body = client.get("/api/v1/apps/papp_1/sources", params={"names": "open,value,trend,by_owner", "section": "pasec_1"}).json()["sources"]
    assert body["open"]["value"] == 1, "one run still at New"
    assert body["value"]["value"] == 2500
    assert [(p["bucket"], p["value"]) for p in body["trend"]["series"]] == [
        ("2026-08-30", 1), ("2026-08-31", 0), ("2026-09-01", 0), ("2026-09-02", 1), ("2026-09-03", 1),
    ]
    assert [(g["key"], g["value"]) for g in body["by_owner"]["groups"]] == [("Priya", 2), ("Karan", 1)]

    page = client.get("/api/v1/apps/papp_1/sections/pasec_1/records", params={"sort": "amount:asc", "limit": "1"}).json()
    assert [r["subject"] for r in page["rows"]] == ["Ravi"] and page["next_cursor"] == "1"


def test_history_walks_every_run_on_the_records_subject() -> None:
    client = _client(FakeRepo(RUN_LENS, RUNS))

    body = client.get("/api/v1/apps/papp_1/records/run_0/history", params={"section": "pasec_1"}).json()
    assert [(e["at"][:10], e["label"], e["state"], e["part"]) for e in body["events"]] == [
        ("2026-08-30", "New", "ok", "Leads"), ("2026-09-03", "New", "ok", "Leads"), ("2026-09-03", "Won", "ok", "Leads"),
    ]
    assert client.get("/api/v1/apps/papp_1/records/run_9/history", params={"section": "pasec_1"}).status_code == 404


def test_bad_state_json_and_the_old_rows_alias_still_work() -> None:
    client = _client(FakeRepo(RUN_LENS, RUNS))
    assert client.get("/api/v1/apps/papp_1/sections/pasec_1/records", params={"state": "[1]"}).status_code == 422
    rows = client.get("/api/v1/apps/papp_1/sections/pasec_1/rows").json()
    assert len(rows["rows"]) == 3 and "error" in rows
