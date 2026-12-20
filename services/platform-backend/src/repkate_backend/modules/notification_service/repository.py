"""Postgres persistence for notification deliveries and provider attempts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseRepository

from .models import (
    NotificationChannel,
    NotificationDelivery,
    NotificationDeliveryAttempt,
    NotificationDeliveryStatus,
)


class NotificationRepository(BaseRepository):
    """Owns all persistence operations for the notification service."""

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
        existing = await self.get_by_idempotency_key(account_id, idempotency_key)
        if existing is not None:
            return existing, False

        async with self._session_factory() as session:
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
            session.add(delivery)
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                existing = await self.get_by_idempotency_key(account_id, idempotency_key)
                if existing is None:
                    raise
                return existing, False
            await session.refresh(delivery)
            return delivery, True

    async def get_by_idempotency_key(
        self,
        account_id: str,
        idempotency_key: str,
    ) -> NotificationDelivery | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(NotificationDelivery)
                .options(selectinload(NotificationDelivery.attempts))
                .where(
                    NotificationDelivery.account_id == account_id,
                    NotificationDelivery.idempotency_key == idempotency_key,
                )
            )
            return result.scalar_one_or_none()

    async def get_delivery(
        self,
        notification_id: str,
        *,
        account_id: str,
    ) -> NotificationDelivery | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(NotificationDelivery)
                .options(selectinload(NotificationDelivery.attempts))
                .where(
                    NotificationDelivery.id == notification_id,
                    NotificationDelivery.account_id == account_id,
                )
            )
            return result.scalar_one_or_none()

    async def list_deliveries(
        self,
        account_id: str,
        *,
        channel: NotificationChannel | None = None,
        status: NotificationDeliveryStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[NotificationDelivery]:
        async with self._session_factory() as session:
            stmt = (
                select(NotificationDelivery)
                .options(selectinload(NotificationDelivery.attempts))
                .where(NotificationDelivery.account_id == account_id)
                .order_by(NotificationDelivery.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            if channel is not None:
                stmt = stmt.where(NotificationDelivery.channel == channel)
            if status is not None:
                stmt = stmt.where(NotificationDelivery.status == status)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def start_attempt(
        self,
        notification_id: str,
        *,
        account_id: str,
        started_at: datetime,
        max_attempts: int,
    ) -> NotificationDeliveryAttempt | None:
        """Atomically claim a queued/retrying delivery for one provider call."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.id == notification_id,
                    NotificationDelivery.account_id == account_id,
                )
                .with_for_update()
            )
            delivery = result.scalar_one_or_none()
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
            delivery.status = NotificationDeliveryStatus.sending
            delivery.attempt_count = attempt_number
            delivery.last_attempt_at = started_at
            delivery.next_retry_at = None
            session.add(attempt)
            await session.commit()
            await session.refresh(attempt)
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
        async with self._session_factory() as session:
            delivery_result = await session.execute(
                select(NotificationDelivery).where(
                    NotificationDelivery.id == notification_id,
                    NotificationDelivery.account_id == account_id,
                )
            )
            delivery = delivery_result.scalar_one_or_none()
            attempt_result = await session.execute(
                select(NotificationDeliveryAttempt).where(
                    NotificationDeliveryAttempt.id == attempt_id,
                    NotificationDeliveryAttempt.notification_id == notification_id,
                    NotificationDeliveryAttempt.account_id == account_id,
                )
            )
            attempt = attempt_result.scalar_one_or_none()
            if delivery is None or attempt is None:
                return None

            attempt.status = status
            attempt.completed_at = completed_at
            attempt.provider_message_reference = provider_message_reference
            attempt.retryable = retryable
            attempt.error_code = error_code
            attempt.error_message = error_message

            delivery.status = status
            delivery.provider_message_reference = provider_message_reference
            delivery.next_retry_at = next_retry_at
            delivery.last_error_code = error_code
            delivery.last_error_message = error_message
            if status == NotificationDeliveryStatus.delivered:
                delivery.delivered_at = completed_at
                delivery.failed_at = None
            elif status == NotificationDeliveryStatus.failed:
                delivery.failed_at = completed_at

            await session.commit()

        return await self.get_delivery(notification_id, account_id=account_id)

    async def apply_provider_status(
        self,
        provider_message_reference: str,
        *,
        status: NotificationDeliveryStatus,
        occurred_at: datetime,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> bool:
        """Apply an idempotent provider callback without trusting account input."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.provider_message_reference
                    == provider_message_reference
                )
                .with_for_update()
            )
            delivery = result.scalar_one_or_none()
            if delivery is None:
                return False
            if status == NotificationDeliveryStatus.delivered:
                delivery.status = status
                delivery.delivered_at = occurred_at
                delivery.failed_at = None
                delivery.last_error_code = None
                delivery.last_error_message = None
            elif status == NotificationDeliveryStatus.failed:
                delivery.status = status
                delivery.failed_at = occurred_at
                delivery.last_error_code = error_code
                delivery.last_error_message = error_message
            await session.commit()
            return True



