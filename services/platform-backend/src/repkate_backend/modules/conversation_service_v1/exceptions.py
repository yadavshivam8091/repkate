"""Conversation service exceptions."""

from __future__ import annotations

from repkate_backend.core.exceptions import AppError, ConflictError, NotFoundError


class SessionNotFoundError(NotFoundError):
    pass


class TurnAlreadyRunningError(ConflictError):
    """Sent a message while the previous one was still being answered."""

    def __init__(
        self,
        message: str = "I'm still working on your last message. Please wait a moment.",
    ) -> None:
        super().__init__(message)


class MessageTooLargeError(AppError):
    """A chat request or message over the configured size caps."""

    status_code = 413
    code = "payload_too_large"
