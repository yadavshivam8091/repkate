"""Trigger activation registry — what ActivateTriggersNode iterates.
Maps WorkflowDocument trigger fields to NodeContext activator attributes."""

from __future__ import annotations

#: `WorkflowDocument` field name -> `NodeContext` attribute name.
#:
#: `poll_triggers` is a property, not a stored field — the activation node reads
#: it with getattr like any other, so a derived trigger source costs nothing extra.
TRIGGER_ACTIVATORS: dict[str, str] = {
    "scheduler": "scheduler",
    "poll_triggers": "poll",
}
