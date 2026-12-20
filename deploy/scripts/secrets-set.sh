#!/usr/bin/env bash
# Fill secret bundles without hand-editing nine encrypted files.
#
#   ./scripts/secrets-set.sh stg                    # every bundle, interactively
#   ./scripts/secrets-set.sh stg db-app             # one bundle
#   ./scripts/secrets-set.sh stg --generate         # only auto-generate; no prompts
#   ./scripts/secrets-set.sh stg db-app --from-file plain.env
#
# Three rules that shape the whole script:
#
#   Values never reach argv.       Anything on a command line lands in shell
#                                  history and in `ps` output for every user on
#                                  the box. Values come from a hidden prompt or
#                                  a file, never from an argument.
#
#   Plaintext never touches the    Decryption goes to a 0600 temp file that is
#   repo directory.                shredded on any exit, including Ctrl-C. The
#                                  encrypted file is only replaced once the new
#                                  ciphertext is written and verified.
#
#   Already-set values are kept.   Re-running is safe; it fills the gaps. Use
#                                  --force to rotate an existing value.
set -euo pipefail

ENVIRONMENT="${1:?usage: secrets-set.sh <prod|stg> [bundle] [--generate] [--force] [--from-file FILE]}"
shift

BUNDLE=""
GENERATE_ONLY=0
FORCE=0
FROM_FILE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --generate)  GENERATE_ONLY=1 ;;
    --force)     FORCE=1 ;;
    --from-file) FROM_FILE="${2:?--from-file needs a path}"; shift ;;
    -*)          echo "unknown flag: $1" >&2; exit 1 ;;
    *)           BUNDLE="$1" ;;
  esac
  shift
done

# One scratch directory, removed on ANY exit path — success, error, or Ctrl-C.
# An interrupted run must not leave a decrypted bundle behind.
SCRATCH="$(mktemp -d)"
chmod 700 "$SCRATCH"
trap 'rm -rf "$SCRATCH"' EXIT INT TERM

DIR="secrets/${ENVIRONMENT}"
[ -d "$DIR" ] || { echo "no bundles at $DIR" >&2; exit 1; }
command -v sops >/dev/null || { echo "sops not installed (brew install sops age)" >&2; exit 1; }

# Keys that should be random rather than typed. A human-chosen service token is
# weaker than 32 bytes of urandom and nobody needs to remember it.
is_generated() {
  case "$1" in
    RUNTIME_API_TOKEN|CONNECTOR_SERVICE_TOKEN|WORKFLOW_STREAM_SECRET) return 0 ;;
    JWT_SECRET_KEY|PII_CRYPTO_KEY|CREDENTIAL_KEY1)                    return 0 ;;
    POSTGRES_PASSWORD|ENGINE_DATABASE_PASSWORD|TEMPORAL_POSTGRES_PASSWORD) return 0 ;;
    RUNTIME_PROFILE_ENCRYPTION_KEY_B64)                               return 0 ;;
    *) return 1 ;;
  esac
}

generate() {
  # No pipe on purpose. `tr ... | head -c` makes head close the pipe, tr dies of
  # SIGPIPE, and pipefail turns that into a script exit — which silently
  # produced no output at all. openssl needs no truncation.
  #
  # Hex rather than base64: these end up in connection strings and HTTP headers,
  # where a stray '/' or '+' would need escaping somewhere downstream.
  openssl rand -hex 32
}

# Values sourced from a plaintext file, if one was given. Read once, up front.
declare -a FILE_KEYS=() FILE_VALS=()
if [ -n "$FROM_FILE" ]; then
  [ -r "$FROM_FILE" ] || { echo "cannot read $FROM_FILE" >&2; exit 1; }
  while IFS='=' read -r k v; do
    case "$k" in ''|\#*) continue ;; esac
    FILE_KEYS+=("$k"); FILE_VALS+=("$v")
  done < "$FROM_FILE"
fi

value_from_file() {
  local want="$1" i
  # bash 3.2 (macOS default) errors on ${!arr[@]} for an empty array under set -u.
  [ "${#FILE_KEYS[@]}" -gt 0 ] || return 1
  for i in "${!FILE_KEYS[@]}"; do
    [ "${FILE_KEYS[$i]}" = "$want" ] && { printf '%s' "${FILE_VALS[$i]}"; return 0; }
  done
  return 1
}

process_bundle() {
  local enc="$1" name; name="$(basename "$enc" .env)"
  local tmp="$SCRATCH/$name.plain"
  ( umask 077 && sops --decrypt "$enc" > "$tmp" )

  local changed=0 line key val new
  local out="$SCRATCH/$name.next"; : > "$out"; chmod 600 "$out"

  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      ''|\#*) printf '%s\n' "$line" >> "$out"; continue ;;
    esac
    key="${line%%=*}"
    val="${line#*=}"

    if [ -n "$val" ] && [ "$FORCE" -eq 0 ]; then
      printf '%s\n' "$line" >> "$out"; continue
    fi

    new=""
    if new_from_file="$(value_from_file "$key")"; then
      new="$new_from_file"
    elif is_generated "$key"; then
      new="$(generate)"
      echo "  $key: generated"
    elif [ "$GENERATE_ONLY" -eq 0 ]; then
      # -s so the value is not echoed to the terminal or captured by scrollback.
      printf '  %s [%s]: ' "$key" "$name" >&2
      read -rs new < /dev/tty || true
      printf '\n' >&2
    fi

    if [ -n "$new" ]; then
      printf '%s=%s\n' "$key" "$new" >> "$out"
      changed=1
    else
      printf '%s\n' "$line" >> "$out"
    fi
  done < "$tmp"

  if [ "$changed" -eq 1 ]; then
    # --filename-override makes SOPS apply the creation rule for the REAL path
    # while reading a temp file, so nothing plaintext is ever written into the
    # repo directory. Encrypt to a staging file and move only on success: a
    # failure here must not truncate the existing ciphertext.
    local encnew="$SCRATCH/$name.enc"
    sops --encrypt --filename-override "$enc" "$out" > "$encnew"
    grep -q '^sops_version=' "$encnew" || { echo "refusing to write unencrypted output for $enc" >&2; return 1; }
    mv "$encnew" "$enc"
    echo "updated $enc"
  else
    echo "unchanged $enc"
  fi
}

targets=()
if [ -n "$BUNDLE" ]; then
  targets=("$DIR/${BUNDLE%.env}.env")
  [ -e "${targets[0]}" ] || { echo "no such bundle: ${targets[0]}" >&2; exit 1; }
else
  for f in "$DIR"/*.env; do targets+=("$f"); done
fi

for t in "${targets[@]}"; do
  echo "── $(basename "$t")"
  process_bundle "$t"
done

echo
./scripts/secrets-verify.sh
