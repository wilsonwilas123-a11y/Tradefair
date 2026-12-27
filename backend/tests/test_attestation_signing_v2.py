"""Principal-AppSec hardening: versioned signing keys, canonical v2 +
server-time, Play Integrity / App Attest verification, grant gating.

The platform verifiers are exercised with crafted-but-real cryptography
(a generated RSA service account against a mock Google transport; a real
EC cert chain + CBOR attestation objects), so verdict logic, nonce binding
and counter monotonicity are proven without store credentials. Live store
verification remains a launch checklist item (docs/ATTESTATION_AND_SIGNING.md).
"""

import base64
import hashlib
import hmac as hmac_mod
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID
from fastapi import HTTPException
from sqlalchemy import select

from app.core import attestation as att
from app.core.config import get_settings
from app.core.request_signing import (
    HEADER_NONCE,
    HEADER_SIGNATURE,
    HEADER_TIMESTAMP,
    canonical_query,
    compute_signature_v2,
    current_signing_kid,
    derive_user_signing_key,
    signing_kids,
    signing_secrets,
)
from app.modules.auth.models import User
from tests.trade_support import headers, register_verified

ME = "/api/v1/auth/me"


# ------------------------------------------------------- key versioning ----


def test_legacy_v1_derivation_is_frozen(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_MASTER_SECRETS", "")
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_CURRENT_KID", "")
    master = signing_secrets()["v1"]
    expected = hmac_mod.new(master.encode(), b"tf-signing:v1:user-1", hashlib.sha256).hexdigest()
    assert derive_user_signing_key("user-1") == expected
    assert current_signing_kid() == "v1"
    assert signing_kids() == ["v1"]


def test_versioned_masters_derive_per_kid_and_order_current_first(monkeypatch) -> None:
    monkeypatch.setattr(
        get_settings(), "REQUEST_SIGNING_MASTER_SECRETS",
        json.dumps({"v1": "old-master-secret-value-0123456789", "v2": "new-master-secret-value-0123456789"}),
    )
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_CURRENT_KID", "v2")
    assert current_signing_kid() == "v2"
    assert signing_kids() == ["v2", "v1"]
    v2_key = derive_user_signing_key("user-1")
    v1_key = derive_user_signing_key("user-1", "v1")
    assert v2_key != v1_key
    assert v2_key == hmac_mod.new(
        b"new-master-secret-value-0123456789", b"tf-signing:v2:user-1", hashlib.sha256).hexdigest()
    with pytest.raises(ValueError):
        derive_user_signing_key("user-1", "v9")


async def test_login_issues_current_kid_and_reports_it(client, session_factory, monkeypatch) -> None:
    from app.core.request_signing import decode_unverified_claims, decrypt_signing_lock
    from app.modules.auth.models import UserSession

    monkeypatch.setattr(
        get_settings(), "REQUEST_SIGNING_MASTER_SECRETS",
        json.dumps({"v2": "new-master-secret-value-0123456789"}),
    )
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_CURRENT_KID", "v2")
    owner = await register_verified(client, phone="08067000111", email="kid-v2@example.com")
    assert owner.get("signing_key_id") == "v2"
    assert len(owner["signing_key"]) == 64
    # The issued lock is TRUE RANDOM now, not derived from the token
    # claims — the derived candidate must NOT match it. The server keeps
    # only an encrypted copy on the session row (see test_signing_rotation).
    claims = decode_unverified_claims(owner["access_token"])
    derived = derive_user_signing_key(
        owner["user"]["id"], "v2",
        session_id=claims.get("sid"), token_id=claims.get("jti"))
    assert owner["signing_key"] != derived
    async with session_factory() as db:
        session = await db.get(UserSession, owner["session_id"])
        assert session is not None and session.signing_kid == "v2"
        assert decrypt_signing_lock(session.signing_key_enc) == ("v2", owner["signing_key"])
        assert owner["signing_key"] not in session.signing_key_enc


# ---------------------------------------------------- canonical v2 + time ----


def _signed_v2(token: str, key: str, method: str, path: str, raw_query: str = "",
               body: bytes = b"", **overrides) -> dict:
    timestamp = overrides.get("timestamp", int(time.time()))
    nonce = overrides.get("nonce", uuid.uuid4().hex)
    signature = overrides.get(
        "signature",
        compute_signature_v2(key, method, path, raw_query, timestamp, nonce, body),
    )
    return {
        "Authorization": f"Bearer {token}",
        HEADER_TIMESTAMP: str(timestamp),
        HEADER_NONCE: nonce,
        HEADER_SIGNATURE: signature,
        "X-TF-Canonical": "v2",
    }


def test_canonical_query_sorts_and_reencodes() -> None:
    assert canonical_query("b=2&a=hello+world&a=1") == "a=1&a=hello%20world&b=2"
    assert canonical_query("") == ""
    assert canonical_query("x=%2F&x=") == "x=&x=%2F"


async def test_v2_signatures_cover_the_query(client, monkeypatch) -> None:
    owner = await register_verified(client, phone="08067000222", email="v2@example.com")
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)
    tok, key = owner["access_token"], owner["signing_key"]

    ok = await client.get(
        f"{ME}?b=2&a=hello%20world",
        headers=_signed_v2(tok, key, "GET", ME, "b=2&a=hello%20world"),
    )
    assert ok.status_code == 200, ok.text
    # Responses carry the server clock for client offset sync.
    assert ok.headers.get("x-tf-server-time", "").isdigit()

    # Signed with a different query than sent: tamper-evident, refused.
    tampered = await client.get(
        f"{ME}?b=2&a=evil",
        headers=_signed_v2(tok, key, "GET", ME, "b=2&a=hello%20world"),
    )
    assert tampered.status_code == 401
    assert tampered.headers.get("x-tf-server-time", "").isdigit()

    # Unknown canonical versions are refused, never silently downgraded.
    future = _signed_v2(tok, key, "GET", ME)
    future["X-TF-Canonical"] = "v99"
    refused = await client.get(ME, headers=future)
    assert refused.status_code == 401


async def test_v1_signatures_still_accepted(client, monkeypatch) -> None:
    from app.core.request_signing import compute_signature

    owner = await register_verified(client, phone="08067000333", email="v1@example.com")
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)
    ts, nonce = int(time.time()), uuid.uuid4().hex
    resp = await client.get(ME, headers={
        "Authorization": f"Bearer {owner['access_token']}",
        HEADER_TIMESTAMP: str(ts),
        HEADER_NONCE: nonce,
        HEADER_SIGNATURE: compute_signature(owner["signing_key"], "GET", ME, ts, nonce, b""),
    })
    assert resp.status_code == 200, resp.text


# --------------------------------------------------------- Play Integrity ----

_RSA_KEY = rsa.generate_private_key(65537, 2048)
_SA_PEM = _RSA_KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption()).decode()


# The "official release" signing-certificate digest the pin expects
# (bare lowercase hex; Google reports colon-separated uppercase).
OFFICIAL_CERT_DIGEST = "aa" * 32


def _configure_play(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "PLAY_INTEGRITY_PACKAGE_NAME", "com.tradefair.app")
    monkeypatch.setattr(get_settings(), "PLAY_INTEGRITY_CERT_SHA256", OFFICIAL_CERT_DIGEST)
    monkeypatch.setattr(get_settings(), "GOOGLE_SERVICE_ACCOUNT_JSON", json.dumps({
        "client_email": "svc@tradefair.iam.gserviceaccount.com",
        "private_key": _SA_PEM,
    }))


def _play_payload(request_hash: str, now_ms: int, **over) -> dict:
    payload = {
        "requestDetails": {
            "requestPackageName": "com.tradefair.app",
            "requestHash": request_hash,
            "timestampMillis": now_ms,
        },
        "appIntegrity": {
            "appRecognitionVerdict": "PLAY_RECOGNIZED",
            "certificateSha256Digest": [":".join(OFFICIAL_CERT_DIGEST[i:i + 2] for i in range(0, 64, 2)).upper()],
        },
        "deviceIntegrity": {"deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"]},
    }
    payload.update(over)
    return payload


def _mock_google(payload_holder: dict, fail_decode: bool = False) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "oauth2.googleapis.com" in url:
            return httpx.Response(200, json={"access_token": "test-token"})
        if fail_decode:
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(200, json={"tokenPayloadExternal": payload_holder["payload"]})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_play_integrity_verdicts(monkeypatch) -> None:
    _configure_play(monkeypatch)
    action_hash = att.attestation_request_hash("payment.checkout")
    now_ms = int(time.time() * 1000)
    holder = {"payload": _play_payload(action_hash, now_ms)}
    http = _mock_google(holder)

    verdict = await att.verify_play_integrity("tok", expected_request_hash=action_hash, http=http, now_ms=now_ms)
    assert verdict["package_name"] == "com.tradefair.app"
    assert verdict["cert_sha256_digest"] == OFFICIAL_CERT_DIGEST
    assert "MEETS_DEVICE_INTEGRITY" in verdict["device_labels"]

    async def reason(**over) -> str:
        holder["payload"] = _play_payload(action_hash, now_ms, **over)
        with pytest.raises(att.AttestationError) as caught:
            await att.verify_play_integrity("tok", expected_request_hash=action_hash, http=http, now_ms=now_ms)
        return caught.value.reason

    assert await reason(requestDetails={
        "requestPackageName": "com.evil.app", "requestHash": action_hash, "timestampMillis": now_ms}) == "package_mismatch"
    assert await reason(requestDetails={
        "requestPackageName": "com.tradefair.app", "requestHash": "other", "timestampMillis": now_ms}) == "request_hash_mismatch"
    assert await reason(requestDetails={
        "requestPackageName": "com.tradefair.app", "requestHash": action_hash,
        "timestampMillis": now_ms - 10 * 60_000}) == "stale_token"
    assert await reason(testingDetails={"isTestingResponse": True}) == "testing_response"
    assert await reason(appIntegrity={"appRecognitionVerdict": "UNRECOGNIZED_APP"}) == "app_not_recognized"
    assert await reason(deviceIntegrity={"deviceRecognitionVerdict": ["MEETS_BASIC_INTEGRITY"]}) == "device_not_integrity"
    # Identity pinning: a genuine token from a differently-signed build
    # (the rebuilt-clone case) is refused on the certificate digest...
    assert await reason(appIntegrity={
        "appRecognitionVerdict": "PLAY_RECOGNIZED",
        "certificateSha256Digest": ["BB:" * 31 + "BB"],
    }) == "cert_digest_mismatch"
    # ...and with no pin configured at all, verification fails closed
    # instead of degrading to generic token validity.
    monkeypatch.setattr(get_settings(), "PLAY_INTEGRITY_CERT_SHA256", "")
    assert await reason() == "cert_digest_pin_missing"


    failing = _mock_google(holder, fail_decode=True)
    with pytest.raises(att.AttestationError) as caught:
        await att.verify_play_integrity("tok", expected_request_hash=action_hash, http=failing, now_ms=now_ms)
    assert caught.value.reason == "google_unavailable"


async def test_play_endpoints_honest_when_unconfigured(client) -> None:
    owner = await register_verified(client, phone="08067000444", email="play-503@example.com")
    status = await client.get("/api/v1/auth/attestation/status", headers=headers(owner["access_token"]))
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["required"] is False
    assert body["play_integrity_configured"] is False
    assert body["app_attest_configured"] is False
    assert body["grants"] == []

    refused = await client.post("/api/v1/auth/attestation/play-integrity", headers=headers(owner["access_token"]), json={
        "token": "x" * 32, "action": "payment.checkout", "device_id": "tf-device-1",
    })
    assert refused.status_code == 503


async def test_play_endpoint_generic_refusal_on_bad_token(client, monkeypatch) -> None:
    _configure_play(monkeypatch)
    owner = await register_verified(client, phone="08067000555", email="play-403@example.com")
    refused = await client.post("/api/v1/auth/attestation/play-integrity", headers=headers(owner["access_token"]), json={
        "token": "x" * 32, "action": "payment.checkout", "device_id": "tf-device-1",
    })
    # Bad/expired token, Google unreachable from the sandbox, rejected
    # service account — indistinguishable to the device by design.
    assert refused.status_code == 403, refused.text
    assert "Device verification could not be completed" in refused.text


# -------------------------------------------------------------- App Attest ----


def _cbor_encode(value) -> bytes:
    if value is None:
        return b"\xf6"
    if isinstance(value, bool):
        return b"\xf5" if value else b"\xf4"
    if isinstance(value, int):
        if value >= 0:
            return _cbor_head(0, value)
        return _cbor_head(1, -1 - value)
    if isinstance(value, bytes):
        return _cbor_head(2, len(value)) + value
    if isinstance(value, str):
        raw = value.encode()
        return _cbor_head(3, len(raw)) + raw
    if isinstance(value, (list, tuple)):
        return _cbor_head(4, len(value)) + b"".join(_cbor_encode(v) for v in value)
    if isinstance(value, dict):
        return _cbor_head(5, len(value)) + b"".join(
            _cbor_encode(k) + _cbor_encode(v) for k, v in value.items())
    raise TypeError(type(value))


def _cbor_head(major: int, value: int) -> bytes:
    mt = major << 5
    if value < 24:
        return bytes([mt | value])
    if value < 256:
        return bytes([mt | 24, value])
    if value < 65536:
        return bytes([mt | 25]) + value.to_bytes(2, "big")
    return bytes([mt | 27]) + value.to_bytes(8, "big")


def _cert(*, cn: str, subject_pub, issuer_cert, issuer_key, is_ca: bool):
    now = datetime.now(timezone.utc)
    builder = (x509.CertificateBuilder()
               .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
               .issuer_name(issuer_cert.subject if issuer_cert else x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
               .public_key(subject_pub)
               .serial_number(x509.random_serial_number())
               .not_valid_before(now - timedelta(days=1))
               .not_valid_after(now + timedelta(days=3650))
               .add_extension(x509.BasicConstraints(ca=is_ca, path_length=0 if is_ca else None), critical=True))
    return builder.sign(issuer_key, hashes.SHA256())


class _FakeApple:
    """A throwaway Apple-like hierarchy: root CA -> intermediate -> leaf
    whose EC key is the App Attest credential key."""

    APP_ID = "com.tradefair.app"

    def __init__(self) -> None:
        self.root_key = ec.generate_private_key(ec.SECP256R1())
        self.root = _cert(cn="Fake Apple Root", subject_pub=self.root_key.public_key(),
                          issuer_cert=None, issuer_key=self.root_key, is_ca=True)
        self.inter_key = ec.generate_private_key(ec.SECP256R1())
        self.inter = _cert(cn="Fake Apple Intermediate", subject_pub=self.inter_key.public_key(),
                           issuer_cert=self.root, issuer_key=self.root_key, is_ca=True)
        self.cred_key = ec.generate_private_key(ec.SECP256R1())
        self.leaf = _cert(cn="Fake Device Cert", subject_pub=self.cred_key.public_key(),
                          issuer_cert=self.inter, issuer_key=self.inter_key, is_ca=False)
        self.cred_id = b"test-credential-id-01"

    @property
    def root_pem(self) -> bytes:
        return self.root.public_bytes(serialization.Encoding.PEM)

    def _cose_key(self) -> dict:
        numbers = self.cred_key.public_key().public_numbers()
        return {1: 2, 3: -7, -1: 1,
                -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")}

    def attestation_object(self, nonce: bytes, *, app_id: str | None = None,
                           counter: int = 7) -> bytes:
        auth_data = (hashlib.sha256((app_id or self.APP_ID).encode()).digest()
                     + bytes([0x41]) + counter.to_bytes(4, "big")
                     + len(self.cred_id).to_bytes(2, "big") + self.cred_id
                     + _cbor_encode(self._cose_key()))
        return _cbor_encode({
            "fmt": "apple",
            "attStmt": {
                "x5c": [self.leaf.public_bytes(serialization.Encoding.DER),
                        self.inter.public_bytes(serialization.Encoding.DER)],
                "nonce": hashlib.sha256(nonce).digest(),
            },
            "authData": auth_data,
        })

    def assertion_object(self, action: str, nonce: bytes, *, counter: int = 8) -> bytes:
        auth_data = (hashlib.sha256(self.APP_ID.encode()).digest()
                     + bytes([0x01]) + counter.to_bytes(4, "big"))
        signature = self.cred_key.sign(
            auth_data + att.grant_client_data_hash(action, nonce),
            ec.ECDSA(hashes.SHA256()))
        return _cbor_encode({
            "authenticatorData": auth_data,
            "clientDataHash": att.grant_client_data_hash(action, nonce),
            "signature": signature,
        })


def _configure_app_attest(monkeypatch, apple: _FakeApple, tmp_path) -> None:
    root_file = tmp_path / "apple-root.pem"
    root_file.write_bytes(apple.root_pem)
    monkeypatch.setattr(get_settings(), "APP_ATTEST_APP_ID", apple.APP_ID)
    monkeypatch.setattr(get_settings(), "APP_ATTEST_ROOT_CA_PATH", str(root_file))


def test_app_attest_attestation_verification() -> None:
    apple = _FakeApple()
    nonce = b"\x11" * 32
    result = att.verify_app_attest_attestation(
        apple.attestation_object(nonce), challenge_nonce=nonce,
        app_id=apple.APP_ID, root_ca_pem=apple.root_pem)
    assert result["counter"] == 7
    assert result["key_id"] == base64.b64encode(apple.cred_id).decode()
    assert "BEGIN PUBLIC KEY" in result["public_key_pem"]

    with pytest.raises(att.AttestationError) as bad_nonce:
        att.verify_app_attest_attestation(
            apple.attestation_object(b"\x22" * 32), challenge_nonce=nonce,
            app_id=apple.APP_ID, root_ca_pem=apple.root_pem)
    assert bad_nonce.value.reason == "nonce_mismatch"

    with pytest.raises(att.AttestationError) as bad_app:
        att.verify_app_attest_attestation(
            apple.attestation_object(nonce), challenge_nonce=nonce,
            app_id="com.other.app", root_ca_pem=apple.root_pem)
    assert bad_app.value.reason == "rp_id_mismatch"

    with pytest.raises(att.AttestationError) as junk:
        att.verify_app_attest_attestation(
            b"\xff\xffjunk", challenge_nonce=nonce,
            app_id=apple.APP_ID, root_ca_pem=apple.root_pem)
    assert junk.value.reason in {"malformed_attestation", "malformed_cbor"}


def test_app_attest_assertion_and_counter() -> None:
    apple = _FakeApple()
    pem = apple.cred_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    nonce = b"\x33" * 32
    expected_hash = att.grant_client_data_hash("payment.checkout", nonce)
    assertion = apple.assertion_object("payment.checkout", nonce, counter=9)
    assert att.verify_app_attest_assertion(
        assertion, expected_client_data_hash=expected_hash,
        public_key_pem=pem, stored_counter=7) == 9
    # Replay: same counter again must be refused.
    with pytest.raises(att.AttestationError) as replay:
        att.verify_app_attest_assertion(
            assertion, expected_client_data_hash=expected_hash,
            public_key_pem=pem, stored_counter=9)
    assert replay.value.reason == "counter_replayed"
    # Bound to a different action: refused.
    other = apple.assertion_object("payout.account", nonce, counter=10)
    with pytest.raises(att.AttestationError) as wrong_action:
        att.verify_app_attest_assertion(
            other, expected_client_data_hash=expected_hash,
            public_key_pem=pem, stored_counter=7)
    assert wrong_action.value.reason == "client_data_mismatch"


def test_cbor_decoder_bounds() -> None:
    assert att._cbor_decode(_cbor_encode({"a": [1, -2, b"x", "y", True, None]})) == {
        "a": [1, -2, b"x", "y", True, None]}
    with pytest.raises(att.AttestationError):
        att._cbor_decode(b"\xa1\x01")  # truncated map
    with pytest.raises(att.AttestationError):
        att._cbor_decode(b"\xc0\x00")  # tag major type not expected
    with pytest.raises(att.AttestationError):
        att._cbor_decode(b"\x5a" + (70_000).to_bytes(4, "big") + b"x" * 10)  # oversize head


async def test_app_attest_http_round_trip_and_grant_gate(client, session_factory, monkeypatch, tmp_path) -> None:
    apple = _FakeApple()
    _configure_app_attest(monkeypatch, apple, tmp_path)
    owner = await register_verified(client, phone="08067000666", email="appattest@example.com")
    tok = headers(owner["access_token"])

    # Gate: enforcement on, no grant -> refused generically.
    async with session_factory() as db:
        user = await db.scalar(select(User).where(User.id == owner["user"]["id"]))
        monkeypatch.setattr(get_settings(), "ATTESTATION_REQUIRED", True)
        with pytest.raises(HTTPException) as blocked:
            await att.require_attestation(db, user, att.PAYMENT_CHECKOUT_ACTION)
        assert blocked.value.status_code == 403
        assert "Device verification is required" in blocked.value.detail

    # Challenge -> attest -> grant recorded -> gate opens for that action only.
    chal = await client.post("/api/v1/auth/attestation/app-attest/challenge",
                             headers=tok, json={"action": "payment.checkout"})
    assert chal.status_code == 200, chal.text
    nonce = base64.b64decode(chal.json()["nonce"])
    attested = await client.post("/api/v1/auth/attestation/app-attest/attest", headers=tok, json={
        "attestation_object": base64.b64encode(apple.attestation_object(nonce)).decode(),
        "nonce": chal.json()["nonce"],
        "action": "payment.checkout",
    })
    assert attested.status_code == 200, attested.text
    key_id = attested.json()["key_id"]

    # The same nonce cannot mint twice.
    replay = await client.post("/api/v1/auth/attestation/app-attest/attest", headers=tok, json={
        "attestation_object": base64.b64encode(apple.attestation_object(nonce)).decode(),
        "nonce": chal.json()["nonce"],
        "action": "payment.checkout",
    })
    assert replay.status_code == 403

    # A later assertion from the registered credential mints another grant.
    chal2 = await client.post("/api/v1/auth/attestation/app-attest/challenge",
                              headers=tok, json={"action": "payment.checkout"})
    nonce2 = base64.b64decode(chal2.json()["nonce"])
    asserted = await client.post("/api/v1/auth/attestation/app-attest/assert", headers=tok, json={
        "key_id": key_id,
        "assertion_object": base64.b64encode(
            apple.assertion_object("payment.checkout", nonce2, counter=8)).decode(),
        "nonce": chal2.json()["nonce"],
        "action": "payment.checkout",
    })
    assert asserted.status_code == 200, asserted.text

    async with session_factory() as db:
        user = await db.scalar(select(User).where(User.id == owner["user"]["id"]))
        await att.require_attestation(db, user, att.PAYMENT_CHECKOUT_ACTION)  # no raise
        with pytest.raises(HTTPException):
            await att.require_attestation(db, user, att.PAYOUT_ACCOUNT_ACTION)  # scoped per action

    status = await client.get("/api/v1/auth/attestation/status", headers=tok)
    assert status.json()["grants"] == ["payment.checkout"]
    assert status.json()["app_attest_configured"] is True


async def test_attestation_gate_is_noop_until_enforced(client, session_factory, monkeypatch) -> None:
    owner = await register_verified(client, phone="08067000777", email="gate-off@example.com")
    # Shipped default is ON (fail-closed); the suite pins it off in
    # conftest, so prove the code default with a clean environment.
    monkeypatch.delenv("ATTESTATION_REQUIRED", raising=False)
    get_settings.cache_clear()
    assert get_settings().ATTESTATION_REQUIRED is True
    monkeypatch.setattr(get_settings(), "ATTESTATION_REQUIRED", False)
    async with session_factory() as db:
        user = await db.scalar(select(User).where(User.id == owner["user"]["id"]))
        await att.require_attestation(db, user, att.PAYMENT_CHECKOUT_ACTION)
