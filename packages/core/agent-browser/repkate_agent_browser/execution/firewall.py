"""Structured reference, secret, egress, and redaction boundary (rev 4 §6).

The ONLY place recipe refs become concrete values. Inputs validate against the
recipe input_schema; secrets resolve from a vault port by declared name; TOTP
seeds become live codes. Host scoping is enforced here so a secret can only be
filled on an allowed origin. Redaction covers every echoed surface, longest-first.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

from repkate_agent_browser.contracts import (
    InputRef,
    LiteralValue,
    RecipeStep,
    SecretDecl,
    SecretRef,
    ValueRef,
)


class SecretResolutionError(RuntimeError):
    """A declared secret could not be resolved, or is used off an allowed host."""


class InputValidationError(ValueError):
    """Run inputs do not satisfy the recipe's declared JSON Schema."""


class SecretVaultPort(Protocol):
    """Resolve a declared secret to its material at point-of-use (never stored)."""

    async def fetch(self, name: str, *, secret_kind: str) -> str: ...


class TotpPort(Protocol):
    """Generate a live one-time code from a stored TOTP seed."""

    async def code(self, name: str) -> str: ...


class Firewall:
    """Per-run substitution + redaction gate."""

    def __init__(
        self,
        *,
        inputs: Mapping[str, Any],
        input_schema: Mapping[str, Any],
        secrets: tuple[SecretDecl, ...],
        allowed_origins: tuple[str, ...],
        vault: SecretVaultPort,
        totp: TotpPort | None = None,
    ) -> None:
        self._inputs = dict(inputs)
        try:
            validator = Draft202012Validator(dict(input_schema))
            validator.check_schema(dict(input_schema))
            validator.validate(self._inputs)
        except (SchemaError, ValidationError) as exc:
            raise InputValidationError(f"recipe inputs failed input_schema: {exc.message}") from exc
        self._secret_kinds = {s.name: s.secret_kind for s in secrets}
        self._allowed_origins = tuple(allowed_origins)
        self._normalized_origins = frozenset(
            value for value in (_origin(origin) for origin in allowed_origins) if value
        )
        self._vault = vault
        self._totp = totp
        self._secret_values: list[str] = []  # for redaction, longest-first

    async def resolve(self, step: RecipeStep, *, current_url: str | None) -> list[Any]:
        """Resolve a step's args to concrete values, enforcing host scope on secrets."""
        return [await self._resolve_one(arg, current_url=current_url) for arg in step.args]

    def step_has_secret(self, step: RecipeStep) -> bool:
        return any(isinstance(a, SecretRef) for a in step.args)

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        return self._allowed_origins

    async def _resolve_one(self, arg: ValueRef, *, current_url: str | None) -> Any:
        if isinstance(arg, LiteralValue):
            return arg.literal
        if isinstance(arg, InputRef):
            if arg.input_ref not in self._inputs:
                raise SecretResolutionError(f"input {arg.input_ref!r} not provided")
            return self._inputs[arg.input_ref]
        if isinstance(arg, SecretRef):
            return await self._resolve_secret(arg, current_url=current_url)
        raise TypeError(f"unknown value ref {type(arg).__name__}")  # pragma: no cover

    async def _resolve_secret(self, ref: SecretRef, *, current_url: str | None) -> str:
        kind = self._secret_kinds.get(ref.secret_ref)
        if kind is None:
            raise SecretResolutionError(f"secret {ref.secret_ref!r} is not declared")
        if not self._host_allowed(current_url):
            raise SecretResolutionError(
                f"refusing to fill secret {ref.secret_ref!r} on non-allowed host "
                f"{_host(current_url or '')!r}"
            )
        if kind == "totp_seed":
            if self._totp is None:
                raise SecretResolutionError("no TOTP provider configured")
            value = await self._totp.code(ref.secret_ref)
        else:
            value = await self._vault.fetch(ref.secret_ref, secret_kind=kind)
        if value:
            self._secret_values.append(value)
        return value

    def _host_allowed(self, url: str | None) -> bool:
        return bool(self._normalized_origins) and _origin(url or "") in self._normalized_origins

    def redact(self, text: str) -> str:
        """Replace resolved secret values with a marker, longest first (rev 4 §6)."""
        redacted = text
        for value in sorted(self._secret_values, key=len, reverse=True):
            if value:
                redacted = redacted.replace(value, "«secret»")
        return redacted

    def redact_value(self, value: Any) -> Any:
        """Recursively redact resolved secrets before values leave the browser kernel."""
        if isinstance(value, str):
            return self.redact(value)
        if isinstance(value, dict):
            return {key: self.redact_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.redact_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.redact_value(item) for item in value)
        return value


def _host(origin: str) -> str:
    parsed = urlsplit(origin if "//" in origin else f"//{origin}")
    if parsed.scheme and parsed.scheme != "https":
        return ""  # HTTPS-only: a non-https url can never match an allowed host
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return ""
    try:
        return hostname.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return hostname


def _origin(url: str) -> tuple[str, str, int] | None:
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return None
    try:
        host = parsed.hostname.encode("idna").decode("ascii").lower()
        port = parsed.port or 443
    except (UnicodeError, ValueError):
        return None
    return "https", host, port


__all__ = [
    "Firewall",
    "InputValidationError",
    "SecretResolutionError",
    "SecretVaultPort",
    "TotpPort",
]
