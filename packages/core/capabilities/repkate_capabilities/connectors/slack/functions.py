"""Compatibility import; Slack implementation lives in ``capabilities.py``."""

from .capabilities import SlackConnector
from .models import (
    ReadMessagesIn,
    ReadMessagesOut,
    SendMessageIn,
    SendMessageOut,
    SlackMessage,
)

__all__ = [
    "ReadMessagesIn",
    "ReadMessagesOut",
    "SendMessageIn",
    "SendMessageOut",
    "SlackConnector",
    "SlackMessage",
]
