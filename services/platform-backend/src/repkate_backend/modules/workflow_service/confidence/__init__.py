"""Confidence service — generic, event-driven reputation scoring. Scores opaque ``(namespace, subject_key)`` subjects from `ConfidenceSignal`s. The"""

from __future__ import annotations

from .module import ConfidenceServiceModule
from .schemas import ConfidenceSignal
from .service import ConfidenceService

__all__ = ["ConfidenceService", "ConfidenceServiceModule", "ConfidenceSignal"]
