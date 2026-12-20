"""Workflow execution (Run) HTTP routes — manual trigger + run reads."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from repkate_backend.common.ids import new_id
from repkate_backend.common.pagination import DEFAULT_LIMIT, MAX_LIMIT, Page
from repkate_backend.modules.user_service.dependencies import CurrentUser

from .constants import API_PREFIX, API_TAG, RunTriggerSource
from .dependencies import ExecutionServiceDep
from .schemas import (
    RunAcceptedOut,
    RunStepOut,
    RunWorkflowRequest,
    WorkflowRunDetailOut,
    WorkflowRunListItemOut,
)

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


@router.post(
    "/workflows/{workflow_id}/run",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RunAcceptedOut,
)
async def run_workflow(
    workflow_id: str,
    body: RunWorkflowRequest,
    current_user: CurrentUser,
    service: ExecutionServiceDep,
) -> RunAcceptedOut:
    """Manually trigger a run of the workflow's live version, of `version_id`, or —
    with `trial` — of the current draft, so a part can be tried once before it is
    switched on (202 — created async).

    Funnels through the same ``trigger_run`` command the scheduler uses; a trial
    run is pinned to the draft's version row and executes exactly like a live
    run (same credential resolution). Poll ``GET /workflows/{id}/runs`` for the
    resulting run."""
    idempotency_key = body.idempotency_key or f"run:manual:{new_id('event')}"
    await service.trigger_run(
        account_id=current_user.account_id,
        workflow_id=workflow_id,
        input_json=body.inputs,
        trigger_source=RunTriggerSource.manual.value,
        idempotency_key=idempotency_key,
        user_id=current_user.user_id,
        session_id=body.session_id,
        version_id=body.version_id,
        trial=body.trial,
    )
    return RunAcceptedOut(workflow_id=workflow_id, idempotency_key=idempotency_key)


@router.get(
    "/workflows/{workflow_id}/runs",
    response_model=Page[WorkflowRunListItemOut],
)
async def list_runs(
    workflow_id: str,
    current_user: CurrentUser,
    service: ExecutionServiceDep,
    status_filter: str | None = Query(default=None, alias="status"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
) -> Page[WorkflowRunListItemOut]:
    """A workflow's runs, newest first (lean rows; keyset-paginated)."""
    rows = await service.list_runs(
        workflow_id=workflow_id,
        account_id=current_user.account_id,
        status=status_filter,
        limit=limit,
        cursor=cursor,
    )
    items = [WorkflowRunListItemOut.from_run(row) for row in rows]
    next_cursor = (
        items[-1].created_at.isoformat() if items and len(items) == limit else None
    )
    return Page(items=items, next_cursor=next_cursor)


@router.get("/runs", response_model=Page[WorkflowRunListItemOut])
async def list_account_runs(
    current_user: CurrentUser,
    service: ExecutionServiceDep,
    status_filter: str | None = Query(default=None, alias="status"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
) -> Page[WorkflowRunListItemOut]:
    """The account's runs across all workflows, newest first (run feed). Each row carries
    its workflow name (joined); keyset-paginated."""
    rows = await service.list_account_runs(
        account_id=current_user.account_id,
        status=status_filter,
        limit=limit,
        cursor=cursor,
    )
    items = [WorkflowRunListItemOut.from_run_named(run, name) for run, name in rows]
    next_cursor = (
        items[-1].created_at.isoformat() if items and len(items) == limit else None
    )
    return Page(items=items, next_cursor=next_cursor)


@router.get("/runs/{run_id}", response_model=WorkflowRunDetailOut)
async def get_run(
    run_id: str,
    current_user: CurrentUser,
    service: ExecutionServiceDep,
) -> WorkflowRunDetailOut:
    """A run plus its result (inputs, outputs, summary, error)."""
    detail = await service.get_run_detail(
        run_id=run_id, account_id=current_user.account_id
    )
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run_not_found")
    run, result = detail
    return WorkflowRunDetailOut.from_run(run, result)


@router.get("/runs/{run_id}/steps", response_model=list[RunStepOut])
async def list_run_steps(
    run_id: str,
    current_user: CurrentUser,
    service: ExecutionServiceDep,
) -> list[RunStepOut]:
    """The run's step scoreboard — current per-step state (snapshot before the
    live stream; `run.step.*` events keep it fresh after)."""
    steps = await service.list_run_steps(
        run_id=run_id, account_id=current_user.account_id
    )
    if steps is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run_not_found")
    return [RunStepOut.from_step(step) for step in steps]
