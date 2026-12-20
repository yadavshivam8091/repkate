"""Connection declarations and generic, sans-I/O connection strategies. Provider classes only declare data (``spec.py``). The strategy classes"""


from __future__ import annotations

from .spec import (
    Authenticate,
    BasicAuth,
    ConnectAttempt,
    ConnectionField,
    ConnectionKind,
    ConnectionOrigin,
    ConnectionSpec,
    HeaderAuth,
    OAuth2,
    PreparedRequest,
    QueryAuth,
    TestRequest,
    TokenExchange,
)
from .strategies import (
    ApiKeyConnection,
    BasicAuthConnection,
    ConnectionBase,
    GuidedLoginConnection,
    OAuth2Connection,
    TokenExchangeConnection,
)

__all__ = [
    "ApiKeyConnection",
    "Authenticate",
    "BasicAuth",
    "BasicAuthConnection",
    "ConnectAttempt",
    "ConnectionBase",
    "ConnectionField",
    "ConnectionKind",
    "ConnectionOrigin",
    "ConnectionSpec",
    "GuidedLoginConnection",
    "HeaderAuth",
    "OAuth2",
    "OAuth2Connection",
    "PreparedRequest",
    "QueryAuth",
    "TestRequest",
    "TokenExchange",
    "TokenExchangeConnection",
]
