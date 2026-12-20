"""Keeps an agent's history short: past a window, older messages fold into one
summary message. V1 is mechanical (joined and cut), no model call."""

from __future__ import annotations

from typing import Any

from pydantic_ai.capabilities import ProcessHistory
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    SystemPromptPart,
    TextPart,
    UserPromptPart,
)

KEEP_RECENT = 10


def _plain_text(message: ModelMessage) -> str:
    """Readable text out of a message, for the placeholder summary."""
    return " ".join(
        part.content
        for part in message.parts
        if isinstance(part, (UserPromptPart, TextPart)) and isinstance(part.content, str)
    )


def _naive_summary(messages: list[ModelMessage]) -> str:
    """V1: mechanical summary — concatenate + truncate, no synthesis. If
    `messages` already starts with a prior "[Summary] ..." message, it's just
    one more short string folded into this one — no special-casing needed
    here for that; it matters once this becomes a real LLM call (pass the
    existing summary + only the new messages since, not the full transcript)."""
    joined = " ".join(text for m in messages if (text := _plain_text(m)))
    return joined[:500]


async def compact_messages(messages: list[ModelMessage], window: int = 20) -> list[ModelMessage]:
    if len(messages) <= window:
        return messages
    to_summarize, recent = messages[:-KEEP_RECENT], messages[-KEEP_RECENT:]
    summary_text = f"[Summary] {_naive_summary(to_summarize)}"
    summary = ModelRequest(parts=[SystemPromptPart(content=summary_text)])
    return [summary, *recent]


def compaction(window: int) -> ProcessHistory[Any]:
    """The capability an agent is built with: history past `window` messages folds."""

    async def compact(messages: list[ModelMessage]) -> list[ModelMessage]:
        return await compact_messages(messages, window)

    return ProcessHistory(compact)
