"""The cross-rail sync bridge: a workflow conversation that BELONGS to an app
attaches its saved workflow back to that app.

The load-bearing contracts:

  * scope=workflow + app_id is a legal session — the app author arranges, the
    workflow author composes, and the session records whose app the piece is for
  * on save, the bridge attaches the workflow as a section of that app through
    the SAME `_attach_piece` machinery the app-scope path uses — exactly once:
    a re-save of an already-attached workflow attaches nothing
  * a session without an app_id never bridges — every existing workflow flow
    is untouched
  * an attach failure is SAID (same words as the app-scope seam) and the save
    stays — never a rollback, never a silent half-state
  * the app's pieces derivation (claim-time `_load_app_facts`) picks up the new
    section with no extra code, and is what makes the re-save idempotent
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from tests.fakes import RecordingApps

from repkate_backend.modules.conversation_service_v1.agents.events import Say
from repkate_backend.modules.conversation_service_v1.chat_engine.template_setup import (
    attach_saved_to_app,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.turns import runner_for
from repkate_backend.modules.conversation_service_v1.models import SessionScope
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.conversation_service_v1.runtime.state import (
    ClaimedTurn,
    ConversationState,
)
from repkate_backend.modules.conversation_service_v1.schemas import SessionCreate
from repkate_backend.modules.conversation_service_v1.services.conversation_service import (
    ConversationService,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims


def _bridge_context(apps: RecordingApps, **overrides: Any) -> AgentContext:
    """A workflow-scoped turn that just saved, in a session belonging to app_1."""
    values: dict[str, Any] = {
        "auth": AuthClaims(user_id="u1", account_id="a1"),
        "conversation_id": "s1",
        "scope": "workflow",
        "app_id": "app_1",
        "workflow_id": "wf_new",
        "pieces": [],
        "agent_outputs": {
            "saved_workflow": {"workflow_id": "wf_new", "name": "Invoices"},
            "result": {"text": "Saved 'Invoices' as a draft (2 change(s))."},
        },
        "ports": ToolPorts(capability=None, workflow=None, catalog=None, apps=apps),
    }
    values.update(overrides)
    return AgentContext(**values)


# ── The session may belong to an app ──


async def test_workflow_session_stores_app_id_and_other_scopes_still_ignore_it():
    class _Repo:
        async def create_session(self, row):
            return row

    service = ConversationService(_Repo())  # type: ignore[arg-type]
    row = await service.create_session(
        "u1", "a1", SessionCreate(scope=SessionScope.workflow, app_id="app_1"),
    )
    assert row.scope == SessionScope.workflow and row.app_id == "app_1"
    row = await service.create_session(
        "u1", "a1", SessionCreate(scope=SessionScope.workflow),
    )
    assert row.app_id is None, "a plain workflow session is exactly what it was"
    row = await service.create_session(
        "u1", "a1", SessionCreate(scope=SessionScope.control_plane, app_id="app_1"),
    )
    assert row.app_id is None


# ── The bridge: save → attach, exactly once ──


async def test_save_in_an_app_owned_workflow_session_attaches_once():
    apps = RecordingApps()
    context = _bridge_context(apps)

    event = await attach_saved_to_app(context)

    assert isinstance(event, Say)
    assert apps.sections == [("app_1", "wf_new", "Invoices")], (
        "attached through add_section — the same machinery as the app scope"
    )
    assert apps.created_apps == [], "the app already exists; never re-created"
    text = context.agent_outputs["result"]["text"]
    assert "Saved 'Invoices' as a draft" in text, "the agent's narration survives"
    assert "added to your app" in text


async def test_resave_of_an_already_attached_workflow_does_not_attach_twice():
    apps = RecordingApps()
    context = _bridge_context(
        apps,
        pieces=[{"id": "wf_new", "name": "Invoices", "description": "", "status": "pending"}],
    )

    assert await attach_saved_to_app(context) is None
    assert apps.sections == [], "already a section of this app — nothing to do"


async def test_session_without_an_app_never_bridges():
    apps = RecordingApps()
    context = _bridge_context(apps, app_id="")
    before = dict(context.agent_outputs["result"])

    assert await attach_saved_to_app(context) is None
    assert apps.sections == [] and apps.created_apps == []
    assert context.agent_outputs["result"] == before, "the turn is byte-identical"


async def test_app_scope_attaches_once_even_when_the_template_resume_already_did():
    # The app rail's template resume attaches inside its own reply; the same
    # seam firing afterwards must not attach the piece a second time. The
    # attach records the piece in the index, which is what makes it idempotent.
    apps = RecordingApps()
    context = _bridge_context(apps, scope="app")
    assert isinstance(await attach_saved_to_app(context), Say)
    assert len(apps.sections) == 1
    assert await attach_saved_to_app(context) is None
    assert len(apps.sections) == 1


async def test_attach_failure_is_said_plainly_and_the_save_stays():
    apps = RecordingApps(fail=True)
    context = _bridge_context(apps)

    event = await attach_saved_to_app(context)

    assert isinstance(event, Say), "the failure is SAID, never swallowed"
    assert context.agent_outputs["saved_workflow"]["workflow_id"] == "wf_new", (
        "the save is never rolled back"
    )
    text = context.agent_outputs["result"]["text"]
    assert "couldn't add it into your app" in text, "same words as the app-scope seam"
    assert "ask me to add it again" in text
    assert "Saved 'Invoices' as a draft" in text


# ── The runtime seam: the resume path yields the bridge event ──


class _Author:
    """A document author whose resumed call the fake leg below answers."""

    agent = SimpleNamespace(name="stub")
    apply_tool = "apply_workflow_operations"


class _Orchestrator:
    kind_classifier = None

    def __init__(self) -> None:
        self.agents = {
            "workflow_authoring": _Author(), "app_authoring": SimpleNamespace(agent=None),
        }


def _leg_that(**outputs: Any):
    """A resumed author leg that leaves `outputs` on the author's own deps."""

    async def leg(target, deps, state, *, carries_history=False, resume=None):
        deps.agent_outputs.update(outputs)
        if False:
            yield None

    return leg


async def test_resume_turn_bridges_after_the_save(monkeypatch):
    import repkate_backend.modules.conversation_service_v1.agents.leg as legs

    apps = RecordingApps()
    context = _bridge_context(apps, agent_outputs={})
    monkeypatch.setattr(legs, "stream_agent_leg", _leg_that(
        saved_workflow={"workflow_id": "wf_new", "name": "Invoices"},
        result={"text": "Saved 'Invoices' as a draft (2 change(s))."},
    ))

    events = [
        event
        async for event in runner_for(context.subject).resume(
            context, ConversationState(), _Orchestrator(),
            {"tool_call_id": "call_1"}, {"tool_call_id": "call_1", "approved": True},
        )
    ]

    assert apps.sections == [("app_1", "wf_new", "Invoices")]
    assert any(
        isinstance(event, Say) and "added to your app" in event.text for event in events
    ), "the attach is narrated on the wire, not just recorded"


# ── The derivation closes the loop ──


class _AppRepoWithSections:
    """One shared section store: what the bridge attaches, the derivation sees."""

    def __init__(self) -> None:
        self.rows: list[tuple[str, str]] = []

    async def get_app(self, app_id, account_id):
        return SimpleNamespace(
            id=app_id, name="Order Desk", description="", status="active", spec={},
        )

    async def list_sections(self, app_id):
        return [
            (SimpleNamespace(name=name, spec={}, design_status="pending"), workflow_id)
            for name, workflow_id in self.rows
        ]


async def test_pieces_derivation_picks_up_the_attached_section():
    repo = _AppRepoWithSections()

    class _Apps:
        async def add_section(self, app_id, body, **kwargs):
            repo.rows.append((body.name, body.workflow_id))

    service = ConversationService(object(), app_repository=lambda: repo)  # type: ignore[arg-type]
    claim = ClaimedTurn(action="granted", scope="workflow", app_id="app_1")

    owner = AuthClaims(user_id="u1", account_id="a1")
    summary, before = await service._load_app_facts(claim, owner)
    assert summary["name"] == "Order Desk" and before == [], (
        "app facts now load for a workflow-scoped session that belongs to an app"
    )

    context = _bridge_context(RecordingApps(), pieces=before)
    context.ports.apps = _Apps()
    await attach_saved_to_app(context)

    _, after = await service._load_app_facts(claim, owner)
    assert [piece["id"] for piece in after] == ["wf_new"], (
        "the ○→✓ flip needs no code — the view derives fresh from sections"
    )

    # And the derived pieces are exactly what makes the next save idempotent.
    recheck = _bridge_context(RecordingApps(), pieces=after)
    assert await attach_saved_to_app(recheck) is None


async def test_facts_stay_empty_without_an_app_id():
    service = ConversationService(object(), app_repository=lambda: _AppRepoWithSections())  # type: ignore[arg-type]
    claim = ClaimedTurn(action="granted", scope="workflow")
    nobody = AuthClaims(user_id="u1", account_id="a1")
    assert await service._load_app_facts(claim, nobody) == ({}, [])


async def test_a_re_proposed_composed_card_keeps_its_compose_marker(monkeypatch):
    """The composed author's save was refused and it proposed again: the new
    card must still resume on THAT author. Live, the marker was lost and the
    next approve fell to the app author, which has no apply tool."""
    import repkate_backend.modules.conversation_service_v1.agents.leg as legs

    context = _bridge_context(RecordingApps(), scope="app", agent_outputs={})
    monkeypatch.setattr(legs, "stream_agent_leg", _leg_that(pending_approval=[
        {"tool_call_id": "call_2", "tool_name": "apply_workflow_operations",
         "args": {"operations": []}},
    ]))

    state = ConversationState()
    compose = {"agent": "workflow_authoring", "tool": "apply_workflow_operations"}
    async for _ in runner_for(context.subject).resume(
        context, state, _Orchestrator(),
        {"tool_call_id": "call_1", "compose": compose},
        {"tool_call_id": "call_1", "approved": True},
    ):
        pass

    assert state.accumulated_intent["pending_plan"]["compose"] == compose
    assert state.accumulated_intent["pending_plan"]["tool_call_id"] == "call_2"
