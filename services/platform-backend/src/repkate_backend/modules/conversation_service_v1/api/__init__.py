"""Conversation Service V1 — API layer.

chat.py handles user messages. stream.py handles SSE connections.
Both reuse the existing infrastructure (session_service, message_service,
repository) and stream AG-UI events through shared/streaming/agui.py builders.
"""

from __future__ import annotations
