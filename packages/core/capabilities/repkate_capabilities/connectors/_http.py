"""Small shared helpers for native REST connector capability packages."""

from __future__ import annotations

from typing import Any

from repkate_contracts import ConnectorHttpRequest, PermanentError


async def request_object(ctx: Any, provider: str, request: ConnectorHttpRequest) -> dict[str, Any]:
    """Execute a provider request and require an object response.

    Provider packages retain ownership of their endpoint and response schema.
    This helper only eliminates the repeated runtime-port guard and JSON-object
    validation that every REST adapter needs.
    """
    if ctx.connector_http is None:
        raise RuntimeError("runtime connector HTTP client is not configured")
    response = await ctx.connector_http.request(provider, request, run_id=ctx.run_id)
    if not isinstance(response.body, dict):
        raise PermanentError(f"{provider} returned a non-object response")
    return response.body


async def request_empty(ctx: Any, provider: str, request: ConnectorHttpRequest) -> None:
    """Execute a provider request whose success response deliberately has no body."""
    if ctx.connector_http is None:
        raise RuntimeError("runtime connector HTTP client is not configured")
    await ctx.connector_http.request(provider, request, run_id=ctx.run_id)


async def request_list(ctx: Any, provider: str, request: ConnectorHttpRequest) -> list[Any]:
    """Execute a provider request and require a top-level JSON array response."""
    if ctx.connector_http is None:
        raise RuntimeError("runtime connector HTTP client is not configured")
    response = await ctx.connector_http.request(provider, request, run_id=ctx.run_id)
    if not isinstance(response.body, list):
        raise PermanentError(f"{provider} returned a non-list response")
    return response.body


def required_string(provider: str, value: dict[str, Any], *fields: str) -> str:
    """Return the first present non-empty string response field."""
    for field in fields:
        candidate = value.get(field)
        if isinstance(candidate, str) and candidate:
            return candidate
    joined = " or ".join(repr(field) for field in fields)
    raise PermanentError(f"{provider} response is missing {joined}")


def first_object_in_list(provider: str, value: dict[str, Any], field: str) -> dict[str, Any]:
    """Require the first item in an object-list response field."""
    items = value.get(field)
    if isinstance(items, list) and items and isinstance(items[0], dict):
        return items[0]
    raise PermanentError(f"{provider} response is missing {field!r} data")
