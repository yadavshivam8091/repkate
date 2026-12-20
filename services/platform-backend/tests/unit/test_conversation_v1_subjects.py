"""The subject registry: WHAT a conversation authors, resolved once per turn.

The load-bearing contracts:

  * `resolve()` maps each scope to its subject, and everything unknown to the
    workflow subject — the rail every pre-scope session was on
  * `control_plane` / `assistant` are explicit workflow-variants, not special
    cases: same turn behavior, but they can never BELONG to an app
  * the workflow subject's `on_saved` is the cross-rail bridge — it attaches
    exactly when the session carries an app_id and the save isn't a piece yet
  * the app subject never consults the kind classifier, and its `on_saved`
    does nothing (its attach rides the template resume)
"""

from __future__ import annotations

from typing import Any

from tests.fakes import RecordingApps

from repkate_backend.modules.conversation_service_v1.agents.events import Say
from repkate_backend.modules.conversation_service_v1.runtime.context import (
    AgentContext,
    ToolPorts,
)
from repkate_backend.modules.conversation_service_v1.subjects import (
    APP,
    ASSISTANT,
    CONTROL_PLANE,
    WORKFLOW,
    resolve,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims


def test_resolve_returns_the_right_subject_per_scope():
    assert resolve("workflow") is WORKFLOW
    assert resolve("app") is APP
    assert resolve("control_plane") is CONTROL_PLANE
    assert resolve("assistant") is ASSISTANT
    assert resolve("") is WORKFLOW, "pre-scope sessions rode the workflow rail"
    assert resolve("nonsense") is WORKFLOW


def test_control_plane_and_assistant_are_workflow_variants_without_app_binding():
    for subject in (CONTROL_PLANE, ASSISTANT):
        assert subject.carries_app_id is False, "neither can BELONG to an app"
        assert subject.classify_kind is WORKFLOW.classify_kind
        assert subject.on_saved is WORKFLOW.on_saved
        assert subject.authoring_route is WORKFLOW.authoring_route


def test_app_subject_never_classifies_kind():
    assert APP.classify_kind is False
    assert WORKFLOW.classify_kind is True


def _saved_context(apps: RecordingApps, **overrides: Any) -> AgentContext:
    values: dict[str, Any] = {
        "auth": AuthClaims(user_id="u1", account_id="a1"),
        "scope": "workflow",
        "app_id": "app_1",
        "workflow_id": "wf_new",
        "agent_outputs": {"saved_workflow": {"workflow_id": "wf_new", "name": "Invoices"}},
        "ports": ToolPorts(capability=None, workflow=None, apps=apps),
    }
    values.update(overrides)
    return AgentContext(**values)


async def test_workflow_on_saved_bridges_when_the_session_belongs_to_an_app():
    apps = RecordingApps()
    event = await WORKFLOW.on_saved(_saved_context(apps))
    assert isinstance(event, Say)
    assert apps.sections == [("app_1", "wf_new", "Invoices")]


async def test_workflow_on_saved_does_nothing_without_an_app_id():
    apps = RecordingApps()
    assert await WORKFLOW.on_saved(_saved_context(apps, app_id="")) is None
    assert apps.sections == []


async def test_app_on_saved_attaches_a_composed_piece_once():
    # A piece composed and approved inside the app chat is saved by the kind's
    # author; the app subject's post-save hook is what attaches it.
    apps = RecordingApps()
    context = _saved_context(apps, scope="app")
    assert isinstance(await APP.on_saved(context), Say)
    assert apps.sections == [("app_1", "wf_new", "Invoices")]
    # The attach recorded the piece in the index, so the same seam firing
    # again (or after a template resume that attached inside its own reply)
    # attaches nothing — one attach per save, on either rail.
    assert [p["id"] for p in context.pieces] == ["wf_new"]
    assert await APP.on_saved(context) is None
    assert len(apps.sections) == 1


def test_context_carries_its_subject_resolved_from_scope():
    assert AgentContext(scope="app").subject is APP
    assert AgentContext().subject is WORKFLOW


# ── intent → agent: the routing hook ──


def test_workflow_subject_routes_exactly_as_before():
    assert WORKFLOW.agent_for("workflow_authoring", "workflow") == "workflow_authoring"
    assert WORKFLOW.agent_for("workflow_authoring", "agent_workflow") == (
        "agent_workflow_authoring"
    )
    assert WORKFLOW.agent_for("information", "workflow") == "information"
    assert WORKFLOW.agent_for("general_message", "workflow") is None, (
        "chit-chat carries its own reply; no agent"
    )
    assert WORKFLOW.agent_for("execution", "workflow") is None, "execution is a card"


def test_app_subject_sends_every_non_execution_turn_to_the_app_author():
    for intent in ("workflow_authoring", "general_message", "information"):
        assert APP.agent_for(intent, "workflow") == "app_authoring", intent
    assert APP.agent_for("execution", "workflow") is None, "run/publish keep their path"
