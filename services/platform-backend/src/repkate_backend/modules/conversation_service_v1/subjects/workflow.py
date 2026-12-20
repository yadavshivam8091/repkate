"""The workflow subject — the session authors ONE workflow document.

Also the shape `control_plane` and `assistant` sessions borrow: they were
always routed down this rail, so the registry maps them to variants of this
subject rather than special-casing them at any call site.

A workflow session may BELONG to an app (`session.app_id`, set at create):
`on_saved` is the cross-rail bridge that attaches the workflow it just saved
back to that app, through the same machinery the app subject uses.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from repkate_backend.modules.workflow_service.kinds import resolve_row_kind

from .app import bridge_saved_piece

if TYPE_CHECKING:
    from ..runtime.context import AgentContext


def session_facts(deps: AgentContext) -> str:
    """Stated, not asked: `kind` is already resolved for this turn (workflow
    row first, session's own choice only before one exists), so the classifier
    reads it rather than re-deciding it mid-turn. When nothing has decided yet
    it reads "workflow" — an ordinary workflow is inspectable step by step and
    an agent is not, so the wrong guess toward "workflow" is the one the user
    can see and correct."""
    bound = (
        "HAS a workflow bound to it" if deps.workflow_json
        else "has NO workflow yet"
    )
    return (
        f"This session {bound} and is authoring a {deps.kind}. "
        f"The user's timezone is {deps.user_timezone}; "
        f"never ask which zone they are in."
    )


def authoring_route(kind: str) -> tuple[str, str]:
    """Defer to the kind registry: which agent owns the authoring turn, and
    the tool a paused plan resumes into, are facts about the document kind."""
    entry = resolve_row_kind(kind)
    return entry.authoring_agent, entry.authoring_tool


def agent_for(intent_type: str, kind: str) -> str | None:
    """Exactly the routing every session always had: authoring goes to the
    kind's author, `information` to the information agent, and nothing else
    has an agent — `execution` is a card, `general_message` carries its own
    reply from the classifier."""
    if intent_type == "workflow_authoring":
        return authoring_route(kind)[0]
    if intent_type == "information":
        return intent_type
    return None


async def template_saved_reply(context: AgentContext, name: str) -> str:
    return f"'{name}' is set up and saved as a draft."


#: The cross-rail bridge: a workflow-scoped session that BELONGS to an app
#: (`session.app_id`, set at create) attaches the workflow it just saved back
#: to that app. Sessions without an app_id never bridge, so every existing
#: workflow flow is untouched. One bridge, both rails — see `subjects/app.py`.
on_saved = bridge_saved_piece


def bind_on_complete(
    context: AgentContext, saved: dict[str, Any],
) -> tuple[str | None, str | None]:
    """Bind the workflow this turn authored: the session's `workflow_id` is
    the only thing later turns resolve their workflow from."""
    return saved.get("workflow_id"), saved.get("name")
