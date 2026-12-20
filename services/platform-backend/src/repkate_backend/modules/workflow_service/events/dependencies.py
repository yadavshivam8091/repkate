"""FastAPI dependency wiring for the workflow event stream router."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, cast

from fastapi import Depends, Request

if TYPE_CHECKING:
    from .workflow_event_module import WorkflowEventStreams


def get_event_streams(request: Request) -> WorkflowEventStreams:
    return cast(
        "WorkflowEventStreams",
        request.app.state._workflow_event_streams,
    )


EventStreamsDep = Annotated["WorkflowEventStreams", Depends(get_event_streams)]
