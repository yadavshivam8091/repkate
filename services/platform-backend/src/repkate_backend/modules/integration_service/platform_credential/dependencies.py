"""Platform credential FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from .service import PlatformCredentialService


def get_platform_credential_service(request: Request) -> PlatformCredentialService:
    return request.app.state._platform_credential_service  # type: ignore[no-any-return]


PlatformCredentialServiceDep = Annotated[
    PlatformCredentialService, Depends(get_platform_credential_service)
]
