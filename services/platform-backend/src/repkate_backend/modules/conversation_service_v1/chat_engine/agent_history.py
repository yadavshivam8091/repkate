"""Bound and sanitize Pydantic AI message history before persistence or replay."""

from __future__ import annotations

import json
import re
from typing import Any

MAX_HISTORY_RUNS = 12
MAX_HISTORY_CHARS = 120_000
MAX_HISTORY_STRING_CHARS = 8_000
_SENSITIVE_KEY = re.compile(
    r"(^|_)(authorization|cookie|credential|otp|pass(word)?|secret|token|api_?key)($|_)",
    re.IGNORECASE,
)


def compact_history(raw: object) -> list[dict[str, object]]:
    """Keep complete recent agent runs and remove redundant/sensitive metadata."""
    if not isinstance(raw, list):
        return []

    groups: list[list[dict[str, object]]] = []
    group_keys: list[str] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        run_id = str(item.get("run_id") or f"message:{index}")
        if not groups or group_keys[-1] != run_id:
            groups.append([])
            group_keys.append(run_id)
        groups[-1].append(_sanitize_message(item))

    groups = groups[-MAX_HISTORY_RUNS:]
    while len(groups) > 1 and _serialized_size(groups) > MAX_HISTORY_CHARS:
        groups.pop(0)
    return [message for group in groups for message in group]


def _sanitize_message(message: dict[str, Any]) -> dict[str, object]:
    # The current agent instructions are injected on every run; retaining old copies
    # wastes context and can preserve obsolete policy after a prompt update.
    omitted = {"instructions", "usage", "provider_details"}
    return {
        str(key): _redact(value, key=str(key))
        for key, value in message.items()
        if key not in omitted
    }


def _redact(value: object, *, key: str = "") -> object:
    if _SENSITIVE_KEY.search(key):
        return "[redacted]"
    if isinstance(value, dict):
        return {str(k): _redact(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str) and len(value) > MAX_HISTORY_STRING_CHARS:
        return f"{value[:MAX_HISTORY_STRING_CHARS]}...[truncated]"
    return value


def _serialized_size(groups: list[list[dict[str, object]]]) -> int:
    return len(json.dumps(groups, separators=(",", ":"), default=str))
