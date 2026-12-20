"""Services module. ``ConversationService`` is exported lazily so importing a leaf submodule of this"""


from __future__ import annotations

from importlib import import_module
from typing import Any

__all__ = ["ConversationService"]


def __getattr__(name: str) -> Any:
    if name != "ConversationService":
        raise AttributeError(name)
    value = import_module(".conversation_service", __name__).ConversationService
    globals()[name] = value
    return value
