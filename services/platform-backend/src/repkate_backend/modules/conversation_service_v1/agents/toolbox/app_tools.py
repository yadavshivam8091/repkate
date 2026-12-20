"""Putting a saved workflow into an app — one way, whoever saved it.

Fills the planned section the part was built for; otherwise adds a section; with
no app yet, creates the draft app around it. Used by the app author for its own
parts, and by the workflow chat's bridge when a workflow chat belongs to an app.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_app_service.schemas import AppCreate, SectionCreate

log = get_logger(__name__)


@dataclass(slots=True)
class Attached:
    app_id: str
    #: True when this attach created the app.
    created: bool


async def attach_workflow(
    apps: Any,
    auth: Any,
    *,
    app_id: str,
    name: str,
    workflow_id: str,
    planned_section: str = "",
    trace_id: str = "",
) -> Attached | None:
    """None when it could not be attached; the workflow stays saved either way."""
    try:
        if apps is None or auth is None:
            raise RuntimeError("app service not wired")
        section = SectionCreate(name=name, workflow_id=workflow_id)
        bound = None
        if app_id and hasattr(apps, "bind_planned_section"):
            # The part the person accepted on the plan: fill that row rather
            # than adding a second section beside it. Looked up by the PART's
            # name, not the saved workflow's — live, the author named the
            # workflow "Complaint list for Customer Complaints" and the planned
            # "Complaint list" was left behind with a twin added beside it.
            bound = await apps.bind_planned_section(
                app_id,
                section_name=planned_section or name,
                workflow_id=workflow_id,
                account_id=auth.account_id,
                caller=auth,
            )
        if bound:
            return Attached(app_id=app_id, created=False)
        if app_id:
            await apps.add_section(
                app_id,
                section,
                account_id=auth.account_id,
                caller=auth,
                role=getattr(auth, "role_key", "member"),
                can_manage=True,
            )
            return Attached(app_id=app_id, created=False)
        made = await apps.create_app(
            AppCreate(name=name, draft=True, sections=[section]),
            account_id=auth.account_id,
            caller=auth,
        )
        return Attached(app_id=str(made.id), created=True)
    except Exception:
        log.exception(
            "app_piece_attach_failed", conversation_id=trace_id, app_id=app_id,
            workflow_id=workflow_id,
        )
        return None


def attach_failed(name: str) -> str:
    """Said when a part is saved but could not go into the app."""
    return (
        f"'{name}' is built and saved, but I couldn't add it into your app "
        "just yet. Nothing is lost — ask me to add it again."
    )


def attached(name: str) -> str:
    return f"'{name}' is set up and added to your app."
