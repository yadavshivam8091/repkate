"""Shared queue/event transport (the one piece of cross-module infrastructure). Exposes the ``QueuePort`` interface, the stream-name constants, the message"""

from repkate_backend.shared.messaging.ports import QueuePort

__all__ = ["QueuePort"]
