"""Notification service — platform notification deliveries, provider-neutral
retry classification, email/WhatsApp/SMS port/adapters."""

from .adapters.fake import FakeNotificationProvider
from .models import NotificationChannel, NotificationDeliveryStatus
from .module import NotificationServiceModule
from .ports import NotificationProviderPort
from .schemas import (
    NotificationDeliveryAttemptOut,
    NotificationDeliveryCreate,
    NotificationDeliveryOut,
)
from .service import NotificationService

__all__ = [
    "FakeNotificationProvider",
    "NotificationChannel",
    "NotificationDeliveryAttemptOut",
    "NotificationDeliveryCreate",
    "NotificationDeliveryOut",
    "NotificationDeliveryStatus",
    "NotificationProviderPort",
    "NotificationService",
    "NotificationServiceModule",
]
