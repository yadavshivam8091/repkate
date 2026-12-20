"""Persistence for ``poll_source`` — the table the execution engine's poller reads.

Only the write side lives here. The poller claims and advances rows itself
against the SQL contract; this service never reads a cursor back.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from repkate_backend.common.ids import new_id
from repkate_backend.modules.workflow_service.runs.models.poll_source import PollSource


class PollSourceRepository:
    def __init__(
        self, session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]]
    ) -> None:
        self._session_factory = session_factory

    async def upsert(
        self,
        *,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str,
        capability_ref: str,
        connection_id: str | None,
        interval_sec: int,
        dedupe_key_path: str,
        case_key_path: str | None,
    ) -> None:
        """Create the source, or update it in place on republish.

        Deliberately NOT delete-and-recreate: ``cursor`` records how far the
        poller has read, and dropping it makes the next poll re-fetch every
        record the workflow already handled. ``next_poll_at`` is left alone for
        the same reason — resetting it would fire an immediate extra poll on
        every publish.
        """
        async with self._session_factory() as session, session.begin():
            existing = await session.scalar(
                select(PollSource).where(
                    PollSource.workflow_id == workflow_id,
                    PollSource.capability_ref == capability_ref,
                )
            )
            if existing is None:
                session.add(
                    PollSource(
                        id=new_id("poll_source"),
                        account_id=account_id,
                        workflow_id=workflow_id,
                        workflow_version_id=workflow_version_id,
                        capability_ref=capability_ref,
                        connection_id=connection_id,
                        interval_sec=interval_sec,
                        dedupe_key_path=dedupe_key_path,
                        case_key_path=case_key_path,
                        status="active",
                    )
                )
                return

            existing.workflow_version_id = workflow_version_id
            existing.connection_id = connection_id
            existing.interval_sec = interval_sec
            existing.dedupe_key_path = dedupe_key_path
            existing.case_key_path = case_key_path
            # Republishing a paused source is an explicit re-activation.
            existing.status = "active"

    async def deactivate_for_workflow(self, *, account_id: str, workflow_id: str) -> None:
        """Stop every source for a workflow — used on delete and on publish failure."""
        async with self._session_factory() as session, session.begin():
            await session.execute(
                update(PollSource)
                .where(
                    PollSource.account_id == account_id,
                    PollSource.workflow_id == workflow_id,
                )
                .values(status="paused")
            )

    async def deactivate_missing(
        self, *, account_id: str, workflow_id: str, keep_refs: list[str]
    ) -> None:
        """Pause sources the new version no longer declares.

        Paused rather than deleted so a trigger removed by mistake can be
        restored with its cursor intact.
        """
        async with self._session_factory() as session, session.begin():
            stmt = update(PollSource).where(
                PollSource.account_id == account_id,
                PollSource.workflow_id == workflow_id,
            )
            if keep_refs:
                stmt = stmt.where(PollSource.capability_ref.notin_(keep_refs))
            await session.execute(stmt.values(status="paused"))
