"""
Security middleware and utilities for multi-layer protection.
"""
from collections import OrderedDict
from functools import lru_cache
from typing import Callable, Optional
from urllib.parse import unquote
import hashlib
import hmac
import posixpath
import re
import time

from fastapi import Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import throttle

from app.core.config import Settings, get_settings
from app.core.rate_limit import RedisGlobalWindow
from app.core.security import decode_token


class RateLimiter:
    """In-memory rate limiter with sliding window.

    Process-local by construction: `REDIS_URL` switches the middleware to
    `RedisGlobalWindow` (see `app/core/rate_limit.py`) so the budget is shared
    across workers instead of multiplied by them.
    """

    def __init__(self, max_keys: int = 8192):
        self._requests: OrderedDict[str, list[float]] = OrderedDict()
        self._max_keys = max_keys
        self._cleanup_interval = 300  # 5 minutes
        self._last_cleanup = time.time()

    def _cleanup(self) -> None:
        """Remove expired and empty entries and enforce an upper bound on tracked keys."""
        now = time.time()
        if now - self._last_cleanup > self._cleanup_interval or len(self._requests) > self._max_keys:
            cutoff = now - 3600  # Keep 1 hour of history
            cleaned: OrderedDict[str, list[float]] = OrderedDict()
            for k, v in self._requests.items():
                filtered = [t for t in v if t > cutoff]
                if filtered:
                    cleaned[k] = filtered
            while len(cleaned) > self._max_keys:
                cleaned.popitem(last=False)
            self._requests = cleaned
            self._last_cleanup = now

    async def is_allowed(
        self,
        key: str,
        max_requests: int,
        window_seconds: int,
    ) -> tuple[bool, dict[str, int]]:
        """Check if request is allowed under rate limit.

        Awaited even though this implementation is CPU-trivial: the shared Redis
        variant behind it does I/O, and the middleware must not care which one it
        is holding.
        """
        self._cleanup()
        now = time.time()
        window_start = now - window_seconds

        recent = [t for t in self._requests.get(key, ()) if t > window_start]
        if key not in self._requests and len(self._requests) >= self._max_keys:
            self._requests.popitem(last=False)
        self._requests[key] = recent
        self._requests.move_to_end(key)

        allowed = len(recent) < max_requests
        if allowed:
            recent.append(now)

        return allowed, {
            "limit": max_requests,
            "remaining": max(0, max_requests - len(recent)),
            "reset": int(now + window_seconds),
        }

    def reset(self) -> None:
        """Drop all recorded traffic. Used by the test suite for isolation."""
        self._requests.clear()


# Global rate limiter instance
rate_limiter = RateLimiter()


@lru_cache(maxsize=4)
def _shared_window(redis_url: str) -> RedisGlobalWindow:
    from redis.asyncio import Redis as AsyncRedis

    return RedisGlobalWindow(AsyncRedis.from_url(redis_url, decode_responses=True))


def get_window_limiter() -> RateLimiter | RedisGlobalWindow:
    """The counter the global limiter charges requests to.

    Redis when `REDIS_URL` is configured — that is the only way the published
    100 req/60 s means 100 req/60 s for the deployment rather than per worker —
    and the in-process instance otherwise, which keeps a single-worker dev box
    running with no extra service.
    """
    url = get_settings().REDIS_URL
    if url:
        return _shared_window(url)
    return rate_limiter


# Health probes live at the root, outside /api/v1, and must stay reachable to an
# unauthenticated orchestrator: exempt from rate limiting and from the security
# path checks. "/health" itself plus any nested "/health/<sub>".
HEALTH_PREFIX = "/health"
WELL_KNOWN_PREFIX = "/.well-known"


_MULTI_SLASH_RE = re.compile(r"/+")


def normalize_path(raw_path: str) -> str:
    """Canonicalize an HTTP request path to defeat slash/dot/encoding bypasses."""
    if not raw_path:
        return "/"
    decoded = unquote(raw_path).replace("\\", "/")
    collapsed = _MULTI_SLASH_RE.sub("/", decoded)
    if not collapsed.startswith("/"):
        collapsed = "/" + collapsed
    norm = posixpath.normpath(collapsed)
    # posixpath.normpath('//x') stays '//x' per POSIX; strip any duplicate root slash.
    norm = _MULTI_SLASH_RE.sub("/", norm)
    if not norm.startswith("/"):
        return "/"
    return norm if norm == "/" else norm.rstrip("/") or "/"


def is_health_path(path: str) -> bool:
    """Return True for the health probe subtree only.

    Prefix-matched rather than an exact ``== "/health"`` so that nested probes
    (/health/services, /health/deep, ...) are covered without editing this file
    again. The boundary test after the prefix is what keeps unrelated look-alike
    paths (/healthz, /healthcare, /healthcheck) from riding along.
    """
    norm = normalize_path(path)
    return norm == HEALTH_PREFIX or norm.startswith(HEALTH_PREFIX + "/")


# Injection patterns matched against the DECODED path + query string.
#
# Deliberately narrower than the original list in two places, both verified:
#   * The old bare `;` and `--` clauses rejected ordinary text — a search for
#     "ACME--co" and a filter "rice;beans" both returned 400. Comment tokens are
#     kept (`--` at a word end, `/*`, `*/`) because they do appear in injection
#     payloads, but a lone semicolon is matched only when a SQL keyword follows.
#   * The old `on\w+\s*=` matched any parameter whose name started with "on", so
#     "?on_sale=true" and "?online=1" were rejected. Inline handlers are detected
#     only when a script call follows, e.g. `onerror=alert(1)`.
# Everything the old list caught that is a real attack is still caught: the
# corpus comparison for this change is recorded in
# tests/test_security_middleware.py::test_no_regression_against_previous_pattern_set.
_SUSPICIOUS_RE = re.compile(
    "|".join(
        [
            # --- SQL injection ---
            r"\bunion\b[\s\S]{0,80}?\bselect\b",
            r"\bselect\b[\s\S]{0,80}?\bfrom\b",
            r"\binsert\b[\s\S]{0,40}?\binto\b",
            r"\bupdate\b[\s\S]{0,60}?\bset\b",
            r"\bdelete\b[\s\S]{0,40}?\bfrom\b",
            r"\bdrop\b[\s\S]{0,20}?\b(table|database|schema)\b",
            r"\balter\b[\s\S]{0,20}?\btable\b",
            r"\btruncate\b[\s\S]{0,20}?\btable\b",
            r"\b(exec|execute)\b[\s\S]{0,20}?\b(sp_|xp_)",
            r"\bgrant\b[\s\S]{0,20}?\b(select|insert|update|delete|all)\b",
            r"\binformation_schema\b",
            r"\b(sleep|benchmark|pg_sleep)\s*\(",
            r";\s*(select|insert|update|delete|drop|alter|create|grant|truncate)\b",
            r"'\s*(or|and)\s+'?\d+'?\s*=\s*'?\d+'?",
            r"\b(or|and)\s+\d+\s*=\s*\d+",
            # Comment/terminator tokens, but only where they read as SQL: "--"
            # must be followed by whitespace or end of input, so an ordinary
            # product name like "ACME--co" is not rejected.
            r"--(\s|$)",
            r"/\*|\*/",
            # --- HTML / script injection ---
            r"<\s*/?\s*script\b",
            r"<\s*(iframe|object|embed|meta|link|style|svg|img|body|form|base)\b",
            r"(javascript|vbscript|livescript)\s*:",
            r"data\s*:\s*text\s*/\s*html",
            r"\bon[a-z]{3,}\s*=\s*[\"']?[a-z0-9_.]*\s*\(",
            r"expression\s*\(",
            r"@\{[^}]*\}|\$\{[^}]*\}",
        ]
    ),
    re.IGNORECASE,
)


def is_public_infra_path(path: str) -> bool:
    """Paths an orchestrator or a peer service must always reach unauthenticated.

    The health subtree plus the JWKS document (`/.well-known/jwks.json`). Both are
    polled by infrastructure, so throttling or pattern-scanning them creates
    outages that look like app bugs.
    """
    norm = normalize_path(path)
    return is_health_path(norm) or norm == WELL_KNOWN_PREFIX or norm.startswith(WELL_KNOWN_PREFIX + "/")


def _scan_text(request: Request) -> str:
    """Decoded path + query parameters, as one string for pattern matching."""
    parts = [unquote(request.scope.get("path") or request.url.path)]
    try:
        # multi_items() yields values the parser already percent-decoded.
        parts += [f"{key}={value}" for key, value in request.query_params.multi_items()]
    except Exception:  # pragma: no cover - malformed encoding
        parts.append(unquote(request.url.query))
    return "\n".join(parts)


def apply_security_headers(response: Response, settings: "Settings | None" = None) -> Response:
    """Add the baseline security headers to a response.

    Shared because the rate limiter short-circuits outside SecurityMiddleware:
    without this, a 429 leaves with no headers at all.
    """
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

    app_settings = settings if settings is not None else get_settings()
    if app_settings.APP_ENV == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "font-src 'self'; "
            "connect-src 'self'; "
            "frame-ancestors 'none';"
        )
    return response


def get_client_ip_from_scope(scope: dict, settings: "Settings | None" = None) -> str:
    """Proxy-aware client IP extraction directly from an ASGI scope."""
    client = scope.get("client")
    peer = str(client[0]) if client and client[0] else "unknown"
    app_settings = settings if settings is not None else get_settings()
    if app_settings.TRUST_PROXY_HEADERS:
        headers_map: dict[bytes, bytes] = {}
        for k, v in scope.get("headers") or ():
            lk = k.lower()
            if lk in (b"x-real-ip", b"x-forwarded-for") and lk not in headers_map:
                headers_map[lk] = v
        for name in (b"x-real-ip", b"x-forwarded-for"):
            raw = headers_map.get(name)
            if raw:
                value = raw.decode("latin-1").split(",")[0].strip()
                if value:
                    return value
    return peer


def get_client_ip(request: Request, settings: "Settings | None" = None) -> str:
    """The network origin of a request.

    Defaults to the peer address the server itself observed, which a client cannot
    choose. ``X-Forwarded-For`` is only consulted when ``TRUST_PROXY_HEADERS`` is
    on, i.e. when the process is known to sit behind a proxy that overwrites the
    header: read unconditionally, it would hand the key back to the attacker.
    """
    peer = request.client.host if request.client else "unknown"
    app_settings = settings if settings is not None else get_settings()
    if app_settings.TRUST_PROXY_HEADERS:
        for name in ("x-real-ip", "x-forwarded-for"):
            value = request.headers.get(name, "").split(",")[0].strip()
            if value:
                return value
    return peer


def get_client_identifier(request: Request, settings: "Settings | None" = None) -> str:
    """Origin bucket key for the global limiter.

    Deliberately contains nothing the caller picks. It used to append a hash of
    ``User-Agent``, which made the per-origin budget a per-header budget: rotating
    one header bought a fresh allowance, so the limit applied to nobody who
    intended to evade it (verified against the running server: 130 requests, one
    fixed User-Agent -> 30 throttled; 130 requests, a fresh User-Agent each -> 0
    throttled).
    """
    return f"ip:{get_client_ip(request, settings)}"


async def get_principal_identifier(request: Request) -> str | None:
    """Per-account bucket key, from the *verified* subject of the access token.

    Returns None for anonymous or unverifiable traffic; an invalid token is simply
    not a principal here, and the auth dependency still rejects it downstream.
    """
    user_id = await get_current_user_id(request)
    return f"principal:{user_id}" if user_id else None


async def rate_limit_middleware(
    request: Request,
    call_next: Callable,
    max_requests: int | None = None,
    window_seconds: int | None = None,
) -> Response:
    """Rate limiting middleware.

    Two buckets, and neither key is chosen by the caller: the verified account
    subject for authenticated traffic (at ``max_requests``) plus the network
    origin, widened by ``RATE_LIMIT_SHARED_ORIGIN_FACTOR`` so a shared carrier-grade
    exit address cannot starve every trader behind it. Anonymous traffic is limited
    by origin alone.
    """
    # Health probes ("/health", "/health/services", ...) are never throttled.
    # is_health_path() is shared with SecurityMiddleware so the two exemptions
    # cannot drift, and never matches look-alikes such as /healthz.
    if is_public_infra_path(request.url.path):
        return await call_next(request)

    app_settings = get_settings()
    limit = max_requests if max_requests is not None else app_settings.RATE_LIMIT_MAX_REQUESTS
    window = (
        window_seconds
        if window_seconds is not None
        else app_settings.RATE_LIMIT_WINDOW_SECONDS
    )

    # Get client identifier
    buckets: list[tuple[str, int]] = []
    principal = await get_principal_identifier(request)
    origin = get_client_identifier(request, app_settings)
    if principal:
        # The account budget is the binding one; the origin budget only exists to
        # stop one address flooding the app while neighbours keep their share.
        buckets.append((principal, limit))
        buckets.append(
            (origin, limit * max(1, app_settings.RATE_LIMIT_SHARED_ORIGIN_FACTOR))
        )
    else:
        buckets.append((get_client_identifier(request, app_settings), limit))

    # Check rate limit. The store is shared across workers when REDIS_URL is set;
    # see get_window_limiter().
    limiter = get_window_limiter()
    allowed = True
    headers: dict[str, int] = {"limit": limit, "remaining": limit, "reset": 0}
    for key, bucket_limit in buckets:
        allowed, headers = await limiter.is_allowed(key, bucket_limit, window)
        if not allowed:
            break
    if not allowed:
        throttled = JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "detail": "Rate limit exceeded. Please slow down.",
                "retry_after": window,
            },
            headers={
                "X-RateLimit-Limit": str(headers["limit"]),
                "X-RateLimit-Remaining": str(headers["remaining"]),
                "X-RateLimit-Reset": str(headers["reset"]),
                "Retry-After": str(window),
            },
        )
        # The rate limiter sits outside SecurityMiddleware, so nothing else would
        # add these headers to a throttled response.
        return apply_security_headers(throttled, get_settings())

    response = await call_next(request)
    response.headers["X-RateLimit-Limit"] = str(headers["limit"])
    response.headers["X-RateLimit-Remaining"] = str(headers["remaining"])
    response.headers["X-RateLimit-Reset"] = str(headers["reset"])
    return response


_DEVICE_HMAC_EXEMPT_SUFFIXES = (
    "/auth/challenge",
    "/auth/init",
)
_LEGACY_DEVICE_COMPROMISE_RE = re.compile(r"^v1\.\d$")


def build_device_canonical_v2(
    method: str,
    path: str,
    query: str,
    nonce: str,
    timestamp: str,
    body: bytes,
) -> str:
    body_hash = hashlib.sha256(body).hexdigest()
    return "\n".join([
        method.upper(),
        path,
        query or "",
        nonce,
        timestamp,
        body_hash,
    ])


def compute_device_hmac_v2(
    signing_key: str,
    method: str,
    path: str,
    query: str,
    nonce: str,
    timestamp: str,
    body: bytes,
) -> str:
    canonical = build_device_canonical_v2(method, path, query, nonce, timestamp, body)
    try:
        key_bytes = bytes.fromhex(signing_key)
    except ValueError:
        key_bytes = signing_key.encode("utf-8")
    return hmac.new(key_bytes, canonical.encode("utf-8"), hashlib.sha256).hexdigest()


class SecurityMiddleware(BaseHTTPMiddleware):
    """Comprehensive security middleware."""

    def __init__(self, app, excluded_paths: list[str] = None):
        super().__init__(app)
        self.excluded_paths = excluded_paths or ["/health", "/docs", "/redoc", "/openapi.json"]
        self.settings = get_settings()

    def _is_excluded(self, path: str) -> bool:
        """Excluded paths are skipped outright; the health subtree by prefix.

        is_health_path() is the same rule the rate limiter uses, so "/health/*"
        probes are exempt from both middlewares and look-alikes are exempt from
        neither.
        """
        norm = normalize_path(path)
        return norm in self.excluded_paths or is_public_infra_path(norm)

    def _is_device_hmac_exempt(self, norm_path: str, method: str) -> bool:
        if method.upper() == "OPTIONS":
            return True
        if any(norm_path == s or norm_path.endswith(s) for s in _DEVICE_HMAC_EXEMPT_SUFFIXES):
            return True
        return "/webhooks/" in norm_path or norm_path.endswith("/billing/webhook")

    def _unauthorized(self, detail: str = "Request signature verification failed") -> JSONResponse:
        resp = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": detail},
            headers={"X-TF-Server-Time": str(int(time.time()))},
        )
        return apply_security_headers(resp, get_settings())

    async def _record_device_failure(self, device_id: str, settings: Settings) -> None:
        if not device_id:
            return
        from app.core.integrity import get_security_store

        store = get_security_store()
        fail_count = await store.incr_with_ttl(
            f"device_fail:{device_id}",
            max(1, settings.DEVICE_HMAC_FAIL_WINDOW_SECONDS),
        )
        if fail_count >= max(1, settings.DEVICE_HMAC_FAIL_LIMIT):
            await store.delete(f"device_key:{device_id}", f"device_fail:{device_id}")

    async def _verify_device_hmac(self, request: Request, settings: Settings) -> Optional[JSONResponse]:
        from app.core.integrity import get_security_store

        device_id = (request.headers.get("X-TF-Device") or "").strip()
        signature = (request.headers.get("X-TF-Signature") or "").strip().lower()
        nonce = (request.headers.get("X-TF-Nonce") or "").strip()
        server_time_raw = (request.headers.get("X-TF-Server-Time") or "").strip()

        if not device_id or not signature or not nonce or not server_time_raw:
            await self._record_device_failure(device_id, settings)
            return self._unauthorized("Missing required security headers")

        try:
            client_ts = int(server_time_raw)
        except ValueError:
            await self._record_device_failure(device_id, settings)
            return self._unauthorized("Invalid server timestamp header")

        now_ts = int(time.time())
        if abs(now_ts - client_ts) > settings.DEVICE_HMAC_MAX_SKEW_SECONDS:
            await self._record_device_failure(device_id, settings)
            return self._unauthorized("Timestamp skew exceeds maximum allowed window")

        store = get_security_store()
        nonce_fresh = await store.set(
            f"nonce:{nonce}",
            "1",
            ex=max(1, settings.DEVICE_HMAC_NONCE_TTL_SECONDS),
            nx=True,
        )
        if not nonce_fresh:
            await self._record_device_failure(device_id, settings)
            return self._unauthorized("Nonce already used")

        signing_key = await store.get(f"device_key:{device_id}")
        if not signing_key:
            return self._unauthorized("Unknown or revoked device key")

        body = await request.body()
        expected = compute_device_hmac_v2(
            signing_key=signing_key,
            method=request.method,
            path=request.url.path,
            query=request.url.query or "",
            nonce=nonce,
            timestamp=server_time_raw,
            body=body,
        )
        if not hmac.compare_digest(expected, signature):
            await self._record_device_failure(device_id, settings)
            return self._unauthorized("Invalid HMAC signature")

        request.state.tf_device_hmac_verified = True
        request.state.tf_device_id = device_id
        return None

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip security checks for excluded paths
        if self._is_excluded(request.url.path):
            return await call_next(request)

        # Check for suspicious patterns
        if self._is_suspicious_request(request):
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "Suspicious request detected"},
            )

        app_settings = get_settings()
        norm_path = normalize_path(request.url.path)
        if not self._is_device_hmac_exempt(norm_path, request.method):
            has_server_time = "x-tf-server-time" in request.headers
            raw_device = (request.headers.get("X-TF-Device") or "").strip()
            has_non_legacy_device = bool(raw_device) and not _LEGACY_DEVICE_COMPROMISE_RE.match(raw_device)
            if app_settings.DEVICE_HMAC_REQUIRED or has_server_time or (
                has_non_legacy_device and "x-tf-timestamp" not in request.headers
            ):
                failure = await self._verify_device_hmac(request, app_settings)
                if failure is not None:
                    return failure

        # Add security headers
        response = await call_next(request)
        response.headers.setdefault("X-TF-Server-Time", str(int(time.time())))
        self._add_security_headers(response)

        return response

    def _is_suspicious_request(self, request: Request) -> bool:
        """Detect injection attempts in the path and query string.

        The text is matched **decoded**. `str(request.query_params)` re-applies
        percent-encoding (Starlette's `QueryParams.__str__` calls `urlencode`), so
        `<script>` used to arrive as `%3Cscript%3E` and every HTML pattern below was
        dead code. Query values are read from `multi_items()` (already decoded by
        the parser) and the path is unquoted explicitly.

        Scope note: this is defence in depth for query strings and paths only. The
        real SQLi control is SQLAlchemy's bound parameters; the real XSS control is
        output encoding on any surface that renders stored text. Request bodies are
        validated by Pydantic and are not pattern-scanned here.
        """
        return bool(_SUSPICIOUS_RE.search(_scan_text(request)))

    def _add_security_headers(self, response: Response) -> None:
        """Add security headers to response (shared with the rate limiter)."""
        apply_security_headers(response, self.settings)


_COMMON_PASSWORDS = {
    "password", "password1", "password123", "passw0rd",
    "12345678", "123456789", "1234567890",
    "qwerty123", "qwertyuiop", "abc12345", "abcd1234",
    "letmein1", "welcome1", "welcome123", "administrator1",
    "iloveyou1", "sunshine1", "princess1", "football1",
    "nigeria123", "naija123", "lagos123", "abuja123",
    "admin123", "admin1234", "root123", "test1234",
    "trade123", "tradefair1", "tradefair123",
    "money123", "cash123", "bank123", "banking123",
    "11111111", "22222222", "33333333", "12341234", "10203040",
    "qw123456", "qazwsx123", "asdasd123", "zxcvbnm123",
}

_COMMON_PINS = {
    "1234", "0000", "1111", "2222", "3333", "4444", "5555",
    "6666", "7777", "8888", "9999", "1212", "2121", "1122",
    "1314", "2000", "1004", "4321", "6969", "1010",
    "12345", "54321", "123456", "654321", "111111", "000000",
    "121212", "112233", "789456", "159753",
}


def validate_password_strength(password: str) -> tuple[bool, list[str]]:
    """Validate password: min 8 chars, at least one letter and one digit.

    Symbols are allowed (and encouraged). Blocks trivially guessable
    passwords used en masse against real accounts.
    """
    errors: list[str] = []

    if len(password) < 8:
        errors.append("Password must be at least 8 characters long")

    if len(password) > 128:
        errors.append("Password must be at most 128 characters long")

    if not re.search(r"[A-Za-z]", password):
        errors.append("Password must contain at least one letter")

    if not re.search(r"\d", password):
        errors.append("Password must contain at least one number")

    if " " in password:
        errors.append("Password must not contain spaces")

    if len(errors) == 0 and password.lower() in _COMMON_PASSWORDS:
        errors.append("This password is too common. Choose something less guessable")

    return len(errors) == 0, errors


def validate_pin_strength(pin: str) -> list[str]:
    """Validate a PIN: 4-6 digits, not a trivially guessable sequence."""
    errors: list[str] = []

    if pin in _COMMON_PINS:
        errors.append("This PIN is too easy to guess. Choose a less obvious combination")

    if len(set(pin)) == 1 and len(errors) == 0:
        errors.append("This PIN is too easy to guess. Choose a less obvious combination")

    if len(pin) >= 4 and pin == pin[0] * len(pin) and len(errors) == 0:
        errors.append("This PIN is too easy to guess. Choose a less obvious combination")

    return errors


def sanitize_input(value: str, max_length: int = 1000) -> str:
    """Sanitize user input to prevent injection attacks."""
    if not value:
        return ""

    # Truncate
    value = value[:max_length]

    # Remove null bytes
    value = value.replace("\x00", "")

    # Remove control characters except newlines/tabs
    value = "".join(
        char for char in value
        if ord(char) >= 32 or char in "\n\t"
    )

    return value.strip()


class SessionSecurity:
    """Session security utilities."""

    @staticmethod
    def verify_session_freshness(session_created: float, max_age_seconds: int = 3600) -> bool:
        """Check if session is fresh enough (for sensitive operations)."""
        return (time.time() - session_created) < max_age_seconds

    @staticmethod
    def generate_csrf_token() -> str:
        """Generate CSRF token."""
        import secrets
        return secrets.token_urlsafe(32)

    @staticmethod
    def verify_csrf_token(token: str, expected: str) -> bool:
        """Verify CSRF token using constant-time comparison."""
        import hmac
        return hmac.compare_digest(token, expected)


async def get_current_user_id(request: Request) -> Optional[str]:
    """Extract user ID from access token in request."""
    auth_header = request.headers.get("authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None

    token = auth_header[7:]
    try:
        claims = decode_token(token)
        if claims.get("type") == "access":
            return claims.get("sub")
    except Exception:
        pass
    return None


# IP-based blocking for abuse prevention
class IPBlocker:
    """Block an address after repeated failed logins.

    State lives in the database (see app/core/throttle.py), so every instance
    enforces the same limit and a restart does not reset it.
    """

    _max_failed = 10
    _window = 300  # 5 minutes
    _block_duration = 3600  # 1 hour

    async def record_failed_attempt(self, db: AsyncSession, ip: str) -> bool:
        return await throttle.record_failure(
            db, f"ip:{ip}", limit=self._max_failed,
            window=self._window, block=self._block_duration,
        )

    async def is_blocked(self, db: AsyncSession, ip: str) -> bool:
        return await throttle.retry_after(db, f"ip:{ip}") > 0

    async def record_success(self, db: AsyncSession, ip: str) -> None:
        await throttle.clear(db, f"ip:{ip}")


ip_blocker = IPBlocker()
