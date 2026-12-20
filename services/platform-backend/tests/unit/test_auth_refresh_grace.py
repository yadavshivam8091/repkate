"""Refresh-token rotation grace window (concurrent-refresh tolerance).

Rotation is single-use, but browsers fire several requests at once near
access-token expiry, each refreshing with the SAME token. Without a grace window
the first rotation wins and the rest see "revoked" → forced logout. These tests
lock in: first use rotates; a reuse within the grace window reissues; a reuse
after the grace window (or of a long-revoked token) still fails.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest

from repkate_backend.core.config import Settings
from repkate_backend.modules.user_service.exceptions import (
    TokenExpiredError,
    TokenInvalidError,
)
from repkate_backend.modules.user_service.models import AccountStatus, User
from repkate_backend.modules.user_service.repository import AuthRepository
from repkate_backend.modules.user_service.service import AuthService


class FakeRefreshRepo:
    """Minimal repo backing AuthService.refresh_tokens."""

    def __init__(self, stored: SimpleNamespace | None, user: User) -> None:
        self._stored = stored
        self._user = user
        self.revoked_ids: list[str] = []
        self.created_tokens: list[dict[str, Any]] = []

    async def get_refresh_token_by_hash(self, token_hash: str) -> SimpleNamespace | None:
        return self._stored

    async def revoke_refresh_token(self, token_id: str) -> None:
        self.revoked_ids.append(token_id)

    async def get_user_by_id(self, user_id: str) -> User | None:
        return self._user

    async def create_refresh_token(self, **kwargs: Any) -> None:
        self.created_tokens.append(kwargs)

    async def get_membership(self, *args: Any, **kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(
            id="mbr_1",
            account_id="acct_1",
            account=SimpleNamespace(status=AccountStatus.active),
        )


def _user() -> User:
    return User(id="usr_1", email="u@example.com", is_active=True)


def _service(repo: FakeRefreshRepo, grace_seconds: int = 30) -> AuthService:
    settings = Settings(refresh_token_reuse_grace_seconds=grace_seconds)
    return AuthService(cast(AuthRepository, repo), settings)


def _stored(*, revoked_at: datetime | None, expires_in_days: int = 30) -> SimpleNamespace:
    return SimpleNamespace(
        id="rft_1",
        user_id="usr_1",
        expires_at=datetime.now(UTC) + timedelta(days=expires_in_days),
        revoked_at=revoked_at,
    )


@pytest.mark.asyncio
async def test_first_use_rotates_and_reissues() -> None:
    repo = FakeRefreshRepo(_stored(revoked_at=None), _user())
    service = _service(repo)

    pair = await service.refresh_tokens("raw-token")

    assert pair.access_token
    assert repo.revoked_ids == ["rft_1"]  # single-use: old token revoked
    assert repo.created_tokens  # new pair issued


@pytest.mark.asyncio
async def test_reuse_within_grace_window_reissues_without_re_revoking() -> None:
    just_revoked = datetime.now(UTC) - timedelta(seconds=5)
    repo = FakeRefreshRepo(_stored(revoked_at=just_revoked), _user())
    service = _service(repo, grace_seconds=30)

    pair = await service.refresh_tokens("raw-token")

    assert pair.access_token  # concurrent refresh tolerated
    assert repo.revoked_ids == []  # already revoked — not re-revoked
    assert repo.created_tokens


@pytest.mark.asyncio
async def test_reuse_after_grace_window_is_rejected() -> None:
    long_revoked = datetime.now(UTC) - timedelta(seconds=120)
    repo = FakeRefreshRepo(_stored(revoked_at=long_revoked), _user())
    service = _service(repo, grace_seconds=30)

    with pytest.raises(TokenInvalidError):
        await service.refresh_tokens("raw-token")


@pytest.mark.asyncio
async def test_unknown_token_is_rejected() -> None:
    repo = FakeRefreshRepo(None, _user())
    service = _service(repo)

    with pytest.raises(TokenInvalidError):
        await service.refresh_tokens("raw-token")


@pytest.mark.asyncio
async def test_expired_token_is_rejected_even_within_grace() -> None:
    # Revoked seconds ago but already past expiry → still rejected (expiry wins).
    stored = _stored(revoked_at=datetime.now(UTC) - timedelta(seconds=5), expires_in_days=-1)
    repo = FakeRefreshRepo(stored, _user())
    service = _service(repo)

    with pytest.raises(TokenExpiredError):
        await service.refresh_tokens("raw-token")
