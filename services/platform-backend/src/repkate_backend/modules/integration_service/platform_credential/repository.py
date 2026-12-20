"""Platform credentials repository — data access for platform_credential."""

from __future__ import annotations

from sqlalchemy import delete, select

from repkate_backend.core.base import BaseRepository

from .models import PlatformCredential, PlatformCredentialType


class PlatformCredentialRepository(BaseRepository):
    """Persistence for platform-level credential references."""

    async def get_by_provider_ref(self, provider_ref: str) -> PlatformCredential | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(PlatformCredential).where(
                    PlatformCredential.provider_ref == provider_ref,
                    PlatformCredential.enabled.is_(True),
                )
            )
            return result.scalar_one_or_none()

    async def list_all(self) -> list[PlatformCredential]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(PlatformCredential).order_by(PlatformCredential.created_at.desc())
            )
            return list(result.scalars().all())

    async def upsert(
        self,
        *,
        id: str,
        name: str,
        provider_ref: str,
        credential_type: PlatformCredentialType,
        encrypted_secret: str,
        key_version: str,
        description: str,
    ) -> PlatformCredential:
        async with self._session_factory() as session:
            result = await session.execute(
                select(PlatformCredential).where(
                    PlatformCredential.provider_ref == provider_ref
                )
            )
            row = result.scalar_one_or_none()
            if row is None:
                row = PlatformCredential(
                    id=id,
                    name=name,
                    provider_ref=provider_ref,
                    credential_type=credential_type,
                    encrypted_secret=encrypted_secret,
                    key_version=key_version,
                    description=description,
                    enabled=True,
                )
                session.add(row)
            else:
                row.name = name
                row.credential_type = credential_type
                row.encrypted_secret = encrypted_secret
                row.key_version = key_version
                row.description = description
                row.enabled = True
            await session.commit()
            await session.refresh(row)
            return row

    async def delete(self, credential_id: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                delete(PlatformCredential).where(PlatformCredential.id == credential_id)
            )
            await session.commit()
