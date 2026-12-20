"""Generic adapter registry + factory helper.
Resolution: exact match in registry dict, or dotted import path for out-of-tree adapters.
"""

from __future__ import annotations

from collections.abc import Callable
from importlib import import_module
from typing import Generic, TypeVar, cast

T = TypeVar("T")

# A builder takes the typed settings object and returns a constructed adapter.
Builder = Callable[..., T]


class UnknownBackendError(ValueError):
    """Raised when a configured backend name cannot be resolved."""


class Registry(Generic[T]):
    """Name -> builder registry with a dotted-path import fallback."""

    def __init__(self, kind: str, builders: dict[str, Builder[T]]) -> None:
        self._kind = kind
        self._builders = dict(builders)

    def register(self, name: str, builder: Builder[T]) -> None:
        """Register an additional backend builder under ``name``."""
        self._builders[name] = builder

    def resolve(self, name: str) -> Builder[T]:
        """Return the builder for ``name`` (registry hit or dotted-path import)."""
        if name in self._builders:
            return self._builders[name]
        if "." in name or ":" in name:
            obj = import_string(name)
            return cast("Builder[T]", obj)
        raise UnknownBackendError(
            f"Unknown {self._kind} backend {name!r}. Available: {self.available}"
        )

    def build(self, name: str, *args: object, **kwargs: object) -> T:
        """Resolve ``name`` and invoke its builder with the given arguments."""
        return self.resolve(name)(*args, **kwargs)

    @property
    def available(self) -> list[str]:
        """Sorted list of registered backend names (for error messages)."""
        return sorted(self._builders)


def import_string(dotted: str) -> object:
    """Import and return an object from a ``pkg.module:Class`` / dotted path.

    Django-style fallback used by :meth:`Registry.resolve` for out-of-tree
    adapters.
    """
    if ":" in dotted:
        module_path, _, attr = dotted.partition(":")
    else:
        module_path, _, attr = dotted.rpartition(".")
    if not module_path or not attr:
        raise UnknownBackendError(f"{dotted!r} is not a valid dotted import path")
    try:
        module = import_module(module_path)
        return getattr(module, attr)
    except (ImportError, AttributeError) as exc:
        raise UnknownBackendError(f"Could not import adapter {dotted!r}: {exc}") from exc
