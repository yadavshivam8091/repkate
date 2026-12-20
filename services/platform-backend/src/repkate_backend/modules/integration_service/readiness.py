"""Integration readiness facade — aggregates opaque refs from every subdomain. Composer uses this through a port so it can decide what setup is still missing"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from repkate_backend.core.base import BaseService
from repkate_backend.modules.integration_service.guided_login import SessionStatus
from repkate_backend.modules.integration_service.vault import CredentialType

from .ref_variants import dedupe as _dedupe
from .ref_variants import ref_variants as _ref_variants

if TYPE_CHECKING:
    from repkate_backend.modules.integration_service.guided_login import ConnectService
    from repkate_backend.modules.integration_service.vault import CredentialsService


class CredentialBindingReadinessOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str = Field(..., min_length=1, max_length=80)
    credential_id: str = Field(..., min_length=1, max_length=80)
    binding_id: str = Field(..., min_length=1, max_length=80)
    is_active: bool


class IntegrationReadinessOut(BaseModel):
    """Account-level refs that composer may use for readiness checks.

    This object intentionally contains only opaque refs. It must never include
    raw secrets, OAuth tokens, browser profile data, or portal credentials.
    """

    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(..., min_length=1, max_length=80)
    integration_refs: list[str] = Field(default_factory=list)
    credential_refs: list[str] = Field(default_factory=list)
    profile_refs: list[str] = Field(default_factory=list)
    approvals: list[str] = Field(default_factory=list)
    workflow_credential_bindings: list[CredentialBindingReadinessOut] = Field(
        default_factory=list
    )
    inactive_binding_refs: list[str] = Field(default_factory=list)


class IntegrationReadinessService(BaseService):
    """Account-scoped integration/profile/credential readiness facade."""

    def __init__(self, credentials: CredentialsService, guided_login: ConnectService) -> None:
        self._credentials = credentials
        self._guided_login = guided_login

    def status(self) -> dict[str, str]:
        return {"service": "integration_service", "status": "ready"}

    async def get_readiness(
        self, account_id: str, workflow_id: str | None = None
    ) -> IntegrationReadinessOut:
        """Return opaque account refs available for composer readiness.

        Credential refs are derived from active credential metadata only.
        Profile refs are derived from completed guided-login sessions.
        """
        credentials = await self._credentials.list_credentials(account_id)
        sessions = await self._guided_login.list_sessions(account_id)

        credential_refs: list[str] = []
        integration_refs: list[str] = []
        profile_refs: list[str] = []
        workflow_credential_bindings: list[CredentialBindingReadinessOut] = []
        inactive_binding_refs: list[str] = []

        for credential in credentials:
            credential_refs.extend(_ref_variants("credential_ref", credential.id))
            credential_refs.extend(_ref_variants("credential_ref", credential.name))
            if credential.credential_type in (
                CredentialType.api_key,
                CredentialType.oauth_token,
            ):
                integration_refs.extend(_ref_variants("integration_ref", credential.name))

        for session in sessions:
            if session.status != SessionStatus.completed:
                continue
            profile_refs.extend(_ref_variants("profile_ref", session.portal_name))
            if session.credential_id:
                credential_refs.extend(_ref_variants("credential_ref", session.credential_id))

        if workflow_id is not None:
            bindings = await self._credentials.list_workflow_bindings(workflow_id, account_id)
            for binding in bindings:
                row = CredentialBindingReadinessOut(
                    workflow_id=binding.workflow_id,
                    credential_id=binding.credential_id,
                    binding_id=binding.id,
                    is_active=binding.is_active,
                )
                workflow_credential_bindings.append(row)
                if binding.is_active:
                    credential_refs.extend(_ref_variants("credential_ref", binding.credential_id))
                else:
                    inactive_binding_refs.extend(
                        _ref_variants("credential_binding", binding.credential_id)
                    )

        return IntegrationReadinessOut(
            account_id=account_id,
            integration_refs=_dedupe(integration_refs),
            credential_refs=_dedupe(credential_refs),
            profile_refs=_dedupe(profile_refs),
            workflow_credential_bindings=workflow_credential_bindings,
            inactive_binding_refs=_dedupe(inactive_binding_refs),
        )
