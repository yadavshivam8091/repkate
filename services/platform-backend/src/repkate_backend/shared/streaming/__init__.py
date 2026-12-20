"""Shared streaming wire format (AG-UI) used by the orchestrator (producer) and
the conversation gateway (consumer/frame log)."""

from .agui import (
    PANEL_CONTRACT_VERSION,
    PANEL_REGISTRY,
    AGUIEvent,
    AGUIFrame,
    PanelComponent,
    PanelContractError,
    PanelMode,
    PanelSpec,
    # SpanStack,  # Not currently active
    builders,
    validate_panel,
)

__all__ = [
    "PANEL_CONTRACT_VERSION",
    "PANEL_REGISTRY",
    "AGUIEvent",
    "AGUIFrame",
    "PanelComponent",
    "PanelContractError",
    "PanelMode",
    "PanelSpec",
    # "SpanStack",  # Not currently active
    "builders",
    "validate_panel",
]
