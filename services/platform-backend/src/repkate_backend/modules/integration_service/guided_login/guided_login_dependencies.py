"""Connect FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from .guided_login_service import (
    ConnectService,
)


def get_connect_service(request: Request) -> ConnectService:
    return request.app.state._connect_service  # type: ignore[no-any-return]


ConnectServiceDep = Annotated[ConnectService, Depends(get_connect_service)]
