from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest

from repkate_backend.core.config import Settings
from repkate_backend.modules.user_service.exceptions import (
    AccountMembershipConflictError,
    InvitationEmailMismatchError,
)
from repkate_backend.modules.user_service.models import AccountStatus, InvitationStatus, User
from repkate_backend.modules.user_service.repository import AuthRepository
from repkate_backend.modules.user_service.service import AuthService


class FakeOAuthInviteRepository:
    def __init__(self, *, invitation_email: str = "invited@example.com") -> None:
        self.invitation = SimpleNamespace(
            id="invte_123",
            account_id="acct_123",
            email=invitation_email,
            role_id="role_member",
            status=InvitationStatus.pending,
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        self.accepted_oauth_kwargs: dict[str, Any] | None = None
        self.audit_events: list[dict[str, Any]] = []
        self.refresh_tokens: list[dict[str, Any]] = []
        self.existing_oauth_account: SimpleNamespace | None = None
        self.existing_user: User | None = None

    async def get_oauth_account(
        self, provider: str, provider_user_id: str
    ) -> SimpleNamespace | None:
        return self.existing_oauth_account

    async def get_user_by_id(self, user_id: str) -> User | None:
        return self.existing_user

    async def get_user_by_email(self, email: str) -> User | None:
        return self.existing_user

    async def get_invitation_by_hash(self, token_hash: str) -> SimpleNamespace:
        return self.invitation

    async def accept_invitation_with_user(
        self,
        invitation_id: str,
        user_kwargs: dict[str, Any],
        profile_kwargs: dict[str, Any],
        oauth_kwargs: dict[str, Any] | None = None,
    ) -> User:
        self.accepted_oauth_kwargs = oauth_kwargs
        return User(**user_kwargs)

    async def get_membership(
        self,
        user_id: str,
        *,
        active_only: bool = False,
        account_id: str | None = None,
        load_account: bool = False,
    ) -> SimpleNamespace:
        return SimpleNamespace(
            id="mbr_123",
            account_id="acct_123",
            account=SimpleNamespace(status=AccountStatus.active),
        )

    async def record_audit_event(self, **kwargs: Any) -> None:
        self.audit_events.append(kwargs)

    async def create_refresh_token(self, **kwargs: Any) -> None:
        self.refresh_tokens.append(kwargs)


def make_service(repo: FakeOAuthInviteRepository) -> AuthService:
    return AuthService(cast(AuthRepository, repo), Settings())


@pytest.mark.asyncio
async def test_oauth_invitation_accepts_matching_invited_email() -> None:
    repo = FakeOAuthInviteRepository()
    service = make_service(repo)

    token_pair = await service._login_or_register_oauth_user(
        "google",
        {
            "provider_user_id": "google-user-1",
            "email": "invited@example.com",
            "name": "Invited User",
            "email_verified": True,
        },
        invitation_token_hash="hashed-invitation-token",
    )

    assert token_pair.is_new_user is True
    assert repo.accepted_oauth_kwargs is not None
    assert repo.accepted_oauth_kwargs["provider"] == "google"
    assert repo.accepted_oauth_kwargs["provider_user_id"] == "google-user-1"
    assert repo.audit_events[0]["action"] == "invitation.accepted"
    assert repo.refresh_tokens


@pytest.mark.asyncio
async def test_oauth_invitation_rejects_wrong_provider_email() -> None:
    repo = FakeOAuthInviteRepository(invitation_email="invited@example.com")
    service = make_service(repo)

    with pytest.raises(InvitationEmailMismatchError):
        await service._login_or_register_oauth_user(
            "google",
            {
                "provider_user_id": "google-user-2",
                "email": "other@example.com",
                "name": "Other User",
            },
            invitation_token_hash="hashed-invitation-token",
        )

    assert repo.accepted_oauth_kwargs is None


@pytest.mark.asyncio
async def test_oauth_invitation_rejects_existing_identity() -> None:
    repo = FakeOAuthInviteRepository()
    repo.existing_oauth_account = SimpleNamespace(user_id="usr_existing")
    service = make_service(repo)

    with pytest.raises(AccountMembershipConflictError):
        await service._login_or_register_oauth_user(
            "google",
            {
                "provider_user_id": "google-user-3",
                "email": "invited@example.com",
            },
            invitation_token_hash="hashed-invitation-token",
        )

    assert repo.accepted_oauth_kwargs is None
