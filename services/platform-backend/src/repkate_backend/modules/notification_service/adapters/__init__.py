"""Notification provider adapter registry and factory."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.registry import Builder, Registry
from repkate_backend.modules.notification_service.adapters.console import (
    ConsoleNotificationAdapter,
)
from repkate_backend.modules.notification_service.adapters.fake import (
    FakeNotificationProvider,
)
from repkate_backend.modules.notification_service.adapters.routing import (
    RoutingNotificationProvider,
)
from repkate_backend.modules.notification_service.adapters.ses import SesNotificationAdapter
from repkate_backend.modules.notification_service.adapters.slack import SlackNotificationAdapter
from repkate_backend.modules.notification_service.adapters.sms import SmsNotificationAdapter
from repkate_backend.modules.notification_service.adapters.smtp import SmtpNotificationAdapter
from repkate_backend.modules.notification_service.adapters.whatsapp import (
    WhatsAppNotificationAdapter,
)

if TYPE_CHECKING:
    from repkate_backend.core.config import Settings

    from ..ports import NotificationProviderPort

NOTIFICATION_PROVIDER_REGISTRY: dict[str, Builder[NotificationProviderPort]] = {
    "routing": lambda settings: _build_routing_provider(settings),
    "fake": lambda settings: FakeNotificationProvider(),
    "slack": lambda settings: SlackNotificationAdapter(
        settings.slack_bot_token,
        timeout_sec=settings.notification_http_timeout_sec,
    ),
    "whatsapp": lambda settings: WhatsAppNotificationAdapter(
        settings.whatsapp_access_token,
        settings.whatsapp_phone_number_id,
        graph_api_version=settings.whatsapp_graph_api_version,
        timeout_sec=settings.notification_http_timeout_sec,
    ),
    "sms": lambda settings: SmsNotificationAdapter(
        settings.twilio_account_sid,
        settings.twilio_auth_token,
        settings.twilio_from_number,
        timeout_sec=settings.notification_http_timeout_sec,
    ),
    "smtp": lambda settings: SmtpNotificationAdapter(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_username,
        settings.smtp_password,
        settings.smtp_from_email,
        starttls=settings.smtp_starttls,
        timeout_sec=settings.notification_http_timeout_sec,
    ),
    "ses": lambda settings: SesNotificationAdapter(
        settings.ses_region,
        settings.ses_from_email,
    ),
    "console": lambda settings: ConsoleNotificationAdapter(),
}


def _build_routing_provider(settings: Settings) -> NotificationProviderPort:
    console = ConsoleNotificationAdapter()
    email: NotificationProviderPort
    if settings.notification_email_backend == "smtp":
        email = SmtpNotificationAdapter(
            settings.smtp_host,
            settings.smtp_port,
            settings.smtp_username,
            settings.smtp_password,
            settings.smtp_from_email,
            starttls=settings.smtp_starttls,
            timeout_sec=settings.notification_http_timeout_sec,
        )
    elif settings.notification_email_backend == "ses":
        email = SesNotificationAdapter(settings.ses_region, settings.ses_from_email)
    else:
        email = console

    whatsapp: NotificationProviderPort = console
    if settings.notification_whatsapp_backend == "meta":
        whatsapp = WhatsAppNotificationAdapter(
            settings.whatsapp_access_token,
            settings.whatsapp_phone_number_id,
            graph_api_version=settings.whatsapp_graph_api_version,
            timeout_sec=settings.notification_http_timeout_sec,
        )

    sms: NotificationProviderPort = console
    if settings.notification_sms_backend == "twilio":
        sms = SmsNotificationAdapter(
            settings.twilio_account_sid,
            settings.twilio_auth_token,
            settings.twilio_from_number,
            timeout_sec=settings.notification_http_timeout_sec,
        )

    slack: NotificationProviderPort = console
    if settings.notification_slack_backend == "slack":
        slack = SlackNotificationAdapter(
            settings.slack_bot_token,
            timeout_sec=settings.notification_http_timeout_sec,
        )

    return RoutingNotificationProvider(
        {
            "email": email,
            "whatsapp": whatsapp,
            "sms": sms,
            "slack": slack,
        }
    )

_registry: Registry[NotificationProviderPort] = Registry(
    "notification",
    NOTIFICATION_PROVIDER_REGISTRY,
)


def build_notification_provider(settings: Settings) -> NotificationProviderPort:
    """Build the provider selected by ``settings.notification_backend``."""
    return _registry.build(settings.notification_backend, settings)



