"""Confidence service stream + group names."""

from __future__ import annotations

from typing import Final

#: Generic confidence-signal stream — any producer (browser handler, composer, …)
#: publishes a ``ConfidenceSignal`` here.
SIGNAL_STREAM: Final = "confidence:signals"
SIGNAL_GROUP: Final = "confidence-signals"
