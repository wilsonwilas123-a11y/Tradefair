"""Request signing: the lock on every app -> server message, and its checker.

The model
---------
* The server holds one master secret (``REQUEST_SIGNING_SECRET``, falling back
  to ``SECRET_KEY``). It never leaves the server.
* Each user's signing key is *derived* from that master:
  ``HMAC(master, "tf-signing:v1:<user_id>")``. The server recomputes it on
  demand, so no per-user key is ever stored in the database, and a database
  leak alone cannot mint a valid signature. At login/register/refresh the
  derived key is returned once (``signing_key`` on the token response); the
  app keeps it in the platform secure store next to the access token.
* Every request after that carries three headers::

      X-TF-Timestamp: unix seconds
      X-TF-Nonce:     uniques per request
      X-TF-Signature: hex HMAC-SHA256(key, canonical) where canonical is

          METHOD \n PATH \n TIMESTAMP \n NONCE \n SHA256(body)

  ``PATH`` is the URL path only (no query string): the query rides inside
  TLS, and replicating every client's query encoding byte-for-byte would
  turn encoding quirks into false rejections. Multipart uploads sign the
  literal marker ``multipart`` in place of the body hash instead of hashing
  potentially large file bytes in middleware.

  Canonical v2 (``X-TF-Canonical: v2``, what current builds send) inserts
  the sorted, re-encoded query string after the path — ``METHOD \n PATH \n
  QUERY \n TIMESTAMP \n NONCE \n SHA256(body)`` — so query parameters are
  tamper-evident too. The checker accepts v1 during the transition and
  rejects unknown versions.

  Master secrets are versioned by key id (``v1``, ``v2``, …; derivation
  context ``tf-signing:<kid>:<user_id>``, with v1's context frozen for
  compatibility). Verification tries every configured kid, so rotating the
  master secret migrates devices at their next login/refresh instead of
  locking them out. Every API response also carries ``X-TF-Server-Time``
  (unix seconds) so clients with skewed clocks can offset their signing
  timestamps instead of failing the validity window.
* The checker (``RequestSigningMiddleware``) verifies the signature, the
  timestamp window and that the nonce has never been seen (replay cache:
  Redis when ``REDIS_URL`` is set, in-process otherwise — with more than one
  worker the Redis store is what makes replay protection deployment-wide).
  Any failure is rejected with a generic 401, logged server-side, and
  recorded as a security event for the platform admin surface
  (``GET /admin/security-events``) with the reason kept server-side only —
  the device receives nothing but the generic 401, and no flag is ever
  written to device logs or storage. Security events and the platform
  admin audit are swept after ``ADMIN_LOG_RETENTION_HOURS`` (24 h default)
  by ``app/core/log_retention.py``.

Rollout
-------
``REQUEST_SIGNING_REQUIRED=True`` (default): authenticated requests and all
mutating requests must be signed; unsigned or badly signed ones are refused.
``False`` (local debugging only): signatures are verified when present and
unsigned traffic passes. Always exempt: health/infra probes, provider
webhooks (they carry their own provider signatures), CORS preflights, and
the bootstrap auth endpoints that run before any key exists
(register/login/oauth/refresh/password reset — already protected by rate
limiting and account lockout). Guest reads (no Authorization, GET) stay open
so marketplace browsing keeps working for signed-out visitors.

Honest limit: a lock extracted from one device only ever compromises
that user's signing until the next refresh — locks under v2+ masters
are true random secrets generated per login/refresh (not derived from
anything in the app), stored server-side only AES-GCM-encrypted under
the master kid, so decompiling the app yields no master secret, no
other user's lock and nothing from which new locks can be created.
Rotating the master (new kid) invalidates every lock issued under the
old kid the moment the kid leaves the map, and clients self-heal by
refreshing (bootstrap-exempt) to receive a fresh random lock.

Motion claim (``X-TF-Motion``)
------------------------------
On sensitive writes (sale checkout, marketplace order, payout-account
change) the app folds a short device-motion sample into the signature: the
canonical string gains a final line carrying the claim
(``v1.<digest16>.<sample_count>.<motion_bucket>``), so the claim cannot be
stripped or altered in transit without failing verification. The digest is
over quantized accelerometer samples captured at signing time; only derived
features cross the wire, never raw traces.

Honest scope: the server cannot verify where motion bytes came from — a
client that can sign can fabricate them. The claim's value is therefore as
an *accumulating absence signal*, not a proof: a well-formed claim records
nothing, while a sensitive write signed without one (headless clients that
never implemented capture) records a ``motion_absent`` risk signal (weight
5) per op. Five such ops inside the risk window step the account up; a
phone at rest still captures a (still) sample and passes clean, and a
capture failure is never a refusal — the request proceeds and only the
signal accrues. Login carries no claim: it is bootstrap (no key exists yet
to bind one to), and device attestation, not motion, is what proves a
genuine app there.
"""

import base64
from collections import OrderedDict
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from functools import lru_cache
from pathlib import Path
from typing import Protocol
from urllib.parse import parse_qsl, quote

import jwt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import get_settings
from app.core.security_middleware import apply_security_headers, is_public_infra_path, normalize_path

log = logging.getLogger("tradefair.security")

HEADER_TIMESTAMP = "X-TF-Timestamp"
HEADER_NONCE = "X-TF-Nonce"
HEADER_SIGNATURE = "X-TF-Signature"
HEADER_CANONICAL = "X-TF-Canonical"
HEADER_SERVER_TIME = "X-TF-Server-Time"
HEADER_MOTION = "X-TF-Motion"
HEADER_DEVICE = "X-TF-Device"

# Body-hash input for multipart uploads (see module docstring).
MULTIPART_BODY_MARKER = b"multipart"

_LEGACY_KID = "v1"

_secrets_cache: dict[tuple, dict[str, str]] = {}


def _secret_file_value(path: str | None) -> str | None:
    """A master secret mounted by a secrets manager (KMS-synced file, Docker
    secret). Missing/unreadable is treated as unset — never an exception."""
    if not path:
        return None
    try:
        value = Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value or None


def signing_secrets() -> dict[str, str]:
    """Every configured master secret by key id. ``v1`` is always present
    (legacy env secret, secret file, else SECRET_KEY) so devices issued
    before versioning keep verifying; newer kids come from
    REQUEST_SIGNING_MASTER_SECRETS (JSON) when configured."""
    settings = get_settings()
    cache_key = (settings.REQUEST_SIGNING_MASTER_SECRETS, settings.REQUEST_SIGNING_SECRET,
                 settings.REQUEST_SIGNING_SECRET_FILE, settings.SECRET_KEY)
    cached = _secrets_cache.get(cache_key)
    if cached is not None:
        return cached
    secrets: dict[str, str] = {}
    raw = settings.REQUEST_SIGNING_MASTER_SECRETS
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                secrets = {str(k): str(v) for k, v in parsed.items() if str(v).strip()}
        except (ValueError, TypeError):
            secrets = {}
    if _LEGACY_KID not in secrets:
        legacy = (settings.REQUEST_SIGNING_SECRET
                  or _secret_file_value(settings.REQUEST_SIGNING_SECRET_FILE)
                  or settings.SECRET_KEY)
        if legacy:
            secrets[_LEGACY_KID] = legacy
    _secrets_cache.clear()
    _secrets_cache[cache_key] = secrets
    return secrets


def _kid_version(kid: str) -> int:
    suffix = kid[1:] if kid.startswith("v") else ""
    return int(suffix) if suffix.isdigit() else -1


def current_signing_kid() -> str:
    """The kid new logins are issued: the configured current kid, else the
    newest configured kid, else legacy v1."""
    settings = get_settings()
    kids = signing_secrets()
    configured = settings.REQUEST_SIGNING_CURRENT_KID
    if configured and configured in kids:
        return configured
    return max(kids, key=_kid_version) if kids else _LEGACY_KID


def signing_kids() -> list[str]:
    """Configured kids, current first — verification tries them in this order."""
    current = current_signing_kid()
    rest = sorted((k for k in signing_secrets() if k != current), key=_kid_version, reverse=True)
    return [current] + rest


def derive_user_signing_key(user_id: str, kid: str | None = None, *,
                            session_id: str | None = None, token_id: str | None = None) -> str:
    """The HMAC key (“the lock”) for one user's requests under one
    master-secret version (kid).

    The lock a device holds is derived server-side and returned at
    login/refresh; nothing per-user is persisted, so there is no key
    table to leak — and decompiling the app reveals neither the master
    nor anyone else's lock, because neither ever ships in the app.

    Rotation model:
    - Legacy kid ``v1``: frozen per-user derivation
      (``tf-signing:v1:<user>``) — keys already issued to installed apps
      keep verifying byte-for-byte.
    - Every later kid: when ``session_id``/``token_id`` are supplied
      (the presented access token's ``sid``/``jti``), the lock is bound
      to that ONE access token
      (``tf-signing:<kid>:<user>:<sid>:<jti>``). Every refresh mints a
      new random ``jti``, hence a brand-new random lock — an extracted
      key is useful for at most one access-token lifetime (≤30 min)
      and cannot be stockpiled or replayed into the next session.
    - Without session/token ids, later kids fall back to the per-user
      derivation (verification fallback for any token minted before
      binding existed, plus tooling/tests).
    - Primary issuance under v2+ masters is actually a true random lock
      stored encrypted on the session (``generate_signing_lock``); this
      derivation remains the fallback candidate set and the v1 format.
    """
    chosen = kid or current_signing_kid()
    master = signing_secrets().get(chosen)
    if master is None:
        raise ValueError(f"unknown signing key id: {chosen}")
    if chosen != _LEGACY_KID and (session_id or token_id):
        context = f"tf-signing:{chosen}:{user_id}:{session_id or '-'}:{token_id or '-'}"
    else:
        context = f"tf-signing:{chosen}:{user_id}"
    digest = hmac.new(master.encode(), context.encode(), hashlib.sha256)
    return digest.hexdigest()


# ------------------------------------------------- random stored locks ----
# The primary issuance model under v2+ masters: the lock itself is a
# 256-bit RANDOM secret generated per login/refresh — not derived from
# the user id, session id or anything else an attacker could recompute.
# Only an AES-GCM copy encrypted under the current master kid is stored
# (on the session row), so the server can still unlock/verify, while a
# database leak alone yields nothing usable and a master leak alone
# cannot recreate locks whose sessions it cannot read. Decompiling the
# app exposes at most the current random lock out of SecureStore; it
# dies at the next refresh (previous generation kept one refresh purely
# so in-flight requests survive the rotation round-trip).


def generate_signing_lock() -> str:
    """A fresh random lock (64 hex chars — same shape devices already store)."""
    return secrets.token_hex(32)


def _lock_encryption_key(kid: str, master: str) -> bytes:
    return hmac.new(master.encode(), f"tf-signing-enc:{kid}".encode(), hashlib.sha256).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def encrypt_signing_lock(lock_hex: str, kid: str) -> str:
    """``kid:nonce:ciphertext`` under that kid's master-derived key."""
    master = signing_secrets().get(kid)
    if master is None:
        raise ValueError(f"unknown signing key id: {kid}")
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(_lock_encryption_key(kid, master)).encrypt(
        nonce, bytes.fromhex(lock_hex), kid.encode())
    return f"{kid}:{_b64(nonce)}:{_b64(ciphertext)}"


def decrypt_signing_lock(blob: str) -> tuple[str, str] | None:
    """``(kid, lock_hex)`` or None — retired kid, tampering or corruption
    all fail closed to None (callers fall through to other candidates)."""
    try:
        kid, nonce_b64, ciphertext_b64 = blob.split(":", 2)
        master = signing_secrets().get(kid)
        if master is None:
            return None
        plaintext = AESGCM(_lock_encryption_key(kid, master)).decrypt(
            _unb64(nonce_b64), _unb64(ciphertext_b64), kid.encode())
        return kid, plaintext.hex()
    except Exception:  # noqa: BLE001 - any malformed blob is simply no lock
        return None


def signing_key_for_token(access_token: str, user_id: str) -> tuple[str, str]:
    """``(key, kid)`` to issue alongside a freshly minted access token:
    the current master kid, with the lock bound to this exact token
    (its ``sid``/``jti`` claims) for v2+ masters. The decode is
    unverified but harmless — the token was minted by us microseconds
    ago, and any parse failure falls back to the per-user derivation.
    """
    kid = current_signing_kid()
    claims = decode_unverified_claims(access_token)
    key = derive_user_signing_key(
        user_id, kid,
        session_id=str(claims.get("sid") or "") or None,
        token_id=str(claims.get("jti") or "") or None,
    )
    return key, kid


def candidate_signing_keys(user_id: str, claims: dict,
                           stored: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    """``(kid, key)`` pairs to try for one presented request. Stored
    random locks for this session (current generation, then previous)
    come first — they are authoritative when present. The claims
    (``sub``/``sid``/``jti``) are unverified — used only to select
    candidate keys, which is self-defeating to fake: claiming someone
    else's ids just means verification runs against keys only that
    user's sessions were issued. Auth dependencies still verify the
    token properly downstream.

    v1 contributes its frozen per-user key. Later kids contribute the
    token-bound derived key for the presented token, then the per-user
    fallback — so a lock issued under any still-configured master keeps
    verifying during rotation, and drops out the moment its kid leaves
    the map (clients then refresh, receive the new kid's lock, retry).
    """
    session_id = str(claims.get("sid") or "") or None
    token_id = str(claims.get("jti") or "") or None
    out: list[tuple[str, str]] = list(stored or [])
    for kid in signing_kids():
        if kid == _LEGACY_KID:
            out.append((kid, derive_user_signing_key(user_id, kid)))
            continue
        if session_id or token_id:
            out.append((kid, derive_user_signing_key(
                user_id, kid, session_id=session_id, token_id=token_id)))
        out.append((kid, derive_user_signing_key(user_id, kid)))
    seen: set[tuple[str, str]] = set()
    deduped: list[tuple[str, str]] = []
    for pair in out:
        if pair not in seen:
            seen.add(pair)
            deduped.append(pair)
    return deduped


def body_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def canonical_request(method: str, path: str, timestamp: int, nonce: str, body: bytes,
                        motion: str = "", device: str = "") -> str:
    lines = [method.upper(), path, str(timestamp), nonce, body_hash(body)]
    if motion:
        lines.append(motion)
    if device:
        lines.append(device)
    return "\n".join(lines)


def compute_signature(
    signing_key_hex: str, method: str, path: str, timestamp: int, nonce: str, body: bytes,
    motion: str = "", device: str = "",
) -> str:
    canonical = canonical_request(method, path, timestamp, nonce, body, motion=motion, device=device)
    return hmac.new(
        bytes.fromhex(signing_key_hex), canonical.encode(), hashlib.sha256
    ).hexdigest()


def verify_signature(
    signing_key_hex: str,
    method: str,
    path: str,
    timestamp: int,
    nonce: str,
    body: bytes,
    signature_hex: str,
    motion: str = "", device: str = "",
) -> bool:
    expected = compute_signature(signing_key_hex, method, path, timestamp, nonce, body, motion=motion, device=device)
    return hmac.compare_digest(expected, signature_hex.strip().lower())


# --- Canonical v2: query string included, sorted and re-encoded ----------
# Pairs are decoded, sorted by (name, value), then re-encoded with
# quote(safe="") and joined "k=v&k=v". Decoding first is what makes the
# form robust across clients: '+' vs '%20', parameter order and duplicate
# keys all collapse to one canonical string, while any added, removed or
# altered pair changes the signature. An empty query is an empty line.

async def _stored_signing_locks(request, session_id: str | None) -> list[tuple[str, str]]:
    """Decrypted random locks stored on the presented token's session
    (current generation, then previous). One indexed primary-key lookup;
    any failure — no factory, no row, retired kid, tampered blob —
    degrades to the derived candidates rather than breaking the checker.
    """
    if not session_id:
        return []
    try:
        from app.modules.auth.models import UserSession

        factory = getattr(request.app.state, "session_factory", None)
        if factory is None:
            return []
        async with factory() as db:
            row = await db.get(UserSession, session_id)
            if row is None:
                return []
            out: list[tuple[str, str]] = []
            for blob in (row.signing_key_enc, row.signing_key_prev_enc):
                if blob:
                    decrypted = decrypt_signing_lock(blob)
                    if decrypted is not None:
                        out.append(decrypted)
            return out
    except Exception as exc:  # noqa: BLE001 - checker must never crash on storage
        log.warning("stored signing lock lookup failed: %s", exc)
        return []


def canonical_query(query_string: str) -> str:
    pairs = sorted(parse_qsl(query_string, keep_blank_values=True))
    return "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in pairs)


def canonical_request_v2(method: str, path: str, query_string: str, timestamp: int,
                         nonce: str, body: bytes, motion: str = "", device: str = "") -> str:
    lines = [method.upper(), path, canonical_query(query_string),
             str(timestamp), nonce, body_hash(body)]
    if motion:
        lines.append(motion)
    if device:
        lines.append(device)
    return "\n".join(lines)


def compute_signature_v2(signing_key_hex: str, method: str, path: str, query_string: str,
                         timestamp: int, nonce: str, body: bytes, motion: str = "", device: str = "") -> str:
    canonical = canonical_request_v2(method, path, query_string, timestamp, nonce, body, motion=motion, device=device)
    return hmac.new(bytes.fromhex(signing_key_hex), canonical.encode(), hashlib.sha256).hexdigest()


def verify_signature_v2(signing_key_hex: str, method: str, path: str, query_string: str,
                        timestamp: int, nonce: str, body: bytes, signature_hex: str,
                        motion: str = "", device: str = "") -> bool:
    expected = compute_signature_v2(signing_key_hex, method, path, query_string,
                                    timestamp, nonce, body, motion=motion, device=device)
    return hmac.compare_digest(expected, signature_hex.strip().lower())


def decode_unverified_claims(token: str) -> dict:
    """JWT payload without signature verification ({} on any malformation).
    Only ever used to select which derived key to check a signature
    against — never as proof of identity."""
    try:
        claims = jwt.decode(token, options={"verify_signature": False})
    except Exception:  # noqa: BLE001 - malformed input is simply no claims
        return {}
    return claims if isinstance(claims, dict) else {}


def claims_from_authorization(authorization: str | None) -> dict:
    """Unverified claims of a ``Bearer`` token ({} when absent/malformed)."""
    if not authorization:
        return {}
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return {}
    return decode_unverified_claims(token.strip())


def subject_from_authorization(authorization: str | None) -> str | None:
    """The ``sub`` claim of a bearer token, *unverified* — used only to pick
    which derived key to check the signature against.

    Trusting it for anything else would be a hole; here it is self-defeating
    for an attacker: claiming someone else's subject just means the checker
    verifies against that user's key, which only that user's devices hold.
    The auth dependencies still verify the token properly downstream.
    """
    subject = claims_from_authorization(authorization).get("sub")
    return str(subject) if subject else None


class NonceStore(Protocol):
    async def claim(self, key: str, ttl_seconds: int) -> bool:
        """Record ``key`` if unseen. True when fresh, False on replay."""
        ...


class _MemoryNonceStore:
    """Process-local replay cache (single-worker deployments), bounded to prevent memory exhaustion."""

    _MAX_ENTRIES = 32768
    _PRUNE_INTERVAL = 512

    def __init__(self) -> None:
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._ops = 0

    def _prune(self, now: float) -> None:
        expired = [k for k, expiry in self._seen.items() if expiry <= now]
        for k in expired:
            del self._seen[k]
        while len(self._seen) >= self._MAX_ENTRIES:
            self._seen.popitem(last=False)

    async def claim(self, key: str, ttl_seconds: int) -> bool:
        now = time.time()
        self._ops += 1
        existing = self._seen.get(key)
        if existing is not None:
            if existing > now:
                return False
            del self._seen[key]
        if len(self._seen) >= self._MAX_ENTRIES or self._ops >= self._PRUNE_INTERVAL:
            self._prune(now)
            self._ops = 0
        self._seen[key] = now + ttl_seconds
        return True


class _RedisNonceStore:
    """Replay cache shared across workers via Redis (SET NX with expiry)."""

    def __init__(self, client) -> None:
        self._client = client
        self._fallback = _MemoryNonceStore()

    async def claim(self, key: str, ttl_seconds: int) -> bool:
        try:
            result = await self._client.set(key, "1", nx=True, ex=ttl_seconds)
            return result is not None
        except Exception as exc:  # noqa: BLE001 - a Redis blip must not 500 the API
            log.warning("request-signing nonce store unavailable, using memory: %s", exc)
            return await self._fallback.claim(key, ttl_seconds)


_memory_store = _MemoryNonceStore()


@lru_cache(maxsize=4)
def _redis_nonce_store(redis_url: str) -> _RedisNonceStore:
    from redis.asyncio import Redis as AsyncRedis

    return _RedisNonceStore(AsyncRedis.from_url(redis_url, decode_responses=True))


def get_nonce_store() -> NonceStore:
    url = get_settings().REDIS_URL
    if url:
        return _redis_nonce_store(url)
    return _memory_store


# --- Motion claim (X-TF-Motion) ------------------------------------------
# Format: v1.<16-hex digest>.<sample_count 1-3 digits>.<bucket 0-3>. The
# digest is over quantized sensor samples; the server never sees raw traces
# and never grades their quality — presence of a well-formed, signature-bound
# claim is the whole signal. Anything else on a sensitive write accrues a
# weak risk signal (see risk.WEIGHTS) and the request still proceeds.
_MOTION_RE = re.compile(r"^v1\.([0-9a-f]{16})\.(\d{1,3})\.([0-3])$")
# Motion v2 (D5): + gyroscope bucket and an on-device spectral bucket
# (0 irregular/human, 1 periodic-human-plausible, 2 strongly
# periodic/mechanical). Raw traces never leave the device; only these
# derived buckets cross the wire. Only bucket 2 records a (weak) risk
# signal — genuine car mounts and engine vibration land there too.
_MOTION_V2_RE = re.compile(r"^v2\.([0-9a-f]{16})\.(\d{1,3})\.([0-3])\.([0-3])\.([0-2])$")
MOTION_CLAIM_MAX_LENGTH = 96

# Device-compromise claim (D3): v1.<strong-signal count 0-9>, folded into
# the canonical string after motion. The count is computed on-device from
# JS heuristics (emulator model, Frida/Xposed traces, tampered
# Function.toString, attached debugger). >= 2 strong signals on a
# sensitive write is refused (generic 401, never announced as detection);
# 1 records a weak signal and proceeds; absent claims nothing (old
# clients), malformed records a weak signal and proceeds.
_DEVICE_RE = re.compile(r"^v1\.(\d)$")
DEVICE_CLAIM_MAX_LENGTH = 32
DEVICE_REFUSE_AT = 2

_SENSITIVE_WRITE_PATTERNS = (
    re.compile(r"/businesses/[^/]+/payout-account$"),
    re.compile(r"/businesses/[^/]+/sales$"),
    re.compile(r"/marketplace/orders$"),
)


def parse_motion_claim(value: str) -> tuple[str, int, int] | None:
    """(digest, sample_count, accel bucket) for a well-formed claim of
    either version, else None."""
    match = _MOTION_RE.match(value) or _MOTION_V2_RE.match(value)
    if not match:
        return None
    return match.group(1), int(match.group(2)), int(match.group(3))


def motion_claim_details(value: str) -> dict | None:
    """Structured view of a claim: v1 has gyro/spectral = None."""
    match = _MOTION_V2_RE.match(value)
    if match:
        return {
            "version": 2,
            "digest": match.group(1),
            "samples": int(match.group(2)),
            "accel_bucket": int(match.group(3)),
            "gyro_bucket": int(match.group(4)),
            "spectral_bucket": int(match.group(5)),
        }
    match = _MOTION_RE.match(value)
    if match:
        return {
            "version": 1,
            "digest": match.group(1),
            "samples": int(match.group(2)),
            "accel_bucket": int(match.group(3)),
            "gyro_bucket": None,
            "spectral_bucket": None,
        }
    return None


def parse_device_claim(value: str) -> int | None:
    """Strong-signal count from a device claim, else None."""
    match = _DEVICE_RE.match(value)
    return int(match.group(1)) if match else None


def _is_sensitive_write(method: str, path: str) -> bool:
    """Writes where a missing motion claim is worth a risk signal: money
    moving (checkout) or the destination it moves to being changed."""
    if method.upper() not in ("POST", "PUT", "PATCH", "DELETE"):
        return False
    return any(pattern.search(path) for pattern in _SENSITIVE_WRITE_PATTERNS)


# Provider callback routes, as the path after the API prefix. Anchored, so a look-alike such as
# `/webhook-logs` or `/webhooksettings` does not inherit the signing exemption.
_WEBHOOK_SUFFIX_RE = re.compile(
    r"^/(?:webhooks?|webhooks/[^/]+|billing/webhooks?(?:/[^/]+)?|partners/[^/]+/webhook)$"
)


def _is_webhook_path(path: str, prefix: str = "/api/v1") -> bool:
    """Provider callbacks carry their own signatures (Paystack/Stripe/Interswitch/OPay) and no app key
    exists on that hop. `path` must already be normalized (see `normalize_path`)."""
    base = prefix.rstrip("/")
    if not path.startswith(base + "/"):
        return False
    return bool(_WEBHOOK_SUFFIX_RE.match(path[len(base):]))


def _bootstrap_paths(prefix: str) -> frozenset[str]:
    """Auth endpoints that run before a signing key can exist."""
    base = prefix.rstrip("/")
    return frozenset(
        {
            f"{base}/auth/register",
            f"{base}/auth/login",
            f"{base}/auth/oauth/login",
            f"{base}/auth/refresh",
            f"{base}/auth/password/reset",
            f"{base}/auth/password/reset/confirm",
            f"{base}/auth/pow-challenge",
        }
    )


def _rejected(request, reason: str, user_id: str | None = None) -> JSONResponse:
    # The reason is kept server-side (flagged below) but never returned:
    # telling an attacker *which* check failed is a free oracle for fixing it.
    response = JSONResponse(
        status_code=401,
        content={
            "detail": "This request could not be verified. Please update the app or sign in again.",
            "code": "request_signature_invalid",
        },
    )
    response.headers[HEADER_SERVER_TIME] = str(int(time.time()))
    return apply_security_headers(response, get_settings())


async def _record_event(request, reason: str, user_id: str | None = None) -> None:
    """Best-effort SecurityEvent insert shared by refusals (_flag) and
    signals that must NOT refuse (motion absence). Never raises."""
    ip = request.client.host if request.client else "unknown"
    try:
        from uuid import UUID

        from app.db.session import AsyncSessionLocal
        from app.modules.admin.models import SecurityEvent

        factory = getattr(request.app.state, "session_factory", None) or AsyncSessionLocal
        parsed_user_id: str | None = None
        if user_id:
            try:
                parsed_user_id = str(UUID(str(user_id)))
            except ValueError:
                parsed_user_id = None
        async with factory() as db:
            db.add(
                SecurityEvent(
                    reason=reason[:64],
                    method=request.method[:10],
                    path=request.url.path[:512],
                    user_id=parsed_user_id,
                    ip_address=ip[:64],
                )
            )
            await db.commit()
    except Exception as exc:  # noqa: BLE001 - recording must never block the request
        log.warning("security event record failed: %s", exc)


async def _flag(request, reason: str, user_id: str | None = None) -> JSONResponse:
    """Record a rejected request in the server-side security log (the admin
    surface's rolling 24 h of flags) and refuse it. Best-effort: a failed
    insert never changes the refusal, and nothing about the flag is sent to
    the device beyond the generic 401."""
    ip = request.client.host if request.client else "unknown"
    log.warning(
        "request signature rejected: reason=%s method=%s path=%s user=%s ip=%s",
        reason,
        request.method,
        request.url.path,
        user_id or "-",
        ip,
    )
    await _record_event(request, reason, user_id)
    return _rejected(request, reason, user_id)


class RequestSigningMiddleware(BaseHTTPMiddleware):
    """Verify the app's per-request signature (see module docstring)."""

    async def dispatch(self, request, call_next):
        settings = get_settings()
        # The signature is checked against the raw path the client signed. Exemptions use the normalized
        # path, so `%2e%2e`, doubled slashes or backslashes cannot slip a route past the check.
        path = request.url.path
        exempt_path = normalize_path(path)

        async def _pass():
            response = await call_next(request)
            # Clock-sync beacon: clients offset their signing timestamps by
            # this instead of trusting a skewed device clock.
            response.headers[HEADER_SERVER_TIME] = str(int(time.time()))
            return response

        if (
            request.method == "OPTIONS"
            or not exempt_path.startswith((settings.API_V1_PREFIX, "/api/r/"))
            or is_public_infra_path(exempt_path)
            or _is_webhook_path(exempt_path, settings.API_V1_PREFIX)
            or exempt_path.rstrip("/") in _bootstrap_paths(settings.API_V1_PREFIX)
            # Pre-login image challenge (PoW-gated, rate-limited): before any key exists.
            or exempt_path.startswith(f"{settings.API_V1_PREFIX.rstrip('/')}/auth/challenge")
        ):
            return await _pass()

        signature = request.headers.get(HEADER_SIGNATURE)
        must_sign = settings.REQUEST_SIGNING_REQUIRED and (
            request.method not in ("GET", "HEAD") or "authorization" in request.headers
        )
        if not signature:
            if must_sign:
                return await _flag(request, "unsigned_request")
            return await _pass()

        canonical_version = request.headers.get(HEADER_CANONICAL, "v1")
        if canonical_version not in ("v1", "v2"):
            return await _flag(request, "unknown_canonical_version")

        timestamp_raw = request.headers.get(HEADER_TIMESTAMP, "")
        nonce = request.headers.get(HEADER_NONCE, "")
        if not timestamp_raw or not nonce:
            return await _flag(request, "missing_timestamp_or_nonce")
        try:
            timestamp = int(timestamp_raw)
        except ValueError:
            return await _flag(request, "malformed_timestamp")

        skew = settings.REQUEST_SIGNING_MAX_SKEW_SECONDS
        if abs(int(time.time()) - timestamp) > skew:
            return await _flag(request, "stale_timestamp")

        claims = claims_from_authorization(request.headers.get("authorization"))
        user_id = str(claims.get("sub") or "") or None
        if not user_id:
            return await _flag(request, "missing_subject")

        motion = (request.headers.get(HEADER_MOTION) or "").strip()
        if len(motion) > MOTION_CLAIM_MAX_LENGTH:
            return await _flag(request, "malformed_motion_claim", user_id)
        device = (request.headers.get(HEADER_DEVICE) or "").strip()
        if len(device) > DEVICE_CLAIM_MAX_LENGTH:
            return await _flag(request, "malformed_device_claim", user_id)

        content_type = request.headers.get("content-type", "")
        if content_type.startswith("multipart/form-data"):
            body = MULTIPART_BODY_MARKER
        else:
            body = await request.body()

        # Try every candidate lock: the session's stored random lock
        # (current, then previous generation) first, then derived
        # fallbacks per configured kid. During master rotation, devices
        # issued under a previous kid keep verifying until their next
        # refresh brings a lock under the new master.
        stored = await _stored_signing_locks(request, str(claims.get("sid") or "") or None)
        matched_kid: str | None = None
        for kid, signing_key in candidate_signing_keys(user_id, claims, stored=stored):
            if canonical_version == "v2":
                ok = verify_signature_v2(signing_key, request.method, path,
                                         request.url.query, timestamp, nonce, body, signature,
                                         motion=motion, device=device)
            else:
                ok = verify_signature(signing_key, request.method, path,
                                      timestamp, nonce, body, signature, motion=motion,
                                      device=device)
            if ok:
                matched_kid = kid
                break
        if matched_kid is None:
            return await _flag(request, "bad_signature", user_id)

        # Canonical floor: X-TF-Canonical is client-asserted, so without
        # this a lock issued under a v2+ kid could be re-labelled "v1"
        # (or the header simply omitted) and its signatures would verify
        # with the query string silently excluded — query integrity
        # stripped by the holder of the lock. A >=v2 lock must be used
        # with the v2 canonical. v1 locks are unaffected (migration path).
        if canonical_version != "v2" and _kid_version(matched_kid) >= 2:
            return await _flag(request, "canonical_downgrade", user_id)

        # A nonce stays claimable for the whole window its timestamp could be
        # replayed in: first seen up to `skew` ahead of the clock, replayed up
        # to `skew` behind it. The claim is atomic (Redis SET NX EX when
        # configured, in-process otherwise) so concurrent replays race-free
        # lose — exactly one copy of a request is ever accepted.
        if not await get_nonce_store().claim(
                f"tf:signing:nonce:{user_id}:{matched_kid}:{nonce}", 2 * skew + 60):
            return await _flag(request, "replayed_nonce", user_id)

        # Motion absence on a sensitive write is a signal, never a refusal:
        # the signature verified, so the request proceeds; a client that
        # repeatedly signs money-moving requests with no (or a malformed)
        # motion claim accrues risk weight per op until it steps up.
        sensitive = _is_sensitive_write(request.method, path)
        if sensitive:
            if not motion:
                await _record_event(request, "motion_absent", user_id)
            else:
                details = motion_claim_details(motion)
                if details is None:
                    await _record_event(request, "motion_malformed", user_id)
                elif details["spectral_bucket"] == 2:
                    # Strongly periodic/mechanical on-device spectrum:
                    # synthetic waveforms and emulator injection land
                    # here — so do car mounts. Weak signal only (D5).
                    await _record_event(request, "motion_periodic", user_id)

        # Device-compromise claim: >= 2 strong signals refuses a sensitive
        # write with the same generic surface as every other refusal (the
        # detection is never announced); a single signal or a malformed
        # claim only accrues weak risk weight.
        if device:
            strong = parse_device_claim(device)
            if strong is None:
                await _record_event(request, "device_malformed", user_id)
            elif strong >= DEVICE_REFUSE_AT:
                if sensitive:
                    return await _flag(request, "device_strong_signals", user_id)
                await _record_event(request, "device_strong_signals", user_id)
            elif strong == 1:
                await _record_event(request, "device_signal", user_id)

        request.state.tf_signature_verified = True
        return await _pass()


def decode_unverified_subject(token: str) -> str | None:
    """Small helper kept for tests/tools: subject of a JWT without verifying."""
    subject = decode_unverified_claims(token).get("sub")
    return str(subject) if subject else None
