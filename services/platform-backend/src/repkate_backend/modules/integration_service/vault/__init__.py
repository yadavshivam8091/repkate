"""Credential vault: encrypted credential references + envelope crypto. Owns its table AND both crypto layers (key2 always, key1 for runtime-openable"""

from __future__ import annotations

from .model import CredentialRef, CredentialType, WorkflowCredentialBinding
from .repo import CredentialsRepository
from .schema import (
    CredentialBindingCreate,
    CredentialBindingOut,
    CredentialCreate,
    CredentialOut,
    CredentialSecretUpdate,
)
from .service import (
    CredentialInUseError,
    CredentialNotFoundError,
    CredentialsService,
    SecretsBackendError,
    SecretsPort,
    WorkflowUsage,
    WorkflowUsageAdapter,
    WorkflowUsagePort,
)

__all__ = [
    "CredentialBindingCreate",
    "CredentialBindingOut",
    "CredentialCreate",
    "CredentialInUseError",
    "CredentialNotFoundError",
    "CredentialOut",
    "CredentialRef",
    "CredentialSecretUpdate",
    "CredentialType",
    "CredentialsRepository",
    "CredentialsService",
    "SecretsBackendError",
    "SecretsPort",
    "WorkflowCredentialBinding",
    "WorkflowUsage",
    "WorkflowUsageAdapter",
    "WorkflowUsagePort",
]
