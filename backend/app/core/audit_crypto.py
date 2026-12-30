"""Encryption for audit records (maze bot hits, honeypot triggers, rate-limit bans).

Two modes, chosen by ``AUDIT_LOG_MODE``:

* ``asymmetric`` (default): PyNaCl SealedBox. The public API encrypts with the
  admin's PUBLIC key only. It cannot decrypt, even if fully compromised. Only
  the admin's offline PRIVATE key reads the records.
* ``symmetric``: Fernet (AES-128-CBC + HMAC-SHA256, authenticated). One key
  both encrypts and decrypts.

Records are never stored as plaintext or as a bare hash, because a hash can't
be turned back into readable text.
"""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from nacl.exceptions import CryptoError
from nacl.public import PrivateKey, PublicKey, SealedBox

from app.core.config import get_settings


class AuditEventType(StrEnum):
    bot_hit = "bot_hit"
    honeypot_trigger = "honeypot_trigger"
    rate_limit_ban = "rate_limit_ban"


class AuditKeyError(RuntimeError):
    """A key the configured mode needs is missing or malformed."""


def _public_key() -> PublicKey:
    raw = get_settings().AUDIT_LOG_PUBLIC_KEY
    if not raw:
        raise AuditKeyError("AUDIT_LOG_PUBLIC_KEY is not set")
    try:
        return PublicKey(bytes.fromhex(raw))
    except (ValueError, TypeError) as exc:
        raise AuditKeyError("AUDIT_LOG_PUBLIC_KEY must be 32 bytes of hex") from exc


def _fernet() -> Fernet:
    raw = get_settings().AUDIT_LOG_FERNET_KEY
    if not raw:
        raise AuditKeyError("AUDIT_LOG_FERNET_KEY is not set")
    try:
        return Fernet(raw.encode())
    except (ValueError, TypeError) as exc:
        raise AuditKeyError("AUDIT_LOG_FERNET_KEY is not a valid Fernet key") from exc


def encrypt_record(payload: dict[str, Any]) -> tuple[str, bytes]:
    """Encrypt one record with the configured mode. Returns (mode, ciphertext).
    The server path touches only the public key (asymmetric) or the Fernet key
    (symmetric), never the private key."""
    settings = get_settings()
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    if settings.AUDIT_LOG_MODE == "symmetric":
        return "symmetric", _fernet().encrypt(body)
    return "asymmetric", SealedBox(_public_key()).encrypt(body)


def decrypt_record(
    mode: str,
    ciphertext: bytes,
    *,
    private_key_hex: str | None = None,
    fernet_key: str | None = None,
) -> dict[str, Any]:
    """Decrypt one record. Used by the admin tool, never by the public API.
    Raises AuditKeyError for a missing key and ValueError for a wrong key or
    tampered ciphertext."""
    if mode == "asymmetric":
        if not private_key_hex:
            raise AuditKeyError("the private key is required to read asymmetric records")
        try:
            box = SealedBox(PrivateKey(bytes.fromhex(private_key_hex)))
            body = box.decrypt(ciphertext)
        except (ValueError, TypeError, CryptoError) as exc:
            raise ValueError("cannot decrypt: wrong key or tampered record") from exc
    elif mode == "symmetric":
        if not fernet_key:
            raise AuditKeyError("the Fernet key is required to read symmetric records")
        try:
            body = Fernet(fernet_key.encode()).decrypt(ciphertext)
        except (InvalidToken, ValueError, TypeError) as exc:
            raise ValueError("cannot decrypt: wrong key or tampered record") from exc
    else:
        raise ValueError(f"unknown audit log mode: {mode!r}")
    return json.loads(body)


def generate_asymmetric_keypair() -> tuple[str, str]:
    """(private_hex, public_hex). Run once, offline. Keep the private key off the public API host."""
    key = PrivateKey.generate()
    return key.encode().hex(), key.public_key.encode().hex()


def generate_fernet_key() -> str:
    return Fernet.generate_key().decode()
