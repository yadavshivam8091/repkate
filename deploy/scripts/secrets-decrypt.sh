#!/usr/bin/env bash
# Decrypt one environment's secret bundles to tmpfs, ready for `docker compose up`.
#
# Runs ON the target host at deploy time, so the age private key never leaves
# that machine and CI only ever holds an SSH key. Output goes to /run, which is
# tmpfs on Linux: plaintext lives in RAM, disappears on reboot, and cannot be
# captured by a disk backup.
#
#   sudo ./scripts/secrets-decrypt.sh prod
#   docker compose --env-file /run/replikate/secrets/compose.env -f compose.prod.yaml up -d
set -euo pipefail

ENVIRONMENT="${1:?usage: secrets-decrypt.sh <prod|stg>}"
SRC="secrets/${ENVIRONMENT}"
DEST="${SECRETS_DIR:-/run/replikate/secrets}"

command -v sops >/dev/null || { echo "sops not found on this host" >&2; exit 1; }
[ -d "$SRC" ] || { echo "no bundles at $SRC" >&2; exit 1; }

# SOPS finds the key here; on a server that is /root/.age/key.txt.
export SOPS_AGE_KEY_FILE="${SOPS_AGE_KEY_FILE:-/root/.age/key.txt}"
[ -r "$SOPS_AGE_KEY_FILE" ] || {
  echo "cannot read age key at $SOPS_AGE_KEY_FILE" >&2
  echo "generate one with scripts/secrets-keygen.sh and add its recipient to .sops.yaml" >&2
  exit 1
}

# Fresh directory each deploy: a bundle deleted from the repo must disappear
# here too, or a removed secret keeps being injected from a stale file.
rm -rf "$DEST"
install -d -m 700 "$DEST"

count=0
for f in "$SRC"/*.env; do
  [ -e "$f" ] || { echo "no .env bundles in $SRC" >&2; exit 1; }
  out="$DEST/$(basename "$f")"
  # Write via a 0600 file from the start — never a default-permission file that
  # is chmod'd a moment later.
  (umask 077 && sops --decrypt "$f" > "$out")
  count=$((count + 1))
done

echo "decrypted $count bundle(s) to $DEST"
ls -1 "$DEST"
