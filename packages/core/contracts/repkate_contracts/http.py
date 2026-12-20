"""Provider HTTP contracts shared by capability code and runtime adapters.

Capabilities describe an authenticated request without owning sockets or secret
material.  The runtime resolves the provider connection, applies authentication,
enforces the provider host allowlist, and performs the request.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HttpMethod = Literal["DELETE", "GET", "PATCH", "POST", "PUT"]
_PATH_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


class ConnectorHttpRequest(BaseModel):
    """One provider-relative HTTP request.

    ``path`` must be relative to the provider manifest's ``base_url``. Absolute
    URLs are deliberately rejected so capability code cannot bypass the runtime's
    host policy.
    """

    model_config = ConfigDict(extra="forbid")

    method: HttpMethod
    path: str = Field(min_length=1)
    credential_path_fields: dict[str, str] = Field(default_factory=dict)
    query: dict[str, str | int | float | bool | list[str]] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    json_body: Any = None
    form_body: dict[str, str] | None = None
    side_effecting: bool = False
    timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    expected_statuses: set[int] = Field(default_factory=lambda: set(range(200, 300)))

    @model_validator(mode="after")
    def _safe_shape(self) -> ConnectorHttpRequest:
        if not self.path.startswith("/") or self.path.startswith("//"):
            raise ValueError("connector HTTP path must start with one '/' and be relative")
        if "://" in self.path:
            raise ValueError("connector HTTP path must not contain an absolute URL")
        placeholders = set(_PATH_PLACEHOLDER_RE.findall(self.path))
        if placeholders != set(self.credential_path_fields):
            raise ValueError(
                "connector HTTP path placeholders must exactly match credential_path_fields"
            )
        if self.json_body is not None and self.form_body is not None:
            raise ValueError("connector HTTP request cannot carry both JSON and form bodies")
        if not self.expected_statuses:
            raise ValueError("connector HTTP request requires at least one expected status")
        return self


class ConnectorHttpResponse(BaseModel):
    """Bounded provider response exposed to a capability adapter."""

    model_config = ConfigDict(extra="forbid")

    status_code: int
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = None
