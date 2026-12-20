"""PII encryption and blind-index helpers. The database stores randomized authenticated ciphertext for PII values. Lookup"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from repkate_backend.core.config import get_settings

_CIPHERTEXT_PREFIX = "pii:v1:"
#: Domain separation only — the name in it is historical and MUST NOT be
#: renamed: it derives the encryption and blind-index keys, so changing it
#: makes every stored email unreadable and unmatchable. Rotating it is a
#: re-encryption migration, never a find-and-replace.
_HKDF_SALT = b"replikate-pii-crypto-v1"


def normalize_email(value: str) -> str:
    return value.strip().lower()


def normalize_phone(value: str) -> str:
    return re.sub(r"[\s\-\(\)]", "", value.strip())


def normalize_gst(value: str) -> str:
    return value.strip().upper()


def encrypt(value: str | None) -> str | None:
    if value is None:
        return None
    return f"{_CIPHERTEXT_PREFIX}{_crypto().fernet.encrypt(value.encode()).decode()}"


def decrypt(value: str | None) -> str | None:
    if value is None:
        return None
    if not value.startswith(_CIPHERTEXT_PREFIX):
        # Transitional compatibility for pre-migration local rows. The migration
        # rewrites these values so steady-state storage is encrypted.
        return value
    token = value.removeprefix(_CIPHERTEXT_PREFIX)
    try:
        return _crypto().fernet.decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Invalid encrypted PII value") from exc


def hash_lookup(value: str | None, *, normalizer: str | None = None) -> str | None:
    if value is None:
        return None
    normalized = normalize(value, normalizer=normalizer)
    return hmac.new(_crypto().hash_key, normalized.encode(), hashlib.sha256).hexdigest()


def normalize(value: str, *, normalizer: str | None = None) -> str:
    if normalizer == "email":
        return normalize_email(value)
    if normalizer == "phone":
        return normalize_phone(value)
    if normalizer == "gst":
        return normalize_gst(value)
    return value


@lru_cache
def _crypto() -> _PiiCrypto:
    master = get_settings().pii_crypto_key
    enc_key = _derive_key(master, b"encryption")
    hash_key = _derive_key(master, b"blind-index")
    return _PiiCrypto(
        fernet=Fernet(base64.urlsafe_b64encode(enc_key)),
        hash_key=hash_key,
    )


def _derive_key(master: str, info: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=info,
    ).derive(master.encode())


class _PiiCrypto:
    def __init__(self, *, fernet: Fernet, hash_key: bytes) -> None:
        self.fernet = fernet
        self.hash_key = hash_key
