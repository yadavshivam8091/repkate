"""Integration service public exports. Imports are lazy so leaf modules such as the generic connection engine do not"""

from __future__ import annotations

from importlib import import_module
from typing import Any

__all__ = [
    "IntegrationReadinessOut",
    "IntegrationReadinessService",
    "IntegrationServiceModule",
]

_EXPORTS = {
    "IntegrationReadinessOut": (".readiness", "IntegrationReadinessOut"),
    "IntegrationReadinessService": (".readiness", "IntegrationReadinessService"),
    "IntegrationServiceModule": (".module", "IntegrationServiceModule"),
}


def __getattr__(name: str) -> Any:
    try:
        module_name, attribute = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(name) from exc
    value = getattr(import_module(module_name, __name__), attribute)
    globals()[name] = value
    return value
