"""Focused notification delivery, retry, idempotency, and API tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from repkate_backend.common.ids import new_id
from repkate_backend.modules.notification_service import (
    FakeNotificationProvider,
    NotificationChannel,
    NotificationDeliveryCreate,
    NotificationDeliveryOut,
    NotificationDeliveryStatus,
    NotificationProviderPort,
    NotificationService,
)
from repkate_backend.modules.notification_service.models import (
    NotificationDelivery,
    NotificationDeliveryAttempt,
    NotificationNotFoundError,
    NotificationProviderError,
    NotificationRetryNotAllowedError,
)
from repkate_backend.modules.notification_service.repository import (
    NotificationRepository,
)
from repkate_backend.modules.notification_service.router import router
from repkate_backend.modules.user_service.dependencies import (
    AuthClaims,
    get_current_user,
)


class FakeNotificationRepository:
    """In-memory repository matching the notification persistence contract."""

    def __init__(self) -> None:
        self.deliveries: dict[str, NotificationDelivery] = {}
        self.by_key: dict[tuple[str, str], str] = {}

    async def get_or_create_delivery(
        self,
        *,
        account_id: str,
        workflow_run_id: str | None,
        channel: NotificationChannel,
        recipient: str,
        template_key: str,
        payload_json: dict[str, Any],
        workflow_output_ids: list[str],
        idempotency_key: str,
        queued_at: datetime,
    ) -> tuple[NotificationDelivery, bool]:
        key = (account_id, idempotency_key)
        existing_id = self.by_key.get(key)
        if existing_id is not None:
            return self.deliveries[existing_id], False
        delivery = NotificationDelivery(
            id=new_id("notification"),
            account_id=account_id,
            workflow_run_id=workflow_run_id,
            channel=channel,
            recipient=recipient,
            template_key=template_key,
            payload_json=payload_json,
            workflow_output_ids_json=workflow_output_ids,
            idempotency_key=idempotency_key,
            status=NotificationDeliveryStatus.queued,
            attempt_count=0,
            queued_at=queued_at,
        )
        delivery.created_at = queued_at
        delivery.updated_at = queued_at
        delivery.attempts = []
        self.deliveries[delivery.id] = delivery
        self.by_key[key] = delivery.id
        return delivery, True

    async def get_delivery(
        self,
        notification_id: str,
        *,
        account_id: str,
    ) -> NotificationDelivery | None:
        delivery = self.deliveries.get(notification_id)
        if delivery is None or delivery.account_id != account_id:
            return None
        return delivery

    async def list_deliveries(
        self,
        account_id: str,
        *,
        channel: NotificationChannel | None = None,
        status: NotificationDeliveryStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[NotificationDelivery]:
        rows = [row for row in self.deliveries.values() if row.account_id == account_id]
        if channel is not None:
            rows = [row for row in rows if row.channel == channel]
        if status is not None:
            rows = [row for row in rows if row.status == status]
        return rows[offset : offset + limit]

    async def start_attempt(
        self,
        notification_id: str,
        *,
        account_id: str,
        started_at: datetime,
        max_attempts: int,
    ) -> NotificationDeliveryAttempt | None:
        delivery = await self.get_delivery(notification_id, account_id=account_id)
        if (
            delivery is None
            or delivery.status
            not in {
                NotificationDeliveryStatus.queued,
                NotificationDeliveryStatus.retrying,
            }
            or delivery.attempt_count >= max_attempts
        ):
            return None
        attempt_number = delivery.attempt_count + 1
        attempt = NotificationDeliveryAttempt(
            id=new_id("notification_attempt"),
            notification_id=delivery.id,
            account_id=account_id,
            attempt_number=attempt_number,
            status=NotificationDeliveryStatus.sending,
            retryable=False,
            started_at=started_at,
        )
        attempt.created_at = started_at
        attempt.updated_at = started_at
        delivery.status = NotificationDeliveryStatus.sending
        delivery.attempt_count = attempt_number
        delivery.last_attempt_at = started_at
        delivery.next_retry_at = None
        delivery.updated_at = started_at
        delivery.attempts.append(attempt)
        return attempt

    async def finish_attempt(
        self,
        notification_id: str,
        attempt_id: str,
        *,
        account_id: str,
        status: NotificationDeliveryStatus,
        completed_at: datetime,
        provider_message_reference: str | None,
        retryable: bool,
        error_code: str | None,
        error_message: str | None,
        next_retry_at: datetime | None,
    ) -> NotificationDelivery | None:
        delivery = await self.get_delivery(notification_id, account_id=account_id)
        if delivery is None:
            return None
        attempt = next((row for row in delivery.attempts if row.id == attempt_id), None)
        if attempt is None:
            return None
        attempt.status = status
        attempt.completed_at = completed_at
        attempt.provider_message_reference = provider_message_reference
        attempt.retryable = retryable
        attempt.error_code = error_code
        attempt.error_message = error_message
        attempt.updated_at = completed_at
        delivery.status = status
        delivery.provider_message_reference = provider_message_reference
        delivery.next_retry_at = next_retry_at
        delivery.last_error_code = error_code
        delivery.last_error_message = error_message
        delivery.updated_at = completed_at
        if status == NotificationDeliveryStatus.delivered:
            delivery.delivered_at = completed_at
            delivery.failed_at = None
        elif status == NotificationDeliveryStatus.failed:
            delivery.failed_at = completed_at
        return delivery


def make_service(
    provider: FakeNotificationProvider | None = None,
    *,
    max_attempts: int = 3,
) -> tuple[NotificationService, FakeNotificationRepository, FakeNotificationProvider]:
    repository = FakeNotificationRepository()
    selected_provider = provider or FakeNotificationProvider()
    service = NotificationService(
        cast(NotificationRepository, repository),
        cast(NotificationProviderPort, selected_provider),
        max_attempts=max_attempts,
    )
    return service, repository, selected_provider


def make_request(
    *,
    channel: NotificationChannel = NotificationChannel.whatsapp,
    recipient: str = "+14155552671",
    idempotency_key: str = "run_123.completed",
) -> NotificationDeliveryCreate:
    return NotificationDeliveryCreate(
        channel=channel,
        recipient=recipient,
        template_key="workflow_completed",
        payload_json={"run_id": "run_123", "summary": "Completed"},
        workflow_run_id="run_123",
        workflow_output_ids=["file_123"],
        idempotency_key=idempotency_key,
    )


@pytest.mark.parametrize(
    ("channel", "recipient"),
    [
        (NotificationChannel.email, "owner@example.com"),
        (NotificationChannel.whatsapp, "+14155552671"),
        (NotificationChannel.sms, "+14155552672"),
    ],
)
@pytest.mark.asyncio
async def test_fake_provider_delivers_all_supported_channels(
    channel: NotificationChannel,
    recipient: str,
) -> None:
    service, _, provider = make_service()

    result = await service.create_delivery(
        "acct_123",
        make_request(channel=channel, recipient=recipient),
    )

    assert result.status == NotificationDeliveryStatus.delivered
    assert result.attempt_count == 1
    assert result.provider_message_reference == f"fake:{channel.value}:{result.id}"
    assert result.workflow_output_ids == ["file_123"]
    assert len(result.attempts) == 1
    assert result.attempts[0].status == NotificationDeliveryStatus.delivered
    assert provider.sent[0].workflow_output_ids == ("file_123",)


@pytest.mark.asyncio
async def test_create_is_idempotent_per_account_and_does_not_resend() -> None:
    service, _, provider = make_service()
    request = make_request()

    first = await service.create_delivery("acct_123", request)
    second = await service.create_delivery("acct_123", request)
    other_account = await service.create_delivery("acct_456", request)

    assert first.id == second.id
    assert other_account.id != first.id
    assert len(provider.sent) == 2


@pytest.mark.asyncio
async def test_get_and_list_are_account_scoped() -> None:
    service, _, _ = make_service()
    created = await service.create_delivery("acct_123", make_request())
    await service.create_delivery(
        "acct_other",
        make_request(idempotency_key="other.completed"),
    )

    rows = await service.list_deliveries("acct_123")

    assert [row.id for row in rows] == [created.id]
    with pytest.raises(NotificationNotFoundError):
        await service.get_delivery("acct_other", created.id)


@pytest.mark.asyncio
async def test_transient_failure_is_sanitized_and_can_be_retried() -> None:
    provider = FakeNotificationProvider(
        [
            NotificationProviderError(
                "upstream_unavailable",
                "temporary outage token=raw-secret",
                retryable=True,
            )
        ]
    )
    service, _, _ = make_service(provider)

    first = await service.create_delivery("acct_123", make_request())
    retried = await service.retry_delivery("acct_123", first.id)

    assert first.status == NotificationDeliveryStatus.retrying
    assert first.next_retry_at is not None
    assert first.last_error_code == "upstream_unavailable"
    assert first.last_error_message == "temporary outage [REDACTED]"
    assert retried.status == NotificationDeliveryStatus.delivered
    assert retried.attempt_count == 2
    assert len(retried.attempts) == 2


@pytest.mark.asyncio
async def test_retry_budget_transitions_to_failed() -> None:
    failure = NotificationProviderError(
        "rate_limited",
        "Provider rate limit reached",
        retryable=True,
    )
    provider = FakeNotificationProvider([failure, failure, failure])
    service, _, _ = make_service(provider, max_attempts=3)

    first = await service.create_delivery("acct_123", make_request())
    second = await service.retry_delivery("acct_123", first.id)
    third = await service.retry_delivery("acct_123", first.id)

    assert first.status == NotificationDeliveryStatus.retrying
    assert second.status == NotificationDeliveryStatus.retrying
    assert third.status == NotificationDeliveryStatus.failed
    assert third.attempt_count == 3
    assert third.failed_at is not None
    with pytest.raises(NotificationRetryNotAllowedError):
        await service.retry_delivery("acct_123", first.id)


@pytest.mark.asyncio
async def test_permanent_failure_is_not_retried() -> None:
    provider = FakeNotificationProvider(
        [
            NotificationProviderError(
                "invalid_recipient",
                "Recipient rejected",
                retryable=False,
            )
        ]
    )
    service, _, _ = make_service(provider)

    result = await service.create_delivery("acct_123", make_request())

    assert result.status == NotificationDeliveryStatus.failed
    assert result.next_retry_at is None
    assert result.attempts[0].retryable is False


@pytest.mark.parametrize(
    "payload",
    [
        {"file_bytes": b"raw"},
        {"password": "secret"},
        {"nested": {"api_key": "secret"}},
    ],
)
def test_payload_rejects_bytes_and_raw_secrets(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        NotificationDeliveryCreate(
            channel=NotificationChannel.email,
            recipient="owner@example.com",
            template_key="workflow_completed",
            payload_json=payload,
            idempotency_key="idem_123",
        )


def test_payload_accepts_opaque_refs_and_requires_file_ids() -> None:
    request = NotificationDeliveryCreate(
        channel=NotificationChannel.email,
        recipient="owner@example.com",
        template_key="workflow_completed",
        payload_json={"credential_ref": "cred_123"},
        workflow_output_ids=["file_123"],
        idempotency_key="idem_123",
    )

    assert request.payload_json == {"credential_ref": "cred_123"}
    with pytest.raises(ValidationError):
        NotificationDeliveryCreate(
            channel=NotificationChannel.email,
            recipient="owner@example.com",
            template_key="workflow_completed",
            workflow_output_ids=["artifact_123"],
            idempotency_key="idem_123",
        )


class RecordingApiService:
    def __init__(self, response: NotificationDeliveryOut) -> None:
        self.response = response
        self.calls: list[tuple[str, str]] = []

    async def create_delivery(
        self,
        account_id: str,
        request: NotificationDeliveryCreate,
    ) -> NotificationDeliveryOut:
        self.calls.append(("create", account_id))
        return self.response

    async def list_deliveries(
        self,
        account_id: str,
        **kwargs: object,
    ) -> list[NotificationDeliveryOut]:
        self.calls.append(("list", account_id))
        return [self.response]

    async def get_delivery(
        self,
        account_id: str,
        notification_id: str,
    ) -> NotificationDeliveryOut:
        self.calls.append(("get", account_id))
        return self.response


def test_api_routes_use_authenticated_account_scope() -> None:
    now = datetime.now(UTC)
    response = NotificationDeliveryOut(
        id="ntf_123",
        account_id="acct_123",
        workflow_run_id="run_123",
        channel=NotificationChannel.email,
        recipient="owner@example.com",
        template_key="workflow_completed",
        payload_json={"run_id": "run_123"},
        workflow_output_ids=["file_123"],
        idempotency_key="idem_123",
        status=NotificationDeliveryStatus.delivered,
        provider_message_reference="fake:email:ntf_123",
        attempt_count=1,
        queued_at=now,
        last_attempt_at=now,
        next_retry_at=None,
        delivered_at=now,
        failed_at=None,
        last_error_code=None,
        last_error_message=None,
        attempts=[],
        created_at=now,
        updated_at=now,
    )
    service = RecordingApiService(response)
    app = FastAPI()
    app.state._notification_service = service
    app.dependency_overrides[get_current_user] = lambda: AuthClaims(
        user_id="usr_123",
        account_id="acct_123",
    )
    app.include_router(router)
    client = TestClient(app)

    created = client.post(
        "/api/v1/notifications",
        json={
            "channel": "email",
            "recipient": "owner@example.com",
            "template_key": "workflow_completed",
            "payload_json": {"run_id": "run_123"},
            "workflow_output_ids": ["file_123"],
            "idempotency_key": "idem_123",
        },
    )
    listed = client.get("/api/v1/notifications")
    fetched = client.get("/api/v1/notifications/ntf_123")

    assert created.status_code == 201
    assert listed.status_code == 200
    assert fetched.status_code == 200
    assert service.calls == [
        ("create", "acct_123"),
        ("list", "acct_123"),
        ("get", "acct_123"),
    ]
