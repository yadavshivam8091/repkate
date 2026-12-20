"""Runtime-facing routes for the dispatch execution path. Two endpoints the http-mode runtime container calls:"""


from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from repkate_backend.core.config import Settings, get_settings
from repkate_backend.core.runtime_token import RuntimeClaims, verify_runtime_token
from repkate_backend.modules.integration_service.connections.service import (
    ConnectionNotFoundError,
    ConnectionService,
)

from .ports import ReportedResult, WorkflowReadPort

runtime_router = APIRouter(prefix="/api/v1/runtime", tags=["runtime-execution"])


async def require_runtime_claims(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> RuntimeClaims:
    """Require a TENANT-SCOPED runtime token and return its claims.

    Unlike ``require_runtime_access`` (which also accepts the unscoped shared
    secret), these endpoints expose per-tenant resources, so the caller MUST
    present a signed per-container token; the raw shared secret carries no
    account/workflow binding and is rejected here. Each endpoint then matches the
    claims against the resource it was asked for.
    """
    scheme, _, token = (authorization or "").partition(" ")
    claims = (
        verify_runtime_token(token, secret=settings.runtime_api_token)
        if scheme.lower() == "bearer"
        else None
    )
    if claims is None:
        raise HTTPException(status_code=401, detail="Runtime token missing tenant scope")
    return claims


def _forbid_cross_tenant(claims: RuntimeClaims, *, account_id: str) -> None:
    if claims.account_id != account_id:
        raise HTTPException(status_code=403, detail="Token not valid for this account")


def _workflow_read(request: Request) -> WorkflowReadPort:
    reader = getattr(request.app.state, "_execution_workflow_read", None)
    if reader is None:
        raise HTTPException(status_code=503, detail="Workflow reader unavailable")
    return cast(WorkflowReadPort, reader)


def _connection_service(request: Request) -> ConnectionService:
    service = getattr(request.app.state, "_connection_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Connection service unavailable")
    return cast(ConnectionService, service)


def _workflow_declares_connector(workflow_json: dict[str, Any], connector: str) -> bool:
    """Whether the current flat workflow plan can use this connector."""
    steps = workflow_json.get("steps")
    if not isinstance(steps, list):
        return False
    return any(
        isinstance(step, dict)
        and step.get("category") == "connector"
        and step.get("provider") == connector
        for step in steps
    )


class RunResultIn(BaseModel):
    status: str
    outputs: dict[str, Any] = Field(default_factory=dict)
    failed_op: dict[str, Any] | None = None


@runtime_router.get("/accounts/{account_id}/workflows/{workflow_id}")
async def fetch_workflow_json(
    account_id: str,
    workflow_id: str,
    request: Request,
    claims: Annotated[RuntimeClaims, Depends(require_runtime_claims)],
    version_id: str | None = None,
) -> dict[str, Any]:
    """Return the workflow definition the runtime should execute.

    Honors the pinned ``version_id`` (the version live when the run was created) so
    publishing a new version while a run is queued can't swap the JSON — falling
    back to the current live version only when no version is pinned.
    """
    # Token scope must match BOTH path axes — a container may only read the
    # workflow it was provisioned for, in its own account.
    _forbid_cross_tenant(claims, account_id=account_id)
    if claims.workflow_id != workflow_id:
        raise HTTPException(status_code=403, detail="Token not valid for this workflow")
    reader = _workflow_read(request)
    resolved = (
        await reader.get_version(workflow_id, version_id, account_id)
        if version_id
        else await reader.get_live(workflow_id, account_id)
    )
    if resolved is None:
        detail = (
            f"Pinned workflow version {version_id!r} not found"
            if version_id
            else "No live workflow version"
        )
        raise HTTPException(status_code=404, detail=detail)
    return {
        "workflowId": workflow_id,
        "workflowVersionId": resolved.workflow_version_id,
        "workflowJson": resolved.workflow_json,
    }


@runtime_router.get("/accounts/{account_id}/connections/{connector}")
async def fetch_connection(
    account_id: str,
    connector: str,
    request: Request,
    claims: Annotated[RuntimeClaims, Depends(require_runtime_claims)],
) -> dict[str, Any]:
    """Report a connector's non-secret connection metadata to the runtime."""
    # A container may only resolve connections in its own account (credentials
    # are account-scoped; another tenant's connector must be unreachable).
    _forbid_cross_tenant(claims, account_id=account_id)
    connection_service = _connection_service(request)
    try:
        resolved = await connection_service.runtime_status(account_id, connector)
    except ConnectionNotFoundError as exc:
        if get_settings().runtime_synthetic_side_effects:
            return {
                "connector": connector,
                "connected": True,
                "credential_ref": f"credential_ref:{connector}",
            }
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return resolved.model_dump(mode="json")


@runtime_router.post(
    "/accounts/{account_id}/runs/{run_id}/connections/{connector}/lease"
)
async def lease_connection_credentials(
    account_id: str,
    run_id: str,
    connector: str,
    request: Request,
    claims: Annotated[RuntimeClaims, Depends(require_runtime_claims)],
) -> JSONResponse:
    """Return account credentials authorized by the run's pinned workflow."""
    _forbid_cross_tenant(claims, account_id=account_id)
    service = getattr(request.app.state, "_workflow_execution_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Execution service unavailable")
    run = await service._runs.get(run_id)  # noqa: SLF001
    if run is None:
        raise HTTPException(status_code=404, detail="run_not_found")
    if run.account_id != claims.account_id or run.workflow_id != claims.workflow_id:
        raise HTTPException(status_code=403, detail="Token not valid for this run")
    reader = _workflow_read(request)
    workflow = (
        await reader.get_version(run.workflow_id, run.workflow_version_id, account_id)
        if run.workflow_version_id
        else await reader.get_live(run.workflow_id, account_id)
    )
    if workflow is None:
        raise HTTPException(status_code=404, detail="run_workflow_not_found")
    if not _workflow_declares_connector(workflow.workflow_json, connector):
        raise HTTPException(
            status_code=403,
            detail=f"Connector {connector!r} is not declared by this workflow",
        )
    connection_service = _connection_service(request)
    try:
        lease = await connection_service.runtime_credentials(account_id, connector)
    except ConnectionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    # The backend is the single decryptor: ``credentials`` is the decrypted,
    # runtime-ready plaintext for every connector type (OAuth = scoped access-token
    # view; credential connectors = full field map). The runtime does no unsealing.
    return JSONResponse(
        {
            "connector": connector,
            "credentials": lease.credentials,
        },
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


@runtime_router.post("/runs/{run_id}/started", status_code=status.HTTP_200_OK)
async def report_run_started(
    run_id: str,
    request: Request,
    claims: Annotated[RuntimeClaims, Depends(require_runtime_claims)],
) -> dict[str, Any]:
    """The container reports it has pulled this run off its command stream and
    begun executing — the backend flips it ``queued → running`` (stamping
    ``started_at``, bringing it under the stale-run sweep) and emits RUN_STARTED.

    ``run_id`` is not in the token, so bind it: the run must belong to the token's
    account AND workflow. Idempotent — a duplicate report (or replay) is a no-op.
    """
    service = getattr(request.app.state, "_workflow_execution_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Execution service unavailable")
    run = await service._runs.get(run_id)  # noqa: SLF001
    if run is None:
        raise HTTPException(status_code=404, detail="run_not_found")
    if run.account_id != claims.account_id or run.workflow_id != claims.workflow_id:
        raise HTTPException(status_code=403, detail="Token not valid for this run")
    started = await service.mark_run_started(run_id)
    return {"started": started}


@runtime_router.post("/runs/{run_id}/result")
async def report_run_result(
    run_id: str,
    body: RunResultIn,
    request: Request,
    claims: Annotated[RuntimeClaims, Depends(require_runtime_claims)],
) -> dict[str, Any]:
    """Save a container's terminal run result synchronously, then ack. One of two
    independent delivery paths converging on the same idempotent write."""
    service = getattr(request.app.state, "_workflow_execution_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Execution service unavailable")
    run = await service._runs.get(run_id)  # noqa: SLF001
    if run is None:
        raise HTTPException(status_code=404, detail="run_not_found")
    if run.account_id != claims.account_id or run.workflow_id != claims.workflow_id:
        raise HTTPException(status_code=403, detail="Token not valid for this run")
    await service.finalize_dispatch_result(
        run_id,
        ReportedResult(
            status=body.status,
            outputs=body.outputs,
            failed_op=body.failed_op,
        ),
    )
    return {"saved": True}
