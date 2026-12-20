"""Admin routes for platform-level credentials."""

from __future__ import annotations

from fastapi import APIRouter, Request

from repkate_backend.modules.user_service.dependencies import CurrentUser, get_auth_service
from repkate_backend.modules.user_service.exceptions import PermissionDeniedError

from .dependencies import PlatformCredentialServiceDep
from .schemas import PlatformCredentialCreate, PlatformCredentialOut

router = APIRouter(prefix="/api/v1/admin/platform-credentials", tags=["admin"])


async def _require_platform_credential_admin(
    current_user: CurrentUser, request: Request
) -> None:
    if current_user.role_key == "owner":
        return
    if await get_auth_service(request).is_platform_super_admin(current_user.user_id):
        return
    raise PermissionDeniedError("Platform credential administrator permission is required")


@router.get("/", response_model=list[PlatformCredentialOut])
async def list_platform_credentials(
    request: Request,
    current_user: CurrentUser,
    service: PlatformCredentialServiceDep,
) -> list[PlatformCredentialOut]:
    await _require_platform_credential_admin(current_user, request)
    return await service.list_credentials()


@router.post("/", status_code=201, response_model=PlatformCredentialOut)
async def upsert_platform_credential(
    body: PlatformCredentialCreate,
    request: Request,
    current_user: CurrentUser,
    service: PlatformCredentialServiceDep,
) -> PlatformCredentialOut:
    await _require_platform_credential_admin(current_user, request)
    return await service.upsert_credential(body)


@router.delete("/{credential_id}", status_code=204)
async def delete_platform_credential(
    credential_id: str,
    request: Request,
    current_user: CurrentUser,
    service: PlatformCredentialServiceDep,
) -> None:
    await _require_platform_credential_admin(current_user, request)
    await service.delete_credential(credential_id)
