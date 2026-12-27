"""Device attestation: Play Integrity (Android) + App Attest (iOS).

Binds sensitive actions to a genuine, untampered app binary on a genuine
device. The client obtains a platform proof bound to an action
(``attestation_request_hash``), the server verifies it against the platform
(Google's decode endpoint / Apple's attestation-object cryptography), and a
short-lived, action-scoped grant is recorded. Enforcement is ON by default
(``ATTESTATION_REQUIRED``): sensitive endpoints demand a fresh grant, and
the layer fails closed — no provider configured -> endpoints answer an
honest 503 and gated actions refuse; a token clears only when its identity
matches the pinned official values (Play: package name + signing-certificate
SHA-256 digest; App Attest: rpIdHash over the pinned app id), never on
generic token validity alone. Failed attempts are tarpitted (jittered delay
plus a risk signal), maze-style, so probing costs time.

Full design, diagrams and failure-mode table: docs/ATTESTATION_AND_SIGNING.md.
Attestation failure reasons are server-side taxonomy only; clients receive
one generic refusal, matching the request-signing checker.
"""

import asyncio
import base64
import hashlib
import json
import random
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.auth.models import AttestationChallenge, AttestationGrant, DeviceAttestation

PAYMENT_CHECKOUT_ACTION = "payment.checkout"
PAYOUT_ACCOUNT_ACTION = "payout.account"

GRANT_TTL = timedelta(minutes=10)
CHALLENGE_TTL = timedelta(minutes=5)
PLAY_MAX_TOKEN_AGE_MS = 300_000
PLAY_REQUIRED_DEVICE_LABELS = ("MEETS_DEVICE_INTEGRITY",)
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_SCOPE = "https://www.googleapis.com/auth/playintegrity"


class AttestationError(Exception):
    """Verification failed. ``reason`` is server-side taxonomy for logs and
    tests; it must never be returned to the device verbatim."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def generic_refusal() -> HTTPException:
    return HTTPException(
        status.HTTP_403_FORBIDDEN,
        "Device verification could not be completed. Update the app and try again.",
    )


def not_configured() -> HTTPException:
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Device verification is not available on this server yet.",
    )


def _normalize_cert_digest(value: str) -> str:
    return (value or "").replace(":", "").replace(" ", "").strip().lower()


def pinned_cert_digests() -> list[str]:
    """Official Play signing-certificate SHA-256 digests (config-pinned).

    Comma-separated in PLAY_INTEGRITY_CERT_SHA256 so an app-signing key
    rotation can pin old + new during the overlap. Normalised to bare
    lowercase hex — the form Google reports is colon-separated uppercase.
    """
    raw = get_settings().PLAY_INTEGRITY_CERT_SHA256 or ""
    return [d for d in (_normalize_cert_digest(part) for part in raw.split(",")) if d]


def play_cert_pin_configured() -> bool:
    return bool(pinned_cert_digests())


async def tarpit_delay(db: AsyncSession, user_id: Any, *, path: str = "") -> None:
    """Make a failed attestation attempt cost time, maze-style.

    Records an ``attestation_failed`` risk signal (weight 10), then sleeps
    a jittered delay within the configured bounds. The refusal that
    follows is byte-identical either way — only the attacker's clock
    notices. Never raises: recording/delay problems must not change the
    refusal outcome (and a 0 bound disables the sleep, as in tests).
    """
    try:
        from app.core.risk import record_risk_signal

        await record_risk_signal(
            db,
            reason="attestation_failed",
            user_id=str(user_id) if user_id else None,
            path=path,
        )
    except Exception:  # noqa: BLE001 - telemetry must never break the refusal
        pass
    settings = get_settings()
    lo = max(float(settings.ATTESTATION_FAIL_DELAY_MIN_SECONDS or 0.0), 0.0)
    hi = max(float(settings.ATTESTATION_FAIL_DELAY_MAX_SECONDS or 0.0), lo)
    delay = lo if hi == lo else random.uniform(lo, hi)
    if delay > 0:
        await asyncio.sleep(delay)


# ------------------------------------------------------------ grant binding ----


def attestation_request_hash(action: str) -> str:
    """The Play Integrity requestHash (and the grant scope) for an action:
    base64url SHA-256 over a domain-separated action string. The client
    requests its integrity token with exactly this hash; Google echoes it
    back inside the verdict, binding the proof to this action only."""
    digest = hashlib.sha256(b"tf-attest-grant:v1:" + action.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def grant_client_data(action: str, nonce: bytes) -> bytes:
    """The opaque clientData an App Attest assertion signs for a grant."""
    return b"tf-attest-grant:v1:" + action.encode() + b":" + nonce


def grant_client_data_hash(action: str, nonce: bytes) -> bytes:
    return hashlib.sha256(grant_client_data(action, nonce)).digest()


# ------------------------------------------------------------- configuration ----


def _service_account_info() -> dict[str, Any] | None:
    settings = get_settings()
    raw = settings.GOOGLE_SERVICE_ACCOUNT_JSON
    if not raw and settings.GOOGLE_SERVICE_ACCOUNT_FILE:
        try:
            raw = Path(settings.GOOGLE_SERVICE_ACCOUNT_FILE).read_text(encoding="utf-8")
        except OSError:
            raw = None
    if not raw:
        return None
    try:
        info = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(info, dict) or not info.get("client_email") or not info.get("private_key"):
        return None
    return info


def play_integrity_configured() -> bool:
    settings = get_settings()
    return bool(settings.PLAY_INTEGRITY_PACKAGE_NAME) and _service_account_info() is not None


def root_ca_pem() -> bytes | None:
    path = get_settings().APP_ATTEST_ROOT_CA_PATH
    if not path:
        return None
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


def app_attest_configured() -> bool:
    settings = get_settings()
    return bool(settings.APP_ATTEST_APP_ID) and root_ca_pem() is not None


# ------------------------------------------------------------ Play Integrity ----


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


async def _google_access_token(info: dict[str, Any], http: httpx.AsyncClient) -> str:
    """Service-account OAuth2 via the JWT-bearer grant, signed locally with
    `cryptography` (no extra google-auth transport dependency)."""
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = {
        "iss": info["client_email"],
        "scope": _GOOGLE_SCOPE,
        "aud": _GOOGLE_TOKEN_URL,
        "iat": now,
        "exp": now + 3600,
    }
    payload = _b64url(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{header}.{payload}".encode()
    try:
        key = load_pem_private_key(str(info["private_key"]).replace("\\n", "\n").encode(), None)
    except (ValueError, TypeError) as exc:
        raise AttestationError("service_account_invalid") from exc
    signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    assertion = f"{header}.{payload}.{_b64url(signature)}"
    try:
        resp = await http.post(_GOOGLE_TOKEN_URL, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        })
        access = resp.json().get("access_token") if resp.status_code == 200 else None
    except (httpx.HTTPError, ValueError) as exc:
        raise AttestationError("google_unavailable") from exc
    if not access:
        raise AttestationError("google_unavailable")
    return str(access)


async def verify_play_integrity(integrity_token: str, *, expected_request_hash: str,
                                http: httpx.AsyncClient | None = None,
                                now_ms: int | None = None) -> dict[str, Any]:
    """Decode + verdict-check a Play Integrity token via Google's API.

    Order matters (Google's own guidance): requestDetails first (package,
    bound request hash, freshness), then app and device verdicts. Any
    transport or shape problem raises AttestationError — callers fail the
    grant, never the user's whole session.
    """
    settings = get_settings()
    package = settings.PLAY_INTEGRITY_PACKAGE_NAME
    info = _service_account_info()
    if not package or info is None:
        raise AttestationError("play_integrity_not_configured")
    owns_client = http is None
    client = http or httpx.AsyncClient(timeout=15)
    try:
        access = await _google_access_token(info, client)
        try:
            resp = await client.post(
                f"https://playintegrity.googleapis.com/v1/{package}:decodeIntegrityToken",
                json={"integrityToken": integrity_token},
                headers={"Authorization": f"Bearer {access}"},
            )
            payload = resp.json().get("tokenPayloadExternal") if resp.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            raise AttestationError("google_unavailable") from exc
    finally:
        if owns_client:
            await client.aclose()
    if not isinstance(payload, dict):
        raise AttestationError("google_unavailable")

    request_details = payload.get("requestDetails") or {}
    if request_details.get("requestPackageName") != package:
        raise AttestationError("package_mismatch")
    if request_details.get("requestHash") != expected_request_hash:
        raise AttestationError("request_hash_mismatch")
    try:
        minted_ms = int(request_details.get("timestampMillis") or 0)
    except (TypeError, ValueError):
        minted_ms = 0
    current_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    if minted_ms <= 0 or abs(current_ms - minted_ms) > PLAY_MAX_TOKEN_AGE_MS:
        raise AttestationError("stale_token")
    if (payload.get("testingDetails") or {}).get("isTestingResponse"):
        raise AttestationError("testing_response")
    app = payload.get("appIntegrity") or {}
    if app.get("appRecognitionVerdict") != "PLAY_RECOGNIZED":
        raise AttestationError("app_not_recognized")
    # Identity pinning: generic validity is not enough — the token must come
    # from OUR official release binary, i.e. a build signed with the pinned
    # certificate. A decompiled-and-rebuilt clone (byte-identical logic,
    # attacker-held signing key) produces a cryptographically genuine token
    # with a different certificateSha256Digest and dies here. No pin
    # configured fails closed: accepting unpinned tokens would silently
    # downgrade this check to "any Play-recognized app".
    pinned = pinned_cert_digests()
    if not pinned:
        raise AttestationError("cert_digest_pin_missing")
    reported = {
        _normalize_cert_digest(str(d)) for d in (app.get("certificateSha256Digest") or [])
    }
    matched_digest = next((d for d in pinned if d in reported), None)
    if matched_digest is None:
        raise AttestationError("cert_digest_mismatch")
    labels = (payload.get("deviceIntegrity") or {}).get("deviceRecognitionVerdict") or []
    if any(label not in labels for label in PLAY_REQUIRED_DEVICE_LABELS):
        raise AttestationError("device_not_integrity")
    return {
        "package_name": package,
        "cert_sha256_digest": matched_digest,
        "app_recognition_verdict": app.get("appRecognitionVerdict"),
        "device_labels": list(labels),
        "timestamp_millis": minted_ms,
    }


# ---------------------------------------------------------------- App Attest ----
# A bounded CBOR decoder for attestation/assertion objects (untrusted input):
# definite-length items only plus indefinite array/map breaks, depth and item
# budgets enforced so a hostile blob costs microseconds, not memory.


class _Cbor:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.items = 0

    def _read(self, n: int) -> bytes:
        chunk = self.data[self.pos:self.pos + n]
        if len(chunk) != n:
            raise AttestationError("malformed_cbor")
        self.pos += n
        return chunk

    def _uint(self, info: int) -> int:
        if info < 24:
            return info
        width = {24: 1, 25: 2, 26: 4, 27: 8}.get(info)
        if width is None:
            raise AttestationError("malformed_cbor")
        return int.from_bytes(self._read(width), "big")

    def decode(self, depth: int = 0) -> Any:
        self.items += 1
        if depth > 8 or self.items > 1024 or self.pos >= len(self.data):
            raise AttestationError("malformed_cbor")
        first = self.data[self.pos]
        self.pos += 1
        major, info = first >> 5, first & 0x1F
        if major == 0:
            return self._uint(info)
        if major == 1:
            return -1 - self._uint(info)
        if major == 2:
            return self._read(self._uint(info)) if info != 31 else self._indefinite_bytes()
        if major == 3:
            raw = self._read(self._uint(info)) if info != 31 else self._indefinite_bytes()
            return raw.decode("utf-8", "strict")
        if major == 4:
            if info == 31:
                out = []
                while self.data[self.pos:self.pos + 1] != b"\xff":
                    out.append(self.decode(depth + 1))
                self.pos += 1
                return out
            return [self.decode(depth + 1) for _ in range(self._uint(info))]
        if major == 5:
            if info == 31:
                out = {}
                while self.data[self.pos:self.pos + 1] != b"\xff":
                    key = self.decode(depth + 1)
                    out[key] = self.decode(depth + 1)
                self.pos += 1
                return out
            return {self.decode(depth + 1): self.decode(depth + 1)
                    for _ in range(self._uint(info))}
        if major == 7:
            if info == 20:
                return False
            if info == 21:
                return True
            if info in (22, 23):
                return None
            raise AttestationError("malformed_cbor")
        raise AttestationError("malformed_cbor")  # tags (6) are not expected here

    def _indefinite_bytes(self) -> bytes:
        out = b""
        while self.data[self.pos:self.pos + 1] != b"\xff":
            out += self.decode()
        self.pos += 1
        return out


def _cbor_decode(data: bytes) -> Any:
    if len(data) > 65_536:
        raise AttestationError("attestation_too_large")
    reader = _Cbor(data)
    value = reader.decode()
    return value


def _cbor_decode_at(data: bytes, offset: int) -> tuple[Any, int]:
    reader = _Cbor(data)
    reader.pos = offset
    value = reader.decode()
    return value, reader.pos


def _cert_valid_now(cert: x509.Certificate, now: datetime) -> bool:
    return cert.not_valid_before_utc <= now <= cert.not_valid_after_utc


def _auth_data_parts(auth_data: bytes) -> tuple[bytes, int, int, bytes, bytes]:
    """(rpIdHash, flags, counter, credential_id, rest) per WebAuthn layout."""
    if len(auth_data) < 39:
        raise AttestationError("malformed_auth_data")
    rp_id_hash = auth_data[:32]
    flags = auth_data[32]
    counter = int.from_bytes(auth_data[33:37], "big")
    cred_len = int.from_bytes(auth_data[37:39], "big")
    end = 39 + cred_len
    if len(auth_data) < end:
        raise AttestationError("malformed_auth_data")
    return rp_id_hash, flags, counter, auth_data[39:end], auth_data[end:]


def verify_app_attest_attestation(attestation_object: bytes, *, challenge_nonce: bytes,
                                  app_id: str, root_ca_pem: bytes,
                                  now: datetime | None = None) -> dict[str, Any]:
    """Verify an App Attest attestation object end to end: CBOR shape, cert
    chain to the pinned Apple root, server nonce, rpIdHash, credential key
    binding. Returns the credential to store."""
    moment = now or datetime.now(timezone.utc)
    try:
        decoded = _cbor_decode(attestation_object)
    except (AttestationError, UnicodeDecodeError, IndexError) as exc:
        raise AttestationError("malformed_attestation") from exc
    if not isinstance(decoded, dict) or decoded.get("fmt") != "apple":
        raise AttestationError("malformed_attestation")
    att_stmt = decoded.get("attStmt") or {}
    auth_data = decoded.get("authData")
    if not isinstance(att_stmt, dict) or not isinstance(auth_data, bytes):
        raise AttestationError("malformed_attestation")
    if att_stmt.get("nonce") != hashlib.sha256(challenge_nonce).digest():
        raise AttestationError("nonce_mismatch")

    x5c = att_stmt.get("x5c") or []
    if not x5c or not all(isinstance(c, bytes) for c in x5c):
        raise AttestationError("missing_cert_chain")
    try:
        certs = [x509.load_der_x509_certificate(c) for c in x5c]
        root = x509.load_pem_x509_certificate(root_ca_pem)
    except (ValueError, TypeError) as exc:
        raise AttestationError("bad_cert_chain") from exc
    try:
        for i in range(len(certs) - 1):
            certs[i].verify_directly_issued_by(certs[i + 1])
        certs[-1].verify_directly_issued_by(root)
    except (InvalidSignature, TypeError, ValueError) as exc:
        raise AttestationError("bad_cert_chain") from exc
    if not all(_cert_valid_now(c, moment) for c in [*certs, root]):
        raise AttestationError("cert_expired")

    rp_id_hash, flags, counter, cred_id, rest = _auth_data_parts(auth_data)
    if rp_id_hash != hashlib.sha256(app_id.encode()).digest():
        raise AttestationError("rp_id_mismatch")
    if not flags & 0x01:
        raise AttestationError("user_presence_missing")
    try:
        cose, _ = _cbor_decode_at(rest, 0)
    except AttestationError as exc:
        raise AttestationError("malformed_credential_key") from exc
    if not isinstance(cose, dict) or cose.get(1) != 2 or cose.get(-1) != 1:
        raise AttestationError("unsupported_credential_key")
    x_bytes, y_bytes = cose.get(-2), cose.get(-3)
    if not (isinstance(x_bytes, bytes) and isinstance(y_bytes, bytes)
            and len(x_bytes) == 32 and len(y_bytes) == 32):
        raise AttestationError("unsupported_credential_key")
    leaf_numbers = certs[0].public_key().public_numbers()
    if (int.from_bytes(x_bytes, "big"), int.from_bytes(y_bytes, "big")) != (leaf_numbers.x, leaf_numbers.y):
        raise AttestationError("credential_key_mismatch")
    public_key = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), b"\x04" + x_bytes + y_bytes)
    pem = public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return {
        "key_id": base64.b64encode(cred_id).decode(),
        "public_key_pem": pem,
        "counter": counter,
    }


def verify_app_attest_assertion(assertion_object: bytes, *,
                                expected_client_data_hash: bytes, public_key_pem: str,
                                stored_counter: int) -> int:
    """Verify an App Attest assertion for one grant: clientData binding,
    signature over authenticatorData||clientDataHash, monotonic counter
    (replay ⇒ refuse). Returns the counter to store."""
    try:
        decoded = _cbor_decode(assertion_object)
    except (AttestationError, UnicodeDecodeError, IndexError) as exc:
        raise AttestationError("malformed_assertion") from exc
    if not isinstance(decoded, dict):
        raise AttestationError("malformed_assertion")
    signature = decoded.get("signature")
    auth_data = decoded.get("authenticatorData")
    client_data_hash = decoded.get("clientDataHash")
    if not (isinstance(signature, bytes) and isinstance(auth_data, bytes)
            and isinstance(client_data_hash, bytes)):
        raise AttestationError("malformed_assertion")
    if client_data_hash != expected_client_data_hash:
        raise AttestationError("client_data_mismatch")
    if len(auth_data) < 37:
        raise AttestationError("malformed_auth_data")
    if not auth_data[32] & 0x01:
        raise AttestationError("user_presence_missing")
    counter = int.from_bytes(auth_data[33:37], "big")
    if stored_counter > 0 and counter <= stored_counter:
        raise AttestationError("counter_replayed")
    try:
        public_key = serialization.load_pem_public_key(public_key_pem.encode())
        public_key.verify(signature, auth_data + client_data_hash, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise AttestationError("bad_signature") from exc
    return counter


# ---------------------------------------------------------- challenges/grants ----


async def issue_challenge(db: AsyncSession, user_id: str, action: str) -> bytes:
    nonce = secrets.token_bytes(32)
    now = utc_now()
    db.add(AttestationChallenge(
        user_id=user_id, action=action,
        nonce_hash=hashlib.sha256(nonce).hexdigest(),
        expires_at=now + CHALLENGE_TTL, created_at=now,
    ))
    await db.commit()
    return nonce


def _aware(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; Postgres timestamptz aware ones.
    Normalise before any Python-side comparison so both behave."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


async def consume_challenge(db: AsyncSession, user_id: str, action: str, nonce: bytes) -> bool:
    """Single-use: the row is marked spent in the same commit that reports
    success, so a nonce can never mint two grants."""
    row = await db.scalar(select(AttestationChallenge).where(
        AttestationChallenge.user_id == user_id,
        AttestationChallenge.nonce_hash == hashlib.sha256(nonce).hexdigest(),
    ))
    now = utc_now()
    if row is None or row.used_at is not None or _aware(row.expires_at) <= now or row.action != action:
        return False
    row.used_at = now
    await db.commit()
    return True


async def issue_grant(db: AsyncSession, user_id: str, platform: str, action: str) -> datetime:
    now = utc_now()
    expires = now + GRANT_TTL
    db.add(AttestationGrant(user_id=user_id, action=action, platform=platform,
                            expires_at=expires, created_at=now))
    await db.commit()
    return expires


async def recent_grant_actions(db: AsyncSession, user_id: str) -> list[str]:
    now = utc_now()
    rows = await db.scalars(select(AttestationGrant.action).where(
        AttestationGrant.user_id == user_id, AttestationGrant.expires_at > now))
    return sorted({a for a in rows if a})


async def require_attestation(db: AsyncSession, user: Any, action: str) -> None:
    """Gate a sensitive action on a fresh attestation grant. Enabled by
    default; a missing/expired grant is tarpitted (delay + risk signal)
    and refused with one generic message."""
    if not get_settings().ATTESTATION_REQUIRED:
        return
    now = utc_now()
    grant = await db.scalar(select(AttestationGrant).where(
        AttestationGrant.user_id == user.id,
        AttestationGrant.action == action,
        AttestationGrant.expires_at > now,
    ).order_by(AttestationGrant.created_at.desc()).limit(1))
    if grant is None:
        await tarpit_delay(db, user.id, path=f"attestation:{action}")
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Device verification is required for this action. Update the app and try again.",
        )


async def upsert_attestation(db: AsyncSession, *, user_id: str, platform: str, key_id: str,
                             public_key_pem: str | None = None, counter: int = 0,
                             app_package: str | None = None) -> DeviceAttestation:
    now = utc_now()
    row = await db.scalar(select(DeviceAttestation).where(
        DeviceAttestation.user_id == user_id, DeviceAttestation.key_id == key_id))
    if row is None:
        row = DeviceAttestation(user_id=user_id, platform=platform, key_id=key_id,
                                public_key_pem=public_key_pem, counter=counter,
                                app_package=app_package, last_attested_at=now)
        db.add(row)
    else:
        row.platform = platform
        if public_key_pem:
            row.public_key_pem = public_key_pem
        row.counter = max(row.counter, counter)
        if app_package:
            row.app_package = app_package
        row.last_attested_at = now
    await db.commit()
    await db.refresh(row)
    return row
