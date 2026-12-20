# Production Operations

## Release gate

```bash
ENV_FILE=/etc/replikate/production.env scripts/validate-production-config.sh
scripts/check-platform-backend-schema.sh
```

Production rejects the local Fernet secret backend. Select Vault Transit or
AWS KMS and use workload identity or an injected short-lived credential where
the provider supports it.

## Observability

The backend exposes:

- `/health/live` for process liveness
- `/health/ready` for database readiness
- `/metrics` for Prometheus request rate, status, and latency

Load `observability/prometheus-alerts.yml` into the production Prometheus rule
loader. Route `severity=page` to the on-call path and `severity=ticket` to the
operations backlog.

Structured access logs include request ID, route template, status, and latency.
Do not log credentials, provider tokens, callback bodies, or browser profiles.

## Secrets

Supported production choices:

- `SECRETS_BACKEND=vault`: HashiCorp Vault Transit encrypt/decrypt/rewrap
- `SECRETS_BACKEND=kms`: AWS KMS encrypt/decrypt with SDK credential chain

Provider credentials for Slack, Meta, Twilio, SMTP, and SES are process
configuration. Workflow JSON stores only opaque refs.

## Backup readiness

Before customer data is enabled:

1. Configure daily `scripts/scheduled-backup.sh` execution.
2. Configure age encryption and offsite rclone destination.
3. Run `scripts/restore-drill-postgres.sh` successfully.
4. Record backup age and restore-drill status in the release checklist.
