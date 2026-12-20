"""The one action endpoint (INTERFACE_SPEC_V2 §4.4).

The section's own spec is the allowlist; a refusal is a 200 with a sentence;
a store that does not answer never becomes a 500; one key acts once.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from repkate_backend.core.exceptions import register_exception_handlers
from repkate_backend.modules.user_service.dependencies import AuthClaims, get_current_user
from repkate_backend.modules.workflow_app_service.actions import bindings_of, permitted
from repkate_backend.modules.workflow_app_service.router import router
from repkate_backend.modules.workflow_app_service.service import WorkflowAppService
from repkate_backend.modules.workflow_app_service.spec.contracts import StoreLocation
from repkate_backend.modules.workflow_app_service.spec.grammar.blocks import Interface
from repkate_backend.modules.workflow_app_service.spec.grammar.facts import (
    FactColumn,
    FactPart,
    SectionFacts,
)
from repkate_backend.modules.workflow_app_service.spec.grammar.recipes import recipes_for
from repkate_backend.modules.workflow_app_service.store.ports import StoreRow, StoreUnavailable

_CALLER = AuthClaims(user_id="usr_1", account_id="acct_1")

LAYOUT = {
    "root": "page",
    "elements": {
        "page": {"type": "Page", "children": ["queue", "board", "table", "form", "bulk_move", "bulk_remind", "download"]},
        "queue": {
            "type": "Queue",
            "props": {"source": "rows", "actions": [
                {"label": "Approve", "press": {"action": "answer", "params": {"interaction": {"$item": "interaction"}}}}
            ]},
        },
        "board": {
            "type": "Board",
            "props": {"source": "rows", "group": "stage", "card": ["subject", "handler"]},
            "on": {"move": {"action": "move_stage", "params": {}}},
        },
        "table": {
            "type": "Table",
            "props": {"source": "rows", "columns": ["subject", "handler"], "actions": [
                {"label": "Assign", "press": {"action": "edit", "params": {"field": "handler"},
                                              "ask": [{"name": "handler", "label": "Assign to", "kind": "person"}]}},
                {"label": "Send reminder", "press": {"action": "run_part", "params": {"part": "Reminder"}}},
            ]},
        },
        "form": {
            "type": "Form",
            "props": {"label": "Add complaint", "fields": ["subject", "handler"]},
            "on": {"submit": {"action": "add", "params": {}}},
        },
        "bulk_move": {
            "type": "Button", "props": {"label": "Move to a stage"},
            "on": {"press": {"action": "move_stage",
                             "params": {"records": {"$selection": True}}}},
        },
        "bulk_remind": {
            "type": "Button", "props": {"label": "Reminder"},
            "on": {"press": {"action": "run_part",
                             "params": {"part": "Reminder", "records": {"$selection": True},
                                        "inputs": {"to": {"$item": "handler"}}}}},
        },
        "download": {
            "type": "Button", "props": {"label": "Download"},
            "on": {"press": {"action": "export", "params": {}}},
        },
    },
}

SPEC: dict[str, Any] = {
    "grammar": "app.v1",
    "archetype": "tracker",
    "entity_label": "Complaint",
    "collection": {
        "variant": "table",
        "columns": [
            {"name": "subject", "label": "Complaint", "kind": "subject"},
            {"name": "handler", "label": "Handler", "kind": "person", "set_by": "person"},
            {"name": "status", "label": "Status", "kind": "badge"},
        ],
    },
    "sources": {"rows": {"kind": "records"}},
    "layout": LAYOUT,
    "detail": {"fields": ["handler"], "actions": [
        {"label": "Escalate", "press": {"action": "run_part", "params": {"part": "Escalation"}}}
    ]},
}

LENS: dict[str, Any] = {
    "out": {
        "subject": "{{$.trigger.complaint}}",
        "stages": [{"step": "open", "stage": "open", "label": "Open", "set_by": "person"}],
        "fields": {"handler": "{{$.inputs.handler}}", "status": "{{$.inputs.status}}"},
    },
    "in": {"actions": {}},
    "store": {
        "location": {"connector": "google_sheets", "params": {"spreadsheet_id": "1abc", "sheet_id": "0"}},
        "key": "Complaint",
        "columns": {"handler": "Handler", "status": "Status"},
        "stage": "Status",
    },
}


class FakeRepo:
    def __init__(self, lens: dict[str, Any] | None = LENS, spec: dict[str, Any] | None = None) -> None:
        self._lens, self._spec = lens, spec if spec is not None else SPEC

    async def get_app(self, app_id: str, account_id: str) -> Any:
        from types import SimpleNamespace

        return SimpleNamespace(id=app_id, account_id=account_id, spec={})

    async def get_section(self, section_id: str, app_id: str) -> Any:
        from types import SimpleNamespace

        if section_id != "pasec_1":
            return None
        return SimpleNamespace(id=section_id, name="Complaints", spec=self._spec)

    async def list_sections(self, app_id: str) -> list[tuple[Any, str | None]]:
        from types import SimpleNamespace

        return [
            (await self.get_section("pasec_1", app_id), "wf_1"),
            (SimpleNamespace(id="pasec_2", name="Reminder", spec=None), "wf_2"),
        ]

    async def transformer_for(self, section_id: str) -> Any:
        from types import SimpleNamespace

        return SimpleNamespace(transform=self._lens) if self._lens else None


class FakeStore:
    def __init__(self, rows: list[StoreRow] | None = None, *, fail: str | None = None) -> None:
        self.rows = rows or [StoreRow(key="2", fields={"Complaint": "Late delivery", "Handler": "Priya", "Status": "Open"})]
        self._fail, self.writes, self.forgotten = fail, [], 0

    def forget(self, location: StoreLocation) -> None:
        self.forgotten += 1

    def _check(self) -> None:
        if self._fail:
            raise StoreUnavailable(self._fail)

    async def list_rows(self, location: StoreLocation, *, account_id: str, cursor: str | None, limit: int) -> Any:
        self._check()
        return self.rows, None

    async def get_row(self, location: StoreLocation, key: str, *, account_id: str) -> StoreRow | None:
        self._check()
        return next((r for r in self.rows if r.key == key), None)

    async def add_row(self, location: StoreLocation, values: dict[str, Any], *, account_id: str,
                      refresh: bool = True) -> str | None:
        self.writes.append(("add", values))
        self._check()
        return "9"

    async def update_row(self, location: StoreLocation, key: str, values: dict[str, Any], *, account_id: str,
                         refresh: bool = True) -> Any:
        self.writes.append(("update", key, values))
        self._check()
        row = next(r for r in self.rows if r.key == key)
        return StoreRow(key=key, fields={**row.fields, **values})


class FakeRuns:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def trigger_run(self, **kwargs: Any) -> str:
        self.calls.append(kwargs)
        return kwargs["idempotency_key"]

    async def get_live(self, workflow_id: str, account_id: str) -> Any:
        return object() if workflow_id == "wf_2" else None


class FakeInteractions:
    def __init__(self) -> None:
        self.answered: list[tuple[str, dict[str, Any]]] = []

    async def complete(self, interaction_id: str, account_id: str, response: dict[str, Any]) -> None:
        self.answered.append((interaction_id, response))


def _client(
    repo: FakeRepo | None = None, store: FakeStore | None = None,
    runs: FakeRuns | None = None, interactions: FakeInteractions | None = None,
) -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)
    app.state._workflow_app_service = WorkflowAppService(  # type: ignore[arg-type]
        repo or FakeRepo(),
        store=store or FakeStore(),
        run_trigger=runs or FakeRuns(),
        workflow_read=runs or FakeRuns(),
        interactions=interactions or FakeInteractions(),
    )
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: _CALLER
    return TestClient(app, raise_server_exceptions=False)


def _press(client: TestClient, action: str, **body: Any) -> dict[str, Any]:
    payload = {"section_id": "pasec_1", "action": action, "params": {}, "record": None,
               "idempotency_key": f"key-{action}", **body}
    response = client.post("/api/v1/apps/papp_1/actions", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


# ── The allowlist ───────────────────────────────────────────────────────────


def test_the_walk_collects_every_binding_a_real_recipe_declares() -> None:
    facts = SectionFacts(
        section="Leads", entity="Lead",
        columns=[FactColumn(name="owner", label="Owner", kind="person", set_by="person")],
        stages=["New", "Won"], stages_set_by="person", has_store=True,
        parts=[FactPart(name="Reminder", inputs=[])],
    )
    composed = recipes_for("pipeline", facts, buttons=[{"label": "Send reminder", "does": "Reminder"}])
    interface = Interface.model_validate(composed.model_dump(mode="json", by_alias=True, exclude_none=True))

    declared = {binding.action for binding in bindings_of(interface)}
    assert "run_part" in declared and declared <= {
        "run_part", "edit", "move_stage", "add", "answer", "open", "ask", "view", "export"
    }
    assert permitted(interface, "run_part", {"part": "Reminder"}) is not None
    assert permitted(interface, "run_part", {"part": "Something else"}) is None
    assert permitted(None, "edit", {"field": "owner"}) is None


def test_a_declared_edit_on_one_field_is_not_permission_for_another() -> None:
    interface = Interface.model_validate({"layout": LAYOUT})
    assert permitted(interface, "edit", {"field": "handler"}) is not None
    assert permitted(interface, "edit", {"field": "status"}) is None
    assert permitted(interface, "run_part", {"part": "Escalation"}) is None, "detail is walked separately"
    detailed = Interface.model_validate({"layout": LAYOUT, "detail": SPEC["detail"]})
    assert permitted(detailed, "run_part", {"part": "Escalation"}) is not None


# ── The verbs ───────────────────────────────────────────────────────────────


def test_edit_writes_the_person_field_through_the_store() -> None:
    store = FakeStore()
    client = _client(store=store)

    body = _press(client, "edit", params={"field": "handler", "value": "Ravi"}, record="2")
    assert body == {"ok": True, "message": "Handler updated.", "run_id": None, "record": {
        "ref": "2", "subject": "Late delivery", "title": None, "stage": "Open", "stage_label": "Open",
        "state": "ok", "updated_at": None, "fields": {"handler": "Ravi", "status": "Open"}}, "results": []}
    assert store.writes == [("update", "2", {"Handler": "Ravi"})], "app field mapped to its store column"


def test_move_stage_writes_the_stage_column() -> None:
    store = FakeStore()
    body = _press(_client(store=store), "move_stage", params={"stage": "Resolved"}, record="2")
    assert body["ok"] and body["message"] == "Moved to Resolved."
    assert store.writes == [("update", "2", {"Status": "Resolved"})]


def test_add_writes_a_new_row() -> None:
    store = FakeStore()
    body = _press(_client(store=store), "add", params={"values": {"handler": "Priya", "status": "Open"}})
    assert body["ok"] and body["message"] == "Added." and body["record"]["ref"] == "9"
    assert store.writes == [("add", {"Handler": "Priya"})], "status is automation-set and is dropped"


def test_run_part_triggers_the_named_part_and_returns_its_run() -> None:
    runs = FakeRuns()
    body = _press(_client(runs=runs), "run_part", params={"part": "Reminder", "inputs": {"to": "Priya"}})
    assert body["ok"] and body["message"] == "Reminder started." and body["run_id"] == "key-run_part"
    assert runs.calls[0]["workflow_id"] == "wf_2" and runs.calls[0]["input_json"] == {"to": "Priya"}
    assert runs.calls[0]["trial"] is False, "wf_2 is live"


def test_run_part_of_a_part_with_no_live_version_is_a_trial() -> None:
    runs = FakeRuns()
    spec = {**SPEC, "layout": {**LAYOUT, "elements": {**LAYOUT["elements"], "table": {
        "type": "Table", "props": {"source": "rows", "columns": ["subject"], "actions": [
            {"label": "Run", "press": {"action": "run_part", "params": {"part": "Complaints"}}}]}}}}}
    _press(_client(FakeRepo(spec=spec), runs=runs), "run_part", params={"part": "Complaints"})
    assert runs.calls[0]["workflow_id"] == "wf_1" and runs.calls[0]["trial"] is True


def test_answer_forwards_to_the_interaction_service() -> None:
    interactions = FakeInteractions()
    body = _press(_client(interactions=interactions), "answer",
                  params={"interaction": "uia_1", "decision": "approve"}, record="2")
    assert body["ok"] and body["message"] == "Answered."
    assert interactions.answered == [("uia_1", {"decision": "approve"})]


def test_export_says_downloads_are_coming() -> None:
    body = _press(_client(), "export")
    assert body == {"ok": False, "message": "Downloads are coming.", "run_id": None, "record": None,
                    "results": []}


# ── Refusals ────────────────────────────────────────────────────────────────


def test_an_action_the_spec_does_not_declare_is_refused() -> None:
    client = _client()
    for action, params in (("edit", {"field": "status", "value": "Closed"}),
                           ("run_part", {"part": "Wire me money"}),
                           ("frobnicate", {})):
        body = _press(client, action, params=params, record="2", idempotency_key=f"k-{action}")
        assert body["ok"] is False and body["message"] == "That isn't something this app can do."


def test_browser_only_verbs_never_reach_the_server() -> None:
    client = _client()
    for action in ("open", "ask", "view"):
        body = _press(client, action, params={"prompt": "x"}, idempotency_key=f"b-{action}")
        assert body == {"ok": False, "message": "That one happens in the browser.", "run_id": None,
                        "record": None, "results": []}


def test_a_section_with_no_store_refuses_every_write() -> None:
    lens = {k: v for k, v in LENS.items() if k != "store"}
    client = _client(FakeRepo(lens=lens))
    body = _press(client, "edit", params={"field": "handler", "value": "Ravi"}, record="2")
    assert body["ok"] is False
    assert body["message"] == "This part keeps no records that can be changed here."


def test_editing_a_row_nobody_named_is_refused_before_the_store() -> None:
    store = FakeStore()
    body = _press(_client(store=store), "edit", params={"field": "handler", "value": "Ravi"})
    assert body["ok"] is False and body["message"] == "Pick a row first." and store.writes == []


def test_a_store_that_does_not_answer_is_a_plain_sentence_not_a_500() -> None:
    store = FakeStore(fail="Google Sheets didn't answer")
    body = _press(_client(store=store), "edit", params={"field": "handler", "value": "Ravi"}, record="2")
    assert body == {"ok": False, "message": "Google Sheets didn't answer. Nothing was changed.",
                    "run_id": None, "record": None, "results": []}


def test_an_unknown_app_or_section_stays_a_404() -> None:
    client = _client()
    assert client.post("/api/v1/apps/papp_1/actions", json={
        "section_id": "pasec_9", "action": "export", "params": {}, "idempotency_key": "k"}).status_code == 404


# ── Idempotency ─────────────────────────────────────────────────────────────


def test_a_double_press_runs_once_and_answers_the_same_receipt() -> None:
    runs, store = FakeRuns(), FakeStore()
    client = _client(store=store, runs=runs)

    first = _press(client, "run_part", params={"part": "Reminder"}, idempotency_key="same")
    again = _press(client, "run_part", params={"part": "Reminder"}, idempotency_key="same")
    assert first == again and len(runs.calls) == 1

    _press(client, "edit", params={"field": "handler", "value": "Ravi"}, record="2", idempotency_key="one")
    _press(client, "edit", params={"field": "handler", "value": "Ravi"}, record="2", idempotency_key="one")
    assert len(store.writes) == 1


# ── Many rows, one press (§4.4 `$selection`) ────────────────────────────────

MANY = [StoreRow(key=str(i), fields={"Complaint": f"Case {i}", "Handler": "Priya", "Status": "Open"})
        for i in range(1, 6)]


class HalfBrokenStore(FakeStore):
    """The provider refuses some rows and not others — the everyday truth."""

    def __init__(self, refuse: set[str]) -> None:
        super().__init__(rows=list(MANY))
        self._refuse = refuse

    async def update_row(self, location: StoreLocation, key: str, values: dict[str, Any], *,
                         account_id: str, refresh: bool = True) -> Any:
        if key in self._refuse:
            raise StoreUnavailable("Google Sheets didn't answer")
        return await super().update_row(location, key, values, account_id=account_id, refresh=refresh)


def test_a_press_on_many_rows_says_plainly_how_many_went_through() -> None:
    store = HalfBrokenStore({"4", "5"})
    body = _press(_client(store=store), "move_stage", params={"stage": "Resolved"},
                  records=["1", "2", "3", "4", "5"])

    assert body["ok"] is True, "three rows really moved"
    assert body["message"] == "3 of 5 moved. 2 didn't: Google Sheets didn't answer."
    assert [(r["record"], r["ok"]) for r in body["results"]] == [
        ("1", True), ("2", True), ("3", True), ("4", False), ("5", False)
    ]
    assert body["results"][3]["message"] == "Google Sheets didn't answer. Nothing was changed."


def test_when_no_row_goes_through_the_press_is_not_ok() -> None:
    body = _press(_client(store=HalfBrokenStore({"1", "2"})), "move_stage",
                  params={"stage": "Resolved"}, records=["1", "2"])
    assert body["ok"] is False
    assert body["message"] == "None of the 2 were moved: Google Sheets didn't answer."


def test_every_row_of_a_press_goes_through_and_the_rows_are_refreshed_once() -> None:
    store = HalfBrokenStore(set())
    body = _press(_client(store=store), "move_stage", params={"stage": "Resolved"},
                  records=["1", "2", "3"])
    assert body["message"] == "3 moved."
    assert store.writes == [("update", k, {"Status": "Resolved"}) for k in ("1", "2", "3")]
    assert store.forgotten == 1, "the rows are re-read once, not once per row"


def test_the_allowlist_is_checked_once_for_the_press_not_once_per_row(monkeypatch: Any) -> None:
    from repkate_backend.modules.workflow_app_service import service as service_module

    checks: list[str] = []
    real = service_module.permitted

    def counted(interface: Any, action: str, params: dict[str, Any], **kwargs: Any) -> Any:
        checks.append(action)
        return real(interface, action, params, **kwargs)

    monkeypatch.setattr(service_module, "permitted", counted)
    _press(_client(store=HalfBrokenStore(set())), "move_stage", params={"stage": "Resolved"},
           records=["1", "2", "3"])
    assert checks == ["move_stage"]


def test_a_press_on_nothing_says_so_plainly() -> None:
    store = HalfBrokenStore(set())
    body = _press(_client(store=store), "move_stage", params={"stage": "Resolved"}, records=[])
    assert body == {"ok": False, "message": "Nothing was picked, so nothing happened.",
                    "run_id": None, "record": None, "results": []}
    assert store.writes == []


def test_pressing_twice_on_the_same_rows_acts_once() -> None:
    store = HalfBrokenStore(set())
    client = _client(store=store)
    first = _press(client, "move_stage", params={"stage": "Resolved"}, records=["1", "2"],
                   idempotency_key="bulk")
    again = _press(client, "move_stage", params={"stage": "Resolved"}, records=["1", "2"],
                   idempotency_key="bulk")
    assert first == again and len(store.writes) == 2


def test_a_bulk_run_part_starts_one_run_per_row_with_that_row_s_values() -> None:
    runs = FakeRuns()
    store = HalfBrokenStore(set())
    body = _press(_client(store=store, runs=runs), "run_part",
                  params={"part": "Reminder", "inputs": {}}, records=["1", "2"],
                  idempotency_key="press")

    assert body["message"] == "2 started."
    assert [r["run_id"] for r in body["results"]] == ["press:1", "press:2"]
    assert [c["input_json"] for c in runs.calls] == [{"to": "Priya"}, {"to": "Priya"}]
    assert len({c["idempotency_key"] for c in runs.calls}) == 2, "one run each, not one run twice"
