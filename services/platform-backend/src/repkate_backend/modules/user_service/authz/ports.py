"""Ports the authorization engine reads through (consumer-defined, in identity).

The workflow domain supplies the adapter (see ``definition/access_reader.py``);
identity depends only on this Protocol + the neutral types in ``access.py``, so the
enforcer never imports the workflow module.
"""

from __future__ import annotations

from typing import Protocol

from .access import AccessLevel, WorkflowAccessInfo


class WorkflowAccessPort(Protocol):
    async def get_by_id(
        self, workflow_id: str, *, account_id: str
    ) -> WorkflowAccessInfo | None: ...

    async def get_access_level(
        self, workflow_id: str, membership_id: str
    ) -> AccessLevel | None: ...
