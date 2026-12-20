"""Credential delete-warning: deleting a credential in use by workflows is blocked
(unless force=True). Reverse-lookup via the WorkflowUsagePort."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.integration_service.vault import (
    CredentialInUseError,
    CredentialsService,
    WorkflowUsage,
)


class FakeRepo:
    def __init__(self, cred: Any) -> None:
        self.cred = cred
        self.deactivated = False

    async def get_by_id(self, credential_id: str, *, account_id: str | None = None) -> Any:
        return self.cred if self.cred and self.cred.id == credential_id else None

    async def has_active_bindings(self, credential_id: str, account_id: str) -> bool:
        return False

    async def deactivate(self, credential_id: str, account_id: str) -> bool:
        self.deactivated = True
        return True


class FakeUsage:
    def __init__(self, by_ref: dict[str, list[WorkflowUsage]]) -> None:
        self.by_ref = by_ref

    async def workflows_using(self, account_id: str, ref: str) -> list[WorkflowUsage]:
        return self.by_ref.get(ref, [])


def _cred() -> Any:
    return SimpleNamespace(id="cred_1", name="WhatsApp", account_id="acct_1")


@pytest.mark.asyncio
async def test_delete_blocked_when_workflow_uses_credential() -> None:
    repo = FakeRepo(_cred())
    usage = FakeUsage(
        {"credential_ref:whatsapp": [WorkflowUsage("wf_1", "Send GST report", "active")]}
    )
    service = CredentialsService(repo, secrets=None, workflow_usage=usage)  # type: ignore[arg-type]

    with pytest.raises(CredentialInUseError, match="used by 1 workflow"):
        await service.delete_credential("cred_1", "acct_1")
    assert repo.deactivated is False


@pytest.mark.asyncio
async def test_force_deletes_despite_usage() -> None:
    repo = FakeRepo(_cred())
    usage = FakeUsage(
        {"credential_ref:whatsapp": [WorkflowUsage("wf_1", "Send GST report", "active")]}
    )
    service = CredentialsService(repo, secrets=None, workflow_usage=usage)  # type: ignore[arg-type]

    await service.delete_credential("cred_1", "acct_1", force=True)
    assert repo.deactivated is True


@pytest.mark.asyncio
async def test_delete_allowed_when_unused() -> None:
    repo = FakeRepo(_cred())
    service = CredentialsService(repo, secrets=None, workflow_usage=FakeUsage({}))  # type: ignore[arg-type]

    await service.delete_credential("cred_1", "acct_1")
    assert repo.deactivated is True
