"""Generic connection lifecycle engine — one flow for every connection kind,
driven by the ``connection`` package's uniform strategy surface."""

from __future__ import annotations

from .model import ConnectorConnection, OAuthConnectionState
from .repo import ConnectionRepository
from .router import router
from .service import (
    ConnectionEngineError,
    ConnectionNotFoundError,
    ConnectionService,
    ConnectionValidationError,
    ConnectorNotFoundError,
    HttpExecutor,
    InvalidConnectionRequest,
    InvalidConnectionState,
    RuntimeCredentialLease,
)
from .tester import ConnectionTesterPort, ConnectionTestResult, ConnectorServiceTester

__all__ = [
    "ConnectionEngineError",
    "ConnectionNotFoundError",
    "ConnectionRepository",
    "ConnectionService",
    "ConnectionTestResult",
    "ConnectionTesterPort",
    "ConnectionValidationError",
    "ConnectorServiceTester",
    "ConnectorConnection",
    "ConnectorNotFoundError",
    "HttpExecutor",
    "InvalidConnectionRequest",
    "InvalidConnectionState",
    "OAuthConnectionState",
    "RuntimeCredentialLease",
    "router",
]
