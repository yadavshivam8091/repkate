# Connector service — wraps ~750 Activepieces piece packages behind /v1/execute.
#
# Node 22 LTS (not 25): this runs unattended in a container, so it tracks the
# supported line rather than current. bookworm-slim, not alpine — some piece
# packages ship native bindings that expect glibc, and a musl surprise would
# only surface at request time for one provider.
#
# The dependency tree is ~1.3 GB, so the layer order matters more than usual:
# package files are copied alone first, and node_modules is only rebuilt when the
# lockfile actually changes — not on every source edit.

# ── deps (full, incl. dev) — needed to compile ────────────────────────────────
FROM node:22-bookworm-slim AS deps
WORKDIR /app
# A handful of transitive deps (cpu-features via ssh2, better-sqlite3) are native
# and run node-gyp on install, which needs a C/C++ toolchain. It lives only in the
# build stages — the runtime image copies the already-compiled node_modules.
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential python3 \
 && rm -rf /var/lib/apt/lists/*
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# ── build ─────────────────────────────────────────────────────────────────────
FROM deps AS build
WORKDIR /app
COPY tsconfig.json ./
COPY src ./src
# scripts/ holds the connector-registry generator that prebuild runs, so the
# image regenerates from the folders actually present rather than trusting a
# committed file.
COPY scripts ./scripts
RUN npm run build

# ── prod deps only (drops typescript/vitest/eslint from the final image) ──────
FROM node:22-bookworm-slim AS prod-deps
WORKDIR /app
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential python3 \
 && rm -rf /var/lib/apt/lists/*
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force

# ── runtime ───────────────────────────────────────────────────────────────────
FROM node:22-bookworm-slim AS runtime
ENV NODE_ENV=production \
    PORT=8081
WORKDIR /app

COPY --from=prod-deps /app/node_modules ./node_modules
COPY --from=build     /app/dist         ./dist
COPY package.json ./

# The stock `node` user, never root: a piece executes third-party HTTP logic, so
# the blast radius of a bad dependency should not include the container itself.
USER node

EXPOSE 8081

# No curl in slim — use the runtime that is already here.
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:'+(process.env.PORT||8081)+'/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]

# Exec form so node is PID 1 and receives SIGTERM directly — server.ts drains
# in-flight provider calls on that signal instead of dropping them.
CMD ["node", "dist/server.js"]
