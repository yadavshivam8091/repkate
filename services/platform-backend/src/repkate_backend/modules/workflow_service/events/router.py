"""Workflow/run live-stream SSE endpoints + the run catch-up read. Snapshot-first contract: the FE loads state from the read APIs, catches up on"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.responses import StreamingResponse

from repkate_backend.modules.user_service.dependencies import (
    CurrentUser,
    EventStreamCurrentUser,
)

from .constants import API_PREFIX, API_TAG
from .dependencies import EventStreamsDep

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


class WorkflowEventsOut(BaseModel):
    """A workflow's replayable events as AG-UI envelopes (same shape as the stream)."""

    items: list[dict[str, Any]] = Field(default_factory=list)
    #: Resume cursor: pass as ``after_sequence`` on the next call / stream attach.
    latest_sequence: int = 0


class RunEventsOut(BaseModel):
    """A run's replayable events as AG-UI envelopes (same shape as the stream)."""

    items: list[dict[str, Any]] = Field(default_factory=list)
    #: Resume cursor: pass as ``after_sequence`` on the next call / stream attach.
    latest_sequence: int = 0


@router.get("/workflows/{workflow_id}/stream")
async def workflow_stream(
    workflow_id: str,
    current_user: EventStreamCurrentUser,
    streams: EventStreamsDep,
) -> StreamingResponse:
    """SSE stream of a workflow's live domain events (shared product state)."""
    response = await streams.workflow_stream(
        workflow_id=workflow_id, account_id=current_user.account_id
    )
    if response is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return response


@router.get("/runs/{run_id}/stream")
async def run_stream(
    run_id: str,
    current_user: EventStreamCurrentUser,
    streams: EventStreamsDep,
) -> StreamingResponse:
    """SSE stream of one run's live domain events (the run-detail live view)."""
    response = await streams.run_stream(run_id=run_id, account_id=current_user.account_id)
    if response is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return response


@router.get("/workflows/{workflow_id}/events", response_model=WorkflowEventsOut)
async def workflow_events(
    workflow_id: str,
    current_user: CurrentUser,
    streams: EventStreamsDep,
    after_sequence: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
) -> WorkflowEventsOut:
    """Catch-up read for a workflow: what happened before the live stream attached.

    Covers authoring AND run activity —
    they share one log, so "why isn't this deployed" is answerable after the fact
    rather than only while someone was watching.
    """
    items = await streams.workflow_events(
        workflow_id=workflow_id,
        account_id=current_user.account_id,
        after_sequence=after_sequence,
        limit=limit,
    )
    if items is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    latest = max((int(item["value"]["sequence"]) for item in items), default=after_sequence)
    return WorkflowEventsOut(items=items, latest_sequence=latest)


@router.get("/runs/{run_id}/events", response_model=RunEventsOut)
async def run_events(
    run_id: str,
    current_user: CurrentUser,
    streams: EventStreamsDep,
    after_sequence: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
) -> RunEventsOut:
    """Catch-up read: events persisted before the live stream attached.

    Replayable history only — live-only types (open HITL questions) never come
    from the DB; validation re-raises anything still relevant."""
    items = await streams.run_events(
        run_id=run_id,
        account_id=current_user.account_id,
        after_sequence=after_sequence,
        limit=limit,
    )
    if items is None:
        raise HTTPException(status_code=404, detail="Run not found")
    latest = max((int(item["value"]["sequence"]) for item in items), default=after_sequence)
    return RunEventsOut(items=items, latest_sequence=latest)
