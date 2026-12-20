# Backups

V1 local backups cover Postgres and MinIO.

Valkey is not backed up by default because Redis Streams are transport, not
durable source of truth.

## Backup scope

| System | Backed up | Reason |
|---|---|---|
| Postgres | Yes | workflow, run, user, runtime metadata |
| MinIO | Yes | encrypted profiles, artifacts, screenshots, debug bundles |
| Valkey | No | queue transport; recover from Postgres/runtime state |

## Create backup

```bash
scripts/backup-now.sh
```

Scheduled operator entrypoint:

```bash
scripts/scheduled-backup.sh
```

It prevents overlapping runs, verifies checksums, applies
`BACKUP_RETENTION_DAYS`, optionally encrypts with `age`, and optionally uploads
the encrypted archive through `rclone`.

Example cron entry:

```cron
15 2 * * * cd /opt/replikate-deployment-artifacts && ENV_FILE=/etc/replikate/production.env scripts/scheduled-backup.sh >> /var/log/replikate-backup.log 2>&1
```

Output:

```text
backups/YYYYMMDD-HHMMSS/
  postgres.dump
  minio/
  checksums.sha256
  backup-manifest.json
```

## Restore Postgres

```bash
scripts/restore-postgres.sh backups/YYYYMMDD-HHMMSS
```

Type `RESTORE_POSTGRES` when prompted.

Non-destructive restore drill against a temporary local database:

```bash
scripts/restore-drill-postgres.sh backups/YYYYMMDD-HHMMSS
```

## Restore MinIO

```bash
scripts/restore-minio.sh backups/YYYYMMDD-HHMMSS
```

Type `RESTORE_MINIO` when prompted.

## Restore safety

Restore scripts refuse to run against non-local targets unless explicitly
overridden:

```bash
ALLOW_NONLOCAL_RESTORE=true scripts/restore-postgres.sh backups/YYYYMMDD-HHMMSS
```

Use that only for deliberate operator-managed restores.

## Production policy

- Set `BACKUP_AGE_RECIPIENT` to encrypt every offsite archive.
- Set `BACKUP_RCLONE_REMOTE` only with encrypted backups enabled.
- Run the Postgres restore drill during release readiness.
- Alert when the scheduled job does not produce a successful verification log.
- MinIO restore drills remain operator-managed until the production object-store
  provider is selected.
