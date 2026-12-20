"""Recording and reading activity — the one seam every module writes through.

In `shared/` rather than in a module because everything writes to it: apps,
workflows, connections, membership. A module owning it would make every other
module import that module, which is the coupling the ports exist to prevent.

Writing NEVER fails a request. An action that succeeded and then failed to be
logged is still an action that succeeded, and a 500 on the way out would be a
worse outcome than a missing line in a feed.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from repkate_backend.common.ids import new_id
from repkate_backend.core.logging import get_logger

from .models import ActivityEvent

log = get_logger(__name__)


class ActivityService:
    def __init__(self, session_factory: async_sessionmaker[Any]) -> None:
        self._session_factory = session_factory

    async def record(
        self,
        *,
        account_id: str,
        action: str,
        subject_type: str,
        subject_id: str,
        summary: str,
        subject_label: str | None = None,
        actor_user_id: str | None = None,
        actor_kind: str = "user",
        actor_label: str | None = None,
        app_id: str | None = None,
        workflow_id: str | None = None,
        run_id: str | None = None,
        details: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> None:
        """One line in the log. Swallows its own failures, deliberately."""
        try:
            async with self._session_factory() as session:
                session.add(
                    ActivityEvent(
                        id=new_id("activity_event"),
                        account_id=account_id,
                        actor_kind=actor_kind,
                        actor_user_id=actor_user_id,
                        actor_label=actor_label,
                        action=action,
                        subject_type=subject_type,
                        subject_id=subject_id,
                        subject_label=subject_label,
                        app_id=app_id,
                        workflow_id=workflow_id,
                        run_id=run_id,
                        summary=summary,
                        details=details or {},
                        request_id=request_id,
                    )
                )
                await session.commit()
        except Exception:  # noqa: BLE001 — see the module docstring
            log.warning(
                "activity_record_failed",
                account_id=account_id,
                action=action,
                subject_id=subject_id,
            )

    async def list(
        self,
        *,
        account_id: str,
        app_id: str | None = None,
        workflow_id: str | None = None,
        subject_type: str | None = None,
        subject_id: str | None = None,
        limit: int = 50,
        before: str | None = None,
    ) -> list[ActivityEvent]:
        """Newest first. Every read is account-scoped first, then narrowed by
        whichever context the surface cares about — each of those has its own
        index, so a feed is one scan rather than a walk through children."""
        async with self._session_factory() as session:
            stmt = select(ActivityEvent).where(ActivityEvent.account_id == account_id)
            if app_id:
                stmt = stmt.where(ActivityEvent.app_id == app_id)
            if workflow_id:
                stmt = stmt.where(ActivityEvent.workflow_id == workflow_id)
            if subject_type:
                stmt = stmt.where(ActivityEvent.subject_type == subject_type)
            if subject_id:
                stmt = stmt.where(ActivityEvent.subject_id == subject_id)
            if before:
                # Keyset on the id, which is time-ordered (ULID-style): stable
                # under inserts, unlike an offset.
                stmt = stmt.where(ActivityEvent.id < before)
            stmt = stmt.order_by(ActivityEvent.id.desc()).limit(min(limit, 200))
            result = await session.execute(stmt)
            return list(result.scalars().all())
