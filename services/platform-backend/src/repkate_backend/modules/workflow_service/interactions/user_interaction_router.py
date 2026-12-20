"""User and runtime APIs for pending interactions."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from repkate_backend.core.config import Settings, get_settings
from repkate_backend.core.runtime_token import verify_runtime_token
from repkate_backend.modules.user_service.dependencies import CurrentUser

from .user_interaction_schemas import (
    RuntimeInteractionCreate,
    RuntimeInteractionOut,
    RuntimeInteractionUpdate,
    UserInteractionComplete,
    UserInteractionCreate,
    UserInteractionOut,
)
from .user_interaction_service import UserInteractionService

router = APIRouter(prefix="/api/v1/user-interactions", tags=["user-interactions"])
runtime_router = APIRouter(prefix="/api/v1/runtime", tags=["runtime"])


def get_service(request: Request) -> UserInteractionService:
    return request.app.state._user_interaction_service  # type: ignore[no-any-return]


ServiceDep = Annotated[UserInteractionService, Depends(get_service)]


async def require_runtime_access(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Authenticate a runtime caller (no tenant scope — see require_runtime_claims).

    Accepts EITHER the raw shared secret (internal backend service-to-service
    calls, e.g. conversation push) OR a valid per-container SIGNED token
    (provisioned containers). Endpoints that must not be reachable cross-tenant
    additionally depend on ``require_runtime_claims`` to bind the request to the
    token's account/workflow.
    """
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid runtime token")
    if secrets.compare_digest(token, settings.runtime_api_token):
        return
    if verify_runtime_token(token, secret=settings.runtime_api_token) is not None:
        return
    raise HTTPException(status_code=401, detail="Invalid runtime token")


@router.get("", response_model=list[UserInteractionOut])
async def list_pending(
    current_user: CurrentUser,
    service: ServiceDep,
) -> list[UserInteractionOut]:
    return await service.list_pending(current_user.account_id)


@router.get("/{interaction_id}", response_model=UserInteractionOut)
async def get_action(
    interaction_id: str,
    current_user: CurrentUser,
    service: ServiceDep,
) -> UserInteractionOut:
    return await service.get_action(interaction_id, current_user.account_id)


@router.post("/{interaction_id}/complete", response_model=UserInteractionOut)
async def complete_action(
    interaction_id: str,
    body: UserInteractionComplete,
    current_user: CurrentUser,
    service: ServiceDep,
) -> UserInteractionOut:
    return await service.complete_action(interaction_id, current_user.account_id, body)


@runtime_router.post(
    "/accounts/{account_id}/user-interactions",
    response_model=UserInteractionOut,
)
async def runtime_create_action(
    account_id: str,
    body: UserInteractionCreate,
    service: ServiceDep,
    _runtime_auth: Annotated[None, Depends(require_runtime_access)],
) -> UserInteractionOut:
    _ = _runtime_auth
    return await service.create_pending_action(account_id, None, body)


@runtime_router.get(
    "/accounts/{account_id}/user-interactions/{interaction_id}",
    response_model=UserInteractionOut,
)
async def runtime_get_action(
    account_id: str,
    interaction_id: str,
    service: ServiceDep,
    _runtime_auth: Annotated[None, Depends(require_runtime_access)],
) -> UserInteractionOut:
    _ = _runtime_auth
    return await service.get_action(interaction_id, account_id)


@runtime_router.post("/runs/{run_id}/interactions", response_model=RuntimeInteractionOut)
async def runtime_create_interaction(
    run_id: str,
    body: RuntimeInteractionCreate,
    service: ServiceDep,
    _runtime_auth: Annotated[None, Depends(require_runtime_access)],
) -> RuntimeInteractionOut:
    _ = _runtime_auth
    # The run is the ownership source; never accept an account id from a runtime body.
    account_id = await _run_account_id(service, run_id)
    return await service.create_runtime_interaction(account_id, run_id, body)


@runtime_router.patch(
    "/runs/{run_id}/interactions/{interaction_key}", response_model=RuntimeInteractionOut
)
async def runtime_update_interaction(
    run_id: str,
    interaction_key: str,
    body: RuntimeInteractionUpdate,
    service: ServiceDep,
    _runtime_auth: Annotated[None, Depends(require_runtime_access)],
) -> RuntimeInteractionOut:
    _ = _runtime_auth
    account_id = await _run_account_id(service, run_id)
    return await service.update_runtime_interaction(account_id, run_id, interaction_key, body)


@router.get("/runs/{run_id}", response_model=list[UserInteractionOut])
async def list_run_interactions(
    run_id: str, current_user: CurrentUser, service: ServiceDep
) -> list[UserInteractionOut]:
    return await service.list_for_run(current_user.account_id, run_id)


async def _run_account_id(service: UserInteractionService, run_id: str) -> str:
    """Resolve runtime ownership without trusting a container-supplied account id."""
    repository = service._repository  # module-private collaborator; avoids a second API service.
    async with repository._session_factory() as session:
        from sqlalchemy import text

        result = await session.execute(
            text("SELECT account_id FROM workflow_run WHERE id = :id"), {"id": run_id}
        )
        account_id = result.scalar_one_or_none()
    if not isinstance(account_id, str):
        raise HTTPException(status_code=404, detail="run_not_found")
    return account_id
