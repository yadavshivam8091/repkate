"""Shared pytest fixtures.

Provides an app + HTTP client built on null adapters (in-memory queue, console
notifier, local storage, env secrets) so tests need no external infrastructure.
Per-module fixtures (test DB, fakes) are added as real tests land.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
import structlog

# Blank the token so test runs never ship spans to the real Logfire project
# (env wins over .env). send_to_logfire="if-token-present" then no-ops.
os.environ["LOGFIRE_TOKEN"] = ""

# Tests never call configure_logging(), so structlog defaults to rich tracebacks
# with locals — minutes per logged agent failure. Plain gives the same chain in ~0s.
structlog.configure(
    processors=[
        structlog.processors.add_log_level,
        structlog.processors.format_exc_info,
        structlog.dev.ConsoleRenderer(exception_formatter=structlog.dev.plain_traceback),
    ],
)


@pytest.fixture(scope="session", autouse=True)
def _null_backends() -> Iterator[None]:
    """Force all swappable backends to their in-memory/null adapters for tests."""
    os.environ.setdefault("QUEUE_BACKEND", "memory")
    os.environ.setdefault("NOTIFICATION_BACKEND", "console")
    os.environ.setdefault("STORAGE_BACKEND", "local")
    os.environ.setdefault("SECRETS_BACKEND", "env")
    # Random Fernet key generated per test run.
    os.environ.setdefault("SECRETS_ENCRYPTION_KEY", __import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key().decode())
    yield


@pytest.fixture
def app() -> object:
    """Return a freshly built FastAPI app (null backends)."""
    from repkate_backend.main import create_app

    return create_app()
