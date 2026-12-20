"""Account-scoped generic connection endpoints + the FastAPI dependency."""

from __future__ import annotations

from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Request

from repkate_backend.modules.user_service.dependencies import CurrentUser

from .schema import (
    BeginConnectionOut,
    CompleteConnectionIn,
    ConnectionConfigOut,
    ConnectionStatusOut,
    ConnectionUsageOut,
)
from .service import ConnectionEngineError, ConnectionService

router = APIRouter(prefix="/api/v1/accounts/{account_id}/connections", tags=["connections"])
internal_router = APIRouter(prefix="/api/internal/connections", tags=["connections-internal"])


def get_service(request: Request) -> ConnectionService:
    return request.app.state._connection_service  # type: ignore[no-any-return]


ConnectionServiceDep = Annotated[ConnectionService, Depends(get_service)]


def _account(current_user: CurrentUser, account_id: str) -> str:
    if current_user.account_id != account_id:
        raise HTTPException(status_code=403, detail="Account access denied")
    return account_id


def _raise(exc: ConnectionEngineError) -> NoReturn:
    raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@internal_router.post("/{connection_id}/resolve")
async def resolve_connection(
    connection_id: str, service: ConnectionServiceDep
) -> dict[str, str]:
    try:
        lease = await service.runtime_credentials_by_id(connection_id)
        return lease.credentials
    except ConnectionEngineError as exc:
        _raise(exc)


@router.get("/{connector}/config", response_model=ConnectionConfigOut)
async def describe_connection(connector: str, service: ConnectionServiceDep) -> ConnectionConfigOut:
    try:
        return await service.describe(connector)
    except ConnectionEngineError as exc:
        _raise(exc)


@router.post("/{connector}/begin", response_model=BeginConnectionOut)
async def begin_connection(
    account_id: str, connector: str, current_user: CurrentUser, service: ConnectionServiceDep
) -> BeginConnectionOut:
    try:
        return await service.begin_connection(_account(current_user, account_id), connector)
    except ConnectionEngineError as exc:
        _raise(exc)


@router.post("/{connector}/complete", response_model=ConnectionStatusOut)
async def complete_connection(
    account_id: str,
    connector: str,
    body: CompleteConnectionIn,
    current_user: CurrentUser,
    service: ConnectionServiceDep,
) -> ConnectionStatusOut:
    try:
        return await service.complete_connection(
            _account(current_user, account_id),
            connector,
            code=body.code,
            state=body.state,
            fields=body.fields,
        )
    except ConnectionEngineError as exc:
        _raise(exc)


@router.post("/{connector}/validate", response_model=ConnectionStatusOut)
async def validate_connection(
    account_id: str, connector: str, current_user: CurrentUser, service: ConnectionServiceDep
) -> ConnectionStatusOut:
    try:
        return await service.validate_connection(_account(current_user, account_id), connector)
    except ConnectionEngineError as exc:
        _raise(exc)


@router.post("/{connector}/refresh", response_model=ConnectionStatusOut)
async def refresh_connection(
    account_id: str,
    connector: str,
    current_user: CurrentUser,
    service: ConnectionServiceDep,
) -> ConnectionStatusOut:
    try:
        return await service.refresh_connection(_account(current_user, account_id), connector)
    except ConnectionEngineError as exc:
        _raise(exc)


@router.get("/{connector}/usage", response_model=ConnectionUsageOut)
async def connection_usage(
    account_id: str, connector: str, current_user: CurrentUser, service: ConnectionServiceDep
) -> ConnectionUsageOut:
    """Impact preview: which workflows use this connection's credential. The FE
    shows this before asking the user to confirm a disconnect."""
    try:
        return await service.connection_usage(_account(current_user, account_id), connector)
    except ConnectionEngineError as exc:
        _raise(exc)


@router.delete("/{connector}", response_model=ConnectionStatusOut)
async def revoke_connection(
    account_id: str,
    connector: str,
    current_user: CurrentUser,
    service: ConnectionServiceDep,
    force: bool = False,
) -> ConnectionStatusOut:
    """Delete the stored credential. Without ``force`` this returns a 409
    (credential_in_use) if a workflow references it; the FE then shows the impact
    list and re-calls with ``force=true`` once the user confirms. Only the
    credential is deleted — referenced workflows are never modified."""
    try:
        return await service.revoke_connection(
            _account(current_user, account_id), connector, force=force
        )
    except ConnectionEngineError as exc:
        _raise(exc)
