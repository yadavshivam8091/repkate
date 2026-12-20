"""Opaque live-stream topic identities. Live fanout topics never carry raw workflow/run ids — the topic id is an HMAC of the"""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Final

_KIND_PREFIXES: Final[dict[str, str]] = {
    "workflow": "wf",
    "run": "rn",
}


class WorkflowStreamTopics:
    """Derives opaque signed topic ids for the live stream gateway."""

    def __init__(self, secret: str) -> None:
        self._secret = secret.encode("utf-8")

    def _opaque_id(self, kind: str, *parts: str) -> str:
        prefix = _KIND_PREFIXES[kind]
        raw = "|".join((kind, *parts)).encode("utf-8")
        digest = hmac.new(self._secret, raw, hashlib.sha256).digest()
        token = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
        return f"stream:{prefix}:{token[:32]}"

    def workflow(self, workflow_id: str) -> str:
        return self._opaque_id("workflow", workflow_id)

    def run(self, run_id: str) -> str:
        return self._opaque_id("run", run_id)
