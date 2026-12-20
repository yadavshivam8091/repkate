"""Workflow version repository. ``create`` + ``get(version_id)`` inherited from :class:`GenericRepository`"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from repkate_backend.core.persistence import GenericRepository
from repkate_backend.modules.workflow_service.definition.models import WorkflowVersion


class WorkflowVersionRepository(GenericRepository[WorkflowVersion]):
    model = WorkflowVersion
    account_column = None

    # create() and get(version_id) are inherited from GenericRepository.

    async def list_for_workflow(self, workflow_id: str) -> list[WorkflowVersion]:
        """All versions of a workflow, newest first — powers the history view."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowVersion)
                .where(WorkflowVersion.workflow_id == workflow_id)
                .order_by(WorkflowVersion.version.desc())
            )
            return list(result.scalars().all())

    async def update(self, version_id: str, **fields: Any) -> WorkflowVersion | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowVersion).where(WorkflowVersion.id == version_id)
            )
            version = result.scalar_one_or_none()
            if version is None:
                return None
            for key, value in fields.items():
                setattr(version, key, value)
            version.updated_at = datetime.now(UTC)
            await session.commit()
            await session.refresh(version)
            return version

    async def list_all(self) -> list[WorkflowVersion]:
        """Durable source for administrative capability-pin reports."""
        async with self._session_factory() as session:
            result = await session.execute(select(WorkflowVersion))
            return list(result.scalars().all())
