"""Platform credential service — encrypts platform secrets before persistence."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.common.ids import ID_PREFIXES, new_id
from repkate_backend.core.base import BaseService

from .models import PlatformCredential
from .repository import PlatformCredentialRepository
from .schemas import PlatformCredentialCreate, PlatformCredentialOut

if TYPE_CHECKING:
    from ..vault.service import SecretsPort


ID_PREFIXES.setdefault("platform_credential", "pcred")


class PlatformCredentialService(BaseService):
    """Platform-level credential management + envelope crypto."""

    def __init__(
        self,
        repository: PlatformCredentialRepository,
        secrets: SecretsPort,
    ) -> None:
        self._repository = repository
        self._secrets = secrets

    async def list_credentials(self) -> list[PlatformCredentialOut]:
        rows = await self._repository.list_all()
        return [PlatformCredentialOut.model_validate(row) for row in rows]

    async def upsert_credential(
        self, req: PlatformCredentialCreate
    ) -> PlatformCredentialOut:
        encrypted_secret = await self._secrets.encrypt(req.secret.encode())
        _, key_version, _ = self._parse_ref(encrypted_secret)
        row = await self._repository.upsert(
            id=new_id("platform_credential"),
            name=req.name,
            provider_ref=req.provider_ref,
            credential_type=req.credential_type,
            encrypted_secret=encrypted_secret,
            key_version=key_version,
            description=req.description,
        )
        return PlatformCredentialOut.model_validate(row)

    async def delete_credential(self, credential_id: str) -> None:
        await self._repository.delete(credential_id)

    async def get_by_provider_ref(
        self, provider_ref: str
    ) -> PlatformCredentialOut | None:
        row = await self._repository.get_by_provider_ref(provider_ref)
        if row is None:
            return None
        return PlatformCredentialOut.model_validate(row)

    @staticmethod
    def _parse_ref(ref: str) -> tuple[str, str, str]:
        """Split ``backend:key_version:ciphertext`` into its three parts."""
        parts = ref.split(":", 2)
        if len(parts) != 3:
            raise ValueError(f"Malformed ciphertext ref: {ref!r}")
        return parts[0], parts[1], parts[2]

    def build_out(self, row: PlatformCredential) -> PlatformCredentialOut:
        return PlatformCredentialOut.model_validate(row)
