"""Deterministic notification delivery orchestration."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import get_logger

from .models import (
    MAX_DELIVERY_ATTEMPTS,
    MAX_SANITIZED_ERROR_LENGTH,
    RETRY_BASE_DELAY_SECONDS,
    RETRY_MAX_DELAY_SECONDS,
    NotificationChannel,
    NotificationDelivery,
    NotificationDeliveryStatus,
    NotificationNotFoundError,
    NotificationProviderError,
    NotificationRetryNotAllowedError,
)
from .ports import NotificationProviderRequest
from .repository import NotificationRepository
from .schemas import (
    NotificationCallbackOut,
    NotificationDeliveryAttemptOut,
    NotificationDeliveryCreate,
    NotificationDeliveryOut,
)

if TYPE_CHECKING:
    from .ports import NotificationProviderPort


log = get_logger(__name__)

_REDACTION_PATTERNS = (
    re.compile(r"(?i)(token|password|secret|api[_-]?key)\s*[=:]\s*[^\s,;]+"),
    re.compile(r"(?i)bearer\s+[a-z0-9._~+/=-]+"),
)


class NotificationService(BaseService):
    """Persists, sends, and classifies retries for platform notifications."""

    def __init__(
        self,
        repository: NotificationRepository,
        provider: NotificationProviderPort,
        *,
        max_attempts: int = MAX_DELIVERY_ATTEMPTS,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._repository = repository
        self._provider = provider
        self._max_attempts = max_attempts

    async def send(
        self,
        account_id: str,
        *,
        channel: str,
        recipient: str,
        template_key: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> str:
        """Primitive-typed convenience send — the GENERIC entry point consumers use
        via a structural port (no import of this module's types needed). Returns the
        delivery id. Wraps :meth:`create_delivery`."""
        delivery = await self.create_delivery(
            account_id,
            NotificationDeliveryCreate(
                channel=NotificationChannel(channel),
                recipient=recipient,
                template_key=template_key,
                payload_json=payload,
                idempotency_key=idempotency_key,
            ),
        )
        return delivery.id

    async def create_delivery(
        self,
        account_id: str,
        request: NotificationDeliveryCreate,
    ) -> NotificationDeliveryOut:
        """Create one idempotent delivery and perform its first provider attempt."""
        queued_at = datetime.now(UTC)
        delivery, created = await self._repository.get_or_create_delivery(
            account_id=account_id,
            workflow_run_id=request.workflow_run_id,
            channel=request.channel,
            recipient=request.recipient,
            template_key=request.template_key,
            payload_json=request.payload_json,
            workflow_output_ids=request.workflow_output_ids,
            idempotency_key=request.idempotency_key,
            queued_at=queued_at,
        )
        if not created:
            log.info(
                "notification_delivery_deduplicated",
                account_id=account_id,
                notification_id=delivery.id,
                workflow_run_id=delivery.workflow_run_id,
                channel=delivery.channel.value,
                status=delivery.status.value,
            )
            return self._to_out(delivery)

        log.info(
            "notification_delivery_queued",
            account_id=account_id,
            notification_id=delivery.id,
            workflow_run_id=delivery.workflow_run_id,
            channel=delivery.channel.value,
        )
        return await self._attempt_delivery(delivery)

    async def get_delivery(
        self,
        account_id: str,
        notification_id: str,
    ) -> NotificationDeliveryOut:
        delivery = await self._repository.get_delivery(
            notification_id,
            account_id=account_id,
        )
        if delivery is None:
            raise NotificationNotFoundError(f"Notification '{notification_id}' not found")
        return self._to_out(delivery)

    async def send_transient_message(
        self,
        *,
        channel: str,
        recipient: str,
        template_key: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> str:
        """Primitive-typed twin of :meth:`send_transient` (pre-account, no durable
        row) — the structural-port entry point for consumers."""
        return await self.send_transient(
            NotificationDeliveryCreate(
                channel=NotificationChannel(channel),
                recipient=recipient,
                template_key=template_key,
                payload_json=payload,
                idempotency_key=idempotency_key,
            )
        )

    async def send_transient(self, request: NotificationDeliveryCreate) -> str:
        """Send a pre-account notification without creating a durable delivery row."""
        delivery_id = self._transient_delivery_id(request)
        result = await self._provider.send(
            NotificationProviderRequest(
                delivery_id=delivery_id,
                channel=request.channel,
                recipient=request.recipient,
                template_key=request.template_key,
                payload_json=request.payload_json,
                workflow_output_ids=tuple(request.workflow_output_ids),
            )
        )
        return result.message_reference or delivery_id

    async def list_deliveries(
        self,
        account_id: str,
        *,
        channel: NotificationChannel | None = None,
        status: NotificationDeliveryStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[NotificationDeliveryOut]:
        deliveries = await self._repository.list_deliveries(
            account_id,
            channel=channel,
            status=status,
            limit=limit,
            offset=offset,
        )
        return [self._to_out(delivery) for delivery in deliveries]

    async def retry_delivery(
        self,
        account_id: str,
        notification_id: str,
    ) -> NotificationDeliveryOut:
        """Perform one explicitly requested retry; scheduler wiring comes later."""
        delivery = await self._repository.get_delivery(
            notification_id,
            account_id=account_id,
        )
        if delivery is None:
            raise NotificationNotFoundError(f"Notification '{notification_id}' not found")
        if (
            delivery.status != NotificationDeliveryStatus.retrying
            or delivery.attempt_count >= self._max_attempts
        ):
            raise NotificationRetryNotAllowedError(
                f"Notification '{notification_id}' is not eligible for retry"
            )
        return await self._attempt_delivery(delivery)

    async def process_whatsapp_callback(
        self,
        body: bytes,
        signature: str,
        app_secret: str | None,
    ) -> NotificationCallbackOut:
        """Verify and reduce Meta WhatsApp delivery status callbacks."""
        if not app_secret:
            raise NotificationProviderError(
                "callback_not_configured",
                "WhatsApp callback verification is not configured",
                retryable=False,
            )
        expected = "sha256=" + hmac.new(
            app_secret.encode(), body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise NotificationProviderError(
                "invalid_callback_signature",
                "WhatsApp callback signature is invalid",
                retryable=False,
            )
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            raise NotificationProviderError(
                "invalid_callback_payload",
                "WhatsApp callback payload is invalid",
                retryable=False,
            ) from exc
        statuses = _whatsapp_statuses(payload)
        accepted = 0
        for message_ref, provider_status, error_code in statuses:
            status = _terminal_callback_status(provider_status)
            if status is None:
                continue
            updated = await self._repository.apply_provider_status(
                message_ref,
                status=status,
                occurred_at=datetime.now(UTC),
                error_code=error_code,
                error_message="Provider reported delivery failure" if error_code else None,
            )
            accepted += int(updated)
        return NotificationCallbackOut(
            provider="whatsapp",
            accepted=accepted,
            ignored=len(statuses) - accepted,
        )

    async def process_twilio_callback(
        self,
        *,
        callback_url: str,
        form: dict[str, str],
        signature: str,
        auth_token: str | None,
    ) -> NotificationCallbackOut:
        """Verify and reduce Twilio SMS status callbacks."""
        if not auth_token:
            raise NotificationProviderError(
                "callback_not_configured",
                "Twilio callback verification is not configured",
                retryable=False,
            )
        signed = callback_url + "".join(f"{key}{form[key]}" for key in sorted(form))
        digest = hmac.new(auth_token.encode(), signed.encode(), hashlib.sha1).digest()
        expected = base64.b64encode(digest).decode()
        if not hmac.compare_digest(expected, signature):
            raise NotificationProviderError(
                "invalid_callback_signature",
                "Twilio callback signature is invalid",
                retryable=False,
            )
        message_ref = form.get("MessageSid", "")
        status = _terminal_callback_status(form.get("MessageStatus", ""))
        if not message_ref or status is None:
            return NotificationCallbackOut(provider="twilio", accepted=0, ignored=1)
        error_code = form.get("ErrorCode") or None
        updated = await self._repository.apply_provider_status(
            message_ref,
            status=status,
            occurred_at=datetime.now(UTC),
            error_code=error_code,
            error_message="Provider reported delivery failure" if error_code else None,
        )
        return NotificationCallbackOut(
            provider="twilio",
            accepted=int(updated),
            ignored=int(not updated),
        )

    async def _attempt_delivery(
        self,
        delivery: NotificationDelivery,
    ) -> NotificationDeliveryOut:
        started_at = datetime.now(UTC)
        attempt = await self._repository.start_attempt(
            delivery.id,
            account_id=delivery.account_id,
            started_at=started_at,
            max_attempts=self._max_attempts,
        )
        if attempt is None:
            current = await self._repository.get_delivery(
                delivery.id,
                account_id=delivery.account_id,
            )
            if current is None:
                raise NotificationNotFoundError(f"Notification '{delivery.id}' not found")
            return self._to_out(current)

        log.info(
            "notification_delivery_sending",
            account_id=delivery.account_id,
            notification_id=delivery.id,
            workflow_run_id=delivery.workflow_run_id,
            channel=delivery.channel.value,
            attempt_number=attempt.attempt_number,
        )

        provider_request = NotificationProviderRequest(
            delivery_id=delivery.id,
            channel=delivery.channel,
            recipient=delivery.recipient,
            template_key=delivery.template_key,
            payload_json=dict(delivery.payload_json),
            workflow_output_ids=tuple(delivery.workflow_output_ids_json),
        )
        try:
            result = await self._provider.send(provider_request)
        except Exception as exc:
            retryable, error_code, error_message = _classify_provider_error(exc)
            exhausted = attempt.attempt_number >= self._max_attempts
            next_status = (
                NotificationDeliveryStatus.retrying
                if retryable and not exhausted
                else NotificationDeliveryStatus.failed
            )
            completed_at = datetime.now(UTC)
            next_retry_at = (
                completed_at + _retry_delay(attempt.attempt_number)
                if next_status == NotificationDeliveryStatus.retrying
                else None
            )
            updated = await self._repository.finish_attempt(
                delivery.id,
                attempt.id,
                account_id=delivery.account_id,
                status=next_status,
                completed_at=completed_at,
                provider_message_reference=None,
                retryable=retryable,
                error_code=error_code,
                error_message=error_message,
                next_retry_at=next_retry_at,
            )
            log.warning(
                "notification_delivery_attempt_failed",
                account_id=delivery.account_id,
                notification_id=delivery.id,
                workflow_run_id=delivery.workflow_run_id,
                channel=delivery.channel.value,
                attempt_number=attempt.attempt_number,
                status=next_status.value,
                retryable=retryable,
                error_code=error_code,
            )
            if updated is None:
                raise NotificationNotFoundError(f"Notification '{delivery.id}' not found") from exc
            return self._to_out(updated)

        completed_at = datetime.now(UTC)
        updated = await self._repository.finish_attempt(
            delivery.id,
            attempt.id,
            account_id=delivery.account_id,
            status=NotificationDeliveryStatus.delivered,
            completed_at=completed_at,
            provider_message_reference=result.message_reference,
            retryable=False,
            error_code=None,
            error_message=None,
            next_retry_at=None,
        )
        log.info(
            "notification_delivery_delivered",
            account_id=delivery.account_id,
            notification_id=delivery.id,
            workflow_run_id=delivery.workflow_run_id,
            channel=delivery.channel.value,
            attempt_number=attempt.attempt_number,
            provider_message_reference=result.message_reference,
        )
        if updated is None:
            raise NotificationNotFoundError(f"Notification '{delivery.id}' not found")
        return self._to_out(updated)

    @staticmethod
    def _to_out(delivery: NotificationDelivery) -> NotificationDeliveryOut:
        return NotificationDeliveryOut(
            id=delivery.id,
            account_id=delivery.account_id,
            workflow_run_id=delivery.workflow_run_id,
            channel=delivery.channel,
            recipient=delivery.recipient,
            template_key=delivery.template_key,
            payload_json=delivery.payload_json,
            workflow_output_ids=list(delivery.workflow_output_ids_json),
            idempotency_key=delivery.idempotency_key,
            status=delivery.status,
            provider_message_reference=delivery.provider_message_reference,
            attempt_count=delivery.attempt_count,
            queued_at=delivery.queued_at,
            last_attempt_at=delivery.last_attempt_at,
            next_retry_at=delivery.next_retry_at,
            delivered_at=delivery.delivered_at,
            failed_at=delivery.failed_at,
            last_error_code=delivery.last_error_code,
            last_error_message=delivery.last_error_message,
            attempts=[
                NotificationDeliveryAttemptOut.model_validate(attempt)
                for attempt in delivery.attempts
            ],
            created_at=delivery.created_at,
            updated_at=delivery.updated_at,
        )

    @staticmethod
    def _transient_delivery_id(request: NotificationDeliveryCreate) -> str:
        digest = hashlib.sha256(
            json.dumps(
                {
                    "channel": request.channel.value,
                    "recipient": request.recipient,
                    "template_key": request.template_key,
                    "idempotency_key": request.idempotency_key,
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()[:24]
        return f"notification_transient_{digest}"


def _classify_provider_error(exc: Exception) -> tuple[bool, str, str]:
    if isinstance(exc, NotificationProviderError):
        return (
            exc.retryable,
            _sanitize_error_text(exc.error_code, fallback="provider_error", max_length=120),
            _sanitize_error_text(exc.safe_message, fallback="Provider delivery failed"),
        )
    if isinstance(exc, TimeoutError):
        return True, "provider_timeout", "Notification provider timed out"
    if isinstance(exc, ConnectionError):
        return True, "provider_unavailable", "Notification provider unavailable"
    return False, "provider_error", "Notification provider rejected the delivery"


def _terminal_callback_status(value: str) -> NotificationDeliveryStatus | None:
    normalized = value.strip().lower()
    if normalized in {"delivered", "read"}:
        return NotificationDeliveryStatus.delivered
    if normalized in {"failed", "undelivered"}:
        return NotificationDeliveryStatus.failed
    return None


def _whatsapp_statuses(payload: object) -> list[tuple[str, str, str | None]]:
    if not isinstance(payload, dict):
        return []
    result: list[tuple[str, str, str | None]] = []
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return result
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        changes = entry.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            statuses = value.get("statuses") if isinstance(value, dict) else None
            if not isinstance(statuses, list):
                continue
            for status in statuses:
                if not isinstance(status, dict):
                    continue
                message_ref = str(status.get("id") or "")
                provider_status = str(status.get("status") or "")
                errors = status.get("errors")
                error_code: str | None = None
                if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                    error_code = str(errors[0].get("code") or "") or None
                if message_ref and provider_status:
                    result.append((message_ref, provider_status, error_code))
    return result


def _sanitize_error_text(
    value: str,
    *,
    fallback: str,
    max_length: int = MAX_SANITIZED_ERROR_LENGTH,
) -> str:
    sanitized = value.replace("\n", " ").replace("\r", " ").strip()
    for pattern in _REDACTION_PATTERNS:
        sanitized = pattern.sub("[REDACTED]", sanitized)
    sanitized = " ".join(sanitized.split())
    return (sanitized or fallback)[:max_length]


def _retry_delay(attempt_number: int) -> timedelta:
    delay_seconds = min(
        RETRY_BASE_DELAY_SECONDS * (2 ** max(attempt_number - 1, 0)),
        RETRY_MAX_DELAY_SECONDS,
    )
    return timedelta(seconds=delay_seconds)



