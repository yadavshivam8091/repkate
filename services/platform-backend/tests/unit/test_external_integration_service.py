from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from repkate_backend.modules.integration_service import IntegrationReadinessService
from repkate_backend.modules.integration_service.guided_login import (
    ConnectSessionOut,
    SessionStatus,
)
from repkate_backend.modules.integration_service.vault import (
    CredentialOut,
    CredentialType,
)


class FakeCredentialsService:
    def __init__(self, credentials: list[CredentialOut]) -> None:
        self.calls: list[str] = []
        self._credentials = credentials

    async def list_credentials(self, account_id: str) -> list[CredentialOut]:
        self.calls.append(account_id)
        return self._credentials


class FakeGuidedLoginService:
    def __init__(self, sessions: list[ConnectSessionOut]) -> None:
        self.calls: list[str] = []
        self._sessions = sessions

    async def list_sessions(self, account_id: str) -> list[ConnectSessionOut]:
        self.calls.append(account_id)
        return self._sessions


def make_credential(
    *,
    id: str = "cred_123",
    name: str = "GST Portal",
    credential_type: CredentialType = CredentialType.portal,
) -> CredentialOut:
    now = datetime.now(UTC)
    return CredentialOut(
        id=id,
        account_id="acct_123",
        name=name,
        credential_type=credential_type,
        key_version="env:1",
        last_rotated_at=None,
        created_at=now,
        updated_at=now,
    )


def make_session(
    *,
    portal_name: str = "GST Portal",
    status: SessionStatus = SessionStatus.completed,
    credential_id: str | None = "cred_123",
) -> ConnectSessionOut:
    now = datetime.now(UTC)
    return ConnectSessionOut(
        id="gls_123",
        account_id="acct_123",
        portal_name=portal_name,
        credential_name="GST Portal",
        session_token="test-token",
        status=status,
        credential_id=credential_id,
        expires_at=now + timedelta(minutes=30),
        error_message=None,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.asyncio
async def test_readiness_returns_opaque_credential_and_profile_refs() -> None:
    credentials = FakeCredentialsService([make_credential()])
    guided_login = FakeGuidedLoginService([make_session()])
    service = IntegrationReadinessService(credentials, guided_login)

    result = await service.get_readiness("acct_123")

    assert credentials.calls == ["acct_123"]
    assert guided_login.calls == ["acct_123"]
    assert result.account_id == "acct_123"
    assert "credential_ref:cred_123" in result.credential_refs
    assert "credential_ref:gst_portal" in result.credential_refs
    assert "profile_ref:gst_portal" in result.profile_refs
    assert "profile_ref:gst" in result.profile_refs


@pytest.mark.asyncio
async def test_readiness_ignores_incomplete_guided_login_profiles() -> None:
    service = IntegrationReadinessService(
        FakeCredentialsService([]),
        FakeGuidedLoginService([make_session(status=SessionStatus.pending)]),
    )

    result = await service.get_readiness("acct_123")

    assert result.profile_refs == []


@pytest.mark.asyncio
async def test_readiness_maps_oauth_credentials_to_integration_refs() -> None:
    service = IntegrationReadinessService(
        FakeCredentialsService(
            [
                make_credential(
                    id="cred_slack",
                    name="Slack Workspace",
                    credential_type=CredentialType.oauth_token,
                )
            ]
        ),
        FakeGuidedLoginService([]),
    )

    result = await service.get_readiness("acct_123")

    assert "credential_ref:slack_workspace" in result.credential_refs
    assert "integration_ref:slack_workspace" in result.integration_refs
