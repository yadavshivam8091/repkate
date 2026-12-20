"""Connection declarations and generic, sans-I/O connection strategies.

Provider classes only declare data (``spec.py``). The strategy classes
(``strategies.py``) build URLs and prepared HTTP requests; the backend owns all
actual network I/O.

Split on the data-vs-behavior seam only — every name previously importable from
``repkate_contracts.connection`` is re-exported here, so
``from repkate_contracts.connection import X`` keeps working unchanged.
"""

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
