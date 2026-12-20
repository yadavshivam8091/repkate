"""Connect service tests."""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest

from repkate_backend.modules.integration_service.guided_login import (
    ConnectRepository,
    ConnectService,
    ConnectSession,
    ConnectSessionComplete,
    ConnectSessionCreate,
    ConnectSessionExpiredError,
    ConnectSessionNotFoundError,
    GuidedLoginProfileCompleteIn,
    SessionStatus,
)
from repkate_backend.modules.integration_service.vault import (
    CredentialOut,
    CredentialType,
)


class FakeConnectRepository:
    """In-memory connect repository for tests."""

    def __init__(self) -> None:
        self.sessions: dict[str, ConnectSession] = {}
        self.by_token: dict[str, ConnectSession] = {}

    async def create_session(
        self,
        *,
        id: str,
        account_id: str,
        portal_name: str,
        credential_name: str,
        session_token: str,
        expires_at: object,
    ) -> ConnectSession:
        now = datetime.now(UTC)
        session = ConnectSession(
            id=id,
            account_id=account_id,
            portal_name=portal_name,
            credential_name=credential_name,
            session_token=session_token,
            status=SessionStatus.pending,
            expires_at=expires_at,
            created_at=now,
            updated_at=now,
        )
        self.sessions[id] = session
        self.by_token[session_token] = session
        return session

    async def get_session(
        self, session_id: str, *, account_id: str | None = None
    ) -> ConnectSession | None:
        session = self.sessions.get(session_id)
        if session and (not account_id or session.account_id == account_id):
            return session
        return None

    async def get_by_token(self, session_token: str) -> ConnectSession | None:
        return self.by_token.get(session_token)

    async def list_for_account(self, account_id: str) -> list[ConnectSession]:
        return [s for s in self.sessions.values() if s.account_id == account_id]

    async def set_status(
        self,
        session_id: str,
        status: SessionStatus,
        *,
        credential_id: str | None = None,
        error_message: str | None = None,
        extra_values: dict[str, Any] | None = None,
    ) -> ConnectSession | None:
        session = self.sessions.get(session_id)
        if session:
            session.status = status
            if credential_id:
                session.credential_id = credential_id
            if error_message:
                session.error_message = error_message
            for key, value in (extra_values or {}).items():
                setattr(session, key, value)
        return session

    async def get_by_profile_ref(
        self, profile_ref: str, *, account_id: str | None = None
    ) -> ConnectSession | None:
        for session in self.sessions.values():
            if session.profile_ref == profile_ref and (
                account_id is None or session.account_id == account_id
            ):
                return session
        return None

    async def mark_takeover_started(
        self,
        session_id: str,
        *,
        started_at: datetime,
    ) -> ConnectSession | None:
        return await self.set_status(
            session_id,
            SessionStatus.active,
            extra_values={"takeover_started_at": started_at},
        )

    async def mark_takeover_completed(
        self,
        session_id: str,
        *,
        closed_at: datetime,
    ) -> ConnectSession | None:
        return await self.set_status(
            session_id,
            SessionStatus.active,
            extra_values={"takeover_closed_at": closed_at},
        )

    async def save_profile_metadata(
        self,
        session_id: str,
        *,
        profile_ref: str,
        storage_key: str,
        checksum_sha256: str,
        size_bytes: int,
        key_version: str,
        completed_at: datetime,
    ) -> ConnectSession | None:
        return await self.set_status(
            session_id,
            SessionStatus.completed,
            extra_values={
                "profile_ref": profile_ref,
                "profile_storage_key": storage_key,
                "profile_checksum_sha256": checksum_sha256,
                "profile_size_bytes": size_bytes,
                "profile_key_version": key_version,
                "takeover_closed_at": completed_at,
                "completed_at": completed_at,
            },
        )


class FakeCredentialsService:
    """Minimal fake credentials service for tests."""

    async def store(self, account_id: str, req: Any) -> CredentialOut:
        now = datetime.now(UTC)
        return CredentialOut(
            id="cred_123",
            account_id=account_id,
            name=req.name,
            credential_type=req.credential_type,
            key_version="1",
            last_rotated_at=None,
            created_at=now,
            updated_at=now,
        )


class FakeStorageService:
    """Minimal fake storage service for tests."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    async def store_opaque_object(
        self,
        *,
        namespace: str,
        data: bytes,
        filename: str,
        content_type: str | None = None,
    ) -> str:
        _ = content_type
        key = f"{namespace}/stored/{filename}"
        self.objects[key] = data
        return key

    async def get_opaque_object(self, storage_key: str) -> bytes:
        return self.objects[storage_key]


def make_service() -> tuple[
    ConnectService,
    FakeConnectRepository,
    FakeCredentialsService,
    FakeStorageService,
]:
    repo = FakeConnectRepository()
    creds = FakeCredentialsService()
    storage = FakeStorageService()
    service = ConnectService(
        cast(ConnectRepository, repo),
        cast(Any, creds),
        cast(Any, storage),
    )
    return service, repo, creds, storage


@pytest.mark.asyncio
async def test_start_session_creates_pending_session_with_token() -> None:
    service, repo, creds, _storage = make_service()

    result = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-gst-cred",
            credential_type=CredentialType.portal,
        ),
    )

    assert result.account_id == "acct_123"
    assert result.portal_name == "gst-portal"
    assert result.credential_name == "my-gst-cred"
    assert result.status == SessionStatus.pending
    assert result.session_token is not None
    assert len(result.session_token) > 20
    assert result.expires_at > datetime.now(UTC)


@pytest.mark.asyncio
async def test_get_session_returns_session() -> None:
    service, repo, creds, _storage = make_service()
    created = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )

    fetched = await service.get_session(created.id, "acct_123")

    assert fetched.id == created.id
    assert fetched.portal_name == "gst-portal"


@pytest.mark.asyncio
async def test_get_session_is_account_scoped() -> None:
    service, repo, creds, _storage = make_service()
    created = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )

    with pytest.raises(ConnectSessionNotFoundError):
        await service.get_session(created.id, "acct_other")


@pytest.mark.asyncio
async def test_list_sessions_returns_account_sessions() -> None:
    service, repo, creds, _storage = make_service()
    session1 = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="cred1",
            credential_type=CredentialType.portal,
        ),
    )
    session2 = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="other-portal",
            credential_name="cred2",
            credential_type=CredentialType.api_key,
        ),
    )

    results = await service.list_sessions("acct_123")

    assert len(results) == 2
    assert {r.id for r in results} == {session1.id, session2.id}


@pytest.mark.asyncio
async def test_complete_session_stores_credential_and_links() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )

    completed = await service.complete_session(
        session.id,
        "acct_123",
        ConnectSessionComplete(secret="username:password"),
    )

    assert completed.status == SessionStatus.completed
    assert completed.credential_id == "cred_123"


@pytest.mark.asyncio
async def test_complete_session_rejects_if_expired() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )
    expired_session = repo.sessions[session.id]
    expired_session.expires_at = datetime.now(UTC) - timedelta(minutes=1)

    with pytest.raises(ConnectSessionExpiredError):
        await service.complete_session(
            session.id,
            "acct_123",
            ConnectSessionComplete(secret="username:password"),
        )


@pytest.mark.asyncio
async def test_fail_session_sets_failed_status_with_reason() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )

    failed = await service.fail_session(
        session.id,
        "acct_123",
        "Login timeout after 5 minutes",
    )

    assert failed.status == SessionStatus.failed
    assert failed.error_message == "Login timeout after 5 minutes"


@pytest.mark.asyncio
async def test_expire_session_sets_expired_status() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )

    await service.expire_session(session.id, "acct_123")

    expired = await service.get_session(session.id, "acct_123")
    assert expired.status == SessionStatus.expired


@pytest.mark.asyncio
async def test_complete_session_raises_if_not_found() -> None:
    service, repo, creds, _storage = make_service()

    with pytest.raises(ConnectSessionNotFoundError):
        await service.complete_session(
            "conn_nonexistent",
            "acct_123",
            ConnectSessionComplete(secret="test"),
        )


@pytest.mark.asyncio
async def test_complete_session_rejects_if_already_completed() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )
    await service.complete_session(
        session.id,
        "acct_123",
        ConnectSessionComplete(secret="secret1"),
    )

    with pytest.raises(ConnectSessionExpiredError):
        await service.complete_session(
            session.id,
            "acct_123",
            ConnectSessionComplete(secret="secret2"),
        )


@pytest.mark.asyncio
async def test_runtime_setup_command_is_account_scoped_and_contains_no_secret_fields() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )

    command = await service.runtime_setup_command(
        session.id,
        "acct_123",
        workspace_root="/workspace",
    )

    dumped = command.model_dump(mode="json")
    assert command.session_id == session.id
    assert command.profile_dir == f"/workspace/acct_123/guided-login/{session.id}/profile"
    assert "secret" not in str(dumped).lower()
    assert "encrypted_bundle" not in str(dumped).lower()


@pytest.mark.asyncio
async def test_runtime_start_takeover_is_idempotent() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )

    first = await service.runtime_start_takeover(session.id, "acct_123")
    second = await service.runtime_start_takeover(session.id, "acct_123")

    assert first.status == SessionStatus.active
    assert second.status == SessionStatus.active
    assert second.takeover_started_at == first.takeover_started_at


@pytest.mark.asyncio
async def test_complete_takeover_requires_started_takeover() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )

    with pytest.raises(ConnectSessionExpiredError, match="Manual takeover has not started"):
        await service.complete_takeover(session.id, "acct_123")


@pytest.mark.asyncio
async def test_complete_takeover_is_account_scoped_and_idempotent() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )
    await service.runtime_start_takeover(session.id, "acct_123")

    with pytest.raises(ConnectSessionNotFoundError):
        await service.complete_takeover(session.id, "acct_other")

    first = await service.complete_takeover(session.id, "acct_123")
    second = await service.complete_takeover(session.id, "acct_123")

    assert first.status == SessionStatus.active
    assert first.takeover_closed_at is not None
    assert second.takeover_closed_at == first.takeover_closed_at


@pytest.mark.asyncio
async def test_runtime_takeover_status_reflects_user_completion() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )
    await service.runtime_start_takeover(session.id, "acct_123")

    waiting = await service.runtime_takeover_status(session.id, "acct_123")
    await service.complete_takeover(session.id, "acct_123")
    completed = await service.runtime_takeover_status(session.id, "acct_123")

    assert waiting.takeover_closed_at is None
    assert completed.status == SessionStatus.active
    assert completed.takeover_closed_at is not None


@pytest.mark.asyncio
async def test_runtime_complete_profile_stores_encrypted_bundle_and_returns_only_ref() -> None:
    service, repo, creds, storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )
    await service.runtime_start_takeover(session.id, "acct_123")
    await service.complete_takeover(session.id, "acct_123")
    encrypted_bundle = b"encrypted-profile-bytes"
    checksum = hashlib.sha256(encrypted_bundle).hexdigest()

    saved = await service.runtime_complete_profile(
        session.id,
        "acct_123",
        GuidedLoginProfileCompleteIn(
            encrypted_bundle_b64=base64.b64encode(encrypted_bundle).decode("ascii"),
            checksum_sha256=checksum,
            key_version="local:1",
        ),
    )

    assert saved.status == SessionStatus.completed
    assert saved.profile_ref.startswith("prof_")
    assert saved.checksum_sha256 == checksum
    assert list(storage.objects.values()) == [encrypted_bundle]
    assert "encrypted-profile-bytes" not in saved.model_dump_json()


@pytest.mark.asyncio
async def test_runtime_complete_profile_requires_user_takeover_completion() -> None:
    service, repo, creds, storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )
    await service.runtime_start_takeover(session.id, "acct_123")
    encrypted_bundle = b"encrypted-profile-bytes"
    checksum = hashlib.sha256(encrypted_bundle).hexdigest()

    with pytest.raises(ConnectSessionExpiredError, match="Manual takeover is not complete"):
        await service.runtime_complete_profile(
            session.id,
            "acct_123",
            GuidedLoginProfileCompleteIn(
                encrypted_bundle_b64=base64.b64encode(encrypted_bundle).decode("ascii"),
                checksum_sha256=checksum,
                key_version="local:1",
            ),
        )

    assert storage.objects == {}


@pytest.mark.asyncio
async def test_runtime_lease_profile_returns_encrypted_bundle_for_same_account() -> None:
    service, repo, creds, _storage = make_service()
    session = await service.start_session(
        "acct_123",
        ConnectSessionCreate(
            portal_name="gst-portal",
            credential_name="my-cred",
            credential_type=CredentialType.portal,
        ),
    )
    encrypted_bundle = b"encrypted-profile-bytes"
    checksum = hashlib.sha256(encrypted_bundle).hexdigest()
    saved = await service.runtime_complete_profile(
        session.id,
        "acct_123",
        GuidedLoginProfileCompleteIn(
            encrypted_bundle_b64=base64.b64encode(encrypted_bundle).decode("ascii"),
            checksum_sha256=checksum,
            key_version="local:1",
        ),
    )

    lease = await service.runtime_lease_profile(saved.profile_ref, "acct_123")

    assert base64.b64decode(lease.encrypted_bundle_b64) == encrypted_bundle
    assert lease.profile_ref == saved.profile_ref
    with pytest.raises(ConnectSessionNotFoundError):
        await service.runtime_lease_profile(saved.profile_ref, "acct_other")
