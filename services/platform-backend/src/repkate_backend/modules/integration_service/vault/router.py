"""Credential vault routes — store and manage per-account encrypted credential refs
+ the FastAPI dependency."""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Request

from repkate_backend.modules.user_service.authz.dependencies import AuthzServiceDep
from repkate_backend.modules.user_service.dependencies import AccountAdmin, CurrentUser

from .schema import (
    CredentialBindingCreate,
    CredentialBindingOut,
    CredentialCreate,
    CredentialOut,
    CredentialSecretUpdate,
)
from .service import CredentialsService

API_PREFIX: Final[str] = "/api/v1/credentials"
API_TAG: Final[str] = "credentials"
# Service-to-service only. The gateway 403s any path containing "/internal" from the
# public internet, so binding (an internal resolution concern) is never user-callable.
INTERNAL_API_PREFIX: Final[str] = "/api/internal/credentials"
INTERNAL_API_TAG: Final[str] = "credentials-internal"


def get_credentials_service(request: Request) -> CredentialsService:
    return request.app.state._credentials_service  # type: ignore[no-any-return]


CredentialsServiceDep = Annotated[CredentialsService, Depends(get_credentials_service)]

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])
# Internal, service-to-service only — gateway-blocked from the public internet.
internal_router = APIRouter(prefix=INTERNAL_API_PREFIX, tags=[INTERNAL_API_TAG])


@router.get("", response_model=list[CredentialOut])
async def list_credentials(
    current_user: AccountAdmin,
    service: CredentialsServiceDep,
) -> list[CredentialOut]:
    return await service.list_credentials(current_user.account_id)


@router.post("", status_code=201, response_model=CredentialOut)
async def create_credential(
    body: CredentialCreate,
    current_user: AccountAdmin,
    service: CredentialsServiceDep,
) -> CredentialOut:
    return await service.store(current_user.account_id, body)


@router.delete("/{credential_id}", status_code=204)
async def delete_credential(
    credential_id: str,
    current_user: AccountAdmin,
    service: CredentialsServiceDep,
    force: Annotated[bool, Query()] = False,
) -> None:
    await service.delete_credential(credential_id, current_user.account_id, force=force)


# --- Internal (service-to-service) — gateway-blocked. Binding is an internal
# resolution concern (workflow ref → concrete credential), not a user action. ---
@internal_router.post(
    "/{credential_id}/bindings", status_code=201, response_model=CredentialBindingOut
)
async def bind_credential(
    credential_id: str,
    body: CredentialBindingCreate,
    current_user: AccountAdmin,
    service: CredentialsServiceDep,
    authz: AuthzServiceDep,
) -> CredentialBindingOut:
    await authz.require_workflow_access(current_user, body.workflow_id)
    return await service.bind_workflow(
        credential_id, body.workflow_id, current_user.account_id
    )


@internal_router.delete("/bindings/{binding_id}", status_code=204)
async def unbind_credential(
    binding_id: str,
    current_user: AccountAdmin,
    service: CredentialsServiceDep,
) -> None:
    await service.unbind_workflow(binding_id, current_user.account_id)


@router.put("/{credential_id}/secret", response_model=CredentialOut)
async def replace_bound_secret(
    credential_id: str,
    body: CredentialSecretUpdate,
    current_user: CurrentUser,
    service: CredentialsServiceDep,
    authz: AuthzServiceDep,
) -> CredentialOut:
    await authz.require_workflow_access(current_user, body.workflow_id)
    return await service.replace_bound_secret(
        credential_id, body.workflow_id, current_user.account_id, body.secret
    )
