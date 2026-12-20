"""Tests for conversation_service_v1's ProcessHistory-based compaction."""

from __future__ import annotations

from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    SystemPromptPart,
    TextPart,
    UserPromptPart,
)

from repkate_backend.modules.conversation_service_v1.agents.compaction import (
    KEEP_RECENT,
    _naive_summary,
    _plain_text,
    compact_messages,
)


def _turn(i: int) -> list:
    return [
        ModelRequest(parts=[UserPromptPart(content=f"user message {i}")]),
        ModelResponse(parts=[TextPart(content=f"assistant reply {i}")]),
    ]


async def test_compact_messages_below_threshold_returns_unchanged() -> None:
    messages = [m for i in range(3) for m in _turn(i)]
    result = await compact_messages(messages)
    assert result is messages


async def test_compact_messages_above_threshold_summarizes_and_keeps_recent() -> None:
    messages = [m for i in range(15) for m in _turn(i)]  # 30 messages, > default window (20)
    result = await compact_messages(messages)

    assert len(result) == KEEP_RECENT + 1
    assert isinstance(result[0], ModelRequest)
    assert isinstance(result[0].parts[0], SystemPromptPart)
    assert result[0].parts[0].content.startswith("[Summary]")
    assert result[1:] == messages[-KEEP_RECENT:]


def test_plain_text_extracts_user_and_assistant_content() -> None:
    request = ModelRequest(parts=[UserPromptPart(content="hello")])
    response = ModelResponse(parts=[TextPart(content="hi back")])
    assert _plain_text(request) == "hello"
    assert _plain_text(response) == "hi back"


def test_naive_summary_truncates_to_500_chars() -> None:
    long_message = ModelRequest(parts=[UserPromptPart(content="x" * 1000)])
    summary = _naive_summary([long_message])
    assert len(summary) == 500
