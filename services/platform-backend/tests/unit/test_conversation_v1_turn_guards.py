"""Chat turn guards: the stale-claim rule and the request size cap."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from starlette.requests import Request

from repkate_backend.modules.conversation_service_v1.api.router import _read_capped_body
from repkate_backend.modules.conversation_service_v1.exceptions import MessageTooLargeError
from repkate_backend.modules.conversation_service_v1.repository import claim_is_stale

NOW = datetime(2026, 9, 27, 12, 0, tzinfo=UTC)


def test_a_fresh_claim_is_live() -> None:
    assert not claim_is_stale(NOW - timedelta(seconds=30), NOW, 600)


def test_an_old_claim_is_stale() -> None:
    assert claim_is_stale(NOW - timedelta(minutes=11), NOW, 600)


def test_a_claim_without_a_start_time_is_stale() -> None:
    """RUNNING rows written before start times existed: take them over."""
    assert claim_is_stale(None, NOW, 600)


def _request(chunks: list[bytes], content_length: int | None = None) -> Request:
    headers = [] if content_length is None else [(b"content-length", str(content_length).encode())]
    pending = [*chunks]

    async def receive() -> dict:
        body = pending.pop(0) if pending else b""
        return {"type": "http.request", "body": body, "more_body": bool(pending)}

    return Request({"type": "http", "method": "POST", "headers": headers}, receive)


async def test_a_small_body_is_read_whole() -> None:
    assert await _read_capped_body(_request([b"ab", b"cd"]), 10) == b"abcd"


async def test_a_declared_oversize_body_is_refused_before_reading() -> None:
    with pytest.raises(MessageTooLargeError):
        await _read_capped_body(_request([b"x"], content_length=11), 10)


async def test_an_undeclared_oversize_body_is_refused_while_streaming() -> None:
    with pytest.raises(MessageTooLargeError):
        await _read_capped_body(_request([b"123456", b"789012"]), 10)
