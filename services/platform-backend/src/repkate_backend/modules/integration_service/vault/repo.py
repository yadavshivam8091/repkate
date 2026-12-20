"""Credential vault repository — data access for credential_ref + its bindings."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult

from repkate_backend.core.base import BaseRepository

from .model import CredentialRef, CredentialType, WorkflowCredentialBinding


class CredentialsRepository(BaseRepository):
    """Persistence for credential references (no secret material stored here)."""

    async def create(
        self,
        *,
        id: str,
        account_id: str,
        name: str,
        credential_type: CredentialType,
        ciphertext_ref: str,
        key_version: str,
    ) -> CredentialRef:
        async with self._session_factory() as session:
            ref = CredentialRef(
                id=id,
                account_id=account_id,
                name=name,
                credential_type=credential_type,
                ciphertext_ref=ciphertext_ref,
                key_version=key_version,
            )
            session.add(ref)
            await session.commit()
            await session.refresh(ref)
            return ref

    async def get_by_id(
        self, credential_id: str, *, account_id: str | None = None
    ) -> CredentialRef | None:
        async with self._session_factory() as session:
            stmt = select(CredentialRef).where(
                CredentialRef.id == credential_id,
                CredentialRef.is_active.is_(True),
            )
            if account_id is not None:
                stmt = stmt.where(CredentialRef.account_id == account_id)
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def list_by_account(
        self, account_id: str, *, limit: int = 100, offset: int = 0
    ) -> list[CredentialRef]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(CredentialRef)
                .where(
                    CredentialRef.account_id == account_id,
                    CredentialRef.is_active.is_(True),
                )
                .order_by(CredentialRef.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return list(result.scalars().all())

    async def deactivate(self, credential_id: str, account_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                update(CredentialRef)
                .where(
                    CredentialRef.id == credential_id,
                    CredentialRef.account_id == account_id,
                    CredentialRef.is_active.is_(True),
                )
                .values(is_active=False)
            )
            await session.commit()
            return bool(cast(CursorResult[tuple[()]], result).rowcount)

    async def update_ciphertext(
        self,
        credential_id: str,
        *,
        ciphertext_ref: str,
        key_version: str,
    ) -> CredentialRef | None:
        async with self._session_factory() as session:
            await session.execute(
                update(CredentialRef)
                .where(CredentialRef.id == credential_id)
                .values(
                    ciphertext_ref=ciphertext_ref,
                    key_version=key_version,
                    last_rotated_at=datetime.now(UTC),
                )
            )
            await session.commit()
        return await self.get_by_id(credential_id)

    async def create_binding(
        self, *, id: str, account_id: str, workflow_id: str, credential_id: str
    ) -> WorkflowCredentialBinding:
        async with self._session_factory() as session:
            row = WorkflowCredentialBinding(
                id=id,
                account_id=account_id,
                workflow_id=workflow_id,
                credential_id=credential_id,
                is_active=True,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row

    async def get_active_binding(
        self, workflow_id: str, credential_id: str, account_id: str
    ) -> WorkflowCredentialBinding | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowCredentialBinding).where(
                    WorkflowCredentialBinding.workflow_id == workflow_id,
                    WorkflowCredentialBinding.credential_id == credential_id,
                    WorkflowCredentialBinding.account_id == account_id,
                    WorkflowCredentialBinding.is_active.is_(True),
                )
            )
            return result.scalar_one_or_none()

    async def has_active_bindings(self, credential_id: str, account_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowCredentialBinding.id)
                .where(
                    WorkflowCredentialBinding.credential_id == credential_id,
                    WorkflowCredentialBinding.account_id == account_id,
                    WorkflowCredentialBinding.is_active.is_(True),
                )
                .limit(1)
            )
            return result.scalar_one_or_none() is not None

    async def list_workflow_bindings(
        self, workflow_id: str, account_id: str
    ) -> list[WorkflowCredentialBinding]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowCredentialBinding)
                .where(
                    WorkflowCredentialBinding.workflow_id == workflow_id,
                    WorkflowCredentialBinding.account_id == account_id,
                )
                .order_by(WorkflowCredentialBinding.created_at.asc())
            )
            return list(result.scalars().all())

    async def deactivate_binding(self, binding_id: str, account_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                update(WorkflowCredentialBinding)
                .where(
                    WorkflowCredentialBinding.id == binding_id,
                    WorkflowCredentialBinding.account_id == account_id,
                    WorkflowCredentialBinding.is_active.is_(True),
                )
                .values(is_active=False)
            )
            await session.commit()
            return bool(cast(CursorResult[tuple[()]], result).rowcount)
