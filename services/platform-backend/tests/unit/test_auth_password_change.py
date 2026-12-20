"""Signed-in password change — the properties that make it safe.

Distinct from the reset flow: identity is already proven by the session, so the
CURRENT password is the second factor. What is locked in here:
  * the current password must actually verify, or a stolen session is enough to
    lock the real owner out of their account;
  * the stored value is a hash, never the plaintext, and it verifies afterwards;
  * a social-login account with no password_hash cannot have one grafted on by
    guessing an empty current password.
"""

from __future__ import annotations

from typing import cast

import pytest

from repkate_backend.core.config import Settings
from repkate_backend.modules.user_service.exceptions import (
    InvalidCredentialsError,
    UserNotFoundError,
)
from repkate_backend.modules.user_service.models import User
from repkate_backend.modules.user_service.repository import AuthRepository
from repkate_backend.modules.user_service.schemas import PasswordChangeRequest
from repkate_backend.modules.user_service.service import AuthService


class FakeUserRepo:
    """Minimal repo backing change_password."""

    def __init__(self, user: User | None) -> None:
        self._user = user
        self.password_hashes: list[tuple[str, str]] = []

    async def get_user_by_id(self, user_id: str, load_profile: bool = False) -> User | None:
        return self._user

    async def set_user_password_hash(self, user_id: str, password_hash: str) -> None:
        self.password_hashes.append((user_id, password_hash))


def _service(user: User | None) -> tuple[AuthService, FakeUserRepo]:
    repo = FakeUserRepo(user)
    service = AuthService(cast(AuthRepository, repo), Settings())
    return service, repo


def _user_with_password(service: AuthService, plain: str) -> User:
    user = User()
    user.id = "usr_change"
    user.password_hash = service._hash_password(plain)
    user.is_active = True
    return user


@pytest.mark.asyncio
async def test_change_stores_a_verifying_hash_of_the_new_password() -> None:
    service, _ = _service(None)
    user = _user_with_password(service, "old-password-123")
    service, repo = _service(user)

    await service.change_password(
        "usr_change",
        PasswordChangeRequest(
            current_password="old-password-123", new_password="brand-new-password"
        ),
    )

    assert len(repo.password_hashes) == 1
    user_id, new_hash = repo.password_hashes[0]
    assert user_id == "usr_change"
    assert "brand-new-password" not in new_hash, "never store the plaintext"
    assert service._verify_password("brand-new-password", new_hash)


@pytest.mark.asyncio
async def test_wrong_current_password_changes_nothing() -> None:
    """A session alone must not be enough — otherwise stealing one locks the
    owner out permanently."""
    service, _ = _service(None)
    user = _user_with_password(service, "old-password-123")
    service, repo = _service(user)

    with pytest.raises(InvalidCredentialsError):
        await service.change_password(
            "usr_change",
            PasswordChangeRequest(
                current_password="not-the-password", new_password="brand-new-password"
            ),
        )

    assert repo.password_hashes == []


@pytest.mark.asyncio
async def test_account_without_a_password_cannot_have_one_grafted_on() -> None:
    """Social-login accounts deliberately have no password_hash."""
    user = User()
    user.id = "usr_social"
    user.password_hash = None
    user.is_active = True
    service, repo = _service(user)

    with pytest.raises(InvalidCredentialsError):
        await service.change_password(
            "usr_social",
            # The schema forbids an empty string, so this is the closest an
            # attacker gets: any guess at all against an account that has no
            # password to guess.
            PasswordChangeRequest(
                current_password="anything", new_password="brand-new-password"
            ),
        )

    assert repo.password_hashes == []


@pytest.mark.asyncio
async def test_unknown_user_is_not_found() -> None:
    service, repo = _service(None)

    with pytest.raises(UserNotFoundError):
        await service.change_password(
            "usr_missing",
            PasswordChangeRequest(current_password="x", new_password="brand-new-password"),
        )

    assert repo.password_hashes == []
