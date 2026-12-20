"""The one action endpoint (INTERFACE_SPEC_V2 §4.4): the spec is the allowlist,
the verbs are dispatched here, and a double press runs once."""

from .allow import bindings_of, is_bulk, permitted
from .dispatch import BROWSER_ONLY, dispatch, dispatch_many
from .idempotency import SeenKeys

__all__ = [
    "BROWSER_ONLY",
    "SeenKeys",
    "bindings_of",
    "dispatch",
    "dispatch_many",
    "is_bulk",
    "permitted",
]
