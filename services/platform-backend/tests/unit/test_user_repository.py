from __future__ import annotations

from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.common import pii_crypto
from repkate_backend.modules.user_service.access_models import MembershipRole
from repkate_backend.modules.user_service.models import Account, Membership, User
from repkate_backend.modules.user_service.repository import AuthRepository


class _FakeResult:
    """Stands in for the system-role lookup (registration resolves 'owner')."""

    def scalar_one_or_none(self) -> str:
        return "role_owner"


class FakeSession:
    def __init__(self) -> None:
        self.added: list[object] = []
        self.flush_snapshots: list[list[type[object]]] = []
        self.committed = False

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def add(self, value: object) -> None:
        self.added.append(value)

    async def execute(self, *args: object, **kwargs: object) -> _FakeResult:
        return _FakeResult()

    async def flush(self) -> None:
        self.flush_snapshots.append([type(value) for value in self.added])

    async def commit(self) -> None:
        self.committed = True


@pytest.mark.asyncio
async def test_registration_flushes_account_and_user_before_membership() -> None:
    session = FakeSession()
    repository = AuthRepository(
        cast(async_sessionmaker[AsyncSession], cast(Any, lambda: session))
    )

    await repository.create_account_with_user(
        {
            "id": "acct_123",
            "account_type": "individual",
            "email": "owner@example.com",
            "country": "IN",
        },
        {
            "id": "usr_123",
            "account_id": "acct_123",
            "email": "owner@example.com",
            "password_hash": "$argon2id$test",
        },
    )

    account = cast(Account, session.added[0])
    user = cast(User, session.added[1])
    assert session.flush_snapshots == [[Account], [Account, User]]
    # Registration now also assigns the owner role (MembershipRole row).
    assert [type(value) for value in session.added] == [
        Account,
        User,
        Membership,
        MembershipRole,
    ]
    assert account.email == "owner@example.com"
    assert account._email != "owner@example.com"
    assert account.email_hash == pii_crypto.hash_lookup("owner@example.com", normalizer="email")
    assert user.email == "owner@example.com"
    assert user._email != "owner@example.com"
    assert user.email_hash == pii_crypto.hash_lookup("owner@example.com", normalizer="email")
    assert session.committed is True
