"""The one registry of session subjects — WHAT a conversation authors.

Keyed by the session's `scope`, a required column on every session row — so
nothing has to be stamped, migrated or hooked on read for this to be
trustworthy. The third registry, alongside `workflow_service/kinds/` (what a
document IS) and the chat agent registry (who writes): the subject says what
the conversation is ABOUT, and bundles everything that differs because of it.

**Resolve the subject ONCE, at the boundary, then pass it inward.** One
`resolve()` per turn, at claim time — `AgentContext` derives and carries it —
plus one at each service seam that has no context yet (create, `_turn_kind`).
No `scope == "app"` comparisons downstream, no second lookup in a deeper
layer: a layer that needs per-scope behavior reads the subject it was handed.
That is what killed the six scattered scope branches this replaces.

A leaf, deliberately: it imports chat-engine helpers (`events`), the
kind registry, and workflow_app_service's schemas — nothing else from the
app, and never back into `services/` or `chat_runtime`. Anything may import
it; it imports nothing back.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from . import app as app_subject
from . import workflow as workflow_subject

if TYPE_CHECKING:
    from ..agents.events import Say
    from ..runtime.context import AgentContext


@dataclass(frozen=True)
class SessionSubject:
    """One kind of conversation subject, and everything that differs about it.

    Frozen and stateless: a subject never holds a session, a port or a
    repository — those ride the `AgentContext` it is handed.
    """

    #: The session row's `scope`, and the registry key.
    scope: str
    #: Does this conversation ask ONE question per turn? An app session's cards
    #: are single-question and its author is held to one; a workflow session's
    #: card can carry several capability choices at once.
    one_question_per_turn: bool
    #: May the session carry / BELONG TO an app? `create_session` keeps or
    #: drops the request's `app_id` on this: the app rail (the session IS the
    #: app's chat) and the workflow rail (the cross-rail bridge) carry one.
    carries_app_id: bool
    #: Consult the kind classifier on the first unbound authoring turn? An app
    #: session has one author regardless of kind, so the question the
    #: classifier answers never arises for it.
    classify_kind: bool
    #: A save with no app yet CREATES one around the piece (an app session's
    #: first piece). A workflow session only bridges into an app it belongs to.
    creates_app_on_save: bool
    #: A saved draft offers to publish itself. Off for an app: the APP is the
    #: unit that goes live (one Publish in the builder's bar), and a card per
    #: part offering to publish it alone contradicted that three times over.
    offers_publish_on_save: bool
    #: The stated-not-asked session facts for the intent classifier's prompt.
    session_facts: Callable[[AgentContext], str]
    #: Which agent owns the authoring turn, and the tool a paused plan resumes
    #: into — given the turn's already-resolved kind.
    authoring_route: Callable[[str], tuple[str, str]]
    #: Which agent answers a classified intent — `(intent_type, kind)` → agent
    #: name, or None when no agent does (execution is a card; a workflow
    #: session's chit-chat is answered by the classifier's own reply). The
    #: app subject sends EVERY non-execution turn to its author: one voice,
    #: one memory, so "but why?" is answered by whoever asked the question.
    agent_for: Callable[[str, str], str | None]
    #: The reply after a template's plan applied: the app subject attaches the
    #: new piece INTO the app here; the workflow subject saved a draft, says so.
    template_saved_reply: Callable[[AgentContext, str], Awaitable[str]]
    #: Post-save hook at the runtime's `saved_workflow` seam. The workflow
    #: subject runs the cross-rail bridge (attach to the owning app, if any);
    #: the app subject attaches through its own paths and does nothing here.
    on_saved: Callable[[AgentContext], Awaitable[Say | None]]
    #: What `complete_chat_turn` binds off a save: (workflow_id, workflow_name)
    #: to write. The workflow subject binds the session to its workflow; the
    #: app subject binds nothing and moves the focus to the piece instead.
    bind_on_complete: Callable[
        [AgentContext, dict[str, Any]], tuple[str | None, str | None]
    ]


WORKFLOW = SessionSubject(
    scope="workflow",
    carries_app_id=True,
    one_question_per_turn=False,
    classify_kind=True,
    creates_app_on_save=False,
    offers_publish_on_save=True,
    session_facts=workflow_subject.session_facts,
    authoring_route=workflow_subject.authoring_route,
    agent_for=workflow_subject.agent_for,
    template_saved_reply=workflow_subject.template_saved_reply,
    on_saved=workflow_subject.on_saved,
    bind_on_complete=workflow_subject.bind_on_complete,
)

APP = SessionSubject(
    scope="app",
    carries_app_id=True,
    one_question_per_turn=True,
    classify_kind=False,
    creates_app_on_save=True,
    offers_publish_on_save=False,
    session_facts=app_subject.session_facts,
    authoring_route=app_subject.authoring_route,
    agent_for=app_subject.agent_for,
    template_saved_reply=app_subject.template_saved_reply,
    on_saved=app_subject.on_saved,
    bind_on_complete=app_subject.bind_on_complete,
)

#: `control_plane` and `assistant` ride the workflow rail exactly as they
#: always implicitly did — registered as explicit variants, never special-cased
#: at a call site. The one deliberate difference: neither can BELONG to an app,
#: so a create request's `app_id` is dropped, exactly as before the bridge.
CONTROL_PLANE = replace(WORKFLOW, scope="control_plane", carries_app_id=False)
ASSISTANT = replace(WORKFLOW, scope="assistant", carries_app_id=False)

SUBJECTS: dict[str, SessionSubject] = {
    subject.scope: subject for subject in (WORKFLOW, APP, CONTROL_PLANE, ASSISTANT)
}


def resolve(scope: str) -> SessionSubject:
    """The subject a session's `scope` declares. THE boundary lookup.

    An empty or unrecognised scope reads as the workflow subject — the rail
    every session was on before scopes existed, and the behavior every
    non-app scope always got.
    """
    return SUBJECTS.get(str(scope or ""), WORKFLOW)


__all__ = [
    "APP",
    "ASSISTANT",
    "CONTROL_PLANE",
    "SUBJECTS",
    "WORKFLOW",
    "SessionSubject",
    "resolve",
]
