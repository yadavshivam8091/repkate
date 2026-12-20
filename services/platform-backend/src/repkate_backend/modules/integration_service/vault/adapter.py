"""The secrets adapter — Fernet symmetric encryption from a single env key. One adapter, not a swap-by-config family. The other three that used to live here"""

from __future__ import annotations

import base64
from typing import TYPE_CHECKING

from cryptography.fernet import Fernet, InvalidToken

from .service import SecretsBackendError

if TYPE_CHECKING:
    from repkate_backend.core.config import Settings

_BACKEND = "env"
_KEY_VERSION = "1"


def _encode_ref(ciphertext: bytes) -> str:
    """Pack backend tag + key version + ciphertext into a storable ref string.

    Format: ``<backend>:<key_version>:<base64url_ciphertext>``
    """
    return f"{_BACKEND}:{_KEY_VERSION}:{base64.urlsafe_b64encode(ciphertext).decode()}"


def _decode_ref(ref: str) -> bytes:
    parts = ref.split(":", 2)
    if len(parts) != 3:
        raise ValueError(f"Malformed ciphertext ref (expected 3 parts): {ref!r}")
    return base64.urlsafe_b64decode(parts[2])


class SecretsAdapter:
    """SecretsPort backed by a single Fernet key from the environment."""

    def __init__(self, key: str) -> None:
        try:
            self._fernet = Fernet(key.encode() if isinstance(key, str) else key)
        except Exception as exc:
            raise SecretsBackendError(
                "SECRETS_ENCRYPTION_KEY is not a valid Fernet key. "
                'Generate one with: python -c "from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"'
            ) from exc

    async def encrypt(self, plaintext: bytes, *, key_id: str | None = None) -> str:
        return _encode_ref(self._fernet.encrypt(plaintext))

    async def decrypt(self, ciphertext_ref: str) -> bytes:
        try:
            token_bytes = _decode_ref(ciphertext_ref)
            return self._fernet.decrypt(token_bytes)
        except InvalidToken as exc:
            raise SecretsBackendError("Credential decryption failed: invalid token") from exc
        except ValueError as exc:
            raise SecretsBackendError(f"Credential decryption failed: {exc}") from exc

    async def rotate(self, ciphertext_ref: str) -> str:
        plaintext = await self.decrypt(ciphertext_ref)
        return await self.encrypt(plaintext)

    @classmethod
    def from_settings(cls, settings: Settings) -> SecretsAdapter:
        key = getattr(settings, "secrets_encryption_key", "")
        if not key:
            raise SecretsBackendError("SECRETS_ENCRYPTION_KEY env var is required")
        return cls(key)
