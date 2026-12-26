"""Adversarial suite, Stage 2: request-signing (HMAC lock) attacks.

The adversary here is assumed to possess whatever the scenario states
(a captured signed request, an extracted lock, a victim's user id) and
tries to make the server accept a request the lock was never meant to
authorize: nonce replay, out-of-window timestamps, body/query tampering,
canonical-version downgrade (v1 label on a v2 lock — query integrity
silently dropped), and a stolen lock presented against a different
session.

Setup follows the suite-wide pattern: accounts are registered with
signing in verify-if-present mode, then REQUEST_SIGNING_REQUIRED is
flipped on for the attack itself. v2-issued accounts (random lock under
a v2 master) are minted by pointing CURRENT_KID at v2 before registering,
exactly as test_attestation_signing_v2 does.
"""

import json
import time
import uuid

import pytest

from app.core.config import get_settings
from app.core.request_signing import compute_signature, compute_signature_v2
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio

ME = "/api/v1/auth/me"
CONSENT = "/api/v1/auth/me/tracking-consent"


def _signed_v1(token: str, key: str, method: str, path: str, body: bytes = b"", **overrides) -> dict:
    timestamp = overrides.get("timestamp", int(time.time()))
    nonce = overrides.get("nonce", uuid.uuid4().hex)
    signature = overrides.get(
        "signature", compute_signature(key, method, path, timestamp, nonce, body))
    hdrs = {
        "Authorization": f"Bearer {token}",
        "X-TF-Timestamp": str(timestamp),
        "X-TF-Nonce": nonce,
        "X-TF-Signature": signature,
    }
    if "canonical" in overrides:
        hdrs["X-TF-Canonical"] = overrides["canonical"]
    return hdrs


def _signed_v2(token: str, key: str, method: str, path: str, raw_query: str = "",
               body: bytes = b"", **overrides) -> dict:
    timestamp = overrides.get("timestamp", int(time.time()))
    nonce = overrides.get("nonce", uuid.uuid4().hex)
    signature = overrides.get(
        "signature", compute_signature_v2(key, method, path, raw_query, timestamp, nonce, body))
    return {
        "Authorization": f"Bearer {token}",
        "X-TF-Timestamp": str(timestamp),
        "X-TF-Nonce": nonce,
        "X-TF-Signature": signature,
        "X-TF-Canonical": "v2",
    }


async def _v2_user(client, monkeypatch, phone: str, email: str) -> dict:
    """A user whose session was issued a random lock under kid v2."""
    monkeypatch.setattr(
        get_settings(), "REQUEST_SIGNING_MASTER_SECRETS",
        json.dumps({"v2": "adv-stage2-master-secret-0123456789"}))
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_CURRENT_KID", "v2")
    owner = await register_verified(client, phone=phone, email=email)
    assert owner.get("signing_key_id") == "v2", owner
    return owner


def _require_signing(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)


# ------------------------------------------------------------- replay ----


async def test_nonce_replay_rejected_v1_session(client, monkeypatch) -> None:
    owner = await register_verified(client, phone="08039020001", email="s2r1@e.ng")
    _require_signing(monkeypatch)
    signed = _signed_v1(owner["access_token"], owner["signing_key"], "GET", ME)

    first = await client.get(ME, headers=signed)
    assert first.status_code == 200, first.text

    replayed = await client.get(ME, headers=signed)
    assert replayed.status_code == 401, "replayed nonce accepted"


async def test_nonce_replay_rejected_v2_session_even_when_resigned(client, monkeypatch) -> None:
    owner = await _v2_user(client, monkeypatch, "08039020002", "s2r2@e.ng")
    _require_signing(monkeypatch)
    tok, key = owner["access_token"], owner["signing_key"]
    nonce = uuid.uuid4().hex

    first = await client.get(f"{ME}?a=1", headers=_signed_v2(tok, key, "GET", ME, "a=1", nonce=nonce))
    assert first.status_code == 200, first.text

    replayed = await client.get(f"{ME}?a=1", headers=_signed_v2(tok, key, "GET", ME, "a=1", nonce=nonce))
    assert replayed.status_code == 401, "byte-identical replay accepted"

    # A fresh, valid signature reusing the burned nonce is still a replay.
    resigned = await client.get(f"{ME}?a=1", headers=_signed_v2(tok, key, "GET", ME, "a=1", nonce=nonce))
    assert resigned.status_code == 401, "nonce reuse with fresh signature accepted"


# ----------------------------------------------------------- timestamp ----


async def test_timestamps_outside_the_window_are_rejected(client, monkeypatch) -> None:
    owner = await register_verified(client, phone="08039020003", email="s2t3@e.ng")
    _require_signing(monkeypatch)
    tok, key = owner["access_token"], owner["signing_key"]
    skew = get_settings().REQUEST_SIGNING_MAX_SKEW_SECONDS
    now = int(time.time())

    stale = await client.get(ME, headers=_signed_v1(tok, key, "GET", ME, timestamp=now - skew - 60))
    assert stale.status_code == 401, "timestamp older than the window accepted"

    future = await client.get(ME, headers=_signed_v1(tok, key, "GET", ME, timestamp=now + skew + 60))
    assert future.status_code == 401, "timestamp beyond the window (future) accepted"

    # Edge-inside still works, proving the rejections above are the window.
    inside = await client.get(ME, headers=_signed_v1(tok, key, "GET", ME, timestamp=now - skew + 60))
    assert inside.status_code == 200, inside.text

    malformed = _signed_v1(tok, key, "GET", ME)
    malformed["X-TF-Timestamp"] = "not-a-number"
    resp = await client.get(ME, headers=malformed)
    assert resp.status_code == 401, "malformed timestamp accepted"


# -------------------------------------------------------------- tamper ----


async def test_body_tamper_breaks_the_signature(client, monkeypatch) -> None:
    owner = await register_verified(client, phone="08039020004", email="s2b4@e.ng")
    _require_signing(monkeypatch)
    tok, key = owner["access_token"], owner["signing_key"]

    granted = json.dumps({"granted": True}).encode()
    revoked = json.dumps({"granted": False}).encode()
    signed = _signed_v1(tok, key, "POST", CONSENT, granted)

    tampered = await client.post(CONSENT, content=revoked, headers=signed)
    assert tampered.status_code == 401, "body modified after signing accepted"

    clean = await client.post(CONSENT, content=granted,
                              headers=_signed_v1(tok, key, "POST", CONSENT, granted))
    assert clean.status_code == 200, clean.text


async def test_v1_query_tampering_accepted_known_design_gap(client, monkeypatch) -> None:
    """DOCUMENTED v1 LIMITATION (asserted, not celebrated): canonical v1
    does not cover the query string, so a v1-signed request's query can be
    rewritten in transit. This test pins the behavior so retiring v1
    flips it to a rejection expectation."""
    owner = await register_verified(client, phone="08039020005", email="s2q5@e.ng")
    _require_signing(monkeypatch)
    tok, key = owner["access_token"], owner["signing_key"]

    signed = _signed_v1(tok, key, "GET", ME)  # query not in the canonical form
    resp = await client.get(f"{ME}?admin=true&debug=1", headers=signed)
    assert resp.status_code == 200, resp.text  # <-- the known v1 gap


async def test_v2_query_tampering_rejected(client, monkeypatch) -> None:
    owner = await _v2_user(client, monkeypatch, "08039020006", "s2q6@e.ng")
    _require_signing(monkeypatch)
    tok, key = owner["access_token"], owner["signing_key"]

    signed = _signed_v2(tok, key, "GET", ME, "a=hello%20world")
    tampered = await client.get(f"{ME}?a=evil", headers=signed)
    assert tampered.status_code == 401, "v2 query tamper accepted"

    clean = await client.get(f"{ME}?a=hello%20world",
                             headers=_signed_v2(tok, key, "GET", ME, "a=hello%20world"))
    assert clean.status_code == 200, clean.text


# ------------------------------------------------------------ downgrade ----


async def test_downgrade_to_v1_canonical_on_v2_session_refused(client, monkeypatch) -> None:
    """A v2-issued lock re-labelled as canonical v1 must be refused:
    otherwise whoever holds the lock can strip query integrity at will
    by omitting X-TF-Canonical, and the v2 rollout means nothing."""
    owner = await _v2_user(client, monkeypatch, "08039020007", "s2d7@e.ng")
    _require_signing(monkeypatch)
    tok, key = owner["access_token"], owner["signing_key"]

    clean = await client.get(f"{ME}?a=1", headers=_signed_v2(tok, key, "GET", ME, "a=1"))
    assert clean.status_code == 200, clean.text

    # v1-canonical signature (query excluded) under the v2 lock, header omitted...
    downgraded = _signed_v1(tok, key, "GET", ME)
    resp = await client.get(f"{ME}?a=evil", headers=downgraded)
    assert resp.status_code == 401, "v1 downgrade on a v2 session accepted (query integrity stripped)"

    # ...and with the v1 label worn openly.
    labelled = _signed_v1(tok, key, "GET", ME, canonical="v1")
    resp = await client.get(f"{ME}?a=evil", headers=labelled)
    assert resp.status_code == 401, "explicit v1 canonical on a v2 session accepted"


# ------------------------------------------------------- stolen lock ----


async def test_stolen_lock_fails_against_a_different_session(client, monkeypatch) -> None:
    a = await register_verified(client, phone="08039020008", email="s2a8@e.ng")
    b = await register_verified(client, phone="08039020009", email="s2b9@e.ng")
    # v2 random-lock pair as well: locks are stored per session row.
    c = await _v2_user(client, monkeypatch, "08039020010", "s2c10@e.ng")
    d = await _v2_user(client, monkeypatch, "08039020011", "s2d11@e.ng")
    _require_signing(monkeypatch)

    # B's lock on A's bearer (v1 derived locks are user-bound).
    resp = await client.get(ME, headers=_signed_v1(a["access_token"], b["signing_key"], "GET", ME))
    assert resp.status_code == 401, "B's lock accepted on A's session"
    resp = await client.get(ME, headers=_signed_v1(b["access_token"], a["signing_key"], "GET", ME))
    assert resp.status_code == 401, "A's lock accepted on B's session"

    # D's random lock on C's bearer, v2 canonical.
    resp = await client.get(ME, headers=_signed_v2(c["access_token"], d["signing_key"], "GET", ME))
    assert resp.status_code == 401, "D's random lock accepted on C's session"

    # Sanity: rightful pairings still work (rejections above aren't blanket).
    assert (await client.get(ME, headers=_signed_v1(a["access_token"], a["signing_key"], "GET", ME))).status_code == 200
    assert (await client.get(ME, headers=_signed_v2(c["access_token"], c["signing_key"], "GET", ME))).status_code == 200


async def test_unsigned_request_refused_when_signing_required(client, monkeypatch) -> None:
    owner = await register_verified(client, phone="08039020012", email="s2u12@e.ng")
    _require_signing(monkeypatch)

    unsigned = await client.get(ME, headers=headers(owner["access_token"]))
    assert unsigned.status_code == 401, "unsigned authenticated request accepted in required mode"

    signed = await client.get(ME, headers=_signed_v1(owner["access_token"], owner["signing_key"], "GET", ME))
    assert signed.status_code == 200, signed.text
