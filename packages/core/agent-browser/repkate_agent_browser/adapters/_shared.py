"""Shared safety and normalization helpers for optional agent-browser adapters."""

from __future__ import annotations

import inspect
from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError


async def maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


def read_field(value: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(value, dict) and name in value:
            return value[name]
        candidate = getattr(value, name, None)
        if candidate is not None:
            return candidate
    return default


def response_result(response: Any) -> Any:
    data = read_field(response, "data", default=response)
    return read_field(data, "result", default=data)


def origin_of(url: str) -> str | None:
    """Normalized ``scheme://host[:port]`` origin, lowercased.

    Port is PRESERVED on purpose — an allowlist that drops the port would let
    ``https://host:8080`` pass as ``https://host``, and dropping the scheme
    would let an ``http://`` downgrade pass a ``https://`` allowlist. Returns
    None when the URL has no usable scheme+authority.
    """
    parsed = urlsplit(url)
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


#: The explicit allow-all token for an origin allowlist.
WILDCARD_ORIGIN = "*"


def is_allow_all_origins(allowed_origins: tuple[str, ...]) -> bool:
    """True when the allowlist is the explicit allow-all wildcard (``*``).

    A normalized origin ALWAYS carries a scheme+host, so it can never equal
    ``*`` — the token is unambiguous. This is the SINGLE source of truth so every
    consumer (start-URL check, CDP navigation firewall, browser-use
    allowed_domains) treats ``*`` identically. Without it, ``allowed_origin_set(
    ["*"])`` silently returns the EMPTY set and each consumer independently
    blocks all navigation — the exact opposite of the wildcard's intent.
    """
    return WILDCARD_ORIGIN in allowed_origins


def allowed_origin_set(allowed_origins: tuple[str, ...]) -> set[str]:
    """The allowlist as normalized origins (scheme + host + port preserved).

    NOTE: a ``*`` wildcard normalizes AWAY here (it has no scheme+host). Callers
    that enforce navigation MUST first check ``is_allow_all_origins`` — this set
    alone cannot represent allow-all.
    """
    return {origin for raw in allowed_origins if (origin := origin_of(raw)) is not None}


def require_allowed_url(url: str | None, allowed_origins: tuple[str, ...]) -> None:
    if url is None:
        return
    if is_allow_all_origins(allowed_origins):
        return
    origin = origin_of(url)
    if origin is None or origin not in allowed_origin_set(allowed_origins):
        raise ValueError(f"agent start URL origin {origin!r} is not allowed")


def bounded_detail(value: Any, limit: int = 2_000) -> str:
    return str(value or "")[:limit]


def output_schema_error(value: Any, schema: dict[str, Any]) -> str | None:
    """Return a bounded validation error; an empty schema accepts any output."""
    if not schema:
        return None
    try:
        validator = Draft202012Validator(schema)
        validator.check_schema(schema)
        validator.validate(value)
    except (SchemaError, ValidationError) as exc:
        return bounded_detail(f"agent output failed output_schema: {exc.message}")
    return None


__all__ = [
    "WILDCARD_ORIGIN",
    "allowed_origin_set",
    "bounded_detail",
    "is_allow_all_origins",
    "maybe_await",
    "origin_of",
    "output_schema_error",
    "read_field",
    "require_allowed_url",
    "response_result",
]
