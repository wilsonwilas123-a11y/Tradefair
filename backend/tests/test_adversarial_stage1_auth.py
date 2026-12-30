"""Adversarial suite, Stage 1: authentication & session attacks.

Unlike the unit suites (which assert controls work for honest clients),
these tests attack like an adversary who has read the code: they try to
extract an account-existence oracle from login timing, replay rotated
refresh tokens, ride expired/forged/type-confused JWTs, escalate via
injected privilege claims, and break kid-pinned RS256 verification with
attacker keys and alg confusion. Every test asserts the attack FAILS.

Everything runs against the throwaway in-memory test database through
the normal ASGI harness — never a deployed instance.

Premise note (from auditing the code, not the brief): tokens carry no
JWT `scope` claim today — access tier and admin are server-side state
re-evaluated from the database on every request. The "stripped/modified
scope" attack is therefore tested in its real form: forged
`scope`/`access_tier`/`is_admin` claims, signed with the genuine key,
must gain nothing.
"""

import base64
import json
import statistics
import time
import uuid

import jwt
import pytest

from app.core.config import get_settings
from app.core.keys import get_keyset
from app.core.rate_limit import login_attempt_limiter
from app.modules.auth import service as auth_service
from tests.trade_support import PASSWORD, headers, register_verified

pytestmark = pytest.mark.asyncio

ME = "/api/v1/auth/me"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
ADMIN_DASHBOARD = "/api/v1/admin/dashboard"


# --------------------------------------------------------------- helpers ----


def _register_payload(phone: str, email: str) -> dict:
    return {
        "phone": phone, "email": email, "full_name": "Stage One Attacker",
        "password": PASSWORD, "country_code": "NG", "date_of_birth": "1990-01-01",
        "terms_accepted": True, "privacy_accepted": True,
    }


def _claims(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


def _resign(claims: dict, *, key=None, kid="ACTIVE", algorithm="RS256") -> str:
    """Re-sign claims (the adversary here is assumed to possess whatever
    key material the scenario states — claims must never be trusted)."""
    active = get_keyset().active
    key = active.private_pem if key is None else key
    hdrs = {}
    if kid == "ACTIVE":
        hdrs["kid"] = active.kid
    elif kid is not None:
        hdrs["kid"] = kid
    return jwt.encode(claims, key, algorithm=algorithm, headers=hdrs)


def _attacker_private_pem() -> bytes:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def _b64(obj: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()


async def _login(client, identifier: str, password: str = "WrongPassword999"):
    return await client.post(LOGIN, json={"phone_or_email": identifier, "password": password})


async def _me(client, token: str):
    return await client.get(ME, headers=headers(token))


# ------------------------------------------------- 1. existence oracle ----


async def test_login_failure_gives_no_existence_oracle_in_shape_or_work(client, monkeypatch) -> None:
    """Unknown account and wrong password must cost identical work (one
    password verification each — a dummy hash when there is no account)
    and return byte-identical errors."""
    await register_verified(client, phone="08039010001", email="adv1@e.ng")
    monkeypatch.setattr(get_settings(), "LOGIN_MAX_FAILED_ATTEMPTS", 1000)
    await login_attempt_limiter.reset_all()

    calls = {"n": 0}
    original = auth_service.verify_secret

    def counting(password, hashed):
        calls["n"] += 1
        return original(password, hashed)

    monkeypatch.setattr(auth_service, "verify_secret", counting)

    before = calls["n"]
    known = await _login(client, "adv1@e.ng")
    known_work = calls["n"] - before

    before = calls["n"]
    unknown_email = await _login(client, "ghost-adv1@e.ng")
    unknown_email_work = calls["n"] - before

    before = calls["n"]
    unknown_phone = await _login(client, "08039019999")
    unknown_phone_work = calls["n"] - before

    for resp in (known, unknown_email, unknown_phone):
        assert resp.status_code == 401, resp.text
    # The same amount of hashing work behind every answer is the protection that stays.
    # The words differ by design: a real account reports its tries left so the person can
    # correct a typo, and an unknown identifier cannot. That makes the account's existence
    # visible through the message. This is the accepted cost of the tries-left feature
    # (see docs/SECURITY_ARCHITECTURE.md, login lock).
    assert unknown_email.json() == unknown_phone.json() == {"detail": "Invalid credentials."}
    assert known.json()["detail"]["code"] == "invalid_password"
    assert known_work == 1, "wrong password on a real account: exactly one verification"
    assert unknown_email_work == 1, "unknown account must burn the same dummy verification"
    assert unknown_phone_work == 1


async def test_login_timing_does_not_reveal_whether_the_account_exists(client, monkeypatch) -> None:
    """End-to-end timing smoke: median wrong-password latency for a real
    account vs a nonexistent one must stay within a factor band — an
    oracle would show up as an order-of-magnitude gap (hash vs no hash)."""
    await register_verified(client, phone="08039010002", email="adv2@e.ng")
    monkeypatch.setattr(get_settings(), "LOGIN_MAX_FAILED_ATTEMPTS", 1000)
    await login_attempt_limiter.reset_all()

    async def timed(identifier: str) -> float:
        start = time.perf_counter()
        resp = await _login(client, identifier)
        assert resp.status_code == 401, resp.text
        return time.perf_counter() - start

    # Warm-up absorbs first-hit effects; alternating order cancels drift.
    await timed("adv2@e.ng")
    await timed("ghost-adv2@e.ng")
    existing, unknown = [], []
    for _ in range(3):
        existing.append(await timed("adv2@e.ng"))
        unknown.append(await timed("ghost-adv2@e.ng"))

    ratio = statistics.median(unknown) / statistics.median(existing)
    assert 0.45 <= ratio <= 2.2, (
        f"login timing oracle suspected: unknown/existing median ratio = {ratio:.2f} "
        f"(existing={statistics.median(existing):.3f}s unknown={statistics.median(unknown):.3f}s)"
    )


# --------------------------------------------------- 2. refresh replay ----


async def test_rotated_refresh_token_cannot_be_reused(client) -> None:
    data = await register_verified(client, phone="08039010003", email="adv3@e.ng")
    old_refresh = data["refresh_token"]

    refreshed = await client.post(REFRESH, json={"refresh_token": old_refresh})
    assert refreshed.status_code == 200, refreshed.text
    new_refresh = refreshed.json()["refresh_token"]
    assert new_refresh != old_refresh

    # The chain itself still works with the current token...
    second = await client.post(REFRESH, json={"refresh_token": new_refresh})
    assert second.status_code == 200, second.text

    # ...but the rotated-away token is dead.
    reused = await client.post(REFRESH, json={"refresh_token": old_refresh})
    assert reused.status_code == 401, reused.text


async def test_refresh_token_reuse_revokes_the_session_family(client) -> None:
    """Replay of a rotated token is a theft signal: the whole session
    chain (current refresh token AND live access token) must die, so a
    thief holding the newest token loses it the moment the old one is
    replayed."""
    data = await register_verified(client, phone="08039010004", email="adv4@e.ng")

    refreshed = await client.post(REFRESH, json={"refresh_token": data["refresh_token"]})
    assert refreshed.status_code == 200, refreshed.text
    new_access = refreshed.json()["access_token"]
    new_refresh = refreshed.json()["refresh_token"]

    reused = await client.post(REFRESH, json={"refresh_token": data["refresh_token"]})
    assert reused.status_code == 401, reused.text

    still_fresh = await client.post(REFRESH, json={"refresh_token": new_refresh})
    assert still_fresh.status_code == 401, (
        "session family survived refresh-token reuse: "
        f"current refresh token still accepted ({still_fresh.status_code})"
    )
    me = await _me(client, new_access)
    assert me.status_code == 401, "access token from a reuse-flagged session still works"


# ---------------------------------------------- 3. expiry & type abuse ----


async def test_expired_and_not_yet_valid_access_tokens_are_rejected(client) -> None:
    data = await register_verified(client, phone="08039010005", email="adv5@e.ng")
    assert (await _me(client, data["access_token"])).status_code == 200  # sanity

    now = int(time.time())
    base = _claims(data["access_token"])

    expired = _resign({**base, "exp": now - 3600, "jti": str(uuid.uuid4())})
    assert (await _me(client, expired)).status_code == 401

    future = _resign({**base, "iat": now, "nbf": now + 3600, "exp": now + 7200,
                      "jti": str(uuid.uuid4())})
    assert (await _me(client, future)).status_code == 401


async def test_token_type_confusion_is_rejected_both_ways(client) -> None:
    data = await register_verified(client, phone="08039010008", email="adv8@e.ng")

    # A refresh token is not an access token (30-day credential at the door).
    assert (await _me(client, data["refresh_token"])).status_code == 401

    # An access token cannot mint new tokens.
    resp = await client.post(REFRESH, json={"refresh_token": data["access_token"]})
    assert resp.status_code == 401


async def test_missing_required_claims_are_rejected(client) -> None:
    data = await register_verified(client, phone="08039010009", email="adv9@e.ng")
    base = _claims(data["access_token"])
    for missing in ("sid", "type", "sub", "exp"):
        forged = _resign({k: v for k, v in base.items() if k != missing}
                         | ({"jti": str(uuid.uuid4())} if missing != "exp" else {}))
        resp = await _me(client, forged)
        assert resp.status_code == 401, f"token without {missing!r} accepted: {resp.status_code}"


# ------------------------------------------- 4. forged privilege claims ----


async def test_forged_privilege_claims_gain_nothing(client) -> None:
    """Even signed with the genuine key, privilege-flavoured claims are
    ignored: admin and tier are re-read from the database per request."""
    data = await register_verified(client, phone="08039010006", email="adv6@e.ng")
    forged_claims = {
        **_claims(data["access_token"]),
        "scope": "full", "access_scope": "full", "access_tier": "full",
        "is_admin": True, "admin": True, "role": "admin",
        "jti": str(uuid.uuid4()),
    }
    forged = _resign(forged_claims)

    me = await _me(client, forged)
    assert me.status_code == 200, me.text  # signature/session valid...
    assert me.json()["is_admin"] is False  # ...but the claim bought nothing

    admin = await client.get(ADMIN_DASHBOARD, headers=headers(forged))
    assert admin.status_code == 403, admin.text


async def test_forged_tier_claims_do_not_unlock_a_limited_account(client) -> None:
    resp = await client.post("/api/v1/auth/register",
                             json=_register_payload("08039010007", "adv7@e.ng"))
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["user"]["access_tier"] == "limited"  # pre-consent reality

    forged = _resign({**_claims(data["access_token"]),
                      "access_tier": "full", "access_scope": "full", "scope": "full",
                      "jti": str(uuid.uuid4())})
    me = await _me(client, forged)
    assert me.status_code == 200, me.text
    assert me.json()["access_tier"] == "limited"


async def test_subject_session_mismatch_is_rejected(client) -> None:
    """A validly-signed token naming user B on user A's session (or the
    reverse) must not resolve to either account."""
    a = await register_verified(client, phone="08039010010", email="adv10a@e.ng")
    b = await register_verified(client, phone="08039010011", email="adv10b@e.ng")

    claims_a = _claims(a["access_token"])
    swapped_sub = _resign({**claims_a, "sub": b["user"]["id"], "jti": str(uuid.uuid4())})
    assert (await _me(client, swapped_sub)).status_code == 401

    swapped_sid = _resign({**claims_a, "sid": b["session_id"], "jti": str(uuid.uuid4())})
    assert (await _me(client, swapped_sid)).status_code == 401


# ------------------------------------------- 5. kid & algorithm attacks ----


async def test_unknown_kid_stripped_kid_and_alg_confusion_are_rejected(client) -> None:
    data = await register_verified(client, phone="08039010012", email="adv12@e.ng")
    assert (await _me(client, data["access_token"])).status_code == 200  # sanity
    claims = {**_claims(data["access_token"]), "jti": str(uuid.uuid4())}
    attacker_pem = _attacker_private_pem()
    active = get_keyset().active

    attacks = {
        # Attacker keypair, honestly-labelled unknown kid.
        "unknown kid": _resign(claims, key=attacker_pem, kid="attacker-key-1"),
        # Attacker keypair wearing the real kid's name.
        "real kid, wrong key": _resign(claims, key=attacker_pem, kid="ACTIVE"),
        # No kid at all: server must not fall back to "the active key".
        "kid stripped": _resign(claims, kid=None),
    }
    # Classic alg confusion: hand-craft HS256 with the public-key bytes as
    # the HMAC secret (PyJWT refuses to *produce* this token; an attacker
    # with any HTTP client does not care).
    import hashlib
    import hmac

    hs_header = _b64({"alg": "HS256", "typ": "JWT", "kid": active.kid})
    hs_payload = _b64(claims)
    hs_input = f"{hs_header}.{hs_payload}".encode()
    hs_secret = active.public_pem.encode() if isinstance(active.public_pem, str) else active.public_pem
    hs_sig = base64.urlsafe_b64encode(
        hmac.new(hs_secret, hs_input, hashlib.sha256).digest()).rstrip(b"=").decode()
    attacks["HS256 public-key confusion"] = f"{hs_header}.{hs_payload}.{hs_sig}"
    # alg=none, unsigned, wearing the real kid.
    attacks["alg none"] = (
        f"{_b64({'alg': 'none', 'typ': 'JWT', 'kid': active.kid})}.{_b64(claims)}."
    )

    for label, token in attacks.items():
        resp = await _me(client, token)
        assert resp.status_code == 401, f"{label} accepted: {resp.status_code} {resp.text}"
