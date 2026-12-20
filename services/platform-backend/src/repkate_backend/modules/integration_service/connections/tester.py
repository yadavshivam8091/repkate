"""Connection testing delegated to the connector service. "Does this credential work" is provider-specific knowledge that the Activepieces"""


from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from repkate_backend.core.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ConnectionTestResult:
    valid: bool
    #: False when the piece publishes no test (OAuth2-only providers). The
    #: credential was NOT proven — never read ``valid`` alone as verified.
    tested: bool
    error: str | None = None


class ConnectionTesterPort(Protocol):
    async def test(self, connector: str, credentials: dict[str, str]) -> ConnectionTestResult: ...


class ConnectorServiceTester:
    """Calls ``POST /v1/connections/test`` on the connector service."""

    def __init__(
        self, base_url: str, *, timeout_sec: float = 15.0, service_token: str | None = None
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_sec = timeout_sec
        self._service_token = service_token

    async def test(self, connector: str, credentials: dict[str, str]) -> ConnectionTestResult:
        headers = {"Authorization": f"Bearer {self._service_token}"} if self._service_token else {}
        async with httpx.AsyncClient(timeout=self._timeout_sec) as client:
            response = await client.post(
                f"{self._base_url}/v1/connections/test",
                json={"provider": connector, "credentials": credentials},
                headers=headers,
            )
        if response.status_code != 200:
            # The connector service could not reach a verdict (piece failed to
            # load, service down). That is not evidence the credential is bad,
            # so it is reported as untested rather than invalid.
            log.warning(
                "connection_test_unavailable",
                connector=connector,
                status_code=response.status_code,
            )
            return ConnectionTestResult(
                valid=True, tested=False, error="connector service unavailable"
            )
        body: dict[str, Any] = response.json()
        return ConnectionTestResult(
            valid=bool(body.get("valid")),
            tested=bool(body.get("tested")),
            error=body.get("error"),
        )
