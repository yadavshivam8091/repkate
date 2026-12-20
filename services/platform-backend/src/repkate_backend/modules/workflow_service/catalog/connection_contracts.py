"""Whether the backend knows how to CONNECT a catalog capability."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from repkate_backend.modules.integration_service.connection import (
    ConnectionBase,
    ConnectionSpec,
)

_NO_USER_CONNECTION = frozenset({"none"})


def supports_connection_contract(
    *,
    category: str,
    connection: str,
    connection_spec: dict[str, Any] | None,
) -> bool:
    """Whether this capability can be offered — i.e. can the user connect it?

    The question is deliberately "do we know what to COLLECT", not "can we
    execute a provider call". Executing is the connector service's job now (the
    Activepieces piece signs its own requests), so demanding an executable
    strategy here would reject every piece-derived capability: a piece never
    exposes its header/template, so its spec has no ``authenticate``.

    OAuth2 is the exception that still needs a runnable strategy, because the
    backend itself performs the authorization-code exchange and refresh — as does
    token_exchange, where the backend mints the token.
    """
    if category != "connector":
        return True
    if connection in _NO_USER_CONNECTION:
        return connection_spec is None
    if connection == "platform":
        # Platform providers need a separate account-readiness contract. Until
        # that exists, the generic connection engine must not claim they work.
        return False
    if connection_spec is None:
        return False

    try:
        parsed = ConnectionSpec.model_validate(connection_spec)
    except (TypeError, ValueError, ValidationError):
        return False
    if parsed.connection_type() != connection:
        return False

    if parsed.kind in {"oauth2", "token_exchange"}:
        # The backend runs these flows itself, so the spec must actually build.
        try:
            ConnectionBase.from_spec(parsed)
        except (TypeError, ValueError, ValidationError):
            return False
        return True

    # Credential kinds: the user fills a form and the connector service uses the
    # result. Knowing the fields is the whole requirement.
    return bool(parsed.fields)
