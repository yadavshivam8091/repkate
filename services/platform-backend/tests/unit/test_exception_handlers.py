"""Focused coverage for application exception logging."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

import repkate_backend.core.exceptions as exceptions_module
from repkate_backend.core.exceptions import ValidationError, register_exception_handlers
from repkate_backend.core.middleware import RequestIdMiddleware


class _FakeLog:
    def __init__(self) -> None:
        self.warnings: list[tuple[str, dict[str, Any]]] = []
        self.errors: list[tuple[str, dict[str, Any]]] = []

    def warning(self, event: str, **kwargs: Any) -> None:
        self.warnings.append((event, dict(kwargs)))

    def error(self, event: str, **kwargs: Any) -> None:
        self.errors.append((event, dict(kwargs)))


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    register_exception_handlers(app)
    return app


def test_app_error_handler_logs_structured_warning(monkeypatch: Any) -> None:
    fake_log = _FakeLog()
    monkeypatch.setattr(exceptions_module, "log", fake_log)
    app = _build_app()

    @app.get("/app-error")
    async def app_error(request: Request) -> None:
        request.state.account_id = "acct_123"
        request.state.user_id = "usr_123"
        raise ValidationError("Feature is not enabled", details={"feature": "composer"})

    with TestClient(app) as client:
        response = client.get("/app-error", headers={"X-Request-Id": "req_123"})

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "validation_error",
            "message": "Feature is not enabled",
            "details": {"feature": "composer"},
        }
    }
    assert fake_log.errors == []
    assert fake_log.warnings == [
        (
            "app_error_handled",
            {
                "error_code": "validation_error",
                "message": "Feature is not enabled",
                "details": {"feature": "composer"},
                "status_code": 422,
                "path": "/app-error",
                "method": "GET",
                "request_id": "req_123",
                "account_id": "acct_123",
                "user_id": "usr_123",
            },
        )
    ]


def test_unhandled_exception_handler_logs_and_returns_sanitized_500(
    monkeypatch: Any,
) -> None:
    fake_log = _FakeLog()
    monkeypatch.setattr(exceptions_module, "log", fake_log)
    app = _build_app()

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("database password leaked")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom", headers={"X-Request-Id": "req_500"})

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "An unexpected error occurred",
        }
    }
    assert "database password leaked" not in response.text
    assert fake_log.warnings == []
    assert len(fake_log.errors) == 1
    event, kwargs = fake_log.errors[0]
    assert event == "unhandled_exception"
    assert kwargs["exception_type"] == "RuntimeError"
    assert kwargs["exception_message"] == "database password leaked"
    exc_type, exc, traceback = kwargs["exc_info"]
    assert exc_type is RuntimeError
    assert isinstance(exc, RuntimeError)
    assert traceback is not None
    assert kwargs["path"] == "/boom"
    assert kwargs["method"] == "GET"
    assert kwargs["request_id"] == "req_500"
