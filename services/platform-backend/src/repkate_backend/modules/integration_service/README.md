# integration (integration_service)

**Capability:** account ↔ external-system connections — credential vault (SecretsPort backends, key1 seal), connections lifecycle (connect/validate/usage/revoke), guided login, platform credentials, runtime credential leases.

- **Sub-modules:** credential_vault/, connection_service/, platform_credential/, guided_login/ (each with own ports).
- **Ports offered:** connection status + runtime lease (token-guarded), readiness refs for validation.
- **Tables:** connector_connection, credential_*, guided_login_*.
- **Connection ownership:** provider fields, auth behavior, OAuth endpoints, and
  validation requests live in `repkate-core` as `ConnectionSpec`. The backend
  connection service is the generic HTTP, OAuth-callback, and credential-storage
  shell; it has no provider-specific connection handlers.
