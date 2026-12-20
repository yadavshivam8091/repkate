"""Connect module exceptions."""

from __future__ import annotations

from repkate_backend.core.exceptions import ConflictError, NotFoundError


class ConnectSessionNotFoundError(NotFoundError):
    code = "connect_session_not_found"


class ConnectSessionExpiredError(ConflictError):
    code = "connect_session_expired"
