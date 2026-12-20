"""Inbox persistence. Plain SQLAlchemy, one job per method."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import func, select, update

from repkate_backend.common.ids import new_id

from .models import AccountNotification

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class InboxRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def add_or_collapse(
        self,
        *,
        account_id: str,
        kind: str,
        severity: str,
        title: str,
        body: str | None,
        entity_type: str | None,
        entity_id: str | None,
        collapse_key: str | None,
        expires_at: datetime | None,
    ) -> AccountNotification:
        """One row per cause while unread.

        A workflow failing every five minutes must not produce 288 rows a day,
        so a repeat bumps the counter and the timestamp instead of inserting.
        Once read, the next occurrence starts a fresh row — otherwise a resolved
        problem could never announce itself again.
        """
        now = datetime.now(UTC)
        async with self._session_factory() as session, session.begin():
            if collapse_key is not None:
                existing = await session.scalar(
                    select(AccountNotification)
                    .where(
                        AccountNotification.account_id == account_id,
                        AccountNotification.collapse_key == collapse_key,
                        AccountNotification.read_at.is_(None),
                    )
                    .with_for_update()
                )
                if existing is not None:
                    existing.occurrence_count += 1
                    existing.last_occurred_at = now
                    existing.title = title
                    existing.body = body
                    existing.expires_at = expires_at
                    await session.flush()
                    await session.refresh(existing)
                    session.expunge(existing)
                    return existing

            row = AccountNotification(
                id=new_id("account_notification"),
                account_id=account_id,
                kind=kind,
                severity=severity,
                title=title,
                body=body,
                entity_type=entity_type,
                entity_id=entity_id,
                collapse_key=collapse_key,
                occurrence_count=1,
                last_occurred_at=now,
                expires_at=expires_at,
            )
            session.add(row)
            await session.flush()
            await session.refresh(row)
            session.expunge(row)
            return row

    async def list_feed(
        self,
        account_id: str,
        *,
        severity: str | None = None,
        unread_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AccountNotification]:
        query = select(AccountNotification).where(AccountNotification.account_id == account_id)
        if severity is not None:
            query = query.where(AccountNotification.severity == severity)
        if unread_only:
            query = query.where(AccountNotification.read_at.is_(None))
        query = (
            query.order_by(AccountNotification.last_occurred_at.desc())
            .limit(limit)
            .offset(offset)
        )
        async with self._session_factory() as session:
            return list((await session.scalars(query)).all())

    async def unread_count(self, account_id: str) -> int:
        async with self._session_factory() as session:
            return int(
                await session.scalar(
                    select(func.count())
                    .select_from(AccountNotification)
                    .where(
                        AccountNotification.account_id == account_id,
                        AccountNotification.read_at.is_(None),
                    )
                )
                or 0
            )

    async def mark_read(self, account_id: str, notification_ids: list[str] | None) -> int:
        """``None`` marks everything read — the "mark all" the panel already has."""
        statement = (
            update(AccountNotification)
            .where(
                AccountNotification.account_id == account_id,
                AccountNotification.read_at.is_(None),
            )
            .values(read_at=datetime.now(UTC))
        )
        if notification_ids is not None:
            if not notification_ids:
                return 0
            statement = statement.where(AccountNotification.id.in_(notification_ids))
        async with self._session_factory() as session, session.begin():
            result = await session.execute(statement)
            return int(result.rowcount or 0)
