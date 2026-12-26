"""Rotating locks: per-token signing keys + master-secret rotation.

Threat model (see docs/ATTESTATION_AND_SIGNING.md §2): decompiling the app
can at most expose ONE user's lock from that device's SecureStore — the
master secret and other users' locks never ship in the app. These tests pin
the mitigations: under v2+ masters the lock is bound to a single access
token (sid+jti), so it rotates randomly at every refresh and an extracted
copy dies with its token (≤30 min); the server derives candidates from the
presented token statelessly, so in-flight requests keep verifying; and
rotating/dropping a master kid self-heals via the bootstrap-exempt refresh.
"""

import hashlib
import hmac as hmac_mod
import importlib.util
import json
import time
import uuid
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.request_signing import (
    HEADER_NONCE,
    HEADER_SIGNATURE,
    HEADER_TIMESTAMP,
    candidate_signing_keys,
    compute_signature_v2,
    decode_unverified_claims,
    decrypt_signing_lock,
    derive_user_signing_key,
    encrypt_signing_lock,
    generate_signing_lock,
)
from app.modules.auth.models import UserSession
from tests.trade_support import PASSWORD, headers, register_verified

ME = "/api/v1/auth/me"
V2_MASTER = "v2-master-secret-value-0123456789ab"
V3_MASTER = "v3-master-secret-value-0123456789ab"


def _configure_v2(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_MASTER_SECRETS",
                        json.dumps({"v2": V2_MASTER}))
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_CURRENT_KID", "v2")
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)


def _signed(token: str, key: str, method: str = "GET", path: str = ME) -> dict:
    # Models the current client: v2 canonical (query covered) for every
    # lock. The server enforces a canonical floor — a v2+ lock used with
    # the v1 canonical is refused as a downgrade (see
    # test_adversarial_stage2_signing) — so signing v1 here, as this
    # helper once did, no longer represents any shipped build.
    ts, nonce = int(time.time()), uuid.uuid4().hex
    return {
        "Authorization": f"Bearer {token}",
        HEADER_TIMESTAMP: str(ts),
        HEADER_NONCE: nonce,
        HEADER_SIGNATURE: compute_signature_v2(key, method, path, "", ts, nonce, b""),
        "X-TF-Canonical": "v2",
    }


# ------------------------------------------------------------ derivation ----


def test_v2_lock_is_bound_to_one_token(monkeypatch) -> None:
    _configure_v2(monkeypatch)
    bound = derive_user_signing_key("user-1", "v2", session_id="sess-1", token_id="tok-1")
    expected = hmac_mod.new(
        V2_MASTER.encode(), b"tf-signing:v2:user-1:sess-1:tok-1", hashlib.sha256).hexdigest()
    assert bound == expected
    # A different access token (next refresh) -> a different lock.
    assert derive_user_signing_key("user-1", "v2", session_id="sess-1", token_id="tok-2") != bound
    # Another user/session -> unrelated lock.
    assert derive_user_signing_key("user-2", "v2", session_id="sess-1", token_id="tok-1") != bound
    # Per-user fallback (no claims) stays available and distinct.
    assert derive_user_signing_key("user-1", "v2") != bound


def test_v1_derivation_stays_frozen_per_user(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_MASTER_SECRETS", "")
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_CURRENT_KID", "")
    plain = derive_user_signing_key("user-1", "v1")
    # Even when claims are offered, v1 ignores them: keys already issued
    # to installed apps must keep verifying byte-for-byte.
    assert derive_user_signing_key("user-1", "v1", session_id="s", token_id="t") == plain


def test_candidates_prefer_token_bound_key(monkeypatch) -> None:
    _configure_v2(monkeypatch)
    claims = {"sub": "user-1", "sid": "sess-1", "jti": "tok-1"}
    candidates = candidate_signing_keys("user-1", claims)
    assert candidates[0] == ("v2", derive_user_signing_key(
        "user-1", "v2", session_id="sess-1", token_id="tok-1"))
    assert ("v2", derive_user_signing_key("user-1", "v2")) in candidates


# ------------------------------------------------------------------- HTTP ----


async def _login(client, phone: str) -> dict:
    resp = await client.post("/api/v1/auth/login", json={
        "phone_or_email": phone, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_lock_rotates_at_every_refresh(client, monkeypatch) -> None:
    owner = await register_verified(client, phone="08067001001", email="rotate@example.com")
    _configure_v2(monkeypatch)  # after registering: the OTP step is unsigned by design
    first = await _login(client, "08067001001")

    ok = await client.get(ME, headers=_signed(first["access_token"], first["signing_key"]))
    assert ok.status_code == 200, ok.text

    refreshed = await client.post("/api/v1/auth/refresh", json={
        "refresh_token": first["refresh_token"]})
    assert refreshed.status_code == 200, refreshed.text
    second = refreshed.json()
    # New access token -> brand-new RANDOM lock: different from the old
    # one and from anything derivable from the token's claims.
    assert second["access_token"] != first["access_token"]
    assert second["signing_key"] != first["signing_key"]
    assert second["signing_key_id"] == "v2"
    claims = decode_unverified_claims(second["access_token"])
    assert second["signing_key"] != derive_user_signing_key(
        second["user"]["id"], "v2", session_id=claims.get("sid"), token_id=claims.get("jti"))

    # The previous generation is session-scoped for exactly one refresh
    # (requests signed before the rotation — incl. attachment downloads —
    # still verify), so yesterday's lock works with the new token during
    # the grace window only. It is gone after the next refresh (below).
    grace_prev = await client.get(ME, headers=_signed(second["access_token"], first["signing_key"]))
    assert grace_prev.status_code == 200, grace_prev.text
    # ...the new lock works...
    ok2 = await client.get(ME, headers=_signed(second["access_token"], second["signing_key"]))
    assert ok2.status_code == 200, ok2.text
    # ...and the previous generation still verifies with its own token
    # (in-flight requests during the rotation round-trip).
    overlap = await client.get(ME, headers=_signed(first["access_token"], first["signing_key"]))
    assert overlap.status_code == 200, overlap.text

    # One more refresh rotates the previous generation out entirely:
    # the first lock is now dead everywhere, the second still has its
    # one-generation grace, the third is current.
    third_resp = await client.post("/api/v1/auth/refresh", json={
        "refresh_token": second["refresh_token"]})
    assert third_resp.status_code == 200, third_resp.text
    third = third_resp.json()
    assert third["signing_key"] not in (first["signing_key"], second["signing_key"])
    dead = await client.get(ME, headers=_signed(first["access_token"], first["signing_key"]))
    assert dead.status_code == 401
    grace = await client.get(ME, headers=_signed(second["access_token"], second["signing_key"]))
    assert grace.status_code == 200, grace.text
    _ = owner


async def test_master_rotation_kills_old_kid_and_self_heals(client, monkeypatch) -> None:
    await register_verified(client, phone="08067001002", email="master-rotate@example.com")
    _configure_v2(monkeypatch)
    first = await _login(client, "08067001002")
    assert first["signing_key_id"] == "v2"

    # Operator rotates the master: v2 leaves the map, v3 becomes current.
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_MASTER_SECRETS",
                        json.dumps({"v3": V3_MASTER}))
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_CURRENT_KID", "v3")

    killed = await client.get(ME, headers=_signed(first["access_token"], first["signing_key"]))
    assert killed.status_code == 401
    assert killed.json().get("code") == "request_signature_invalid"

    # Refresh is bootstrap-exempt (and RS256-authenticated): the device
    # trades its refresh token for a fresh lock under v3 — no re-login.
    refreshed = await client.post("/api/v1/auth/refresh", json={
        "refresh_token": first["refresh_token"]})
    assert refreshed.status_code == 200, refreshed.text
    second = refreshed.json()
    assert second["signing_key_id"] == "v3"
    assert second["signing_key"] != first["signing_key"]

    healed = await client.get(ME, headers=_signed(second["access_token"], second["signing_key"]))
    assert healed.status_code == 200, healed.text


async def test_legacy_v1_users_keep_verifying_during_rotation(client, monkeypatch) -> None:
    # Default test config: only the legacy v1 master (env/SECRET_KEY).
    owner = await register_verified(client, phone="08067001003", email="legacy@example.com")
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_MASTER_SECRETS",
                        json.dumps({"v2": V2_MASTER}))
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_CURRENT_KID", "v2")
    # The v1-issued lock (per-user, frozen derivation) still verifies
    # under the same access token while v1 remains in the map.
    resp = await client.get(
        ME, headers=_signed(owner["access_token"], owner["signing_key"]))
    assert resp.status_code == 200, resp.text


# -------------------------------------------------------- rotation script ----


def _load_rotation_script():
    path = Path(__file__).resolve().parents[1] / "scripts" / "rotate_signing_master.py"
    spec = importlib.util.spec_from_file_location("rotate_signing_master", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rotation_script_generates_fresh_random_master() -> None:
    script = _load_rotation_script()
    assert script.next_kid({}) == "v2"          # v1 is the implicit legacy
    assert script.next_kid({"v1": "a"}) == "v2"
    assert script.next_kid({"v2": "a", "v9": "b"}) == "v10"

    mapping, new_kid = script.rotate(json.dumps({"v1": "old-a", "v2": "old-b"}))
    assert new_kid == "v3"
    assert mapping["v1"] == "old-a" and mapping["v2"] == "old-b"
    fresh = mapping["v3"]
    assert len(fresh) == 64 and all(c in "0123456789abcdef" for c in fresh)
    # Every run is independently random.
    again, _ = script.rotate(json.dumps({"v1": "old-a", "v2": "old-b"}))
    assert again["v3"] != fresh

    retired, kid = script.rotate(json.dumps({"v1": "old-a", "v2": "old-b"}), drop=["v1", "v2"])
    assert kid == "v3"  # never reuse a number, even when dropping the top kid
    assert "v1" not in retired and "v2" not in retired
    assert set(retired) == {"v3"}


# ------------------------------------------------------- random locks ----


def test_random_lock_encryption_roundtrip_and_hiding(monkeypatch) -> None:
    _configure_v2(monkeypatch)
    lock_a, lock_b = generate_signing_lock(), generate_signing_lock()
    assert len(lock_a) == 64 and lock_a != lock_b  # true random, not derived
    blob = encrypt_signing_lock(lock_a, "v2")
    assert lock_a not in blob  # the database alone cannot sign anything
    assert decrypt_signing_lock(blob) == ("v2", lock_a)
    # Tampered ciphertext fails closed.
    assert decrypt_signing_lock(blob[:-2] + "AA") is None
    assert decrypt_signing_lock("v2:not-base64!!!:junk") is None
    assert decrypt_signing_lock("") is None
    # Retired kid: undecryptable -> None (clients refresh into the new kid).
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_MASTER_SECRETS",
                        json.dumps({"v3": V3_MASTER}))
    assert decrypt_signing_lock(blob) is None
    with pytest.raises(ValueError):
        encrypt_signing_lock(lock_a, "v9")


async def test_stored_lock_generations_in_db(client, session_factory, monkeypatch) -> None:
    await register_verified(client, phone="08067001004", email="stored-lock@example.com")
    _configure_v2(monkeypatch)
    first = await _login(client, "08067001004")
    async with session_factory() as db:
        session = await db.get(UserSession, first["session_id"])
        assert session.signing_kid == "v2"
        assert decrypt_signing_lock(session.signing_key_enc) == ("v2", first["signing_key"])
        assert session.signing_key_prev_enc is None

    refreshed = await client.post("/api/v1/auth/refresh", json={
        "refresh_token": first["refresh_token"]})
    second = refreshed.json()
    async with session_factory() as db:
        session = await db.get(UserSession, first["session_id"])
        assert decrypt_signing_lock(session.signing_key_enc) == ("v2", second["signing_key"])
        # Previous generation retained exactly one refresh (overlap grace).
        assert decrypt_signing_lock(session.signing_key_prev_enc) == ("v2", first["signing_key"])
