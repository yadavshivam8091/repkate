"""HTTP middleware: request-id propagation and access logging. Both are thin Starlette middlewares. ``RequestIdMiddleware`` ensures every"""

from __future__ import annotations

import uuid
from time import perf_counter
from typing import TYPE_CHECKING

from starlette.middleware.base import BaseHTTPMiddleware
from structlog.contextvars import bind_contextvars, clear_contextvars

from repkate_backend.core.logging import get_logger
from repkate_backend.core.observability import HTTP_DURATION, HTTP_REQUESTS

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from starlette.requests import Request
    from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-Id"
log = get_logger(__name__)


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Attach/propagate a correlation id on every request and response."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        request.state.request_id = request_id
        clear_contextvars()
        bind_contextvars(request_id=request_id)
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response


class AccessLogMiddleware(BaseHTTPMiddleware):
    """Emit structured access logs and low-cardinality request metrics."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started_at = perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = perf_counter() - started_at
            route = request.scope.get("route")
            route_path = getattr(route, "path", "unmatched")
            HTTP_REQUESTS.labels(request.method, route_path, str(status_code)).inc()
            HTTP_DURATION.labels(request.method, route_path).observe(elapsed)
            log.info(
                "http_request_completed",
                request_id=getattr(request.state, "request_id", None),
                method=request.method,
                route=route_path,
                status_code=status_code,
                duration_ms=round(elapsed * 1000, 3),
            )
