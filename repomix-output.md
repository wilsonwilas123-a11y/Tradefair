This file is a merged representation of a subset of the codebase, containing specifically included files, combined into a single document by Repomix.

# File Summary

## Purpose
This file contains a packed representation of a subset of the repository's contents that is considered the most important context.
It is designed to be easily consumable by AI systems for analysis, code review,
or other automated processes.

## File Format
The content is organized as follows:
1. This summary section
2. Repository information
3. Directory structure
4. Repository files (if enabled)
5. Multiple file entries, each consisting of:
  a. A header with the file path (## File: path/to/file)
  b. The full contents of the file in a code block

## Usage Guidelines
- This file should be treated as read-only. Any changes should be made to the
  original repository files, not this packed version.
- When processing this file, use the file path to distinguish
  between different files in the repository.
- Be aware that this file may contain sensitive information. Handle it with
  the same level of security as you would the original repository.

## Notes
- Some files may have been excluded based on .gitignore rules and Repomix's configuration
- Binary files are not included in this packed representation. Please refer to the Repository Structure section for a complete list of file paths, including binary files
- Only files matching these patterns are included: backend/app/modules/auth/**, backend/app/core/security_middleware.py, backend/tests/test_phone_linking.py, AUTHENTICATION_GUIDE.md
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded
- Files are sorted by Git change count (files with more changes are at the bottom)

# Directory Structure
````
backend/
  app/
    core/
      security_middleware.py
    modules/
      auth/
        __init__.py
        identifiers.py
        models.py
        router.py
        schemas.py
        service.py
  tests/
    test_phone_linking.py
AUTHENTICATION_GUIDE.md
````

# Files

## File: backend/app/core/security_middleware.py
````python
"""
Security middleware and utilities for multi-layer protection.
"""
from datetime import timedelta
from typing import Callable, Optional
import hashlib
import json
import re
import time

from fastapi import Request, Response, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import get_settings
from app.core.security import decode_token
from app.core.time import utc_now


class RateLimiter:
    """In-memory rate limiter with sliding window."""

    def __init__(self):
        self._requests: dict[str, list[float]] = {}
        self._cleanup_interval = 300  # 5 minutes
        self._last_cleanup = time.time()

    def _cleanup(self) -> None:
        """Remove expired entries."""
        now = time.time()
        if now - self._last_cleanup > self._cleanup_interval:
            cutoff = now - 3600  # Keep 1 hour of history
            self._requests = {
                k: [t for t in v if t > cutoff]
                for k, v in self._requests.items()
            }
            self._last_cleanup = now

    def is_allowed(
        self,
        key: str,
        max_requests: int,
        window_seconds: int,
    ) -> tuple[bool, dict[str, int]]:
        """Check if request is allowed under rate limit."""
        self._cleanup()
        now = time.time()
        window_start = now - window_seconds

        if key not in self._requests:
            self._requests[key] = []

        # Filter to window
        self._requests[key] = [t for t in self._requests[key] if t > window_start]

        allowed = len(self._requests[key]) < max_requests
        if allowed:
            self._requests[key].append(now)

        return allowed, {
            "limit": max_requests,
            "remaining": max(0, max_requests - len(self._requests[key])),
            "reset": int(now + window_seconds),
        }


# Global rate limiter instance
rate_limiter = RateLimiter()


def get_client_identifier(request: Request) -> str:
    """Get unique identifier for client (IP + User-Agent hash)."""
    ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "")
    ua_hash = hashlib.sha256(user_agent.encode()).hexdigest()[:16]
    return f"{ip}:{ua_hash}"


def get_device_fingerprint(request: Request) -> str:
    """Generate device fingerprint from request headers."""
    components = [
        request.headers.get("user-agent", ""),
        request.headers.get("accept-language", ""),
        request.headers.get("accept-encoding", ""),
        request.headers.get("sec-ch-ua", ""),
        request.headers.get("sec-ch-ua-platform", ""),
        request.headers.get("sec-ch-ua-mobile", ""),
    ]
    fingerprint = hashlib.sha256("|".join(components).encode()).hexdigest()
    return fingerprint


async def rate_limit_middleware(
    request: Request,
    call_next: Callable,
    max_requests: int = 100,
    window_seconds: int = 60,
) -> Response:
    """Rate limiting middleware."""
    # Skip rate limiting for health checks
    if request.url.path == "/health":
        return await call_next(request)

    # Get client identifier
    client_id = get_client_identifier(request)

    # Check rate limit
    allowed, headers = rate_limiter.is_allowed(client_id, max_requests, window_seconds)

    if not allowed:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "detail": "Rate limit exceeded. Please slow down.",
                "retry_after": window_seconds,
            },
            headers={
                "X-RateLimit-Limit": str(headers["limit"]),
                "X-RateLimit-Remaining": str(headers["remaining"]),
                "X-RateLimit-Reset": str(headers["reset"]),
                "Retry-After": str(window_seconds),
            },
        )

    response = await call_next(request)
    response.headers["X-RateLimit-Limit"] = str(headers["limit"])
    response.headers["X-RateLimit-Remaining"] = str(headers["remaining"])
    response.headers["X-RateLimit-Reset"] = str(headers["reset"])
    return response


class SecurityMiddleware(BaseHTTPMiddleware):
    """Comprehensive security middleware."""

    def __init__(self, app, excluded_paths: list[str] = None):
        super().__init__(app)
        self.excluded_paths = excluded_paths or ["/health", "/docs", "/redoc", "/openapi.json"]
        self.settings = get_settings()

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip security checks for excluded paths
        if request.url.path in self.excluded_paths:
            return await call_next(request)

        # Check for suspicious patterns
        if self._is_suspicious_request(request):
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "Suspicious request detected"},
            )

        # Add security headers
        response = await call_next(request)
        self._add_security_headers(response)

        return response

    def _is_suspicious_request(self, request: Request) -> bool:
        """Detect suspicious request patterns."""
        # Check for SQL injection patterns in query params
        sql_patterns = [
            r"(\bunion\b.*\bselect\b)",
            r"(\bselect\b.*\bfrom\b)",
            r"(\binsert\b.*\binto\b)",
            r"(\bupdate\b.*\bset\b)",
            r"(\bdelete\b.*\bfrom\b)",
            r"(\bdrop\b.*\btable\b)",
            r"(--|;|/\*|\*/)",
            r"(\bor\b\s+\d+\s*=\s*\d+)",
            r"(\band\b\s+\d+\s*=\s*\d+)",
        ]

        query_string = str(request.query_params).lower()
        for pattern in sql_patterns:
            if re.search(pattern, query_string, re.IGNORECASE):
                return True

        # Check for XSS patterns
        xss_patterns = [
            r"<script[^>]*>",
            r"javascript:",
            r"on\w+\s*=",
            r"<iframe[^>]*>",
            r"<object[^>]*>",
            r"<embed[^>]*>",
        ]

        for pattern in xss_patterns:
            if re.search(pattern, query_string, re.IGNORECASE):
                return True

        return False

    def _add_security_headers(self, response: Response) -> None:
        """Add security headers to response."""
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

        if self.settings.APP_ENV == "production":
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
    """Track and block abusive IPs."""

    def __init__(self):
        self._failed_attempts: dict[str, list[float]] = {}
        self._blocked_ips: dict[str, float] = {}
        self._max_failed = 10
        self._window = 300  # 5 minutes
        self._block_duration = 3600  # 1 hour

    def record_failed_attempt(self, ip: str) -> bool:
        """Record a failed login attempt. Returns True if IP should be blocked."""
        now = time.time()

        # Clean old attempts
        if ip in self._failed_attempts:
            self._failed_attempts[ip] = [
                t for t in self._failed_attempts[ip]
                if now - t < self._window
            ]
        else:
            self._failed_attempts[ip] = []

        self._failed_attempts[ip].append(now)

        if len(self._failed_attempts[ip]) >= self._max_failed:
            self._blocked_ips[ip] = now + self._block_duration
            return True

        return False

    def is_blocked(self, ip: str) -> bool:
        """Check if IP is currently blocked."""
        if ip in self._blocked_ips:
            if time.time() < self._blocked_ips[ip]:
                return True
            else:
                # Block expired
                del self._blocked_ips[ip]
        return False

    def record_success(self, ip: str) -> None:
        """Record successful login, clear failed attempts."""
        if ip in self._failed_attempts:
            del self._failed_attempts[ip]

    def reset(self) -> None:
        self._failed_attempts.clear()
        self._blocked_ips.clear()


ip_blocker = IPBlocker()
````

## File: backend/app/modules/auth/__init__.py
````python

````

## File: backend/app/modules/auth/identifiers.py
````python
"""Helpers for resolving and normalizing login identifiers."""

import re

from app.modules.auth.schemas import normalize_phone


def resolve_identifier_type(identifier: str, explicit: str | None = None) -> str:
    """Decide whether a login identifier is a phone number, email, or business name."""
    if explicit in ("phone", "email", "business_name"):
        return explicit
    if "@" in identifier:
        return "email"
    compact = re.sub(r"[\s\-()]", "", identifier)
    if compact.startswith("+"):
        compact = compact[1:]
    if compact.isdigit():
        return "phone"
    return "business_name"


def login_rate_key(identifier: str, identifier_type: str, country_code: str) -> str:
    """Build the stable key used by the per-identifier login limiter."""
    if identifier_type == "email":
        return f"email:{identifier.strip().lower()}"
    if identifier_type == "phone":
        try:
            normalized = normalize_phone(identifier, country_code)
        except ValueError:
            normalized = identifier.strip()
        return f"phone:{normalized}"
    # Business-name matching is case-sensitive, but the lockout key is
    # lowercased so repeated attempts against the same name with different
    # casing still count toward one identifier's limit.
    return f"business:{identifier.strip().lower()}"
````

## File: backend/app/modules/auth/models.py
````python
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time import utc_now
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    phone: Mapped[str | None] = mapped_column(String(20), unique=True, index=True, nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pin_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    phone_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Pending phone-link verification (OTP)
    pending_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone_otp_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone_otp_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    phone_otp_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    phone_otp_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # OAuth provider fields
    google_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    apple_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class UserSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_sessions"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    refresh_jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    device_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    user: Mapped[User] = relationship(back_populates="sessions")
````

## File: backend/app/modules/auth/router.py
````python
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import get_current_session_id, get_current_user, require_full_access
from app.core.rate_limit import login_attempt_limiter, otp_request_limiter
from app.core.security_middleware import (
    ip_blocker,
    validate_password_strength,
    validate_pin_strength,
)
from app.db.session import get_db
from app.modules.auth.identifiers import login_rate_key, resolve_identifier_type
from app.modules.auth.models import User
from app.modules.auth.schemas import (
    LoginRequest,
    OAuthLoginRequest,
    PhoneOtpRequest,
    PhoneOtpRequestResponse,
    PhoneOtpVerifyRequest,
    PinSetRequest,
    PinVerifyRequest,
    PinVerifyResponse,
    RefreshRequest,
    RegisterRequest,
    SessionOut,
    TokenResponse,
    UserOut,
)
from app.modules.auth.service import (
    authenticate_oauth_user,
    authenticate_user,
    list_user_sessions,
    refresh_user_session,
    register_user,
    request_phone_link_otp,
    revoke_all_sessions,
    revoke_session,
    set_user_pin,
    to_user_out,
    verify_phone_link_otp,
    verify_user_pin,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None

    # Cap account creation per IP: blocks mass fake-account registration.
    signup_key = f"signup:ip:{ip or 'unknown'}"
    if not await otp_request_limiter.allow(
        signup_key, get_settings().SIGNUP_MAX_PER_IP, get_settings().SIGNUP_WINDOW_SECONDS
    ):
        retry = await otp_request_limiter.retry_after(
            signup_key, get_settings().SIGNUP_WINDOW_SECONDS
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many accounts created from this network. Please try again later.",
            headers={"Retry-After": str(retry)},
        )

    # Validate password strength
    is_valid, errors = validate_password_strength(payload.password)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Password does not meet security requirements", "errors": errors},
        )

    return await register_user(db, payload, ip_address=ip)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    identifier = payload.phone_or_email.strip()
    identifier_type = resolve_identifier_type(identifier, payload.identifier_type)
    rate_key = login_rate_key(identifier, identifier_type, payload.country_code)

    # Per-identifier lockout survives IP rotation.
    if await login_attempt_limiter.is_locked(rate_key):
        retry_after = await login_attempt_limiter.retry_after(rate_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    # Check if IP is blocked
    if ip and ip_blocker.is_blocked(ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Please try again later.",
        )

    try:
        result = await authenticate_user(db, payload, ip_address=ip)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            await login_attempt_limiter.record_failure(rate_key)
            if ip:
                ip_blocker.record_failed_attempt(ip)
        raise

    await login_attempt_limiter.clear(rate_key)
    if ip:
        ip_blocker.record_success(ip)
    return result


@router.post(
    "/phone/request-otp",
    response_model=PhoneOtpRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def request_phone_otp(
    payload: PhoneOtpRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PhoneOtpRequestResponse:
    return await request_phone_link_otp(db, current_user, payload)


@router.post("/phone/verify-otp", response_model=TokenResponse)
async def verify_phone_otp(
    payload: PhoneOtpVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session_id: str = Depends(get_current_session_id),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    return await verify_phone_link_otp(
        db,
        current_user,
        payload,
        session_id,
        ip_address=ip,
    )


@router.post("/oauth/login", response_model=TokenResponse)
async def oauth_login(
    payload: OAuthLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """
    OAuth login for Google and Apple Sign-In.
    Mobile app sends the ID token from Google/Apple SDK.
    Backend verifies the token and creates/logs in the user.
    """
    ip = request.client.host if request.client else None
    return await authenticate_oauth_user(db, payload, ip_address=ip)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    return await refresh_user_session(db, payload.refresh_token)


@router.get("/me", response_model=UserOut)
async def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return to_user_out(current_user)


@router.get("/sessions", response_model=list[SessionOut])
async def get_sessions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SessionOut]:
    sessions = await list_user_sessions(db, current_user.id)
    return [SessionOut.model_validate(s) for s in sessions]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def logout_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await revoke_session(db, current_user.id, session_id)


@router.post("/logout-all", status_code=status.HTTP_200_OK)
async def logout_all(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    revoked_count = await revoke_all_sessions(db, current_user.id)
    return {"revoked_sessions": revoked_count}


@router.post("/pin", status_code=status.HTTP_204_NO_CONTENT)
async def set_pin(
    payload: PinSetRequest,
    current_user: User = Depends(require_full_access),
    db: AsyncSession = Depends(get_db),
) -> None:
    errors = validate_pin_strength(payload.pin)
    if errors:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "PIN is too easy to guess", "errors": errors},
        )
    await set_user_pin(db, current_user, payload.current_password, payload.pin)


@router.post("/pin/verify", response_model=PinVerifyResponse)
async def verify_pin(
    payload: PinVerifyRequest,
    current_user: User = Depends(require_full_access),
) -> PinVerifyResponse:
    key = f"pin:{current_user.id}"

    if await login_attempt_limiter.is_locked(key):
        retry_after = await login_attempt_limiter.retry_after(key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect PIN attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    verified = verify_user_pin(current_user, payload.pin)
    if verified:
        await login_attempt_limiter.clear(key)
    else:
        await login_attempt_limiter.record_failure(key)

    return PinVerifyResponse(verified=verified)
````

## File: backend/app/modules/auth/schemas.py
````python
from datetime import datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Dial codes for supported countries (ISO-3166 alpha-2 -> calling code).
_DIAL_CODES: dict[str, str] = {
    "NG": "234",
    "GH": "233",
    "KE": "254",
    "ZA": "27",
    "EG": "20",
    "US": "1",
    "CA": "1",
    "GB": "44",
    "AE": "971",
    "IN": "91",
    "CN": "86",
    "BR": "55",
    "FR": "33",
    "DE": "49",
    "IT": "39",
    "ES": "34",
    "NL": "31",
    "TR": "90",
    "SA": "966",
    "PK": "92",
}


def normalize_phone(raw: str, country_code: str = "NG") -> str:
    """Normalize a phone number to E.164 using the given country.

    - Accepts full international numbers (``+234...``, ``+44...``).
    - Nigerian local formats: ``08012345678`` (11 digits) or ``8012345678``.
    - Other countries: national number is prefixed with the country's dial code.
    """
    cleaned = re.sub(r"[\s\-()]", "", raw.strip())
    cc = (country_code or "NG").upper()

    if cleaned.startswith("+"):
        if not re.fullmatch(r"\+[1-9]\d{7,14}", cleaned):
            raise ValueError(
                "Enter a valid phone number in international format (e.g. +2348012345678)."
            )
        return cleaned

    if not cleaned.isdigit():
        raise ValueError("Enter a valid phone number (digits only).")

    if cc == "NG":
        # Nigerian local formats: 08012345678 (11) or 8012345678 (10).
        if len(cleaned) == 11 and cleaned.startswith("0"):
            national = cleaned[1:]
        elif len(cleaned) == 13 and cleaned.startswith("234"):
            national = cleaned[3:]
        elif len(cleaned) == 10:
            national = cleaned
        else:
            raise ValueError(
                "Enter a valid 11-digit Nigerian phone number (e.g. 08012345678)."
            )
        return "+234" + national

    dial = _DIAL_CODES.get(cc)
    if dial is None:
        raise ValueError(f"Unsupported country code: {cc}.")
    national = cleaned[1:] if cleaned.startswith("0") else cleaned
    if national.startswith(dial) and len(national) > len(dial) + 4:
        candidate = "+" + national
    else:
        candidate = "+" + dial + national
    if not re.fullmatch(r"\+[1-9]\d{7,14}", candidate):
        raise ValueError("Enter a valid phone number for the selected country.")
    return candidate


class RegisterRequest(BaseModel):
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")
    phone: str = Field(..., min_length=7, max_length=20)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    email: str = Field(..., max_length=255)
    device_name: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_and_normalize(self):
        if not self.full_name.strip():
            raise ValueError("Enter your name.")
        self.country_code = self.country_code.upper()
        self.phone = normalize_phone(self.phone, self.country_code)
        return self

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not _EMAIL_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned


class LoginRequest(BaseModel):
    phone_or_email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)
    device_name: str | None = Field(default=None, max_length=120)
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")
    identifier_type: Literal["phone", "email", "business_name"] | None = None


class PhoneOtpRequest(BaseModel):
    phone: str = Field(..., min_length=7, max_length=20)
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")

    @model_validator(mode="after")
    def normalize(self):
        self.country_code = self.country_code.upper()
        self.phone = normalize_phone(self.phone, self.country_code)
        return self


class PhoneOtpVerifyRequest(PhoneOtpRequest):
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class PhoneOtpRequestResponse(BaseModel):
    message: str
    expires_in: int
    resend_after: int


class OAuthLoginRequest(BaseModel):
    """Request for OAuth login (Google/Apple)"""
    provider: str = Field(..., pattern="^(google|apple)$")
    id_token: str = Field(..., min_length=10)
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    avatar_url: str | None = Field(default=None, max_length=512)
    device_name: str | None = Field(default=None, max_length=120)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class PinSetRequest(BaseModel):
    pin: str = Field(..., pattern=r"^\d{4,6}$")
    current_password: str = Field(..., min_length=1, max_length=128)


class PinVerifyRequest(BaseModel):
    pin: str = Field(..., pattern=r"^\d{4,6}$")


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    phone: str | None
    email: str | None
    full_name: str
    access_tier: Literal["full", "limited"] = "limited"
    is_active: bool
    is_phone_verified: bool
    is_email_verified: bool
    has_pin: bool = False
    avatar_url: str | None = None
    google_id: str | None = None
    apple_id: str | None = None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    session_id: str
    access_scope: Literal["full", "link_phone_only"] = "full"
    user: UserOut


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    device_name: str | None
    ip_address: str | None
    last_used_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime


class PinVerifyResponse(BaseModel):
    verified: bool
````

## File: backend/app/modules/auth/service.py
````python
from datetime import datetime, timedelta
import secrets
import uuid
from typing import Any

from fastapi import HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
import jwt
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rate_limit import otp_request_limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_secret,
    verify_secret,
)
from app.core.sms import SmsDeliveryError, send_sms
from app.core.time import utc_now
from app.modules.auth.identifiers import resolve_identifier_type
from app.modules.auth.models import User, UserSession
from app.modules.auth.schemas import (
    LoginRequest,
    OAuthLoginRequest,
    PhoneOtpRequest,
    PhoneOtpRequestResponse,
    PhoneOtpVerifyRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
    normalize_phone,
)
from app.modules.businesses.models import Business

# A fixed hash used to equalize timing when an identifier does not exist.
_DUMMY_PASSWORD_HASH = hash_secret("tradefair-timing-equalizer-not-a-real-password")


def to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        phone=user.phone,
        email=user.email,
        full_name=user.full_name,
        access_tier="full" if user.phone and user.phone.startswith("+234") else "limited",
        is_active=user.is_active,
        is_phone_verified=user.is_phone_verified,
        is_email_verified=user.is_email_verified,
        has_pin=user.pin_hash is not None,
        avatar_url=user.avatar_url,
        google_id=user.google_id,
        apple_id=user.apple_id,
        created_at=user.created_at,
    )


async def _issue_session_tokens(
    db: AsyncSession,
    user: User,
    device_name: str | None,
    ip_address: str | None,
) -> TokenResponse:
    settings = get_settings()
    jti = str(uuid.uuid4())
    now = utc_now()
    session = UserSession(
        user_id=user.id,
        refresh_jti=jti,
        device_name=device_name,
        ip_address=ip_address,
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        last_used_at=now,
    )
    db.add(session)
    await db.flush()

    scope = "full" if user.phone and user.is_phone_verified else "link_phone_only"
    access_token = create_access_token(
        subject=user.id,
        session_id=session.id,
        extra_claims={"scope": scope},
    )
    refresh_token = create_refresh_token(subject=user.id, session_id=session.id, jti=jti)
    await db.commit()
    await db.refresh(user)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        session_id=session.id,
        access_scope=scope,
        user=to_user_out(user),
    )


async def register_user(
    db: AsyncSession,
    payload: RegisterRequest,
    ip_address: str | None = None,
) -> TokenResponse:
    existing = await db.scalar(
        select(User).where(
            or_(User.phone == payload.phone, User.email == payload.email)
        )
    )
    if existing is not None:
        if existing.phone == payload.phone:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this phone number already exists.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        phone=payload.phone,
        email=payload.email,
        full_name=payload.full_name.strip(),
        password_hash=hash_secret(payload.password),
    )
    db.add(user)
    await db.flush()
    return await _issue_session_tokens(db, user, payload.device_name, ip_address)


async def _find_user_by_business_name(
    db: AsyncSession,
    business_name: str,
    password: str,
) -> User | None:
    """Resolve a business name to its owner, using the password as the tiebreaker.

    Business names are not unique and matching is case-sensitive: the name
    must match exactly what the user saved. When two owners share a name, the
    password decides which account is signing in. All failures are reported
    as generic invalid credentials so the endpoint cannot be used to
    enumerate names.
    """
    candidates = (
        await db.scalars(
            select(User)
            .join(Business, Business.owner_id == User.id)
            .where(Business.name == business_name)
            .distinct()
            .limit(10)
        )
    ).all()

    if not candidates:
        return None

    matches = [
        candidate
        for candidate in candidates
        if candidate.password_hash is not None
        and verify_secret(password, candidate.password_hash)
    ]
    if len(matches) > 1 or (not matches and len(candidates) == 10):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )
    return matches[0] if matches else None


async def authenticate_user(
    db: AsyncSession,
    payload: LoginRequest,
    ip_address: str | None = None,
) -> TokenResponse:
    identifier = payload.phone_or_email.strip()
    identifier_type = resolve_identifier_type(identifier, payload.identifier_type)
    user: User | None = None
    password_verified = False

    if identifier_type == "business_name":
        user = await _find_user_by_business_name(db, identifier, payload.password)
        password_verified = user is not None
    elif identifier_type == "email":
        user = await db.scalar(select(User).where(User.email == identifier.lower()))
    else:
        try:
            normalized = normalize_phone(identifier, payload.country_code)
        except ValueError:
            normalized = identifier
        user = await db.scalar(select(User).where(User.phone == normalized))

    if user is None:
        # Burn the same hashing work as a real account to blunt timing probes.
        verify_secret(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )

    if not password_verified:
        if user.password_hash is None:
            verify_secret(payload.password, _DUMMY_PASSWORD_HASH)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials.",
            )
        if not verify_secret(payload.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials.",
            )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )

    # Phone-less accounts sign in with a restricted token and finish linking.
    return await _issue_session_tokens(db, user, payload.device_name, ip_address)


def _clear_phone_otp(user: User) -> None:
    user.pending_phone = None
    user.phone_otp_hash = None
    user.phone_otp_expires_at = None
    user.phone_otp_attempts = 0


def _as_utc(value: datetime | None) -> datetime | None:
    from datetime import timezone

    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


async def request_phone_link_otp(
    db: AsyncSession,
    user: User,
    payload: PhoneOtpRequest,
) -> PhoneOtpRequestResponse:
    settings = get_settings()

    # Accounts verifying their own signup phone are allowed; accounts that
    # already hold a verified number may not add or change it here.
    if user.phone and user.is_phone_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account already has a phone number.",
        )

    now = utc_now()
    sent_at = _as_utc(user.phone_otp_sent_at)
    if sent_at is not None:
        elapsed = (now - sent_at).total_seconds()
        if elapsed < settings.OTP_RESEND_SECONDS:
            wait = int(settings.OTP_RESEND_SECONDS - elapsed) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait} seconds before requesting another code.",
                headers={"Retry-After": str(wait)},
            )

    user_key = f"otp:user:{user.id}"
    if not await otp_request_limiter.allow(
        user_key,
        settings.OTP_REQUESTS_PER_WINDOW,
        settings.OTP_REQUEST_WINDOW_SECONDS,
    ):
        retry = await otp_request_limiter.retry_after(
            user_key, settings.OTP_REQUEST_WINDOW_SECONDS
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification requests. Please try again later.",
            headers={"Retry-After": str(retry)},
        )

    phone_key = f"otp:phone:{payload.phone}"
    if not await otp_request_limiter.allow(
        phone_key,
        settings.OTP_REQUESTS_PER_WINDOW,
        settings.OTP_REQUEST_WINDOW_SECONDS,
    ):
        retry = await otp_request_limiter.retry_after(
            phone_key, settings.OTP_REQUEST_WINDOW_SECONDS
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification requests. Please try again later.",
            headers={"Retry-After": str(retry)},
        )

    taken = await db.scalar(
        select(User).where(User.phone == payload.phone, User.id != user.id)
    )
    if taken is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This phone number is already linked to another account.",
        )

    otp = f"{secrets.randbelow(1_000_000):06d}"
    user.pending_phone = payload.phone
    user.phone_otp_hash = hash_secret(otp)
    user.phone_otp_expires_at = now + timedelta(seconds=settings.OTP_TTL_SECONDS)
    user.phone_otp_attempts = 0
    user.phone_otp_sent_at = now
    await db.commit()

    message = (
        f"Your TradeFair verification code is {otp}. "
        f"It expires in {max(1, settings.OTP_TTL_SECONDS // 60)} minutes."
    )
    try:
        await send_sms(payload.phone, message)
    except SmsDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="We could not send the code right now. Please try again.",
        ) from exc

    return PhoneOtpRequestResponse(
        message="Verification code sent.",
        expires_in=settings.OTP_TTL_SECONDS,
        resend_after=settings.OTP_RESEND_SECONDS,
    )


async def verify_phone_link_otp(
    db: AsyncSession,
    user: User,
    payload: PhoneOtpVerifyRequest,
    current_session_id: str,
    ip_address: str | None = None,
) -> TokenResponse:
    settings = get_settings()

    if user.phone and user.is_phone_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account already has a phone number.",
        )

    if (
        user.pending_phone != payload.phone
        or user.phone_otp_hash is None
        or user.phone_otp_expires_at is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request a new verification code.",
        )

    now = utc_now()
    expires_at = _as_utc(user.phone_otp_expires_at)
    if expires_at is None or expires_at <= now:
        _clear_phone_otp(user)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This code has expired. Request a new one.",
        )

    if user.phone_otp_attempts >= settings.OTP_MAX_ATTEMPTS:
        _clear_phone_otp(user)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Request a new code.",
        )

    user.phone_otp_attempts += 1
    if not verify_secret(payload.otp, user.phone_otp_hash):
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification code.",
        )

    # Re-check at verification time in case another account claimed it meanwhile.
    taken = await db.scalar(
        select(User).where(User.phone == payload.phone, User.id != user.id)
    )
    if taken is not None:
        _clear_phone_otp(user)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This phone number is already linked to another account.",
        )

    user.phone = payload.phone
    user.is_phone_verified = True
    user.phone_verified_at = now
    _clear_phone_otp(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This phone number is already linked to another account.",
        ) from exc

    # The restricted session is replaced by a full-access session.
    await revoke_session(db, user.id, current_session_id)
    return await _issue_session_tokens(db, user, None, ip_address)


async def refresh_user_session(
    db: AsyncSession,
    refresh_token: str,
) -> TokenResponse:
    try:
        claims = decode_token(refresh_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        ) from exc

    if claims.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
        )

    session_id = claims.get("sid")
    jti = claims.get("jti")
    user_id = claims.get("sub")
    if not isinstance(session_id, str) or not isinstance(jti, str) or not isinstance(user_id, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed refresh token.",
        )

    session = await db.scalar(select(UserSession).where(UserSession.id == session_id))
    now = utc_now()
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.refresh_jti != jti
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is no longer valid.",
        )

    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        from datetime import timezone
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired.",
        )

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )

    # Rotate refresh JTI
    new_jti = str(uuid.uuid4())
    session.refresh_jti = new_jti
    session.last_used_at = now
    await db.commit()

    access_token = create_access_token(subject=user.id, session_id=session.id)
    new_refresh_token = create_refresh_token(subject=user.id, session_id=session.id, jti=new_jti)
    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
        session_id=session.id,
        user=to_user_out(user),
    )


async def list_user_sessions(db: AsyncSession, user_id: str) -> list[UserSession]:
    result = await db.scalars(
        select(UserSession)
        .where(UserSession.user_id == user_id)
        .order_by(UserSession.created_at.desc())
    )
    return list(result.all())


async def revoke_session(db: AsyncSession, user_id: str, session_id: str) -> None:
    session = await db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user_id,
        )
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found.",
        )
    if session.revoked_at is None:
        session.revoked_at = utc_now()
        await db.commit()


async def revoke_all_sessions(db: AsyncSession, user_id: str) -> int:
    sessions = await list_user_sessions(db, user_id)
    now = utc_now()
    count = 0
    for s in sessions:
        if s.revoked_at is None:
            s.revoked_at = now
            count += 1
    await db.commit()
    return count


async def set_user_pin(
    db: AsyncSession,
    user: User,
    current_password: str,
    pin: str,
) -> None:
    if not verify_secret(current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )
    user.pin_hash = hash_secret(pin)
    await db.commit()


def verify_user_pin(user: User, pin: str) -> bool:
    if user.pin_hash is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PIN has not been configured for this account.",
        )
    return verify_secret(pin, user.pin_hash)


async def _verify_google_token(id_token: str) -> dict[str, Any]:
    """Verify Google ID token and return user info."""
    settings = get_settings()
    try:
        # Verify the ID token
        idinfo = google_id_token.verify_oauth2_token(
            id_token,
            google_requests.Request(),
            settings.GOOGLE_CLIENT_ID,
        )

        # Verify the token is from the correct issuer
        if idinfo["iss"] not in ["accounts.google.com", "https://accounts.google.com"]:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token issuer.",
            )

        return {
            "provider_id": idinfo["sub"],
            "email": idinfo.get("email"),
            "full_name": idinfo.get("name"),
            "avatar_url": idinfo.get("picture"),
            "email_verified": idinfo.get("email_verified", False),
        }
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token.",
        ) from exc


async def _verify_apple_token(id_token: str) -> dict[str, Any]:
    """Verify Apple ID token and return user info.

    Apple uses a different approach - we need to fetch their public keys
    and verify the JWT signature. For simplicity, we use the PyJWT library
    with the Apple public keys endpoint.
    """
    settings = get_settings()
    try:
        # Fetch Apple's public keys
        import httpx
        async with httpx.AsyncClient() as client:
            keys_response = await client.get("https://appleid.apple.com/auth/keys")
            keys_response.raise_for_status()
            keys = keys_response.json()["keys"]

        # Find the matching key
        unverified_header = jwt.get_unverified_header(id_token)
        key = None
        for k in keys:
            if k["kid"] == unverified_header.get("kid"):
                key = jwt.algorithms.RSAAlgorithm.from_jwk(k)
                break

        if key is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unable to find matching key for Apple token.",
            )

        # Verify and decode the token
        payload = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=settings.APPLE_CLIENT_ID,
            issuer="https://appleid.apple.com",
        )

        return {
            "provider_id": payload["sub"],
            "email": payload.get("email"),
            "full_name": None,  # Apple doesn't provide name in token
            "avatar_url": None,
            "email_verified": payload.get("email_verified", False),
        }
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Apple ID token.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Apple token verification failed.",
        ) from exc


async def authenticate_oauth_user(
    db: AsyncSession,
    payload: OAuthLoginRequest,
    ip_address: str | None = None,
) -> TokenResponse:
    """Authenticate user via Google or Apple OAuth."""
    settings = get_settings()

    if payload.provider == "google":
        if not settings.GOOGLE_CLIENT_ID:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Google OAuth not configured.",
            )
        user_info = await _verify_google_token(payload.id_token)
    elif payload.provider == "apple":
        if not settings.APPLE_CLIENT_ID:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Apple OAuth not configured.",
            )
        user_info = await _verify_apple_token(payload.id_token)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported OAuth provider.",
        )

    provider_id = user_info["provider_id"]
    email = user_info.get("email")
    full_name = payload.full_name or user_info.get("full_name") or "User"
    avatar_url = payload.avatar_url or user_info.get("avatar_url")

    # Try to find existing user by OAuth provider ID
    if payload.provider == "google":
        user = await db.scalar(select(User).where(User.google_id == provider_id))
    else:
        user = await db.scalar(select(User).where(User.apple_id == provider_id))

    # If not found by provider ID, try by email
    if user is None and email:
        user = await db.scalar(select(User).where(User.email == email.lower()))

    if user is None:
        # Create new user
        user = User(
            phone=None,
            email=email,
            full_name=full_name.strip(),
            password_hash=None,  # OAuth users don't have passwords initially
            is_phone_verified=False,
            is_email_verified=user_info.get("email_verified", False),
        )
        if payload.provider == "google":
            user.google_id = provider_id
        else:
            user.apple_id = provider_id
        user.avatar_url = avatar_url
        db.add(user)
        await db.flush()
    else:
        # Update existing user with OAuth info
        if payload.provider == "google" and not user.google_id:
            user.google_id = provider_id
        elif payload.provider == "apple" and not user.apple_id:
            user.apple_id = provider_id
        if avatar_url and not user.avatar_url:
            user.avatar_url = avatar_url
        if email and not user.is_email_verified and user_info.get("email_verified"):
            user.is_email_verified = True
        await db.flush()

    return await _issue_session_tokens(db, user, payload.device_name, ip_address)
````

## File: backend/tests/test_phone_linking.py
````python
from datetime import timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import utc_now
from app.modules.auth.models import User

PASSWORD = "StrongPassword123"
SessionFactory = async_sessionmaker[AsyncSession]


async def _register(
    client: AsyncClient,
    *,
    phone: str,
    email: str,
    full_name: str = "Adaeze Okafor",
) -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "email": email,
            "full_name": full_name,
            "password": PASSWORD,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _make_phone_less(session_factory: SessionFactory, email: str) -> None:
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.phone = None
        user.is_phone_verified = False
        await session.commit()


async def _restricted_login(client: AsyncClient, email: str) -> dict:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": email, "password": PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["access_scope"] == "link_phone_only"
    assert body["user"]["phone"] is None
    return body


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_phone_link_flow_issues_full_access(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch,
) -> None:
    await _register(client, phone="08031234567", email="adaeze@example.com")
    await _make_phone_less(session_factory, "adaeze@example.com")

    login = await _restricted_login(client, "adaeze@example.com")
    restricted_headers = _headers(login["access_token"])

    # A restricted session can read itself and link a phone, but not touch business data.
    assert (await client.get("/api/v1/auth/me", headers=restricted_headers)).status_code == 200
    assert (await client.get("/api/v1/businesses", headers=restricted_headers)).status_code == 403

    monkeypatch.setattr(
        "app.modules.auth.service.secrets.randbelow", lambda _: 123456
    )

    requested = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=restricted_headers,
        json={"phone": "08055556666"},
    )
    assert requested.status_code == 202, requested.text
    assert "123456" not in requested.text

    verified = await client.post(
        "/api/v1/auth/phone/verify-otp",
        headers=restricted_headers,
        json={"phone": "08055556666", "otp": "123456"},
    )
    assert verified.status_code == 200, verified.text
    linked = verified.json()
    assert linked["user"]["phone"] == "+2348055556666"
    assert linked["user"]["is_phone_verified"] is True
    assert linked["access_scope"] == "full"

    # The old restricted session is revoked.
    assert (await client.get("/api/v1/auth/me", headers=restricted_headers)).status_code == 401

    # The new token reaches business routes.
    full_headers = _headers(linked["access_token"])
    assert (await client.get("/api/v1/businesses", headers=full_headers)).status_code == 200

    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "adaeze@example.com"))
        assert user is not None
        assert user.phone_verified_at is not None


async def test_cannot_link_phone_owned_by_another_account(
    client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    await _register(client, phone="08011112222", email="owner@example.com")
    await _register(client, phone="08033334444", email="other@example.com")
    await _make_phone_less(session_factory, "other@example.com")

    login = await _restricted_login(client, "other@example.com")

    resp = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=_headers(login["access_token"]),
        json={"phone": "08011112222"},
    )
    assert resp.status_code == 409
    assert "already linked" in resp.json()["detail"]


async def test_wrong_otp_and_attempt_limit(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch,
) -> None:
    await _register(client, phone="08031234567", email="attempts@example.com")
    await _make_phone_less(session_factory, "attempts@example.com")
    login = await _restricted_login(client, "attempts@example.com")
    headers = _headers(login["access_token"])

    monkeypatch.setattr(
        "app.modules.auth.service.secrets.randbelow", lambda _: 654321
    )
    requested = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "08077778888"},
    )
    assert requested.status_code == 202, requested.text

    for _ in range(5):
        wrong = await client.post(
            "/api/v1/auth/phone/verify-otp",
            headers=headers,
            json={"phone": "08077778888", "otp": "000000"},
        )
        assert wrong.status_code == 400, wrong.text
        assert wrong.json()["detail"] == "Invalid verification code."

    exhausted = await client.post(
        "/api/v1/auth/phone/verify-otp",
        headers=headers,
        json={"phone": "08077778888", "otp": "000000"},
    )
    assert exhausted.status_code == 429
    assert exhausted.json()["detail"] == "Too many attempts. Request a new code."

    # The OTP was invalidated, so even the correct code needs a fresh request.
    after = await client.post(
        "/api/v1/auth/phone/verify-otp",
        headers=headers,
        json={"phone": "08077778888", "otp": "654321"},
    )
    assert after.status_code == 400
    assert after.json()["detail"] == "Request a new verification code."


async def test_expired_otp_is_rejected(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch,
) -> None:
    await _register(client, phone="08031234567", email="expired@example.com")
    await _make_phone_less(session_factory, "expired@example.com")
    login = await _restricted_login(client, "expired@example.com")
    headers = _headers(login["access_token"])

    monkeypatch.setattr(
        "app.modules.auth.service.secrets.randbelow", lambda _: 112233
    )
    requested = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "08088889999"},
    )
    assert requested.status_code == 202, requested.text

    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "expired@example.com"))
        assert user is not None
        user.phone_otp_expires_at = utc_now() - timedelta(minutes=1)
        await session.commit()

    expired = await client.post(
        "/api/v1/auth/phone/verify-otp",
        headers=headers,
        json={"phone": "08088889999", "otp": "112233"},
    )
    assert expired.status_code == 400
    assert expired.json()["detail"] == "This code has expired. Request a new one."


async def test_otp_resend_cooldown(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch,
) -> None:
    await _register(client, phone="08031234567", email="cooldown@example.com")
    await _make_phone_less(session_factory, "cooldown@example.com")
    login = await _restricted_login(client, "cooldown@example.com")
    headers = _headers(login["access_token"])

    monkeypatch.setattr(
        "app.modules.auth.service.secrets.randbelow", lambda _: 445566
    )
    first = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "08099990000"},
    )
    assert first.status_code == 202, first.text

    second = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "08099990000"},
    )
    assert second.status_code == 429
    assert "wait" in second.json()["detail"].lower()


async def test_phone_endpoints_require_authentication(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/v1/auth/phone/request-otp",
        json={"phone": "08031234567"},
    )
    assert resp.status_code == 401


async def test_login_identifier_lockout_survives_identifier_change(
    client: AsyncClient,
) -> None:
    await _register(client, phone="08012340000", email="locked@example.com")

    for _ in range(5):
        failed = await client.post(
            "/api/v1/auth/login",
            json={"phone_or_email": "locked@example.com", "password": "WrongPass123"},
        )
        assert failed.status_code == 401

    locked = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "locked@example.com", "password": PASSWORD},
    )
    assert locked.status_code == 429
    assert locked.headers.get("Retry-After") is not None

    # The same account can still sign in with its phone number.
    by_phone = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "08012340000", "password": PASSWORD},
    )
    assert by_phone.status_code == 200, by_phone.text


async def test_business_name_errors_do_not_reveal_existence(
    client: AsyncClient,
) -> None:
    reg = await _register(client, phone="08012341111", email="business@example.com")
    created = await client.post(
        "/api/v1/businesses",
        headers=_headers(reg["access_token"]),
        json={
            "name": "Adaeze Cold Room",
            "category": "frozen_food",
            "operating_type": "both",
        },
    )
    assert created.status_code == 201, created.text

    existing = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "Adaeze Cold Room", "password": "WrongPass123"},
    )
    missing = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "No Such Business", "password": "WrongPass123"},
    )

    assert existing.status_code == 401
    assert missing.status_code == 401
    assert existing.json() == missing.json() == {"detail": "Invalid credentials."}
````

## File: AUTHENTICATION_GUIDE.md
````markdown
# 🔐 TradeFair Authentication System — Complete Guide

**Last Updated:** December 9, 2026, 10:26 PM

---

## ✅ Authentication Methods Implemented

Your TradeFair app now supports **4 authentication methods**:

1. ✅ **Phone Number + Password** — Primary method (Nigerian users)
2. ✅ **Email + Password** — Alternative credential  
3. 🔄 **Google Sign-In** — OAuth (UI ready, backend needs OAuth token verification)
4. 🔄 **Apple Sign-In** — OAuth (UI ready, iOS only, backend needs OAuth token verification)

---

## 🎯 What Works Right Now

### ✅ **Backend (Ready to Use)**
- Phone number, email, or business name + password authentication
- Registration with both a phone number and an email (both required)
- JWT token generation (access + refresh tokens)
- Session management
- Login endpoint: `POST /api/v1/auth/login`
- Register endpoint: `POST /api/v1/auth/register`
- OAuth endpoint added: `POST /api/v1/auth/oauth/login` (needs implementation)

### ✅ **Frontend (Ready to Use)**
- Login screen with Phone / Email / Business modes
- Signup screen with phone number and email (both required)
- Google Sign-In button (shows "Coming Soon" until backend is ready)
- Apple Sign-In button (iOS only, shows "Coming Soon" until backend is ready)
- Form validation
- Error handling

---

## 📱 Mobile UI Flow

### **Login Screen**
```
┌─────────────────────────────┐
│      TradeFair Logo         │
│   Business made simple      │
├─────────────────────────────┤
│ [Phone] [Email] [Business]  │
│ Phone / email / business    │
├─────────────────────────────┤
│ Password Input              │
│ ••••••••                    │
│           [Forgot password?]│
├─────────────────────────────┤
│      [Sign In Button]       │
├─────────────────────────────┤
│    or continue with         │
├─────────────────────────────┤
│  [Google]  |  [Apple iOS]   │
├─────────────────────────────┤
│ Don't have an account?      │
│          [Sign up]          │
└─────────────────────────────┘
```

### **Signup Screen**
```
┌─────────────────────────────┐
│   [← Back]                  │
│ Create your account         │
├─────────────────────────────┤
│ [Continue with Google]      │
│ [Continue with Apple]  iOS  │
├─────────────────────────────┤
│    or sign up with          │
├─────────────────────────────┤
│ Full Name: John Doe         │
│ Phone: 080 1234 5678        │
│ Email: (Optional)           │
│ Password: ••••••••          │
│ Confirm: ••••••••           │
├─────────────────────────────┤
│   [Create Account Button]   │
├─────────────────────────────┤
│ Already have an account?    │
│          [Sign in]          │
└─────────────────────────────┘
```

---

## 🔧 Backend Schema Changes

### **User Model** (`app/modules/auth/models.py`)

**BEFORE:**
```python
phone: str (required, unique)
email: str | None (optional)
password_hash: str (required)
```

**AFTER:**
```python
phone: str | None (optional, unique)
email: str | None (optional, unique)
password_hash: str | None (optional for OAuth)

# NEW OAuth fields
google_id: str | None (unique)
apple_id: str | None (unique)
avatar_url: str | None
is_email_verified: bool
```

**Migration Required:** Yes, run database migration to add new columns.

---

## 🔌 API Endpoints

### **1. Register (Phone Number + Email)**

```bash
POST /api/v1/auth/register

{
  "phone": "08012345678",           # Required
  "email": "john@example.com",      # Required
  "full_name": "John Doe",
  "password": "password123",
  "device_name": "iPhone 15"        # Optional
}

Response:
{
  "access_token": "eyJhbGc...",
  "refresh_token": "eyJhbGc...",
  "token_type": "bearer",
  "session_id": "uuid",
  "user": {
    "id": "uuid",
    "phone": "+2348012345678",
    "email": "john@example.com",
    "full_name": "John Doe",
    "access_tier": "full",
    ...
  }
}
```

`access_tier` is `full` when the stored phone number is `+234...`, otherwise `limited`.

### **2. Login (Phone / Email / Business Name)**

```bash
POST /api/v1/auth/login

{
  "phone_or_email": "08012345678",  # phone number, email, or business name
  "password": "password123",
  "identifier_type": "phone",       # phone | email | business_name (optional; auto-detected)
  "country_code": "NG",             # used to normalize phone numbers
  "device_name": "iPhone 15"
}

Response: Same as register
```

Business name login:

```bash
POST /api/v1/auth/login

{
  "phone_or_email": "Adaeze Cold Room",
  "password": "password123",
  "identifier_type": "business_name"
}
```

Business names are not unique. The backend checks the password against every owner of a business with that name; exactly one match signs in. All failures return the same `401 Invalid credentials.` so the endpoint cannot be used to discover which names exist.

### **3. Link a Phone Number (OTP)**

Accounts that sign in without a phone number (legacy email-only accounts and OAuth users) receive a restricted token with `access_scope: "link_phone_only"`. That token can read `/auth/me`, manage its own sessions, and call the two phone endpoints. Business and PIN routes return `403` until linking completes.

```bash
# Step 1 — request a code
POST /api/v1/auth/phone/request-otp
Authorization: Bearer <restricted access token>

{
  "phone": "08055556666",
  "country_code": "NG"
}

Response 202:
{
  "message": "Verification code sent.",
  "expires_in": 600,
  "resend_after": 60
}
```

```bash
# Step 2 — verify the code
POST /api/v1/auth/phone/verify-otp
Authorization: Bearer <restricted access token>

{
  "phone": "08055556666",
  "otp": "123456",
  "country_code": "NG"
}

Response 200: the same TokenResponse as login, with access_scope "full".
The old restricted session is revoked.
```

OTP rules: 10-minute expiry, 5 verification attempts, 60-second resend cooldown, and 3 requests per 15 minutes per user and per phone number. A number already linked to another account is rejected at both steps, including a race-safe unique-constraint check at verification.

Login failures are also limited per normalized identifier (email, phone, or business name): 5 failures trigger a 15-minute lockout that follows the identifier even if the attacker rotates IPs. The limiter stores state in-process by default; set `REDIS_URL` to share it across workers. OTP codes are sent via Termii (`SMS_PROVIDER_API_KEY`); without a key, development logs them to the console.

### **4. OAuth Login (Google/Apple)** 🔄 **Needs Implementation**

```bash
POST /api/v1/auth/oauth/login

{
  "provider": "google",             # or "apple"
  "id_token": "eyJhbGc...",         # From Google/Apple SDK
  "full_name": "John Doe",          # Optional
  "email": "john@gmail.com",        # Optional
  "avatar_url": "https://...",      # Optional
  "device_name": "iPhone 15"        # Optional
}

Response: Same as register
```

**Status:** Endpoint exists but returns `NotImplementedError`. Needs OAuth token verification logic.

---

## 📦 Required Packages (Already Added)

### **Frontend** (`package.json` updated)

```json
"@react-native-google-signin/google-signin": "^11.0.0",
"@invertase/react-native-apple-authentication": "^2.3.0",
"@react-native-async-storage/async-storage": "^1.21.0"
```

### **Backend** (Need to add)

```bash
pip install google-auth httpx PyJWT[crypto]
```

For Apple Sign-In, you'll need to verify the JWT token using Apple's public keys.

---

## 🚀 Setup Instructions

### **1. Install New Dependencies**

```bash
cd frontend
npm install
```

### **2. Configure Google Sign-In**

#### **Android:**
1. Get OAuth 2.0 Client ID from [Google Cloud Console](https://console.cloud.google.com/)
2. Add to `android/app/build.gradle`:
```gradle
defaultConfig {
    resValue "string", "google_web_client_id", "YOUR_CLIENT_ID.apps.googleusercontent.com"
}
```

#### **iOS:**
1. Add GoogleService-Info.plist to `ios/` folder
2. Add URL scheme in `Info.plist`

### **3. Configure Apple Sign-In (iOS Only)**

Add capability in Xcode:
- Open `ios/[YourApp].xcworkspace`
- Select target → Signing & Capabilities
- Add "Sign in with Apple"

### **4. Database Migration**

Create Alembic migration for new User fields:

```bash
cd backend
alembic revision --autogenerate -m "Add OAuth fields to User"
alembic upgrade head
```

---

## 🔄 What Still Needs Implementation

### **Backend (Priority 1)**

#### **OAuth Token Verification Service**

Create `backend/app/modules/auth/oauth_service.py`:

```python
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests

async def verify_google_token(token: str) -> dict:
    """Verify Google ID token and return user info"""
    try:
        idinfo = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            "YOUR_GOOGLE_CLIENT_ID"
        )
        return {
            "google_id": idinfo["sub"],
            "email": idinfo.get("email"),
            "full_name": idinfo.get("name"),
            "avatar_url": idinfo.get("picture"),
            "is_email_verified": idinfo.get("email_verified", False),
        }
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid Google token")

async def verify_apple_token(token: str) -> dict:
    """Verify Apple ID token and return user info"""
    # Apple uses JWT with their public keys
    # Implementation needed
    pass
```

#### **Update `authenticate_oauth_user` in `service.py`**

```python
async def authenticate_oauth_user(
    db: AsyncSession,
    payload: OAuthLoginRequest,
    ip_address: str | None = None,
) -> TokenResponse:
    # 1. Verify token with Google/Apple
    if payload.provider == "google":
        oauth_data = await verify_google_token(payload.id_token)
    elif payload.provider == "apple":
        oauth_data = await verify_apple_token(payload.id_token)
    
    # 2. Find or create user
    if payload.provider == "google":
        user = await db.scalar(select(User).where(User.google_id == oauth_data["google_id"]))
    elif payload.provider == "apple":
        user = await db.scalar(select(User).where(User.apple_id == oauth_data["apple_id"]))
    
    if not user:
        # Create new user
        user = User(
            google_id=oauth_data.get("google_id"),
            apple_id=oauth_data.get("apple_id"),
            email=oauth_data.get("email"),
            full_name=payload.full_name or oauth_data.get("full_name"),
            avatar_url=oauth_data.get("avatar_url"),
            is_email_verified=oauth_data.get("is_email_verified", False),
            password_hash=None,  # No password for OAuth users
        )
        db.add(user)
        await db.flush()
    
    # 3. Create session and return tokens
    # ... (same as regular login)
```

---

## 🧪 Testing Guide

### **Test Phone/Email Login (Works Now)**

```bash
# Start backend
cd backend
uvicorn app.main:app --reload

# Register with phone
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "phone": "08012345678",
    "email": "john@example.com",
    "full_name": "John Doe",
    "password": "password123"
  }'

# Login with phone
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "phone_or_email": "08012345678",
    "password": "password123",
    "identifier_type": "phone"
  }'

# Login with email
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "phone_or_email": "john@example.com",
    "password": "password123",
    "identifier_type": "email"
  }'

# Login with business name
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "phone_or_email": "Adaeze Cold Room",
    "password": "password123",
    "identifier_type": "business_name"
  }'
```

### **Test Google Sign-In (After Implementation)**

1. Run mobile app: `npm run android` or `npm run ios`
2. Tap "Continue with Google"
3. Select Google account
4. App receives OAuth token
5. Sends to backend: `POST /api/v1/auth/oauth/login`
6. Backend verifies token, creates/logs in user
7. App receives access token

---

## 📋 Summary of Changes Made

### **Backend Files Changed:**
1. ✅ `app/modules/auth/models.py` — Added OAuth fields to User model
2. ✅ `app/modules/auth/schemas.py` — Added OAuthLoginRequest, made phone/email optional
3. ✅ `app/modules/auth/router.py` — Added `/oauth/login` endpoint

### **Frontend Files Changed:**
1. ✅ `src/screens/auth/LoginScreen.tsx` — Added Google/Apple buttons
2. ✅ `src/screens/auth/SignupScreen.tsx` — Added Google/Apple buttons
3. ✅ `package.json` — Added OAuth packages

### **New Files Needed:**
1. 🔄 `backend/app/modules/auth/oauth_service.py` — Token verification logic
2. 🔄 Database migration file — Add new User columns

---

## 🎯 Next Steps

### **Priority 1: Get Phone/Email Login Working**
1. Run database migration
2. Test registration and login
3. ✅ This already works!

### **Priority 2: Implement OAuth Backend**
1. Add Google/Apple token verification
2. Update `authenticate_oauth_user` service
3. Test with Postman/curl

### **Priority 3: Configure OAuth SDKs**
1. Set up Google Cloud project
2. Set up Apple Developer account
3. Configure mobile app with client IDs

---

## 📚 Documentation References

- **Google Sign-In:** https://react-native-google-signin.github.io/docs/
- **Apple Sign-In:** https://github.com/invertase/react-native-apple-authentication
- **Google Token Verification:** https://developers.google.com/identity/sign-in/web/backend-auth
- **Apple Token Verification:** https://developer.apple.com/documentation/sign_in_with_apple/sign_in_with_apple_rest_api/verifying_a_user

---

**🎉 Your authentication system is now ready for multi-method login!**

**What works:** Phone/Email + Password  
**What's next:** OAuth token verification (1-2 days of work)
````
