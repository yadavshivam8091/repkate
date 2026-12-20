"""Smoke tests: the scaffold builds and serves /health on null backends."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_create_app_builds(app: FastAPI) -> None:
    """create_app wires all modules without error."""
    assert isinstance(app, FastAPI)
    # Every module mounted its routes under /api/v1 (resolved via the OpenAPI schema).
    paths = app.openapi().get("paths", {})
    assert any(p.startswith("/api/v1/") for p in paths)


def test_health_ok(app: FastAPI) -> None:
    """The health endpoint responds even with no DB/broker running."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
