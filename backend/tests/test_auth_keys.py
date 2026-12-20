"""RS256 key management, the HS256 migration window, and verification hardening.

These tests exist because the interesting failure modes of moving from a shared
HMAC secret to asymmetric signing are all silent:

* the JWKS endpoint leaking private material,
* algorithm confusion (attacker uses the *published* RSA public key as the HMAC
  secret and mints an accepted token),
* a rotation logging out every active session,
* production minting a throwaway keyset at boot that vanishes on restart.
"""

from datetime import timedelta
import json
from pathlib import Path

import jwt
import pytest

from app.core.config import get_settings
from app.core.keys import KeySetError, get_keyset, reset_keyset_cache
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    create_refresh_token,
    decode_token,
)
from app.core.time import utc_now


@pytest.fixture(autouse=True)
def isolated_keyset(tmp_path, monkeypatch) -> Path:
    """Give every test its own keyset directory."""
    directory = tmp_path / "jwt"
    monkeypatch.setenv("JWT_KEYSET_DIR", str(directory))
    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "true")
    get_settings.cache_clear()
    reset_keyset_cache()
    yield directory
    reset_keyset_cache()
    get_settings.cache_clear()


def _header(token: str) -> dict:
    return jwt.get_unverified_header(token)


def test_access_tokens_are_rs256_and_carry_a_kid() -> None:
    token = create_access_token(subject="user-1", session_id="sess-1")
    header = _header(token)
    assert header["alg"] == "RS256"
    assert header["kid"] == get_keyset().active.kid
    claims = decode_token(token)
    assert claims["sub"] == "user-1"
    assert claims["sid"] == "sess-1"
    assert claims["type"] == "access"
    assert claims["iss"] == get_settings().JWT_ISSUER
    assert claims["aud"] == get_settings().JWT_AUDIENCE


def test_keyset_persists_to_disk_and_is_reused() -> None:
    first = get_keyset().active.kid
    reset_keyset_cache()
    assert get_keyset().active.kid == first, "keyset was regenerated instead of loaded"


def test_development_auto_generates_a_keyset(isolated_keyset: Path) -> None:
    get_keyset().active  # first use is what triggers generation
    assert (isolated_keyset / "keyset.json").exists()
    assert list(isolated_keyset.glob("private_*.pem"))
    assert list(isolated_keyset.glob("public_*.pem"))


def test_private_key_files_are_owner_readable_only(isolated_keyset: Path) -> None:
    for path in isolated_keyset.glob("private_*.pem"):
        mode = path.stat().st_mode & 0o777
        assert mode == 0o600, f"{path.name} is mode {oct(mode)}, expected 0o600"


# ---------------------------------------------------------------- JWKS -----

async def test_jwks_endpoint_publishes_the_active_kid_without_private_material(
    client, isolated_keyset
) -> None:
    token = create_access_token(subject="user-2", session_id="sess-2")
    res = await client.get("/.well-known/jwks.json")
    assert res.status_code == 200
    doc = res.json()
    kids = {key["kid"] for key in doc["keys"]}
    assert _header(token)["kid"] in kids
    for key in doc["keys"]:
        assert key["kty"] == "RSA" and key["alg"] == "RS256"
        assert {"n", "e", "kid"} <= set(key)
        # The parameters that would constitute a private key.
        assert not ({"d", "p", "q", "dp", "dq", "qi", "priv_exponent"} & set(key))
    assert "private" not in json.dumps(doc).lower().replace("p5c_hint", "")


# --------------------------------------------------- algorithm confusion ---

def test_public_key_used_as_hmac_secret_is_rejected() -> None:
    """The classic RS256->HS256 confusion attack must not authenticate.

    The attacker reads /.well-known/jwks.json (or the public PEM), takes the key,
    and signs an HS256 token with it as the HMAC secret. Verification is split
    into one call per algorithm, so this token is checked against SECRET_KEY
    only — and fails.
    """
    import base64
    import hmac
    import hashlib

    # PyJWT refuses to *create* such a token, so the HMAC is assembled by hand —
    # an attacker is not going to use the library's guard rails.
    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    header = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": get_keyset().active.kid}).encode())
    body = b64(
        json.dumps(
            {
                "sub": "attacker",
                "sid": "x",
                "type": "access",
                "iat": int(utc_now().timestamp()),
                "exp": int((utc_now() + timedelta(hours=1)).timestamp()),
                "iss": get_settings().JWT_ISSUER,
                "aud": get_settings().JWT_AUDIENCE,
            }
        ).encode()
    )
    signing_input = f"{header}.{body}".encode()
    signature = b64(
        hmac.new(get_keyset().active.public_pem.encode(), signing_input, hashlib.sha256).digest()
    )
    evil = f"{signing_input.decode()}.{signature}"

    assert _header(evil)["alg"] == "HS256"  # the attack really is the HMAC path
    with pytest.raises(jwt.PyJWTError):
        decode_token(evil)


def test_unknown_or_untrusted_kid_is_rejected() -> None:
    # Sign with a key that is not part of the keyset at all.
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    stray = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = stray.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    token = jwt.encode(
        {"sub": "u", "sid": "s", "type": "access", "iat": int(utc_now().timestamp()),
         "exp": int((utc_now() + timedelta(minutes=5)).timestamp()),
         "iss": get_settings().JWT_ISSUER, "aud": get_settings().JWT_AUDIENCE},
        private_pem,
        algorithm="RS256",
        headers={"kid": "not-a-real-kid"},
    )
    with pytest.raises(jwt.InvalidKeyError):
        decode_token(token)


def test_alg_none_token_is_rejected() -> None:
    import base64

    def b64(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    none_token = f'{b64({"alg": "none", "typ": "JWT"})}.{b64({"sub":"u","type":"access"})}.'
    with pytest.raises(jwt.PyJWTError):
        decode_token(none_token)


# ------------------------------------------------- HS256 migration window ---

def _legacy_hs256_token(**claims) -> str:
    payload = {
        "sub": "legacy-user",
        "sid": "legacy-session",
        "type": "access",
        "iat": int(utc_now().timestamp()),
        "exp": int((utc_now() + timedelta(minutes=10)).timestamp()),
    }
    payload.update(claims)
    return jwt.encode(payload, get_settings().SECRET_KEY, algorithm="HS256")


def test_pre_migration_hs256_tokens_still_work(monkeypatch) -> None:
    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "true")
    get_settings.cache_clear()
    reset_keyset_cache()
    token = _legacy_hs256_token()
    assert decode_token(token)["sub"] == "legacy-user"


def test_sessions_survive_a_rotation_then_the_window_closes(monkeypatch) -> None:
    """Rotation must not log anyone out; closing the window must stop HS256."""
    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "true")
    get_settings.cache_clear()
    old_token = _legacy_hs256_token()
    get_keyset().rotate()  # new active key, old keys still trusted
    assert decode_token(old_token)["sub"] == "legacy-user"
    fresh = create_access_token(subject="post-rotation", session_id="s")
    assert decode_token(fresh)["sub"] == "post-rotation"

    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "false")
    get_settings.cache_clear()
    with pytest.raises(jwt.InvalidAlgorithmError):
        decode_token(old_token)
    assert decode_token(fresh)["sub"] == "post-rotation"


def test_revoking_a_key_kills_tokens_signed_with_it() -> None:
    token = create_access_token(subject="victim-of-key-leak", session_id="s")
    kid = _header(token)["kid"]
    assert get_keyset().revoke(kid) is True
    with pytest.raises(jwt.InvalidKeyError):
        decode_token(token)


def test_rotate_creates_new_active_key_and_keeps_old_verifiable() -> None:
    old_kid = get_keyset().active.kid
    token = create_access_token(subject="u", session_id="s")
    new_kid = get_keyset().rotate().kid
    assert new_kid != old_kid
    assert _header(create_access_token(subject="u2", session_id="s"))["kid"] == new_kid
    assert decode_token(token)["sub"] == "u"  # rotated-out key still trusted
    assert {k["kid"] for k in get_keyset().jwks()["keys"]} == {old_kid, new_kid}


# ------------------------------------------------------------ expiry ------

def test_expired_token_is_rejected(monkeypatch) -> None:
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "-1")
    get_settings.cache_clear()
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(create_access_token(subject="u", session_id="s"))


def test_a_token_minted_by_a_clock_running_ahead_still_verifies(monkeypatch) -> None:
    """Clock skew must not turn a fresh token into a 401.

    `create_access_token` stamps `nbf` from the minting process and
    `decode_token` compares it against the verifying process. With no leeway,
    any skew -- two replicas, or one container whose clock steps during an NTP
    correction -- makes a token that is seconds old read as not-yet-valid, and
    `get_current_user` reports that as "Invalid or expired access token." That
    is the intermittent 401 this repo can produce under load, and it is the one
    failure mode no request-level test would ever catch, because in a single
    process the two clocks are the same clock.
    """
    from app.core import security

    real_now = security.utc_now
    monkeypatch.setattr(security, "utc_now", lambda: real_now() + timedelta(seconds=3))
    try:
        token = create_access_token(subject="u", session_id="s")
    finally:
        monkeypatch.setattr(security, "utc_now", real_now)

    assert decode_token(token)["sub"] == "u"


def test_the_skew_margin_is_bounded(monkeypatch) -> None:
    """Seconds of slack, not a licence to pre-mint tokens.

    The offset here is absolute on purpose. Scaling it from the setting under
    test makes the assertion self-referential -- it then passes whether the
    margin is five seconds or five hours, which is exactly the regression worth
    catching: a wide `leeway` widens every other claim it touches too, and it
    would let someone hand out tokens dated for later.
    """
    from app.core import security

    assert get_settings().JWT_CLOCK_SKEW_SECONDS <= 60, (
        "JWT_CLOCK_SKEW_SECONDS absorbs clock drift; past a minute it is a "
        "validity extension and belongs on ACCESS_TOKEN_EXPIRE_MINUTES."
    )

    real_now = security.utc_now
    monkeypatch.setattr(security, "utc_now", lambda: real_now() + timedelta(minutes=5))
    try:
        token = create_access_token(subject="u", session_id="s")
    finally:
        monkeypatch.setattr(security, "utc_now", real_now)

    with pytest.raises(jwt.ImmatureSignatureError):
        decode_token(token)




def test_refresh_token_carries_a_distinct_type_claim() -> None:
    assert decode_token(create_refresh_token(subject="u", session_id="s", jti="jti-1"))["type"] == "refresh"


async def test_refresh_token_rejected_by_api(client) -> None:
    from httpx import AsyncClient  # noqa: F401  (typing only)

    token = create_refresh_token(subject="u", session_id="s", jti="jti-2")
    res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401


async def test_password_reset_token_cannot_be_used_for_api_access(client) -> None:
    token = create_password_reset_token(subject="someone")
    res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401


# ------------------------------------------------- production behaviour ----

def test_production_does_not_mint_a_keyset(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "x" * 48)
    monkeypatch.setenv("JWT_KEYSET_DIR", str(tmp_path / "empty-keyset"))
    get_settings.cache_clear()
    reset_keyset_cache()
    try:
        with pytest.raises(KeySetError) as exc_info:
            get_keyset().load()
        assert "rotate" in str(exc_info.value)
    finally:
        reset_keyset_cache()
        get_settings.cache_clear()


def test_tampered_rs256_payload_is_rejected() -> None:
    token = create_access_token(subject="honest", session_id="s")
    header, payload, signature = token.split(".")
    import base64

    def b64d(part: str) -> bytes:
        return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))

    claims = json.loads(b64d(payload))
    claims["sub"] = "someone-else"
    forged = ".".join([header, base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("="), signature])
    with pytest.raises(jwt.PyJWTError):
        decode_token(forged)


# ------------------------------------- F2: the HS256 window must stay closed --
# Found by attacking the running server. JWT_ALLOW_HS256_LEGACY defaulted to true and
# the HS256 branch verifies against SECRET_KEY, whose value is committed to this
# repository. Re-signing claims with it returned 200. `sub` is not freely attacker-
# chosen (an invented or foreign sid is refused: "Session has been revoked or does not
# exist."), so this is not blanket impersonation - but it does mean anyone who can read
# the repo can mint tokens for any session row they ever obtain, and HS256 bypasses the
# keyset entirely, so those tokens survive a rotation.

def test_legacy_window_is_closed_by_default(monkeypatch) -> None:
    monkeypatch.delenv("JWT_ALLOW_HS256_LEGACY", raising=False)
    get_settings.cache_clear()
    reset_keyset_cache()
    try:
        assert get_settings().JWT_ALLOW_HS256_LEGACY is False
        with pytest.raises(jwt.InvalidAlgorithmError):
            decode_token(_legacy_hs256_token())
    finally:
        monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "true")
        get_settings.cache_clear()


def test_repo_default_secret_cannot_authorize_legacy_tokens_outside_local(monkeypatch) -> None:
    """The window may be open, but not against the secret published in this repo."""
    from app.core.config import DEV_SECRET_KEY_DEFAULT

    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "true")
    monkeypatch.setenv("SECRET_KEY", DEV_SECRET_KEY_DEFAULT)
    monkeypatch.setenv("APP_ENV", "staging")
    get_settings.cache_clear()
    try:
        token = _legacy_hs256_token()
        with pytest.raises(jwt.InvalidKeyError) as exc_info:
            decode_token(token)
        assert "repository default" in str(exc_info.value)
    finally:
        get_settings.cache_clear()


def test_local_environments_may_still_use_the_dev_secret(monkeypatch) -> None:
    """Scoped deliberately: a laptop with nothing real on it must keep working."""
    from app.core.config import DEV_SECRET_KEY_DEFAULT

    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "true")
    monkeypatch.setenv("SECRET_KEY", DEV_SECRET_KEY_DEFAULT)
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    try:
        assert decode_token(_legacy_hs256_token())["sub"] == "legacy-user"
    finally:
        get_settings.cache_clear()


def test_window_still_works_with_a_rotated_secret(monkeypatch) -> None:
    """The escape hatch survives: a real cutover is still possible on purpose."""
    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "true")
    monkeypatch.setenv("SECRET_KEY", "r" * 48)
    monkeypatch.setenv("APP_ENV", "staging")
    get_settings.cache_clear()
    try:
        assert decode_token(_legacy_hs256_token())["sub"] == "legacy-user"
    finally:
        get_settings.cache_clear()


def test_production_refuses_to_boot_with_the_window_open(monkeypatch) -> None:
    from app.main import create_app

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "y" * 48)
    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "true")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError) as exc_info:
            create_app()
        assert "JWT_ALLOW_HS256_LEGACY" in str(exc_info.value)
    finally:
        monkeypatch.setenv("APP_ENV", "development")
        get_settings.cache_clear()


def test_env_examples_ship_the_window_closed() -> None:
    """Docs drift is how this stayed open: every example file must say false."""
    from pathlib import Path

    backend = Path(__file__).resolve().parents[1]
    for name in (".env.example", ".env.staging.example", ".env.prod.example"):
        text = (backend / name).read_text()
        assert "JWT_ALLOW_HS256_LEGACY=false" in text, f"{name} still advertises the window"
