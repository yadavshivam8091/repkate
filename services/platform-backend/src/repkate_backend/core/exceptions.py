"""Application error hierarchy + FastAPI exception handlers. Modules raise subclasses of :class:`AppError`; a single set of handlers maps"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi.responses import JSONResponse

from repkate_backend.core.logging import get_logger

if TYPE_CHECKING:
    from fastapi import FastAPI, Request

log = get_logger(__name__)


class AppError(Exception):
    """Base class for all expected, mapped application errors."""

    status_code: int = 500
    code: str = "internal_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class RateLimitError(AppError):
    status_code = 429
    code = "rate_limited"


class ValidationError(AppError):
    status_code = 422
    code = "validation_error"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


def _request_log_context(request: Request) -> dict[str, Any]:
    context: dict[str, Any] = {
        "path": request.url.path,
        "method": request.method,
        "request_id": getattr(request.state, "request_id", None),
    }
    account_id = getattr(request.state, "account_id", None)
    user_id = getattr(request.state, "user_id", None)

    for attr in ("current_user", "auth", "auth_claims", "claims", "user"):
        if account_id is not None and user_id is not None:
            break
        claims = getattr(request.state, attr, None)
        if claims is None:
            continue
        if account_id is None:
            account_id = getattr(claims, "account_id", None)
        if user_id is None:
            user_id = getattr(claims, "user_id", None)

    if account_id is not None:
        context["account_id"] = account_id
    if user_id is not None:
        context["user_id"] = user_id
    return context


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """Render an :class:`AppError` as a structured JSON response."""
    log_method = log.warning if exc.status_code < 500 else log.error
    log_method(
        "app_error_handled",
        error_code=exc.code,
        message=exc.message,
        details=exc.details,
        status_code=exc.status_code,
        **_request_log_context(request),
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log unexpected exceptions and return a sanitized 500 response."""
    log.error(
        "unhandled_exception",
        exception_type=type(exc).__name__,
        exception_message=str(exc),
        exc_info=(type(exc), exc, exc.__traceback__),
        **_request_log_context(request),
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "An unexpected error occurred",
            }
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach the application's exception handlers to the FastAPI app."""
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)
