#!/usr/bin/env bash
# Refuse to let a plaintext secret sit in secrets/prod or secrets/stg.
#
# The gitignore admits those directories so ciphertext can be committed, which
# means one forgotten `sops -e` would publish real credentials. A SOPS-encrypted
# dotenv always carries `sops_version=`, so its absence is decisive — and this
# needs no key, so CI can run it.
set -euo pipefail

fail=0

for dir in secrets/prod secrets/stg; do
  [ -d "$dir" ] || continue
  for f in "$dir"/*; do
    [ -e "$f" ] || continue

    if ! grep -q '^sops_version=' "$f" 2>/dev/null; then
      echo "PLAINTEXT: $f is not SOPS-encrypted" >&2
      fail=1
      continue
    fi

    # Encrypted, but check the values really are: SOPS leaves keys readable, so
    # a truncated or hand-edited file could keep the footer and lose the
    # encryption. Every non-empty value must be an ENC[...] blob.
    #
    # `=.` skips `KEY=` with nothing after it. SOPS leaves empty values as-is
    # and an empty value discloses nothing — flagging them would make a
    # not-yet-filled bundle indistinguishable from a leak.
    if grep -vE '^(#|$|sops_)' "$f" | grep -E '=.' | grep -qvE '=ENC\[' ; then
      echo "PARTIAL: $f has values outside ENC[...] — re-run 'sops -e -i $f'" >&2
      fail=1
    fi
  done
done

# Templates are placeholders by design, but a real value pasted into one would
# be committed in the clear. Anything that looks like live key material fails.
for f in secrets/templates/*.env; do
  [ -e "$f" ] || continue
  if grep -nE '=(sk-|ghp_|xox[baprs]-|AKIA|age1|pylf_)' "$f"; then
    echo "REAL SECRET in template $f — templates hold placeholders only" >&2
    fail=1
  fi
done

# An age PRIVATE key anywhere in the tree. `git add -A` will happily stage one:
# the keygen script writes .txt, and the *.key ignore pattern does not match it.
# Content-matched rather than name-matched, so a rename cannot slip past.
while IFS= read -r f; do
  echo "PRIVATE KEY in the working tree: $f — move it to a password manager and delete it" >&2
  fail=1
done < <(grep -rlE '^AGE-SECRET-KEY-1' . --exclude-dir=.git 2>/dev/null || true)

if [ "$fail" -eq 0 ]; then
  echo "secrets check passed"
fi
exit "$fail"
