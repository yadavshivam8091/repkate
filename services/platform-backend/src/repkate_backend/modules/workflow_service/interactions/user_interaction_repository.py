"""Persistence for user interactions."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.core.base import BaseRepository

from .user_interaction_models import UserInteraction, UserInteractionStatus


class UserInteractionRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def create(self, interaction: UserInteraction) -> UserInteraction:
        async with self._session_factory() as session:
            session.add(interaction)
            await session.commit()
            await session.refresh(interaction)
            return interaction

    async def get(self, interaction_id: str, account_id: str) -> UserInteraction | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserInteraction).where(
                    UserInteraction.id == interaction_id,
                    UserInteraction.account_id == account_id,
                )
            )
            return result.scalar_one_or_none()

    async def list_pending(self, account_id: str) -> list[UserInteraction]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserInteraction)
                .where(
                    UserInteraction.account_id == account_id,
                    UserInteraction.status == UserInteractionStatus.pending,
                )
                .order_by(UserInteraction.created_at.asc())
            )
            return list(result.scalars().all())

    async def get_by_interaction_key(self, interaction_key: str) -> UserInteraction | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserInteraction).where(UserInteraction.interaction_key == interaction_key)
            )
            return result.scalar_one_or_none()

    async def list_for_run(self, run_id: str, account_id: str) -> list[UserInteraction]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserInteraction)
                .where(UserInteraction.run_id == run_id, UserInteraction.account_id == account_id)
                .order_by(UserInteraction.created_at)
            )
            return list(result.scalars().all())

    async def update_runtime(self, row: UserInteraction, **fields: Any) -> UserInteraction:
        async with self._session_factory() as session:
            merged = await session.merge(row)
            for key, value in fields.items():
                setattr(merged, key, value)
            await session.commit()
            await session.refresh(merged)
            return merged

    async def complete(
        self,
        interaction: UserInteraction,
        *,
        response_json: dict[str, object],
        completed_at: datetime,
    ) -> UserInteraction:
        async with self._session_factory() as session:
            row = await session.merge(interaction)
            row.status = UserInteractionStatus.completed
            row.response_json = response_json
            row.completed_at = completed_at
            await session.commit()
            await session.refresh(row)
            return row

    async def complete_pending_for_source(
        self,
        account_id: str,
        source_ref: str,
        *,
        response_json: dict[str, object],
        completed_at: datetime,
    ) -> int:
        """Mark every pending interaction for a ``source_ref`` completed (on resume).

        Idempotent: returns the number actually transitioned (0 if none pending).
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(UserInteraction).where(
                    UserInteraction.account_id == account_id,
                    UserInteraction.source_ref == source_ref,
                    UserInteraction.status == UserInteractionStatus.pending,
                )
            )
            rows = list(result.scalars().all())
            for row in rows:
                row.status = UserInteractionStatus.completed
                row.response_json = response_json
                row.completed_at = completed_at
            if rows:
                await session.commit()
            return len(rows)
