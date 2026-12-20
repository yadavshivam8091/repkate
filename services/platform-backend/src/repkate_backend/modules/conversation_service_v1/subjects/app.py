"""The app subject — ONE session authors an app plus the workflows inside it.

The pieces get no sessions of their own; the shared FOCUS (`focus_ref`) says
what the conversation is looking at, and a saved piece moves the focus rather
than binding the session (the session stays the APP's).

Also houses the piece-attach machinery (`attach_piece`): putting a workflow
into an app is app-domain work whichever rail triggers it — this subject's
template path, or the workflow subject's cross-rail bridge.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from repkate_backend.core.logging import get_logger

from ..agents.events import Say
from ..agents.toolbox.app_tools import attach_failed, attach_workflow, attached

if TYPE_CHECKING:
    from ..runtime.context import AgentContext

log = get_logger(__name__)


def session_facts(deps: AgentContext) -> str:
    """Stated, not asked — same idiom as the workflow subject's kind fact: the
    app, its pieces, and the focus are session facts read fresh from the DB
    this turn, never questions for the user."""
    app = deps.app_summary
    named = (
        f"is building the app '{app['name']}'" if app
        else "is an app conversation with no app yet"
    )
    focus = deps.focus_ref or "the app itself"
    return (
        f"This session {named}, holding {len(deps.pieces)} "
        f"piece(s), and is currently focused on {focus}. "
        f"The user's timezone is {deps.user_timezone}; "
        f"never ask which zone they are in."
    )


def authoring_route(kind: str) -> tuple[str, str]:
    """An APP session has one author regardless of kind: the kind registry
    describes workflow documents, and the app is not one. Its only pausable
    plan today is a template's (resumed by code, never through the agent), so
    the tool name is the proposer's for the record.

    The agent name is `AppAuthoringAgent.intent_type()` — kept as a literal
    here because the agent module imports `AgentContext` at runtime, and this
    leaf must never import back through it.
    """
    return "app_authoring", "instantiate_template"


#: The intents that are conversation, not action — all of them the app
#: author's, so the same voice that asked a question answers the follow-up.
_AUTHOR_INTENTS = frozenset({"workflow_authoring", "general_message", "information"})


def agent_for(intent_type: str, kind: str) -> str | None:
    """Every non-execution turn of an app session is the app author's — a
    "but why?" after its own question must never fall to a general agent that
    knows nothing about the app. Execution stays a card, as on every rail."""
    return authoring_route(kind)[0] if intent_type in _AUTHOR_INTENTS else None


async def template_saved_reply(context: AgentContext, name: str) -> str:
    """An app session's piece goes INTO the app, through the app-create
    machinery itself — never a session-side copy of what it holds."""
    return await attach_piece(context, name)


async def bridge_saved_piece(context: AgentContext) -> Say | None:
    """The post-save bridge, shared by BOTH rails: a turn that saved a workflow
    while carrying an app attaches it to that app as a piece.

    Idempotent: a piece already in `context.pieces` attaches nothing — the
    index is read fresh at claim time, and `attach_piece` appends to it on
    success, so a template resume (which attaches inside its own reply) is
    not attached a second time here. None when there is nothing to bridge.

    The attach reply is APPENDED to the turn's result rather than replacing
    it: the authoring agent already narrated the save, and both sentences
    must survive into the persisted message.
    """
    saved = context.agent_outputs.get("saved_workflow") or {}
    workflow_id = str(saved.get("workflow_id") or "")
    # An APP session with no app yet has `attach_piece` CREATE it around this
    # piece. A workflow-rail session that belongs to no app never bridges —
    # its save is just a saved workflow.
    if not workflow_id or not (context.app_id or context.subject.creates_app_on_save):
        return None
    if any(str(piece.get("id")) == workflow_id for piece in context.pieces):
        return None
    prior = str((context.agent_outputs.get("result") or {}).get("text") or "")
    text = await attach_piece(context, str(saved.get("name") or "workflow"))
    context.agent_outputs["result"] = {"text": f"{prior}\n\n{text}".strip()}
    return Say(text)


async def on_saved(context: AgentContext) -> Say | None:
    """An app session's own save (a composed piece approved in the app chat)
    attaches through the same bridge the workflow rail uses — and then speaks
    in the app's voice only. The composing author narrated the save in its own
    words ("I added a draft workflow that: …"), and live that reached the user
    inside an app chat. Here the attach sentence IS the reply."""
    said = await bridge_saved_piece(context)
    if said is not None:
        context.agent_outputs["result"] = {"text": said.text}
    return said


def bind_on_complete(
    context: AgentContext, saved: dict[str, Any],
) -> tuple[str | None, str | None]:
    """An app session never binds to a piece it authored — the session stays
    the APP's. The new piece becomes the focus instead."""
    if saved.get("workflow_id"):
        context.focus_ref = str(saved["workflow_id"])
        context.focus_moved = True
    return None, None


async def attach_piece(context: AgentContext, name: str) -> str:
    """Attach the just-saved piece to the session's app, the one way parts join
    an app (`agents/app_author/attach.py`). No app yet (intake): the draft app
    is made WITH the section, and its id rides `agent_outputs["created_app"]` to
    be bound to the session exactly once.

    Returns what happened as TEXT — the caller decides how it lands. A failure
    is SAID, never smoothed over: the piece stays saved and visible, and asking
    again retries cleanly because nothing conversational was recorded.
    """
    planned = str(context.agent_outputs.get("building_part") or name)
    result = await attach_workflow(
        context.ports.apps if context.ports else None,
        context.auth,
        app_id=context.app_id,
        name=name,
        workflow_id=context.workflow_id,
        planned_section=planned,
        trace_id=context.conversation_id,
    )
    if result is None:
        return attach_failed(name)
    if result.created:
        context.app_id = result.app_id
        context.agent_outputs["created_app"] = context.app_id
        context.agent_outputs["created_app_name"] = name
    # The plan card ticks this part off at turn end (see `mark_plan_parts`).
    context.agent_outputs["built_part"] = planned
    # The index now includes the piece, so `bridge_saved_piece` later in the
    # same turn sees it and attaches nothing — one attach per save.
    context.pieces.append({
        "id": context.workflow_id, "name": name, "description": "", "status": "unpublished",
    })
    log.info(
        "app_piece_attached",
        conversation_id=context.conversation_id,
        app_id=context.app_id,
        workflow_id=context.workflow_id,
    )
    return attached(name)
