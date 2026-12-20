"""FastAPI dependencies for the authorization service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request

if TYPE_CHECKING:
    from .service import AuthzService


def get_authz_service(request: Request) -> AuthzService:
    return request.app.state._authz_service  # type: ignore[no-any-return]


AuthzServiceDep = Annotated["AuthzService", Depends(get_authz_service)]
