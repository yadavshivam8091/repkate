"""What both document authors do the same way around a save — one wording, so
the two can never drift."""

from __future__ import annotations

import re
from typing import Any

from pydantic_ai import Agent as PydanticAgent
from pydantic_ai import ModelRetry, RunContext

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    WorkflowOperationsResponse,
)

from .deps import AuthorDeps

log = get_logger(__name__)


#: A list, a heading or a bolded "field: value" line — the shapes a settings
#: read-back takes. Any of them after a save means the model is restating the
#: document instead of saying what it does.
_LISTY = re.compile(r"(^|\n)\s*(?:[-*•]|\d+[.)]|#{1,4}\s|\*\*[^*\n]+\*\*\s*[:—-])", re.M)
_BRIEF_MAX_CHARS = 320


def register_brief_reply_validator(agent: PydanticAgent[AuthorDeps, Any]) -> None:
    """After a save, the reply is one or two plain sentences about what the
    thing will do — enforced, not hoped for. Live, both authors read the
    saved document back as a bulleted settings list plus a "please provide"
    form, however the prompt asked (probe scenarios 8 and 14). A retry is
    cheaper than a user reading the panel twice."""

    @agent.output_validator
    async def brief_after_save(
        ctx: RunContext[AuthorDeps], output: Any,
    ) -> Any:
        if not isinstance(output, str) or not ctx.deps.agent_outputs.get("saved_workflow"):
            return output
        if _LISTY.search(output) or len(output) > _BRIEF_MAX_CHARS:
            raise ModelRetry(
                "Too long or list-shaped. It is saved; reply with ONE or two plain "
                "sentences about what it will do for the user — no bullets, no "
                "headings, no settings, no values still needed (the panel collects "
                "those)."
            )
        return output


def saved_this_turn(deps: AuthorDeps, approved: bool) -> str | None:
    """A turn saves at most once. Live, the approve turn saved and the author
    then proposed the same two steps again as `replace_step`, leaving a second
    pending card under the approved one and no reply. The receipt below is
    what the model gets instead of a dry-run and a pause."""
    if approved or not deps.agent_outputs.get("saved_workflow"):
        return None
    return (
        "Already saved this turn — do not propose further changes now. Reply with "
        "ONE short sentence about what it will do; the user can ask for changes next."
    )


def record_saved(deps: AuthorDeps, response: WorkflowOperationsResponse) -> str:
    """Update the turn context and tell the model what was saved.

    Shared with the agent-workflow author: both save through the same pipeline
    and both must leave the turn in the same state (panel open, id bound), so
    one of them wording it differently would be a bug, not a variation.
    """
    deps.workflow_id = response.workflow_id or deps.workflow_id
    deps.draft_version_id = response.version_id or deps.draft_version_id
    name = response.workflow_json.get("name") or "workflow"
    deps.agent_outputs["saved_workflow"] = {
        "workflow_id": deps.workflow_id,
        "version_id": response.version_id or None,
        "name": name,
    }
    log.info(
        "workflow_authored",
        conversation_id=deps.conversation_id,
        workflow_id=deps.workflow_id,
        version_id=response.version_id,
        changes=[change.label for change in response.changes],
    )
    saved = f"Saved '{name}' as a draft ({len(response.changes)} change(s))."
    if response.missing:
        # A count, not the list: live, the model read the list back as a
        # numbered "please provide" form, which the panel already collects.
        return saved + (
            f" {len(response.missing)} value(s) are still blank and the panel "
            "collects them — do not list them. Reply with ONE short sentence "
            "about what it will do."
        )
    return saved
