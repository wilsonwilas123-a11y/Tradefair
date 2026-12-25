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

Honest limit: a per-user key extracted from one device only compromises
that user's signing — it cannot be used for anyone else, because the key is
derived per user id. Rotating ``REQUEST_SIGNING_SECRET`` invalidates every
derived key at once (users simply receive a fresh one at next login).
"""

import hashlib
import hmac
import logging
import time
from functools import lru_cache
from typing import Protocol

import jwt
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import get_settings
from app.core.security_middleware import apply_security_headers, is_public_infra_path

log = logging.getLogger("tradefair.security")

HEADER_TIMESTAMP = "X-TF-Timestamp"
HEADER_NONCE = "X-TF-Nonce"
HEADER_SIGNATURE = "X-TF-Signature"

# Body-hash input for multipart uploads (see module docstring).
MULTIPART_BODY_MARKER = b"multipart"

_DERIVE_CONTEXT = "tf-signing:v1:"


def _master_secret() -> str:
    settings = get_settings()
    return settings.REQUEST_SIGNING_SECRET or settings.SECRET_KEY


def derive_user_signing_key(user_id: str) -> str:
    """The HMAC key for one user's requests, derived from the master secret.

    Returned to the user's own devices at login; recomputed here to verify.
    Nothing per-user is persisted, so there is no key table to leak.
    """
    digest = hmac.new(
        _master_secret().encode(),
        f"{_DERIVE_CONTEXT}{user_id}".encode(),
        hashlib.sha256,
    )
    return digest.hexdigest()


def body_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def canonical_request(method: str, path: str, timestamp: int, nonce: str, body: bytes) -> str:
    return "\n".join([method.upper(), path, str(timestamp), nonce, body_hash(body)])


def compute_signature(
    signing_key_hex: str, method: str, path: str, timestamp: int, nonce: str, body: bytes
) -> str:
    canonical = canonical_request(method, path, timestamp, nonce, body)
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
) -> bool:
    expected = compute_signature(signing_key_hex, method, path, timestamp, nonce, body)
    return hmac.compare_digest(expected, signature_hex.strip().lower())


def subject_from_authorization(authorization: str | None) -> str | None:
    """The ``sub`` claim of a bearer token, *unverified* — used only to pick
    which derived key to check the signature against.

    Trusting it for anything else would be a hole; here it is self-defeating
    for an attacker: claiming someone else's subject just means the checker
    verifies against that user's key, which only that user's devices hold.
    The auth dependencies still verify the token properly downstream.
    """
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    try:
        claims = jwt.decode(token.strip(), options={"verify_signature": False})
    except Exception:  # noqa: BLE001 - any malformed token is simply not a subject
        return None
    subject = claims.get("sub")
    return str(subject) if subject else None


class NonceStore(Protocol):
    async def claim(self, key: str, ttl_seconds: int) -> bool:
        """Record ``key`` if unseen. True when fresh, False on replay."""
        ...


class _MemoryNonceStore:
    """Process-local replay cache (single-worker deployments)."""

    def __init__(self) -> None:
        self._seen: dict[str, float] = {}

    async def claim(self, key: str, ttl_seconds: int) -> bool:
        now = time.time()
        # Opportunistic prune: the dict is bounded by the validity window's
        # traffic, and a full sweep per claim keeps it from growing forever.
        expired = [k for k, expiry in self._seen.items() if expiry <= now]
        for k in expired:
            del self._seen[k]
        if key in self._seen:
            return False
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


def _is_webhook_path(path: str) -> bool:
    """Provider callbacks carry their own signatures (Paystack/Stripe/
    Interswitch/Shipbubble) and no app key exists on that hop."""
    return "/webhook" in path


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
    return apply_security_headers(response, get_settings())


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
    except Exception as exc:  # noqa: BLE001 - recording must never block the refusal
        log.warning("security event record failed: %s", exc)
    return _rejected(request, reason, user_id)


class RequestSigningMiddleware(BaseHTTPMiddleware):
    """Verify the app's per-request signature (see module docstring)."""

    async def dispatch(self, request, call_next):
        settings = get_settings()
        path = request.url.path

        if (
            request.method == "OPTIONS"
            or not path.startswith(settings.API_V1_PREFIX)
            or is_public_infra_path(path)
            or _is_webhook_path(path)
            or path.rstrip("/") in _bootstrap_paths(settings.API_V1_PREFIX)
        ):
            return await call_next(request)

        signature = request.headers.get(HEADER_SIGNATURE)
        must_sign = settings.REQUEST_SIGNING_REQUIRED and (
            request.method not in ("GET", "HEAD") or "authorization" in request.headers
        )
        if not signature:
            if must_sign:
                return await _flag(request, "unsigned_request")
            return await call_next(request)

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

        user_id = subject_from_authorization(request.headers.get("authorization"))
        if not user_id:
            return await _flag(request, "missing_subject")

        content_type = request.headers.get("content-type", "")
        if content_type.startswith("multipart/form-data"):
            body = MULTIPART_BODY_MARKER
        else:
            body = await request.body()

        signing_key = derive_user_signing_key(user_id)
        if not verify_signature(signing_key, request.method, path, timestamp, nonce, body, signature):
            return await _flag(request, "bad_signature", user_id)

        # A nonce stays claimable for the whole window its timestamp could be
        # replayed in: first seen up to `skew` ahead of the clock, replayed up
        # to `skew` behind it.
        if not await get_nonce_store().claim(f"tf:signing:nonce:{user_id}:{nonce}", 2 * skew + 60):
            return await _flag(request, "replayed_nonce", user_id)

        request.state.tf_signature_verified = True
        return await call_next(request)


def decode_unverified_subject(token: str) -> str | None:
    """Small helper kept for tests/tools: subject of a JWT without verifying."""
    try:
        claims = jwt.decode(token, options={"verify_signature": False})
    except Exception:  # noqa: BLE001
        return None
    subject = claims.get("sub")
    return str(subject) if subject else None
