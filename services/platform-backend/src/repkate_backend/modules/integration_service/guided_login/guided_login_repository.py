"""Connect repository — data access for the connect_session table."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult

from repkate_backend.core.base import BaseRepository

from .guided_login_models import (
    ConnectSession,
    SessionStatus,
)


class ConnectRepository(BaseRepository):
    """Persistence for guided-login sessions."""

    async def create_session(
        self,
        *,
        id: str,
        account_id: str,
        portal_name: str,
        credential_name: str,
        session_token: str,
        expires_at: object,
    ) -> ConnectSession:
        async with self._session_factory() as session:
            cs = ConnectSession(
                id=id,
                account_id=account_id,
                portal_name=portal_name,
                credential_name=credential_name,
                session_token=session_token,
                status=SessionStatus.pending,
                expires_at=expires_at,
            )
            session.add(cs)
            await session.commit()
            await session.refresh(cs)
            return cs

    async def get_session(
        self, session_id: str, *, account_id: str | None = None
    ) -> ConnectSession | None:
        async with self._session_factory() as session:
            stmt = select(ConnectSession).where(ConnectSession.id == session_id)
            if account_id is not None:
                stmt = stmt.where(ConnectSession.account_id == account_id)
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def get_by_token(self, session_token: str) -> ConnectSession | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ConnectSession).where(ConnectSession.session_token == session_token)
            )
            return result.scalar_one_or_none()

    async def get_by_profile_ref(
        self, profile_ref: str, *, account_id: str | None = None
    ) -> ConnectSession | None:
        async with self._session_factory() as session:
            stmt = select(ConnectSession).where(ConnectSession.profile_ref == profile_ref)
            if account_id is not None:
                stmt = stmt.where(ConnectSession.account_id == account_id)
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def list_pending_for_account(self, account_id: str) -> list[ConnectSession]:
        """Return pending sessions oldest-first for runtime dispatch."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(ConnectSession)
                .where(
                    ConnectSession.account_id == account_id,
                    ConnectSession.status == SessionStatus.pending,
                )
                .order_by(ConnectSession.created_at)
            )
            return list(result.scalars().all())

    async def claim_session(self, session_id: str, account_id: str) -> ConnectSession | None:
        """Atomically transition pending → active (CAS). Returns None if not claimable."""
        async with self._session_factory() as session, session.begin():
            result = await session.execute(
                update(ConnectSession)
                .where(
                    ConnectSession.id == session_id,
                    ConnectSession.account_id == account_id,
                    ConnectSession.status == SessionStatus.pending,
                )
                .values(status=SessionStatus.active)
            )
            if not cast(CursorResult[Any], result).rowcount:
                return None
        return await self.get_session(session_id)

    async def list_for_account(self, account_id: str) -> list[ConnectSession]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ConnectSession)
                .where(ConnectSession.account_id == account_id)
                .order_by(ConnectSession.created_at.desc())
            )
            return list(result.scalars().all())

    async def set_status(
        self,
        session_id: str,
        status: SessionStatus,
        *,
        credential_id: str | None = None,
        error_message: str | None = None,
        extra_values: dict[str, Any] | None = None,
    ) -> ConnectSession | None:
        values: dict[str, object] = {"status": status}
        if credential_id is not None:
            values["credential_id"] = credential_id
        if error_message is not None:
            values["error_message"] = error_message
        if extra_values:
            values.update(extra_values)
        async with self._session_factory() as session:
            await session.execute(
                update(ConnectSession).where(ConnectSession.id == session_id).values(**values)
            )
            await session.commit()
        return await self.get_session(session_id)

    async def mark_takeover_started(
        self,
        session_id: str,
        *,
        started_at: datetime,
    ) -> ConnectSession | None:
        return await self.set_status(
            session_id,
            SessionStatus.active,
            extra_values={"takeover_started_at": started_at},
        )

    async def mark_takeover_completed(
        self,
        session_id: str,
        *,
        closed_at: datetime,
    ) -> ConnectSession | None:
        return await self.set_status(
            session_id,
            SessionStatus.active,
            extra_values={"takeover_closed_at": closed_at},
        )

    async def save_profile_metadata(
        self,
        session_id: str,
        *,
        profile_ref: str,
        storage_key: str,
        checksum_sha256: str,
        size_bytes: int,
        key_version: str,
        completed_at: datetime,
    ) -> ConnectSession | None:
        return await self.set_status(
            session_id,
            SessionStatus.completed,
            extra_values={
                "profile_ref": profile_ref,
                "profile_storage_key": storage_key,
                "profile_checksum_sha256": checksum_sha256,
                "profile_size_bytes": size_bytes,
                "profile_key_version": key_version,
                "takeover_closed_at": completed_at,
                "completed_at": completed_at,
            },
        )

    async def save_profile_snapshot(
        self,
        profile_ref: str,
        account_id: str,
        *,
        storage_key: str,
        checksum_sha256: str,
        size_bytes: int,
        key_version: str,
    ) -> ConnectSession | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(ConnectSession).where(
                    ConnectSession.profile_ref == profile_ref,
                    ConnectSession.account_id == account_id,
                    ConnectSession.status == SessionStatus.completed,
                )
            )
            row = result.scalar_one_or_none()
            if row is None:
                return None
            row.profile_storage_key = storage_key
            row.profile_checksum_sha256 = checksum_sha256
            row.profile_size_bytes = size_bytes
            row.profile_key_version = key_version
            await session.commit()
            await session.refresh(row)
            return row
