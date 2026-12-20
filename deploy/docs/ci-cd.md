# CI/CD — branches, images, secrets

## Branches

| branch | meaning | image tags produced |
|---|---|---|
| `stg` | default branch; everything lands here first | `stg`, `stg-<sha>` |
| `prod` | what is deployed | `prod`, `prod-<sha>`, `latest` |

`prod` is cut from `stg`, never committed to directly. Promotion is a
fast-forward:

```bash
git checkout prod && git merge --ff-only stg && git push origin prod
```

A pull request builds but does not push. Fork PRs therefore never see registry
credentials.

## Images

Registry is GHCR: `ghcr.io/repkate-enterprises/<repo>`.

Three services produce images — `repkate-platform-backend`,
`repkate-external-connectors-service`, `repkate-workflow-execution-engine`.
`repkate-web-platform` deploys from the repo to Vercel/Cloudflare Pages, so its
workflow only runs checks.

Every image is built for **linux/amd64 and linux/arm64** in one manifest, so
the x86 host and the ARM host each pull their own architecture and **neither
server ever builds**. That matters: a Maven build on a 4 vCPU box would compete
with production.

**Deploy by digest or `<branch>-<sha>`, not by a moving tag.** `prod` and
`latest` move; `prod-a1b2c3d` does not. A rollback should name something that
cannot have changed underneath you.

## Environments

Configured on each service repo:

| environment | allowed branch | holds |
|---|---|---|
| `staging` | `stg` | secrets for the dev/staging target |
| `production` | `prod` | secrets for the live target |

Branch policies are enforced by GitHub — a workflow running on `stg` cannot
read `production` secrets even if it asks for that environment. That is the
control, not convention.

## Where secrets go

**Nothing is needed for build and push.** `GITHUB_TOKEN` is injected
automatically and `permissions: packages: write` is declared in the workflow.
Do not create a PAT for GHCR.

Deploy secrets belong in the **environment**, not the repository, so a
`stg` build cannot reach production credentials:

| scope | name | notes |
|---|---|---|
| environment | `SSH_HOST` | target server |
| environment | `SSH_USER` | deploy user, not root |
| environment | `SSH_KEY` | ed25519 private key, deploy-only |
| environment | `COOLIFY_WEBHOOK_<SERVICE>` | if deploying via Coolify instead of SSH |

Repository **variables** (not secrets) for non-sensitive values that differ per
service: `REGISTRY`, image names, service names.

Never put application secrets — database URLs, the credential-vault key,
provider tokens — in GitHub. Those belong on the servers, in `age`-encrypted
env files or a vault. GitHub only needs enough to *reach* the server.

## Adding a deploy step later

```yaml
deploy:
  needs: image
  if: github.ref == 'refs/heads/prod'
  runs-on: ubuntu-latest
  environment: production        # ← this line is what gates the secrets
  steps:
    - run: ssh $SSH_USER@$SSH_HOST 'cd /srv/replikate && docker compose pull && docker compose up -d'
```

The `environment:` key is load-bearing. Without it the job runs with repository
secrets only and the branch policy above does nothing.
