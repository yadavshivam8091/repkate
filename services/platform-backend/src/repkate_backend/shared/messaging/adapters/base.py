"""Optional shared base for queue adapters. Holds boilerplate common to concrete brokers — JSON (de)serialization of the"""

from __future__ import annotations

import json
from abc import ABC
from typing import Any


class BaseQueueAdapter(ABC):
    """Shared serialization/lease helpers for concrete queue adapters."""

    @staticmethod
    def _serialize(message: dict[str, Any]) -> bytes:
        """Encode a message dict to bytes for the wire."""
        return json.dumps(message, separators=(",", ":"), sort_keys=True).encode("utf-8")

    @staticmethod
    def _deserialize(raw: bytes) -> dict[str, Any]:
        """Decode wire bytes back into a message dict."""
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("Queue payload must decode to a JSON object")
        return value
