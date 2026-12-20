#!/usr/bin/env bash
# Generate one age keypair and print only the PUBLIC recipient.
#
# Run this once per holder: your laptop, the prod host, the stg host, and one
# break-glass key. The private half is written with 0600 and never printed, so
# nothing sensitive lands in your terminal scrollback or a CI log.
#
#   ./scripts/secrets-keygen.sh operator     # → ~/.config/sops/age/keys.txt
#   ./scripts/secrets-keygen.sh prod-server  # → run ON the server, as root
#   ./scripts/secrets-keygen.sh breakglass   # → move the private key OFFLINE
#
# Paste the printed recipient into .sops.yaml. Recipients are public; committing
# them is expected.
set -euo pipefail

NAME="${1:?usage: secrets-keygen.sh <operator|prod-server|stg-server|breakglass>}"

command -v age-keygen >/dev/null || {
  echo "age-keygen not found. macOS: brew install age. Debian: apt install age" >&2
  exit 1
}

case "$NAME" in
  operator)   KEY_FILE="${HOME}/.config/sops/age/keys.txt" ;;
  breakglass) KEY_FILE="./breakglass-age-key.txt" ;;
  *)          KEY_FILE="/root/.age/key.txt" ;;
esac

if [ -e "$KEY_FILE" ]; then
  echo "refusing to overwrite an existing key at $KEY_FILE" >&2
  echo "its recipient is: $(grep -o 'age1[0-9a-z]*' "$KEY_FILE" | head -1)" >&2
  exit 1
fi

install -d -m 700 "$(dirname "$KEY_FILE")"
age-keygen -o "$KEY_FILE" 2>/dev/null
chmod 600 "$KEY_FILE"

echo "private key: $KEY_FILE  (0600, never commit, never paste)"
echo
echo "public recipient for .sops.yaml:"
grep -o 'age1[0-9a-z]*' "$KEY_FILE" | head -1

if [ "$NAME" = "breakglass" ]; then
  cat <<'EOF'

  ⚠ break-glass key: copy the file into your password manager, then delete it
    from this machine. Its whole purpose is to survive every other key being
    lost — a copy sitting next to the others defeats that.
EOF
fi
