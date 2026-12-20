"""How a workflow starts running: trigger types and their activation.

See docs/architecture/WORKFLOW_TRIGGER_MODEL.md for the full design.
"""

from __future__ import annotations

from .extractor import PhraseScheduleExtractor, ScheduleExtractorPort
from .ports import SchedulerPort, TriggerActivator
from .registry import TRIGGER_ACTIVATORS
from .scheduler_activator import SchedulerActivator

__all__ = [
    "TRIGGER_ACTIVATORS",
    "PhraseScheduleExtractor",
    "ScheduleExtractorPort",
    "SchedulerActivator",
    "SchedulerPort",
    "TriggerActivator",
]
