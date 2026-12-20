"""Notification delivery request and response contracts."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, TypeAdapter, field_validator

from .models import NotificationChannel, NotificationDeliveryStatus

_EMAIL_ADAPTER = TypeAdapter(EmailStr)
_E164_PATTERN = re.compile(r"^\+[1-9]\d{7,14}$")
_SENSITIVE_KEY_PARTS = {
    "access_key",
    "api_key",
    "authorization",
    "credential",
    "password",
    "private_key",
    "secret",
    "token",
}


def _contains_sensitive_value(value: object) -> bool:
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = str(key).strip().lower()
            is_opaque_reference = normalized.endswith(("_id", "_ids", "_ref", "_refs"))
            if not is_opaque_reference and any(
                sensitive in normalized for sensitive in _SENSITIVE_KEY_PARTS
            ):
                return True
            if _contains_sensitive_value(nested):
                return True
    elif isinstance(value, list):
        return any(_contains_sensitive_value(item) for item in value)
    return False


def _is_json_safe(value: object) -> bool:
    if value is None or isinstance(value, (bool, int, float, str)):
        return True
    if isinstance(value, list):
        return all(_is_json_safe(item) for item in value)
    if isinstance(value, dict):
        return all(isinstance(key, str) and _is_json_safe(item) for key, item in value.items())
    return False


class NotificationDeliveryCreate(BaseModel):
    """Create and synchronously attempt one account-scoped delivery."""

    model_config = ConfigDict(extra="forbid")

    channel: NotificationChannel
    recipient: str = Field(..., min_length=1, max_length=320)
    template_key: str = Field(..., min_length=1, max_length=120)
    payload_json: dict[str, Any] = Field(default_factory=dict)
    workflow_run_id: str | None = Field(default=None, min_length=1, max_length=80)
    workflow_output_ids: list[str] = Field(default_factory=list, max_length=50)
    idempotency_key: str = Field(..., min_length=1, max_length=255)

    @field_validator("workflow_output_ids")
    @classmethod
    def validate_workflow_output_ids(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("workflow_output_ids must not contain duplicates")
        for output_id in value:
            if len(output_id) > 80 or not output_id.startswith("file_"):
                raise ValueError("workflow_output_ids must contain compact file_ IDs")
        return value

    @field_validator("payload_json")
    @classmethod
    def reject_secret_bearing_payloads(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not _is_json_safe(value):
            raise ValueError("payload_json must be JSON and must not contain file bytes")
        if _contains_sensitive_value(value):
            raise ValueError("payload_json must contain references, not raw secrets")
        return value

    @field_validator("recipient")
    @classmethod
    def validate_recipient(cls, value: str, info: Any) -> str:
        channel = info.data.get("channel")
        if channel == NotificationChannel.email:
            return str(_EMAIL_ADAPTER.validate_python(value))
        if (
            channel in {NotificationChannel.whatsapp, NotificationChannel.sms}
            and _E164_PATTERN.fullmatch(value) is None
        ):
            raise ValueError("WhatsApp and SMS recipients must use E.164 format")
        return value


class NotificationDeliveryAttemptOut(BaseModel):
    """One persisted provider attempt."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    notification_id: str
    attempt_number: int
    status: NotificationDeliveryStatus
    provider_message_reference: str | None
    retryable: bool
    error_code: str | None
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None


class NotificationDeliveryOut(BaseModel):
    """Durable delivery state with its provider attempt history."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    workflow_run_id: str | None
    channel: NotificationChannel
    recipient: str
    template_key: str
    payload_json: dict[str, Any]
    workflow_output_ids: list[str]
    idempotency_key: str
    status: NotificationDeliveryStatus
    provider_message_reference: str | None
    attempt_count: int
    queued_at: datetime
    last_attempt_at: datetime | None
    next_retry_at: datetime | None
    delivered_at: datetime | None
    failed_at: datetime | None
    last_error_code: str | None
    last_error_message: str | None
    attempts: list[NotificationDeliveryAttemptOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class NotificationCallbackOut(BaseModel):
    """Safe provider callback processing result."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    accepted: int
    ignored: int



