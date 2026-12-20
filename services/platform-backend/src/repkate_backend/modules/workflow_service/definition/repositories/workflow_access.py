"""Workflow access repository — per-membership access-level lookup for authz."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.core.base import BaseRepository

from ..models import WorkflowAccess, WorkflowAccessLevel


class WorkflowAccessRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def get_access_level(
        self, workflow_id: str, membership_id: str
    ) -> WorkflowAccessLevel | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowAccess.access_level).where(
                    WorkflowAccess.workflow_id == workflow_id,
                    WorkflowAccess.membership_id == membership_id,
                )
            )
            return result.scalar_one_or_none()
