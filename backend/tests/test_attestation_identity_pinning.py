"""Identity pinning (Play Integrity): a decompiled-and-rebuilt clone —
byte-identical logic, different package name and/or signing certificate —
must never obtain a grant, even with an otherwise cryptographically
genuine verdict from a genuine device. Generic token validity is not
enough: package name AND certificate SHA-256 must match the pinned
official values, and a missing pin fails closed.

Also pins the failure economics: failed attestation attempts are
tarpitted (jittered delay + ``attestation_failed`` risk signal) instead
of a clean fast rejection, and the marketplace order-pay initiation —
a checkout-equivalent money path — sits behind the same gate.
"""

import json
import time

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import attestation as att
from app.core.config import get_settings
from app.modules.admin.models import SecurityEvent
from app.modules.auth.models import AttestationGrant, DeviceAttestation
from app.modules.payments.models import PayoutAccount
from tests.trade_support import headers, new_business, register_verified

SessionFactory = async_sessionmaker[AsyncSession]

_RSA_KEY = rsa.generate_private_key(65537, 2048)
_SA_PEM = _RSA_KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()

OFFICIAL_PACKAGE = "com.wilson10k.tradefair"
OFFICIAL_CERT_DIGEST = "cc" * 32
CLONE_CERT_DIGEST = "dd" * 32


def _digest_list(bare_hex: str) -> list[str]:
    upper = bare_hex.upper()
    return [":".join(upper[i:i + 2] for i in range(0, 64, 2))]


def _payload(*, package: str, cert: str, action: str = "payout.account") -> dict:
    return {
        "requestDetails": {
            "requestPackageName": package,
            "requestHash": att.attestation_request_hash(action),
            "timestampMillis": int(time.time() * 1000),
        },
        "appIntegrity": {
            "appRecognitionVerdict": "PLAY_RECOGNIZED",
            "certificateSha256Digest": _digest_list(cert),
        },
        "deviceIntegrity": {"deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"]},
    }


def _configure(monkeypatch, holder: dict) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "PLAY_INTEGRITY_PACKAGE_NAME", OFFICIAL_PACKAGE)
    monkeypatch.setattr(settings, "PLAY_INTEGRITY_CERT_SHA256", OFFICIAL_CERT_DIGEST)
    monkeypatch.setattr(settings, "GOOGLE_SERVICE_ACCOUNT_JSON", json.dumps({
        "client_email": "svc@tradefair.iam.gserviceaccount.com",
        "private_key": _SA_PEM,
    }))
    monkeypatch.setattr(settings, "ATTESTATION_REQUIRED", True)
    monkeypatch.setattr(settings, "ATTESTATION_FAIL_DELAY_MIN_SECONDS", 0.0)
    monkeypatch.setattr(settings, "ATTESTATION_FAIL_DELAY_MAX_SECONDS", 0.0)

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2.googleapis.com" in str(request.url):
            return httpx.Response(200, json={"access_token": "test-token"})
        return httpx.Response(200, json={"tokenPayloadExternal": holder["payload"]})

    real_client = httpx.AsyncClient  # capture before patching (else recursion)

    def factory(*args, **kwargs):
        return real_client(transport=httpx.MockTransport(handler), timeout=15)

    monkeypatch.setattr(att.httpx, "AsyncClient", factory)


async def _counts(session_factory: SessionFactory, user_id: str) -> tuple[int, int, int]:
    async with session_factory() as db:
        grants = int(await db.scalar(
            select(func.count()).select_from(AttestationGrant)
            .where(AttestationGrant.user_id == user_id)))
        devices = int(await db.scalar(
            select(func.count()).select_from(DeviceAttestation)
            .where(DeviceAttestation.user_id == user_id)))
        failed = int(await db.scalar(
            select(func.count()).select_from(SecurityEvent)
            .where(SecurityEvent.reason == "attestation_failed",
                   SecurityEvent.user_id == user_id)))
    return grants, devices, failed


async def test_rebuilt_clone_never_gets_grant_or_route(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner = await register_verified(
        client, phone="08064440001", email="clone@example.com", full_name="Clone Victim"
    )
    business = await new_business(client, owner["access_token"], "Clone Shop")
    user_id = owner["user"]["id"]
    holder: dict = {}
    _configure(monkeypatch, holder)
    tok = headers(owner["access_token"])
    payout_path = f"/api/v1/businesses/{business['id']}/payout-account"
    payout_body = {"bank_code": "044", "account_number": "0123456789"}

    # 1) Rebuilt clone: same code, same genuine-device verdicts, but the
    #    attacker's package name. No grant; the gated route then refuses
    #    at the attestation check — route logic never runs (no row).
    holder["payload"] = _payload(package="com.evil.clone", cert=OFFICIAL_CERT_DIGEST)
    resp = await client.post("/api/v1/auth/attestation/play-integrity", headers=tok, json={
        "token": "clone-token", "action": "payout.account", "device_id": "clone-dev"})
    assert resp.status_code == 403, resp.text
    assert "Device verification could not be completed" in resp.text
    grants, devices, failed = await _counts(session_factory, user_id)
    assert (grants, devices) == (0, 0)
    assert failed >= 1  # probing was recorded (and tarpitted at 0s here)

    resp = await client.put(payout_path, headers=tok, json=payout_body)
    assert resp.status_code == 403, resp.text
    assert "verification is required" in resp.text
    async with session_factory() as db:
        assert await db.scalar(select(PayoutAccount)) is None

    # 2) Same package, attacker signing key (rebuilt + re-signed clone):
    #    certificate digest mismatch — still no grant, still refused.
    holder["payload"] = _payload(package=OFFICIAL_PACKAGE, cert=CLONE_CERT_DIGEST)
    resp = await client.post("/api/v1/auth/attestation/play-integrity", headers=tok, json={
        "token": "clone-token-2", "action": "payout.account", "device_id": "clone-dev"})
    assert resp.status_code == 403, resp.text
    grants, devices, _failed = await _counts(session_factory, user_id)
    assert (grants, devices) == (0, 0)
    resp = await client.put(payout_path, headers=tok, json=payout_body)
    assert resp.status_code == 403, resp.text

    # 3) The official identity clears: grant minted, gated route runs.
    holder["payload"] = _payload(package=OFFICIAL_PACKAGE, cert=OFFICIAL_CERT_DIGEST)
    resp = await client.post("/api/v1/auth/attestation/play-integrity", headers=tok, json={
        "token": "official-token", "action": "payout.account", "device_id": "real-dev"})
    assert resp.status_code == 200, resp.text
    grants, devices, _failed = await _counts(session_factory, user_id)
    assert (grants, devices) == (1, 1)
    # Route logic itself needs the payment provider; fake its subaccount
    # call the way test_payments_perks does, so a 200 proves the gate —
    # not the provider — was the only thing standing in the way before.
    from app.modules.payments import service as payments_service

    async def _fake_paystack_call(method, path, **kwargs):
        return {"subaccount_code": "ACCT_test", "settlement_bank": "Access Bank",
                "account_name": "TEST TRADER"}

    monkeypatch.setattr(payments_service.paystack, "call", _fake_paystack_call)
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", "sk_test_x")
    # The gate is cleared, so the request now reaches the payout lifecycle:
    # without the SMS step-up code it is refused there (changed-account
    # hardening) and no row is written.
    resp = await client.put(payout_path, headers=tok, json=payout_body)
    assert resp.status_code == 403, resp.text
    async with session_factory() as db:
        assert await db.scalar(select(PayoutAccount)) is None
    # With a valid step-up code the route completes (200 proves attestation
    # was the only gate standing in the way; step-up is the new second lock):
    # the destination is queued pending behind the hold.
    sent: list[str] = []

    async def _capture_sms(phone: str, message: str) -> None:
        sent.append(message)

    monkeypatch.setattr(payments_service, "send_sms", _capture_sms)
    step = await client.post(f"{payout_path}/step-up", headers=tok)
    assert step.status_code == 200, step.text
    import re as _re
    code = _re.search(r"use code (\d{6})", sent[-1]).group(1)
    resp = await client.put(payout_path, headers=tok, json={**payout_body, "step_up_code": code})
    assert resp.status_code == 200, resp.text
    async with session_factory() as db:
        row = await db.scalar(select(PayoutAccount))
        assert row is not None and row.pending_subaccount_code == "ACCT_test"
        assert row.pending_account_last4 == "6789"

    # 4) Pin removed from config: even the official identity fails closed
    #    rather than degrading to generic token validity. (Fresh action
    #    scope so the earlier grant cannot mask the refusal.)
    monkeypatch.setattr(get_settings(), "PLAY_INTEGRITY_CERT_SHA256", "")
    holder["payload"] = _payload(package=OFFICIAL_PACKAGE, cert=OFFICIAL_CERT_DIGEST,
                                 action="payment.checkout")
    resp = await client.post("/api/v1/auth/attestation/play-integrity", headers=tok, json={
        "token": "official-token", "action": "payment.checkout", "device_id": "real-dev"})
    assert resp.status_code == 403, resp.text
    async with session_factory() as db:
        checkout_grants = int(await db.scalar(
            select(func.count()).select_from(AttestationGrant)
            .where(AttestationGrant.user_id == user_id,
                   AttestationGrant.action == "payment.checkout")))
    assert checkout_grants == 0


async def test_failed_attestation_is_tarpitted(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner = await register_verified(
        client, phone="08064440002", email="tarpit@example.com", full_name="Tarpit Probe"
    )
    business = await new_business(client, owner["access_token"], "Tarpit Shop")
    holder: dict = {"payload": _payload(package="com.evil.clone", cert=CLONE_CERT_DIGEST)}
    _configure(monkeypatch, holder)
    settings = get_settings()
    monkeypatch.setattr(settings, "ATTESTATION_FAIL_DELAY_MIN_SECONDS", 0.35)
    monkeypatch.setattr(settings, "ATTESTATION_FAIL_DELAY_MAX_SECONDS", 0.35)
    tok = headers(owner["access_token"])

    started = time.monotonic()
    resp = await client.post("/api/v1/auth/attestation/play-integrity", headers=tok, json={
        "token": "clone-token-x", "action": "payout.account", "device_id": "clone-dev"})
    elapsed = time.monotonic() - started
    assert resp.status_code == 403, resp.text
    assert elapsed >= 0.25, f"expected tarpit delay, got {elapsed:.3f}s"

    # The gated-route refusal is delayed too (grant check, before logic).
    started = time.monotonic()
    resp = await client.put(
        f"/api/v1/businesses/{business['id']}/payout-account", headers=tok,
        json={"bank_code": "044", "account_number": "0123456789"})
    elapsed = time.monotonic() - started
    assert resp.status_code == 403, resp.text
    assert elapsed >= 0.25, f"expected tarpit delay, got {elapsed:.3f}s"


async def test_order_payment_initiation_is_attestation_gated(
    client: AsyncClient, monkeypatch
) -> None:
    """POST /marketplace/orders/{id}/pay demands a checkout grant before
    any order lookup: with enforcement on, an unknown order answers 403
    (attestation), not 404 (route logic) — ordering is the assertion."""
    owner = await register_verified(
        client, phone="08064440003", email="paygate@example.com", full_name="Pay Gate"
    )
    tok = headers(owner["access_token"])
    monkeypatch.setattr(get_settings(), "ATTESTATION_REQUIRED", True)
    resp = await client.post("/api/v1/marketplace/orders/nonexistent/pay", headers=tok,
                             json={"channel": "paystack"})
    assert resp.status_code == 403, resp.text
    assert "verification is required" in resp.text
