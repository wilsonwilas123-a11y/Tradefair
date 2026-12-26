"""Token creation and verification.

Signing is RS256 by default (``JWT_SIGNING_ALGORITHM``), using the keyset in
``app.core.keys`` — auth holds the private key, anyone else verifies with public
keys from the keyset directory or a cached JWKS document.

Verification is deliberately split into two independent attempts, one per
algorithm, each with a single-element ``algorithms`` list::

    RS256 -> jwt.decode(token, <public key chosen by kid>, algorithms=["RS256"])
    HS256 -> jwt.decode(token, settings.SECRET_KEY,        algorithms=["HS256"])

A mixed list (``algorithms=["RS256", "HS256"]``) would be a textbook
algorithm-confusion bug: an attacker could take the *published* RSA public key,
use it as an HMAC secret and mint a token the server accepts. Splitting the
calls means an HS256 token is only ever checked against the shared secret, and
an RS256 token only ever against a public key we chose by ``kid``.

The HS256 branch exists solely for the migration window
(``JWT_ALLOW_HS256_LEGACY``) so that sessions issued before the cutover keep
working until their refresh tokens rotate out. Flip it to false to end the
migration; that is the only way old tokens stop being accepted.
"""

from datetime import timedelta
import uuid
from typing import Any

import jwt

from app.core.config import LOCAL_ENVIRONMENTS, get_settings, secret_is_dev_default
from app.core.keys import KeySetError, get_keyset, resolve_verification_key
from app.core.time import utc_now

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_password_hasher = PasswordHasher()

# Claim names this platform owns. Anything else (entitlements, scopes) is added
# by the auth service and must be re-checked server-side, never trusted from the
# client.
ACCESS = "access"
#: Relay-token type/audience for the AI service hop (see create_relay_token).
AI_RELAY = "ai_relay"
AI_RELAY_AUDIENCE = "tradefair-ai"
AI_RELAY_TTL_SECONDS = 120
REFRESH = "refresh"
PASSWORD_RESET = "password_reset"


def hash_secret(plain: str) -> str:
    return _password_hasher.hash(plain)


def verify_secret(plain: str, hashed: str) -> bool:
    try:
        return _password_hasher.verify(hashed, plain)
    except VerifyMismatchError:
        return False
    except Exception:
        # Malformed hash, wrong encoder, truncated stored value: an auth failure,
        # never a crash that leaks which one it was.
        return False


def _sign(payload: dict[str, Any]) -> str:
    settings = get_settings()
    algorithm = (settings.JWT_SIGNING_ALGORITHM or "RS256").upper()
    if algorithm == "HS256":
        # Explicit legacy mode (single-provider monoliths that have not cut over).
        return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")
    if algorithm not in ("RS256",):
        raise KeySetError(f"Unsupported JWT_SIGNING_ALGORITHM {settings.JWT_SIGNING_ALGORITHM!r}")
    key = get_keyset().active
    return jwt.encode(
        payload,
        key.private_pem,
        algorithm="RS256",
        headers={"kid": key.kid, "typ": "JWT"},
    )


def create_access_token(
    subject: str,
    session_id: str,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    settings = get_settings()
    now = utc_now()
    expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: dict[str, Any] = {
        "sub": subject,
        "sid": session_id,
        "type": ACCESS,
        "jti": str(uuid.uuid4()),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return _sign(payload)


def create_relay_token(subject: str, session_id: str | None) -> str:
    """Short-lived identity assertion for the AI relays (AI Stage 5, F1).

    The relays used to forward the caller's live access token to the
    external AI service. This token carries identity only: its type and
    audience differ from an access token, so our own API rejects it
    everywhere (401), and it expires in two minutes if a provider log
    ever captures it. The provider verifies it against the same JWKS
    and resolves the account from the `sub`/`sid` claims.
    """
    settings = get_settings()
    now = utc_now()
    expire = now + timedelta(seconds=AI_RELAY_TTL_SECONDS)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": AI_RELAY,
        "jti": str(uuid.uuid4()),
        "iss": settings.JWT_ISSUER,
        "aud": AI_RELAY_AUDIENCE,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if session_id:
        payload["sid"] = session_id
    return _sign(payload)


def create_refresh_token(subject: str, session_id: str, jti: str) -> str:
    settings = get_settings()
    now = utc_now()
    expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload: dict[str, Any] = {
        "sub": subject,
        "sid": session_id,
        "type": REFRESH,
        "jti": jti,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return _sign(payload)


def create_password_reset_token(subject: str, ttl_minutes: int | None = None) -> str:
    settings = get_settings()
    now = utc_now()
    ttl = ttl_minutes or settings.PASSWORD_RESET_TOKEN_TTL_MINUTES
    return _sign(
        {
            "sub": subject,
            "type": PASSWORD_RESET,
            "jti": str(uuid.uuid4()),
            "iss": settings.JWT_ISSUER,
            "aud": settings.JWT_AUDIENCE,
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=ttl)).timestamp()),
        }
    )


def _base_options() -> dict[str, Any]:
    return {
        "require": ["exp", "iat", "sub", "type"],
        "verify_signature": True,
        "verify_exp": True,
        "verify_iat": True,
        "verify_nbf": True,
        "verify_aud": True,
    }


def decode_token(token: str) -> dict[str, Any]:
    """Return verified claims, or raise a ``jwt.PyJWTError`` subclass.

    Callers already map ``PyJWTError`` to 401, so every rejection here —
    unknown kid, revoked key, wrong issuer, foreign audience, tampered body —
    surfaces as an authentication failure rather than a 500.
    """
    settings = get_settings()
    # PyJWT 2.10 names these kwargs `audience` / `issuer`. Passing `aud=` / `iss=`
    # instead is silently dropped (RemovedInPyjwt3Warning) and the audience check
    # then fails with InvalidAudienceError for every token — verified.
    expected = {"audience": settings.JWT_AUDIENCE, "issuer": settings.JWT_ISSUER}

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:  # malformed / non-JWT input
        raise jwt.InvalidTokenError("Malformed token.") from exc

    algorithm = (header.get("alg") or "").upper()

    if algorithm == "RS256":
        key = resolve_verification_key(header.get("kid"))
        if key is None:
            raise jwt.InvalidKeyError(
                "No verification key for this token's kid (unknown, expired or revoked)."
            )
        return jwt.decode(
            token,
            key.public_pem,
            algorithms=["RS256"],
            options=_base_options(),
            leeway=settings.JWT_CLOCK_SKEW_SECONDS,
            **expected,
        )

    if algorithm == "HS256":
        if not settings.JWT_ALLOW_HS256_LEGACY:
            raise jwt.InvalidAlgorithmError(
                "HS256 tokens are no longer accepted (JWT_ALLOW_HS256_LEGACY=false)."
            )
        # The legacy branch trusts the shared secret, and for years that secret was
        # a value committed to this repository. Anywhere real traffic is served, an
        # open window plus that secret means anyone who can read the repo can mint
        # tokens — and because HS256 never consults the keyset, those tokens survive
        # an RS256 rotation. Local environments are exempt: nothing real runs there.
        if settings.APP_ENV not in LOCAL_ENVIRONMENTS and secret_is_dev_default(
            settings.SECRET_KEY
        ):
            raise jwt.InvalidKeyError(
                "JWT_ALLOW_HS256_LEGACY is open but SECRET_KEY is still the "
                "repository default; rotate SECRET_KEY or close the window."
            )
        # Tokens minted before this migration carry no iss/aud. Demanding them here
        # would log out every active session the moment RS256 went on, which is the
        # one thing the cutover must not do. Authenticity still rests on the shared
        # secret; only the *shape* checks are relaxed, and only during the window.
        return jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=["HS256"],  # single element: the RSA key is never an HMAC secret here
            options={**_base_options(), "verify_aud": False},
            leeway=settings.JWT_CLOCK_SKEW_SECONDS,
        )

    raise jwt.InvalidAlgorithmError(f"Unsupported token algorithm {header.get('alg')!r}.")
