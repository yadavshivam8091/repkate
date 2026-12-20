"""A comments thread on a record, through the real HTTP layer.

Comments are OURS: they live in `product_app_comment`, keyed by the section and
the opaque record key, never in the customer's sheet. The key need not name a
row that exists — the store may be unreachable and the thread still reads.
"""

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
from repkate_backend.modules.workflow_app_service.spec.grammar.blocks import Detail
from repkate_backend.modules.workflow_app_service.spec.grammar.facts import SectionFacts
from repkate_backend.modules.workflow_app_service.spec.grammar.recipes import recipes_for

ASHA = AuthClaims(user_id="usr_asha", account_id="acct_1")
RAVI = AuthClaims(user_id="usr_ravi", account_id="acct_1")


class FakeRepo:
    """Only what the comment paths touch."""

    def __init__(self) -> None:
        self.comments: list[Any] = []
        self._at = datetime(2026, 9, 12, 9, tzinfo=UTC)

    async def get_app(self, app_id: str, account_id: str) -> Any:
        owned = app_id == "papp_1" and account_id == "acct_1"
        return SimpleNamespace(id=app_id, account_id=account_id, spec={}) if owned else None

    async def get_section(self, section_id: str, app_id: str) -> Any:
        return SimpleNamespace(id=section_id, name="Leads") if section_id == "pasec_1" else None

    async def list_comments(self, section_id: str, record_key: str) -> list[Any]:
        rows = [c for c in self.comments if c.section_id == section_id and c.record_key == record_key]
        return sorted(rows, key=lambda c: (c.created_at, c.id))

    async def add_comment(self, *, section_id: str, record_key: str, body: str, user_id: str) -> Any:
        self._at += timedelta(minutes=1)
        row = SimpleNamespace(
            id=f"pacmt_{len(self.comments) + 1}", section_id=section_id, record_key=record_key,
            body=body, created_by=user_id, created_at=self._at,
        )
        self.comments.append(row)
        return row

    async def get_comment(self, comment_id: str) -> Any:
        return next((c for c in self.comments if c.id == comment_id), None)

    async def delete_comment(self, comment_id: str, *, user_id: str) -> bool:
        before = len(self.comments)
        self.comments = [c for c in self.comments if not (c.id == comment_id and c.created_by == user_id)]
        return len(self.comments) < before


def _client(repo: FakeRepo, caller: AuthClaims = ASHA) -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)
    app.state._workflow_app_service = WorkflowAppService(repo)  # type: ignore[arg-type]
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: caller
    return TestClient(app, raise_server_exceptions=False)


def test_a_team_talks_on_a_record_add_list_and_delete_your_own() -> None:
    repo = FakeRepo()
    asha, ravi = _client(repo, ASHA), _client(repo, RAVI)
    url = "/api/v1/apps/papp_1/records/2/comments"

    created = asha.post(url, params={"section": "pasec_1"}, json={"body": "  Called, wants a demo  "})
    assert created.status_code == 201
    body = created.json()
    assert body["body"] == "Called, wants a demo", "trimmed"
    assert body["by"] == "usr_asha" and body["mine"] is True

    ravi.post(url, params={"section": "pasec_1"}, json={"body": "Demo booked Friday"})
    thread = asha.get(url, params={"section": "pasec_1"}).json()["comments"]
    assert [c["body"] for c in thread] == ["Called, wants a demo", "Demo booked Friday"], "oldest first"
    assert [c["mine"] for c in thread] == [True, False], "mine is decided server-side"

    gone = asha.delete(f"/api/v1/apps/papp_1/comments/{body['id']}")
    assert gone.status_code == 204
    assert [c["body"] for c in asha.get(url, params={"section": "pasec_1"}).json()["comments"]] == [
        "Demo booked Friday"
    ]


def test_another_member_cannot_delete_your_note() -> None:
    repo = FakeRepo()
    mine = _client(repo, ASHA).post(
        "/api/v1/apps/papp_1/records/2/comments", params={"section": "pasec_1"}, json={"body": "Mine"}
    ).json()

    refused = _client(repo, RAVI).delete(f"/api/v1/apps/papp_1/comments/{mine['id']}")
    assert refused.status_code == 403
    assert repo.comments, "still there"


def test_a_record_in_a_section_you_cannot_reach_is_refused() -> None:
    repo = FakeRepo()
    asha = _client(repo, ASHA)
    other_account = _client(repo, AuthClaims(user_id="usr_x", account_id="acct_2"))

    assert asha.get("/api/v1/apps/papp_1/records/2/comments", params={"section": "pasec_9"}).status_code == 404
    assert asha.post(
        "/api/v1/apps/papp_1/records/2/comments", params={"section": "pasec_9"}, json={"body": "hi"}
    ).status_code == 404
    assert other_account.post(
        "/api/v1/apps/papp_1/records/2/comments", params={"section": "pasec_1"}, json={"body": "hi"}
    ).status_code == 404, "another account never sees the app"
    assert repo.comments == []


def test_a_note_with_no_words_is_refused() -> None:
    asha = _client(FakeRepo(), ASHA)
    for body in ("   ", ""):
        assert asha.post(
            "/api/v1/apps/papp_1/records/2/comments", params={"section": "pasec_1"}, json={"body": body}
        ).status_code == 422


FACTS = {
    "section": "Leads",
    "entity": "Lead",
    "columns": [
        {"name": "subject", "label": "Lead", "kind": "subject"},
        {"name": "owner", "label": "Owner", "kind": "person", "set_by": "person"},
    ],
    "stages": ["New", "Won"],
    "stages_set_by": "person",
    "has_store": True,
}


def test_the_grammar_flag_reaches_detail_and_only_where_people_work_together() -> None:
    assert Detail().comments is False, "off unless a recipe asks for it"

    facts = SectionFacts.model_validate(FACTS)
    for recipe in ("pipeline", "desk"):
        assert recipes_for(recipe, facts).detail is not None
        assert recipes_for(recipe, facts).detail.comments is True  # type: ignore[union-attr]
    for recipe in ("ledger", "log", "schedule"):
        assert recipes_for(recipe, facts).detail.comments is False  # type: ignore[union-attr]
