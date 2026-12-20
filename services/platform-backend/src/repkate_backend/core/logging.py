"""Structured logging setup (structlog). Console renderer for local dev, JSON renderer for staging/prod (driven by"""

from __future__ import annotations

import functools
import inspect
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast, overload

import structlog

if TYPE_CHECKING:
    from collections.abc import Callable

    from repkate_backend.core.config import Settings


def configure_logging(settings: Settings) -> None:
    """Configure structlog processors and stdlib logging once at startup."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if settings.log_file:
        log_path = Path(settings.log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        # 10MB x 5 backups: a crash/restart (incl. --reload) never loses the last run's
        # log to a naive `> file.log` redirect getting overwritten.
        # ponytail: the console renderer's ANSI color codes land in the file too when
        # log_json=False; split via structlog.stdlib.ProcessorFormatter (per-handler
        # renderers) if that gets in the way of grepping.
        handlers.append(
            RotatingFileHandler(log_path, maxBytes=10_000_000, backupCount=5)
        )
    logging.basicConfig(level=settings.log_level, format="%(message)s", handlers=handlers)
    renderer = (
        structlog.processors.JSONRenderer()
        if settings.log_json
        else structlog.dev.ConsoleRenderer(
            exception_formatter=structlog.dev.plain_traceback
        )
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(settings.log_level)
        ),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None, **initial_values: Any) -> Any:
    """Return a structlog logger, optionally bound with initial context."""
    return structlog.get_logger(name, **initial_values)


@overload
def log_method[**P, R](_func: Callable[P, R]) -> Callable[P, R]: ...


@overload
def log_method[**P, R](
    *, level: str = "debug"
) -> Callable[[Callable[P, R]], Callable[P, R]]: ...


def log_method[**P, R](
    _func: Callable[P, R] | None = None, *, level: str = "debug"
) -> Callable[P, R] | Callable[[Callable[P, R]], Callable[P, R]]:
    """Signature-preserving entry/error logging for service methods.

    Works bare (``@log_method``) or parametrized (``@log_method(level="info")``);
    async and sync functions keep their exact signatures for type checkers.
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        qual = func.__qualname__
        parts = qual.rsplit(".", 1)
        svc = parts[0] if len(parts) == 2 else ""
        method = parts[-1]
        _log = get_logger(func.__module__)

        @functools.wraps(func)
        async def async_wrapper(*args: P.args, **kwargs: P.kwargs) -> Any:
            getattr(_log, level)(f"{qual}", service=svc, method=method)
            try:
                return await cast("Any", func(*args, **kwargs))
            except Exception:
                _log.exception(f"{qual}_error", service=svc, method=method)
                raise

        @functools.wraps(func)
        def sync_wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            getattr(_log, level)(f"{qual}", service=svc, method=method)
            try:
                return func(*args, **kwargs)
            except Exception:
                _log.exception(f"{qual}_error", service=svc, method=method)
                raise

        if inspect.iscoroutinefunction(func):
            return cast("Callable[P, R]", async_wrapper)
        return sync_wrapper

    if _func is not None:
        return decorator(_func)
    return decorator


__all__ = ["configure_logging", "get_logger", "log_method"]
