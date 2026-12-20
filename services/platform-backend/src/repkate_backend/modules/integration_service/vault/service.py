"""Credential vault — reference management + dual-layer crypto (key2 for storage,
key1 for runtime-openable credentials). Both crypto layers live in one place."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from cryptography.fernet import Fernet

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseService
from repkate_backend.core.exceptions import AppError, ConflictError, NotFoundError

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..ref_variants import dedupe, ref_variants
from .model import CredentialRef
from .repo import CredentialsRepository
from .schema import CredentialBindingOut, CredentialCreate, CredentialOut

# ── Exceptions ──────────────────────────────────────────────────────────────


class CredentialNotFoundError(NotFoundError):
    code = "credential_not_found"


class CredentialInUseError(ConflictError):
    code = "credential_in_use"


class SecretsBackendError(AppError):
    """Raised when the secrets adapter fails."""

    status_code = 502
    code = "secrets_backend_error"


# ── Ports ───────────────────────────────────────────────────────────────────


@runtime_checkable
class SecretsPort(Protocol):
    """Encrypts/decrypts secret material via the managed key backend."""

    async def encrypt(self, plaintext: bytes, *, key_id: str | None = None) -> str:
        """Encrypt ``plaintext``; return an opaque, storable ciphertext ref."""
        ...

    async def decrypt(self, ciphertext_ref: str) -> bytes:
        """Decrypt a previously stored ciphertext reference."""
        ...


@dataclass(frozen=True, slots=True)
class WorkflowUsage:
    """An active workflow whose current version references a credential ref."""

    workflow_id: str
    name: str
    status: str


@runtime_checkable
class WorkflowUsagePort(Protocol):
    """Active workflows referencing ``ref`` (e.g. ``credential_ref:whatsapp``).

    The vault depends on this to answer "which active workflows reference this
    credential?" before a delete, so it can warn (or block, behind ``force``).
    The concrete adapter wraps ``workflow_api_service``'s reverse lookup and is
    wired in at the module boundary — keeping this a Protocol means the vault
    never hard-imports the workflow module.
    """

    async def workflows_using(self, account_id: str, ref: str) -> list[WorkflowUsage]: ...


class WorkflowUsageAdapter:
    """Implements ``WorkflowUsagePort`` over workflow_api's ``WorkflowUsageService``
    (the GIN-indexed ``resource_refs`` reverse lookup). Built from the session
    factory directly — no ``app.state`` ordering dependency on workflow_api."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        from repkate_backend.modules.workflow_service.definition.repositories import (
            WorkflowRepository,
        )
        from repkate_backend.modules.workflow_service.definition.usage_service import (
            WorkflowUsageService,
        )

        self._usage = WorkflowUsageService(WorkflowRepository(session_factory))

    async def workflows_using(self, account_id: str, ref: str) -> list[WorkflowUsage]:
        rows = await self._usage.workflows_using(account_id, ref)
        return [
            WorkflowUsage(workflow_id=r["workflow_id"], name=r["name"], status=r["status"])
            for r in rows
        ]


# ── Service ─────────────────────────────────────────────────────────────────


class CredentialsService(BaseService):
    """Credential reference management + envelope crypto."""

    def __init__(
        self,
        repository: CredentialsRepository,
        secrets: SecretsPort,
        workflow_usage: WorkflowUsagePort | None = None,
        *,
        credential_key1: str | None = None,
    ) -> None:
        self._repository = repository
        self._secrets = secrets
        #: optional reverse-lookup — warns/blocks deleting a credential in use by workflows.
        self._workflow_usage = workflow_usage
        #: Shared inner (key1) Fernet key. The runtime holds the same key and
        #: opens the blob after this service peels key2.
        self._credential_key1 = credential_key1

    # -- key1: the inner layer the runtime can open --

    def _seal_key1(self, plaintext: str) -> str:
        """Wrap ``plaintext`` in the inner (key1) layer. A missing key is a hard
        error rather than a silent plaintext store — an unsealed blob would fail
        to open in the runtime."""
        if not self._credential_key1:
            raise RuntimeError(
                "CREDENTIAL_KEY1 is not configured; runtime-openable credentials "
                "cannot be sealed and the runtime could not open them"
            )
        return Fernet(self._credential_key1.encode()).encrypt(plaintext.encode()).decode()

    def _unseal_key1(self, sealed: str) -> str:
        """Open the inner (key1) layer. Mirror of ``_seal_key1`` — a missing key
        is a hard error, never a silent passthrough."""
        if not self._credential_key1:
            raise RuntimeError(
                "CREDENTIAL_KEY1 is not configured; runtime-openable credentials "
                "cannot be opened"
            )
        return Fernet(self._credential_key1.encode()).decrypt(sealed.encode()).decode()

    # -- store / reveal / rotate --

    async def store(
        self, account_id: str, req: CredentialCreate, *, runtime_openable: bool = False
    ) -> CredentialOut:
        """Encrypt ``req.secret`` and persist only the opaque reference.

        ``runtime_openable`` adds the inner key1 layer so the runtime can open
        the blob itself after this service's key2 layer is peeled.
        """
        secret = self._seal_key1(req.secret) if runtime_openable else req.secret
        ciphertext_ref = await self._secrets.encrypt(secret.encode())
        _, key_version, _ = self._parse_ref(ciphertext_ref)
        ref = await self._repository.create(
            id=new_id("credential"),
            account_id=account_id,
            name=req.name,
            credential_type=req.credential_type,
            ciphertext_ref=ciphertext_ref,
            key_version=key_version,
        )
        return CredentialOut.model_validate(ref)

    async def list_credentials(self, account_id: str) -> list[CredentialOut]:
        refs = await self._repository.list_by_account(account_id)
        return [CredentialOut.model_validate(r) for r in refs]

    async def get_credential(self, credential_id: str, account_id: str) -> CredentialOut:
        ref = await self._repository.get_by_id(credential_id, account_id=account_id)
        if ref is None:
            raise CredentialNotFoundError(f"Credential '{credential_id}' not found")
        return CredentialOut.model_validate(ref)

    async def delete_credential(
        self, credential_id: str, account_id: str, *, force: bool = False
    ) -> None:
        ref = await self._repository.get_by_id(credential_id, account_id=account_id)
        if ref is None:
            raise CredentialNotFoundError(f"Credential '{credential_id}' not found")
        if not force:
            using = await self._workflows_using(account_id, ref)
            if using:
                names = ", ".join(w.name for w in using[:5])
                more = "" if len(using) <= 5 else f" (+{len(using) - 5} more)"
                raise CredentialInUseError(
                    f"Credential is used by {len(using)} workflow(s): {names}{more}. "
                    "Pass force=true to delete anyway."
                )
            if await self._repository.has_active_bindings(credential_id, account_id):
                raise CredentialInUseError(
                    "Credential is bound to an active workflow; remove the binding first"
                )
        deleted = await self._repository.deactivate(credential_id, account_id)
        if not deleted:
            raise CredentialNotFoundError(f"Credential '{credential_id}' not found")

    async def workflows_using_credential(
        self, credential_id: str, account_id: str
    ) -> list[WorkflowUsage]:
        """Public: active workflows that reference this credential — the impact
        list shown to the user before they confirm a disconnect/delete. Returns
        an empty list if the credential does not exist (nothing to warn about)."""
        ref = await self._repository.get_by_id(credential_id, account_id=account_id)
        if ref is None:
            return []
        return await self._workflows_using(account_id, ref)

    async def _workflows_using(
        self, account_id: str, credential: CredentialRef
    ) -> list[WorkflowUsage]:
        """Active workflows whose resource_refs reference this credential (by name or id)."""
        if self._workflow_usage is None:
            return []
        refs = dedupe(
            ref_variants("credential_ref", credential.name)
            + ref_variants("credential_ref", credential.id)
        )
        seen: set[str] = set()
        using: list[WorkflowUsage] = []
        for ref in refs:
            for workflow in await self._workflow_usage.workflows_using(account_id, ref):
                if workflow.workflow_id not in seen:
                    seen.add(workflow.workflow_id)
                    using.append(workflow)
        return using

    async def bind_workflow(
        self, credential_id: str, workflow_id: str, account_id: str
    ) -> CredentialBindingOut:
        if await self._repository.get_by_id(credential_id, account_id=account_id) is None:
            raise CredentialNotFoundError(f"Credential '{credential_id}' not found")
        existing = await self._repository.get_active_binding(
            workflow_id, credential_id, account_id
        )
        if existing is not None:
            return CredentialBindingOut.model_validate(existing)
        row = await self._repository.create_binding(
            id=new_id("workflow_credential_binding"),
            account_id=account_id,
            workflow_id=workflow_id,
            credential_id=credential_id,
        )
        return CredentialBindingOut.model_validate(row)

    async def unbind_workflow(self, binding_id: str, account_id: str) -> None:
        if not await self._repository.deactivate_binding(binding_id, account_id):
            raise CredentialNotFoundError("Credential binding not found")

    async def list_workflow_bindings(
        self, workflow_id: str, account_id: str
    ) -> list[CredentialBindingOut]:
        rows = await self._repository.list_workflow_bindings(workflow_id, account_id)
        return [CredentialBindingOut.model_validate(row) for row in rows]

    async def replace_bound_secret(
        self, credential_id: str, workflow_id: str, account_id: str, secret: str
    ) -> CredentialOut:
        binding = await self._repository.get_active_binding(
            workflow_id, credential_id, account_id
        )
        if binding is None:
            raise CredentialNotFoundError("Credential is not bound to this workflow")
        ciphertext_ref = await self._secrets.encrypt(secret.encode())
        _, key_version, _ = self._parse_ref(ciphertext_ref)
        updated = await self._repository.update_ciphertext(
            credential_id, ciphertext_ref=ciphertext_ref, key_version=key_version
        )
        if updated is None:
            raise CredentialNotFoundError(f"Credential '{credential_id}' not found")
        return CredentialOut.model_validate(updated)

    async def replace_secret(
        self,
        credential_id: str,
        account_id: str,
        secret: str,
        *,
        runtime_openable: bool = False,
    ) -> CredentialOut:
        """Internal connection-engine rotation path (not workflow-binding scoped).

        ``runtime_openable`` must match what the credential was stored with, so a
        refresh doesn't strip the inner key1 layer the runtime needs.
        """
        if runtime_openable:
            secret = self._seal_key1(secret)
        ciphertext_ref = await self._secrets.encrypt(secret.encode())
        _, key_version, _ = self._parse_ref(ciphertext_ref)
        updated = await self._repository.update_ciphertext(
            credential_id, ciphertext_ref=ciphertext_ref, key_version=key_version
        )
        if updated is None or updated.account_id != account_id:
            raise CredentialNotFoundError(f"Credential '{credential_id}' not found")
        return CredentialOut.model_validate(updated)

    async def reveal_secret(
        self,
        credential_id: str,
        account_id: str | None = None,
        *,
        runtime_openable: bool = False,
    ) -> bytes:
        """Decrypt and return the raw secret bytes.

        Used internally by the connections service and runtime — never exposed
        via API. Pass ``account_id`` to scope the lookup (connect path); omit
        for internal runtime use where account scoping is already enforced
        upstream. ``runtime_openable`` peels the inner key1 layer too, yielding
        plaintext — it must match how the credential was stored.
        """
        ref = await self._repository.get_by_id(credential_id, account_id=account_id)
        if ref is None:
            raise CredentialNotFoundError(f"Credential '{credential_id}' not found")
        raw = await self._secrets.decrypt(ref.ciphertext_ref)
        if runtime_openable:
            return self._unseal_key1(raw.decode()).encode()
        return raw

    @staticmethod
    def _parse_ref(ref: str) -> tuple[str, str, str]:
        """Split ``backend:key_version:ciphertext`` into its three parts."""
        parts = ref.split(":", 2)
        if len(parts) != 3:
            raise ValueError(f"Malformed ciphertext ref: {ref!r}")
        return parts[0], parts[1], parts[2]
