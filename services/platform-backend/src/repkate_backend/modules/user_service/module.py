"""User service module assembly.

Owns user/account identity concerns: registration, login, OAuth, OTP, and
token lifecycle. Auth remains an API capability of this service, not a
standalone backend module boundary.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule

from .repository import AuthRepository
from .router import router
from .service import AuthService

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort


class UserServiceModule(BaseModule):
    name = "user_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._repository = AuthRepository(session_factory)
        self._service = AuthService(self._repository, settings)

    def register(self, app: FastAPI) -> None:
        app.state._user_service = self._service
        # Backward-compatible alias while routers/tests still use AuthServiceDep.
        app.state._auth_service = self._service
        app.include_router(router)
