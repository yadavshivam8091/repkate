"""Which tools may change the person's data. Every agent tool is listed here: a
CARD tool saves only once the person approves its card, an INSTANT tool changes
things at once (each with the reason), and every other tool only reads.

`ToolPolicy` holds each call to it: while a tool runs, the ports it was given
(`guarded`) refuse to write unless the tool may.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, fields, replace
from typing import Any

from pydantic_ai.capabilities import AbstractCapability

#: Save only once the person approves the card they proposed.
CARD = frozenset({"apply_workflow_operations", "apply_agent_operations"})
#: Change things at once, and why that is allowed.
INSTANT = {
    "propose_plan": "saves the plan as a draft app, to preview it; archived if declined",
    "change_layout": "a screen change the person asked for, shown to them at once",
}
READ = frozenset({
    "ask_user", "capability_details", "compose_automation", "find_ready_made",
    "get_app_state", "get_workflow", "instantiate_template", "list_actions", "list_runs",
    "list_workflows", "search_providers", "set_focus",
})

#: Port methods that change the person's data.
WRITES = frozenset({
    "create_draft", "update_config", "create_app", "update_app", "add_section",
    "replace_planned_sections", "bind_planned_section", "archive_app", "change_layout",
})

#: Whether the code running now may write. Outside a tool call it may: those
#: paths run on an answered card (a save, an attach, an archive on decline).
_may_write: ContextVar[bool] = ContextVar("may_write", default=True)


@dataclass
class ToolPolicy(AbstractCapability[Any]):
    async def wrap_tool_execute(
        self, ctx: Any, *, call: Any, tool_def: Any, args: Any, handler: Any,
    ) -> Any:
        name = tool_def.name
        if name in CARD:
            allowed = bool(ctx.tool_call_approved)
        elif name in INSTANT:
            allowed = True
        elif name in READ:
            allowed = False
        else:
            raise RuntimeError(f"tool '{name}' is not in the tool policy (agents/toolbox/policy.py)")
        token = _may_write.set(allowed)
        try:
            return await handler(args)
        finally:
            _may_write.reset(token)


class _Guarded:
    """A port whose writes refuse unless the running tool may write."""

    def __init__(self, port: Any) -> None:
        self._port = port

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._port, name)
        if name not in WRITES or not callable(attr):
            return attr

        def write(*args: Any, **kwargs: Any) -> Any:
            if not _may_write.get():
                raise PermissionError(f"'{name}' needs the person's approval first")
            return attr(*args, **kwargs)

        return write


def guarded(ports: Any) -> Any:
    """The same ports, each refusing to write while a tool that may not is running."""
    return replace(ports, **{
        field.name: _Guarded(port)
        for field in fields(ports)
        if (port := getattr(ports, field.name)) is not None
    })
