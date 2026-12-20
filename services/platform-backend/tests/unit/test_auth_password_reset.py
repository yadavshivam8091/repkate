"""Password reset — challenge issue/confirm, and the properties that matter.

The flow is stateless: `start` returns a signed challenge JWT carrying a hash of
a 6-digit code that is emailed separately, and `confirm` re-derives that hash.
No table, no server-side code store.

What is locked in here is the security shape, not the happy path alone:
  * an unknown email still gets a well-formed challenge (no enumeration oracle)
    but one that can never be confirmed;
  * social-login accounts (no password_hash) are treated as unknown, so a reset
    cannot graft a password onto an account that deliberately has none;
  * confirming revokes every refresh token, or a user resetting BECAUSE they
    were compromised leaves the attacker's session alive;
  * an email-verification challenge cannot be replayed as a reset.
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from repkate_backend.core.config import Settings
from repkate_backend.modules.user_service.exceptions import InvalidCredentialsError
from repkate_backend.modules.user_service.models import User
from repkate_backend.modules.user_service.repository import AuthRepository
from repkate_backend.modules.user_service.schemas import (
    EmailVerificationStartRequest,
    PasswordResetConfirmRequest,
    PasswordResetStartRequest,
)
from repkate_backend.modules.user_service.service import AuthService


class FakeResetRepo:
    """Minimal repo backing start/confirm_password_reset."""

    def __init__(self, user: User | None) -> None:
        self._user = user
        self.password_hashes: list[tuple[str, str]] = []
        self.revoked_user_ids: list[str] = []

    async def get_user_by_email(self, email: str) -> User | None:
        return self._user

    async def get_account_by_email(self, email: str) -> None:
        # Only reached by start_email_verification, which the replay test uses
        # to mint a rival challenge. None = "no account", its happy path.
        return None

    async def set_user_password_hash(self, user_id: str, password_hash: str) -> None:
        self.password_hashes.append((user_id, password_hash))

    async def revoke_all_user_refresh_tokens(self, user_id: str) -> None:
        self.revoked_user_ids.append(user_id)


def _user(*, password_hash: str | None = "argon2:existing", is_active: bool = True) -> User:
    user = User()
    user.id = "usr_reset"
    user.password_hash = password_hash
    user.is_active = is_active
    return user


def _service(user: User | None) -> tuple[AuthService, FakeResetRepo]:
    repo = FakeResetRepo(user)
    service = AuthService(cast(AuthRepository, repo), Settings())
    return service, repo


async def _start(service: AuthService, email: str) -> tuple[Any, str | None]:
    return await service.start_password_reset(PasswordResetStartRequest(email=email))


@pytest.mark.asyncio
async def test_reset_sets_new_hash_and_kills_every_session() -> None:
    service, repo = _service(_user())
    challenge, code = await _start(service, "user@example.com")
    assert code is not None

    await service.confirm_password_reset(
        PasswordResetConfirmRequest(
            email="user@example.com",
            code=code,
            reset_token=challenge.reset_token,
            new_password="a-brand-new-password",
        )
    )

    assert len(repo.password_hashes) == 1
    user_id, new_hash = repo.password_hashes[0]
    assert user_id == "usr_reset"
    # Stored hashed, never in the clear, and actually verifies.
    assert "a-brand-new-password" not in new_hash
    assert service._verify_password("a-brand-new-password", new_hash)
    assert repo.revoked_user_ids == ["usr_reset"]


@pytest.mark.asyncio
async def test_unknown_email_gets_a_challenge_that_cannot_be_confirmed() -> None:
    """No enumeration oracle: same 202 shape, but nothing is sent and no code works."""
    service, repo = _service(None)
    challenge, code = await _start(service, "nobody@example.com")

    assert code is None, "nothing may be emailed for an address with no account"
    assert challenge.reset_token, "the response must still look like a real start"

    # Even the code an attacker would guess from the known generator cannot work.
    for guess in ("000000", "123456", "999999"):
        with pytest.raises(InvalidCredentialsError):
            await service.confirm_password_reset(
                PasswordResetConfirmRequest(
                    email="nobody@example.com",
                    code=guess,
                    reset_token=challenge.reset_token,
                    new_password="does-not-matter",
                )
            )
    assert repo.password_hashes == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user",
    [
        pytest.param(_user(password_hash=None), id="social-login-only"),
        pytest.param(_user(is_active=False), id="deactivated"),
    ],
)
async def test_undeliverable_accounts_are_treated_as_unknown(user: User) -> None:
    service, repo = _service(user)
    _challenge, code = await _start(service, "user@example.com")
    assert code is None
    assert repo.password_hashes == []


@pytest.mark.asyncio
async def test_wrong_code_is_rejected() -> None:
    service, repo = _service(_user())
    challenge, code = await _start(service, "user@example.com")
    assert code is not None
    wrong = "000000" if code != "000000" else "111111"

    with pytest.raises(InvalidCredentialsError):
        await service.confirm_password_reset(
            PasswordResetConfirmRequest(
                email="user@example.com",
                code=wrong,
                reset_token=challenge.reset_token,
                new_password="a-brand-new-password",
            )
        )
    assert repo.password_hashes == []


@pytest.mark.asyncio
async def test_challenge_is_bound_to_the_email_it_was_issued_for() -> None:
    service, repo = _service(_user())
    challenge, code = await _start(service, "user@example.com")
    assert code is not None

    with pytest.raises(InvalidCredentialsError):
        await service.confirm_password_reset(
            PasswordResetConfirmRequest(
                email="someone-else@example.com",
                code=code,
                reset_token=challenge.reset_token,
                new_password="a-brand-new-password",
            )
        )
    assert repo.password_hashes == []


@pytest.mark.asyncio
async def test_email_verification_challenge_cannot_be_replayed_as_a_reset() -> None:
    """Both flows mint a signed code challenge; the `type` claim keeps them apart."""
    service, repo = _service(_user())
    verification, code = await service.start_email_verification(
        EmailVerificationStartRequest(email="user@example.com")
    )

    with pytest.raises(InvalidCredentialsError):
        await service.confirm_password_reset(
            PasswordResetConfirmRequest(
                email="user@example.com",
                code=code,
                reset_token=verification.verification_token,
                new_password="a-brand-new-password",
            )
        )
    assert repo.password_hashes == []
