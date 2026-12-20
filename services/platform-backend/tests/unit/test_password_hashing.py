from __future__ import annotations

from typing import Any, cast

from pwdlib.hashers.bcrypt import BcryptHasher

from repkate_backend.core.config import Settings
from repkate_backend.modules.user_service.repository import AuthRepository
from repkate_backend.modules.user_service.service import AuthService


def make_service() -> AuthService:
    return AuthService(cast(AuthRepository, cast(Any, object())), Settings())


def test_new_passwords_use_argon2_and_verify() -> None:
    service = make_service()

    hashed = service._hash_password("SmokePass123")

    assert hashed.startswith("$argon2id$")
    assert service._verify_password("SmokePass123", hashed) is True
    assert service._verify_password("wrong-password", hashed) is False


def test_legacy_bcrypt_hashes_still_verify() -> None:
    service = make_service()
    legacy_hash = BcryptHasher().hash("SmokePass123")

    assert service._verify_password("SmokePass123", legacy_hash) is True
