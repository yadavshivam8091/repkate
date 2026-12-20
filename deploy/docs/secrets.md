# Secrets

Two tiers, handled differently because they fail differently.

| tier | what | mechanism |
|---|---|---|
| **Customer credentials** | provider logins the product stores on a user's behalf | `SECRETS_BACKEND` — sealedbox / vault / kms. **Never `env`**, which the field's own comment marks dev-only |
| **Infrastructure secrets** | database passwords, service tokens, key material, LLM keys | SOPS-encrypted bundles in this repo — the rest of this document |

The two are separate on purpose: a full compromise of the API service should
yield ciphertext it cannot decrypt. That property only holds if the sealedbox
private key never reaches the backend — it belongs in the sandbox runtime alone.

## Bundles

Secrets are grouped into **objects**, and each service declares only the ones it
needs. The connector service executes ~750 third-party piece packages, so it
receives two bundles and never sees a database credential.

| bundle | contents | consumed by |
|---|---|---|
| `db-app` | app Postgres creds, asyncpg + jdbc URLs | backend, engine, poller, postgres |
| `db-temporal` | Temporal's own Postgres | temporal |
| `svc-tokens` | `RUNTIME_API_TOKEN`, `CONNECTOR_SERVICE_TOKEN`, `WORKFLOW_STREAM_SECRET` | backend, engine, poller, connector |
| `crypto` | sealedbox public key, `CREDENTIAL_KEY1`, `PII_CRYPTO_KEY`, `JWT_SECRET_KEY` | **backend only** |
| `llm` | model provider keys | backend |
| `queue` | `QUEUE_URL`, `QUEUE_KEY_PREFIX` | backend, engine, poller |
| `storage` | S3 credentials | backend |
| `observability` | `LOGFIRE_TOKEN`, `OTLP_AUTH` | all |
| `notifications` | SMTP / Slack / WhatsApp / Twilio | backend |

Templates with placeholder values live in `secrets/templates/`. Encrypted real
values live in `secrets/prod/` and `secrets/stg/`.

## First-time setup

**1 — Generate four keypairs.** Private keys never leave the machine that owns
them, and never appear in a terminal:

```bash
./scripts/secrets-keygen.sh operator      # your laptop
./scripts/secrets-keygen.sh breakglass    # → password manager, then delete locally
ssh prod 'cd /srv/replikate && ./scripts/secrets-keygen.sh prod-server'
ssh stg  'cd /srv/replikate && ./scripts/secrets-keygen.sh stg-server'
```

**2 — Paste the four public recipients into `.sops.yaml`.** They are public;
committing them is expected. The prod and stg rules list *different* recipients,
so staging cannot decrypt production — a cryptographic boundary, not a naming
convention.

**3 — Create the encrypted bundles:**

```bash
mkdir -p secrets/prod
for f in secrets/templates/*.env; do
  cp "$f" "secrets/prod/$(basename "$f")"
  sops -e -i "secrets/prod/$(basename "$f")"   # encrypt in place
  sops "secrets/prod/$(basename "$f")"         # edit — real values
done
./scripts/secrets-verify.sh                     # must pass before committing
```

## Daily use

```bash
sops secrets/prod/db-app.env        # edit; plaintext never touches disk
sops -d secrets/prod/db-app.env     # view
sops updatekeys secrets/prod/*.env  # after changing recipients in .sops.yaml
```

`git diff` shows **which** key changed, never the value — SOPS encrypts values
and leaves keys readable.

## Deploy

```bash
sudo ./scripts/secrets-decrypt.sh prod
docker compose -f compose.prod.yaml up -d
```

Decryption happens **on the target host**, writing to `/run` (tmpfs), so:

- plaintext lives in RAM and is gone on reboot
- a disk backup can never capture it
- **CI holds only an SSH key** — GitHub never gains the ability to read a
  production secret

Putting `SOPS_AGE_KEY` in a GitHub environment secret would be more convenient
and strictly worse: it would make GitHub able to decrypt everything.

## Guards

`scripts/secrets-verify.sh` runs in CI on every push and pull request. It needs
no key, and refuses:

- a file under `secrets/prod` or `secrets/stg` that is not SOPS-encrypted
- a half-encrypted file (metadata footer present, values in the clear)
- anything resembling live key material pasted into a template

Second line of defence: the backend **refuses to start** outside
`APP_ENV=local` if any secret still holds its development default. A missing
value becomes a crash on deploy rather than a silent fallback to localhost — or
to a token committed in this repository.

## Repo rules

- Commit `.env.example` and `secrets/templates/*.env` — placeholders only.
- Never commit `.env`, raw portal credentials, browser profiles, cookies,
  OTPs, or workflow artifacts.
- Raw workflow credentials never travel through compose env vars. They are
  referenced by `credentialRef` and leased at runtime.

## Rotation

1. `sops secrets/prod/<bundle>.env` — set the new value
2. Commit and deploy
3. Revoke the old credential at its source

Removing a compromised **recipient** additionally requires rotating every secret
it could read: the old ciphertext is still in git history, and that key still
opens it.

## Known gap

`compose.prod.yaml` currently defines four services — connector, engine, poller,
gateway. The backend, Postgres, Redis and Temporal are absent, so `db-temporal`,
`crypto`, `llm`, `storage` and `notifications` have no consumer there yet. They
are defined ahead of the topology in the deployment plan (backend and stateful
services on the primary host).
