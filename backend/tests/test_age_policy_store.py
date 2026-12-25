"""Per-country age policy, parental consent, and store-payment routing.

Covers docs/STORE_POLICIES_AGE_PAYMENTS.md: the consent-age table, teen
gates on checkout/publishing, the parent-consent lifecycle (request ->
provider/manual verification -> revoke), honest 503s while Yoti / store
keys are unissued, the payment-routes matrix, and store-purchase
verification with mocked transports (no live keys needed).
"""

import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509 import CertificateBuilder, Name, NameAttribute
from cryptography.x509.oid import NameOID
from sqlalchemy import func, select, update

from app.core import age_verification, store_billing
from app.core.age_policy import age_band, assess, policy_for
from app.core.config import get_settings
from app.modules.auth.models import (
    AgeVerificationSession,
    GuardianVerification,
    ParentalConsent,
    User,
)
from app.modules.billing.service import seed_catalog
from tests.trade_support import headers, new_business, seed_product

_counter = 0


def _uniq() -> int:
    global _counter
    _counter += 1
    return _counter


async def _register(client, *, country: str, dob: str, phone_local: str) -> dict:
    n = _uniq()
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone_local,
            "email": f"age{n}@example.com",
            "full_name": "Age Tester",
            "password": "StrongPassword123",
            "country_code": country,
            "date_of_birth": dob,
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _admin_token(client, session_factory) -> str:
    data = await _register(client, country="NG", dob="1990-01-01", phone_local="08055550101")
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == data["user"]["id"]).values(is_admin=True))
        await db.commit()
    return data["access_token"]


async def _grant_tracking(client, token: str) -> None:
    resp = await client.post(
        "/api/v1/auth/me/tracking-consent", headers=headers(token), json={"granted": True}
    )
    assert resp.status_code == 200, resp.text


async def _seed_plans(session_factory) -> None:
    async with session_factory() as db:
        await seed_catalog(db)
        await db.commit()


# ---------------------------------------------------------------------------
# Policy table (pure) + status surface
# ---------------------------------------------------------------------------


def test_policy_table_and_bands() -> None:
    assert policy_for("GB").consent_age == 13
    assert policy_for("DE").consent_age == 16
    assert policy_for("FR").consent_age == 15
    assert policy_for("ES").consent_age == 14
    assert policy_for("US").consent_age == 13
    assert policy_for("NG").enforced is False
    assert policy_for(None).enforced is False
    assert policy_for("").enforced is False
    assert age_band(None) == "unknown"
    assert age_band(12) == "under_13"
    assert age_band(14) == "13_15"
    assert age_band(17) == "16_17"
    assert age_band(18) == "adult"
    teen = assess(None, "DE")
    assert teen.needs_parental_consent is True
    assert teen.adult_service_allowed is False


async def test_status_and_userout_expose_teen_facts(client) -> None:
    data = await _register(client, country="DE", dob="2012-01-01", phone_local="015123456782")
    user = data["user"]
    assert user["country_code"] == "DE"
    assert user["age_band"] == "13_15"
    assert user["needs_parental_consent"] is True
    assert user["age_verified"] is False

    status_resp = await client.get(
        "/api/v1/auth/me/age-policy/status", headers=headers(data["access_token"])
    )
    assert status_resp.status_code == 200, status_resp.text
    body = status_resp.json()
    assert body["consent_age"] == 16
    assert body["needs_parental_consent"] is True
    assert body["adult_service_allowed"] is False
    assert body["parental_consent_status"] is None


async def test_under_13_still_rejected_at_registration(client) -> None:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": "015123456783",
            "email": "tooyoung@example.com",
            "full_name": "Too Young",
            "password": "StrongPassword123",
            "country_code": "DE",
            "date_of_birth": "2016-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# Teen gates: checkout + publishing; consent unlocks; NG untouched
# ---------------------------------------------------------------------------


async def test_gb_teen_checkout_blocked_until_parent_verified(client, session_factory) -> None:
    await _seed_plans(session_factory)
    teen = await _register(client, country="GB", dob="2010-01-01", phone_local="07911123451")
    token = teen["access_token"]

    blocked = await client.post(
        "/api/v1/billing/checkout", headers=headers(token), json={"plan_key": "ai-lite"}
    )
    assert blocked.status_code == 403, blocked.text
    assert "parent" in blocked.json()["detail"].lower()

    req = await client.post(
        "/api/v1/auth/me/parental-consent/request",
        headers=headers(token),
        json={"parent_name": "Pat Parent", "parent_email": "pat@example.com"},
    )
    assert req.status_code == 201, req.text
    body = req.json()
    assert body["status"] == "pending"
    assert body["manage_token"]

    # Only the hash is stored.
    async with session_factory() as db:
        row = await db.scalar(
            select(ParentalConsent).where(ParentalConsent.teen_user_id == teen["user"]["id"])
        )
        assert row is not None
        assert row.manage_token_hash != body["manage_token"]
        assert row.manage_token_hash == hashlib.sha256(body["manage_token"].encode()).hexdigest()
        consent_id = row.id

    admin = await _admin_token(client, session_factory)
    verified = await client.post(
        f"/api/v1/admin/parental-consents/{consent_id}/verify", headers=headers(admin)
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "verified"
    assert verified.json()["verification_method"] == "manual_review"

    allowed = await client.post(
        "/api/v1/billing/checkout", headers=headers(token), json={"plan_key": "ai-lite"}
    )
    # Gate passed: the answer is now whatever the payment rail says
    # (200 local-dev or an honest 503), never the teen 403.
    assert allowed.status_code in {200, 503}, allowed.text


async def test_de_teen_below_consent_age_cannot_publish(client, session_factory) -> None:
    teen = await _register(client, country="DE", dob="2012-01-01", phone_local="015123456784")
    token = teen["access_token"]
    await _grant_tracking(client, token)
    business = await new_business(client, token, "Teen Shop DE")
    product = await seed_product(client, token, business["id"], name="Widget", price=500)

    resp = await client.put(
        f"/api/v1/businesses/{business['id']}/listings/{product['id']}",
        headers=headers(token),
        json={"is_published": True},
    )
    assert resp.status_code == 403, resp.text
    assert "parent" in resp.json()["detail"].lower()


async def test_gb_16yo_can_publish_without_consent(client, session_factory) -> None:
    teen = await _register(client, country="GB", dob="2010-01-01", phone_local="07911123452")
    token = teen["access_token"]
    await _grant_tracking(client, token)
    business = await new_business(client, token, "Teen Shop GB")
    product = await seed_product(client, token, business["id"], name="Widget", price=500)

    resp = await client.put(
        f"/api/v1/businesses/{business['id']}/listings/{product['id']}",
        headers=headers(token),
        json={"is_published": True},
    )
    assert resp.status_code == 200, resp.text


async def test_ng_teen_is_outside_the_strict_gates(client, session_factory) -> None:
    await _seed_plans(session_factory)
    teen = await _register(client, country="NG", dob="2010-01-01", phone_local="08055550102")
    resp = await client.post(
        "/api/v1/billing/checkout",
        headers=headers(teen["access_token"]),
        json={"plan_key": "ai-lite"},
    )
    assert resp.status_code != 403, resp.text


# ---------------------------------------------------------------------------
# Consent lifecycle: manage token, revoke, provider 503s
# ---------------------------------------------------------------------------


async def test_parental_consent_lifecycle_and_revoke(client, session_factory) -> None:
    await _seed_plans(session_factory)
    teen = await _register(client, country="GB", dob="2010-01-01", phone_local="07911123453")
    token = teen["access_token"]
    req = await client.post(
        "/api/v1/auth/me/parental-consent/request",
        headers=headers(token),
        json={"parent_name": "Pat Parent", "parent_email": "pat@example.com"},
    )
    assert req.status_code == 201, req.text
    manage_token = req.json()["manage_token"]

    manage = await client.get(f"/api/v1/auth/parental-consent/manage?token={manage_token}")
    assert manage.status_code == 200, manage.text
    assert manage.json()["status"] == "pending"
    assert manage.json()["teen_first_name"] == "Age"

    # No Yoti keys in the test env: the parent verify start is an honest 503.
    start = await client.post(
        "/api/v1/auth/parental-consent/manage/verify", json={"token": manage_token}
    )
    assert start.status_code == 503, start.text

    revoked = await client.post(
        "/api/v1/auth/parental-consent/manage/revoke", json={"token": manage_token}
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "revoked"

    # A revoked consent cannot be verified afterwards.
    again = await client.post(
        "/api/v1/auth/parental-consent/manage/verify", json={"token": manage_token}
    )
    assert again.status_code == 409, again.text

    # Wrong token -> 404, never a metadata leak.
    wrong = await client.get("/api/v1/auth/parental-consent/manage?token=" + "x" * 40)
    assert wrong.status_code == 404, wrong.text


async def test_self_verification_and_callback_unconfigured(client) -> None:
    teen = await _register(client, country="GB", dob="2010-01-01", phone_local="07911123454")
    session_resp = await client.post(
        "/api/v1/auth/age-assurance/session",
        headers=headers(teen["access_token"]),
        json={"purpose": "self"},
    )
    assert session_resp.status_code == 503, session_resp.text

    callback = await client.post(
        "/api/v1/auth/age-assurance/callback",
        json={"provider_session_id": "no-such-session"},
    )
    assert callback.status_code == 404, callback.text


async def test_provider_callback_completes_parental_consent(client, session_factory, monkeypatch) -> None:
    await _seed_plans(session_factory)
    settings = get_settings()
    monkeypatch.setattr(settings, "AGE_ASSURANCE_PROVIDER", "yoti")
    monkeypatch.setattr(settings, "YOTI_CLIENT_SDK_ID", "test-sdk")
    monkeypatch.setattr(settings, "YOTI_CLIENT_SECRET", "test-secret")

    async def fake_create(*, purpose, threshold_age=18, transport=None):
        return {
            "provider": "Yoti",
            "provider_session_id": "sess-123",
            "client_session_token": "tok-123",
            "flow_url": "https://www.yoti.com/flow/tok-123",
        }

    async def fake_outcome(provider_session_id, *, transport=None):
        return {"over_threshold": True, "date_of_birth": None, "method": "yoti_face", "check_types": ["AGE_OVER"]}

    monkeypatch.setattr(age_verification, "create_session", fake_create)
    monkeypatch.setattr(age_verification, "fetch_outcome", fake_outcome)

    teen = await _register(client, country="GB", dob="2010-01-01", phone_local="07911123455")
    req = await client.post(
        "/api/v1/auth/me/parental-consent/request",
        headers=headers(teen["access_token"]),
        json={"parent_name": "Pat Parent", "parent_email": "pat@example.com"},
    )
    assert req.status_code == 201, req.text
    start = await client.post(
        "/api/v1/auth/parental-consent/manage/verify", json={"token": req.json()["manage_token"]}
    )
    assert start.status_code == 200, start.text
    assert start.json()["flow_url"] == "https://www.yoti.com/flow/tok-123"

    done = await client.post(
        "/api/v1/auth/age-assurance/callback", json={"provider_session_id": "sess-123"}
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"

    mine = await client.get(
        "/api/v1/auth/me/parental-consent", headers=headers(teen["access_token"])
    )
    assert mine.status_code == 200, mine.text
    assert mine.json()["consent"]["status"] == "verified"
    assert mine.json()["consent"]["verification_method"] == "yoti_face"


# ---------------------------------------------------------------------------
# Payment routing matrix + store billing honesty
# ---------------------------------------------------------------------------


async def test_payment_routes_matrix(client, monkeypatch) -> None:
    async def routes(**params):
        resp = await client.get("/api/v1/billing/payment-routes", params=params)
        assert resp.status_code == 200, resp.text
        return resp.json()["required_rail"]

    assert await routes(country_code="DE", channel="ios", goods_kind="physical") == "external_gateway"
    assert await routes(country_code="DE", channel="android", goods_kind="physical") == "external_gateway"
    assert await routes(country_code="DE", channel="ios", goods_kind="digital") == "apple_iap"
    assert await routes(country_code="DE", channel="android", goods_kind="digital") == "google_play_billing"
    assert await routes(country_code="DE", channel="web", goods_kind="digital") == "external_gateway"
    assert await routes(country_code="US", channel="ios", goods_kind="digital") == "apple_iap"
    assert await routes(country_code="US", channel="android", goods_kind="digital") == "google_play_billing"

    settings = get_settings()
    monkeypatch.setattr(settings, "APPLE_EXTERNAL_PURCHASE_US", True)
    monkeypatch.setattr(settings, "GOOGLE_PLAY_ALT_BILLING_US", True)
    assert await routes(country_code="US", channel="ios", goods_kind="digital") == "apple_external_purchase"
    assert await routes(country_code="US", channel="android", goods_kind="digital") == "google_play_alt_billing"
    # The US exceptions never leak to other storefronts.
    assert await routes(country_code="GB", channel="ios", goods_kind="digital") == "apple_iap"


async def test_store_billing_unconfigured_is_honest_503(client, session_factory) -> None:
    await _seed_plans(session_factory)
    adult = await _register(client, country="DE", dob="1990-01-01", phone_local="015123456785")
    token = adult["access_token"]

    checkout = await client.post(
        "/api/v1/billing/checkout",
        headers=headers(token),
        json={"plan_key": "ai-lite", "channel": "ios"},
    )
    assert checkout.status_code == 503, checkout.text

    verify = await client.post(
        "/api/v1/billing/store/apple/verify",
        headers=headers(token),
        json={"plan_key": "ai-lite", "credential": "x" * 32},
    )
    assert verify.status_code == 503, verify.text

    unknown = await client.post(
        "/api/v1/billing/store/samsung/verify",
        headers=headers(token),
        json={"plan_key": "ai-lite", "credential": "x" * 32},
    )
    assert unknown.status_code == 404, unknown.text


async def test_store_verify_grants_once_with_mocked_store(client, session_factory, monkeypatch) -> None:
    await _seed_plans(session_factory)
    adult = await _register(client, country="DE", dob="1990-01-01", phone_local="015123456786")
    token = adult["access_token"]

    async def fake_verify(store, credential, product_id, *, transport=None):
        assert (store, product_id) == ("google_play", "ai-lite")
        return {"valid": True, "transaction_reference": "txn-abc", "expires_at": None}

    monkeypatch.setattr(store_billing, "verify_store_purchase", fake_verify)

    first = await client.post(
        "/api/v1/billing/store/google_play/verify",
        headers=headers(token),
        json={"plan_key": "ai-lite", "credential": "purchase-token-123"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["applied"] is True

    # Replay: same transaction reference -> idempotent no-op, no double grant.
    second = await client.post(
        "/api/v1/billing/store/google_play/verify",
        headers=headers(token),
        json={"plan_key": "ai-lite", "credential": "purchase-token-123"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["applied"] is False


# ---------------------------------------------------------------------------
# Provider adapters with mock transports (Yoti / Play / Apple)
# ---------------------------------------------------------------------------


def _yoti_settings(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "AGE_ASSURANCE_PROVIDER", "yoti")
    monkeypatch.setattr(settings, "YOTI_CLIENT_SDK_ID", "test-sdk")
    monkeypatch.setattr(settings, "YOTI_CLIENT_SECRET", "test-secret")


async def test_yoti_adapter_over_mock_transport(monkeypatch) -> None:
    _yoti_settings(monkeypatch)
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        if request.method == "POST":
            body = json.loads(request.content)
            seen["body"] = body
            return httpx.Response(200, json={"session_id": "s-1", "client_session_token": "ct-1"})
        return httpx.Response(
            200,
            json={
                "outcome": {
                    "completed_checks": [
                        {"type": "AGE_OVER", "result": "SUCCESS"},
                        {"type": "LIVENESS", "result": "SUCCESS"},
                    ]
                }
            },
        )

    transport = httpx.MockTransport(handler)
    created = await age_verification.create_session(purpose="parental", transport=transport)
    assert created["provider_session_id"] == "s-1"
    assert created["flow_url"] == "https://www.yoti.com/flow/ct-1"
    checks = seen["body"]["desired_scenarios"]["requested_checks"]
    assert {"type": "AGE_OVER", "config": {"age_threshold": 18}} in checks

    outcome = await age_verification.fetch_outcome("s-1", transport=transport)
    assert outcome["over_threshold"] is True
    assert outcome["method"] == "yoti_face"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


async def test_apple_jws_verification(monkeypatch) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = Name([NameAttribute(NameOID.COMMON_NAME, "Test Leaf")])
    now = datetime.now(timezone.utc)
    certificate = (
        CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(1001)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    settings = get_settings()
    monkeypatch.setattr(settings, "APPLE_BUNDLE_ID", "com.example.tradefair")
    monkeypatch.setattr(settings, "APPLE_IAP_KEY_ID", "KEY123")
    monkeypatch.setattr(settings, "APPLE_IAP_ISSUER_ID", "ISSUER123")
    monkeypatch.setattr(
        settings,
        "APPLE_IAP_PRIVATE_KEY",
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode(),
    )

    header = {"alg": "ES256", "typ": "JWT", "x5c": [base64.b64encode(certificate.public_bytes(serialization.Encoding.DER)).decode()]}
    payload = {
        "bundleId": "com.example.tradefair",
        "productId": "ai-lite",
        "transactionId": "2000000123",
        "expiresDate": 1893456000000,
    }
    head_b64 = _b64url(json.dumps(header).encode())
    body_b64 = _b64url(json.dumps(payload).encode())
    signature = key.sign(f"{head_b64}.{body_b64}".encode(), ec.ECDSA(hashes.SHA256()))
    jws = f"{head_b64}.{body_b64}.{_b64url(signature)}"

    result = store_billing._verify_apple_jws(jws, "ai-lite")
    assert result["valid"] is True
    assert result["transaction_reference"] == "2000000123"

    with pytest.raises(store_billing.StorePurchaseInvalid):
        store_billing._verify_apple_jws(jws, "ai-max")


async def test_play_verification_over_mock_transport(tmp_path, monkeypatch) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    sa_path = tmp_path / "sa.json"
    sa_path.write_text(
        json.dumps({"client_email": "svc@example.iam.gserviceaccount.com", "private_key": pem})
    )
    settings = get_settings()
    monkeypatch.setattr(settings, "GOOGLE_PLAY_PACKAGE_NAME", "com.example.tradefair")
    monkeypatch.setattr(settings, "GOOGLE_PLAY_SERVICE_ACCOUNT_JSON", str(sa_path))
    store_billing._play_token_cache.clear()

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2.googleapis.com" in str(request.url):
            return httpx.Response(200, json={"access_token": "ya29.test", "expires_in": 3600})
        assert request.headers.get("Authorization") == "Bearer ya29.test"
        return httpx.Response(
            200,
            json={
                "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE",
                "lineItems": [
                    {"productId": "ai-lite", "expiryTime": "2027-01-01T00:00:00Z"}
                ],
            },
        )

    transport = httpx.MockTransport(handler)
    result = await store_billing.verify_store_purchase(
        "google_play", "purchase-token-xyz", "ai-lite", transport=transport
    )
    assert result["valid"] is True
    assert result["transaction_reference"] == hashlib.sha256(b"purchase-token-xyz").hexdigest()[:40]

    with pytest.raises(store_billing.StorePurchaseInvalid):
        await store_billing.verify_store_purchase(
            "google_play", "purchase-token-xyz", "ai-max", transport=transport
        )


# ---------------------------------------------------------------------------
# Guardian verifications live in their own table — never colliding with an
# adult's self age verification or with any user account row.
# ---------------------------------------------------------------------------


def _mock_provider(monkeypatch, *, session_id: str, over: bool) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "AGE_ASSURANCE_PROVIDER", "yoti")
    monkeypatch.setattr(settings, "YOTI_CLIENT_SDK_ID", "test-sdk")
    monkeypatch.setattr(settings, "YOTI_CLIENT_SECRET", "test-secret")

    async def fake_create(*, purpose, threshold_age=18, transport=None):
        return {
            "provider": "Yoti",
            "provider_session_id": session_id,
            "client_session_token": "tok-x",
            "flow_url": "https://www.yoti.com/flow/tok-x",
        }

    async def fake_outcome(provider_session_id, *, transport=None):
        return {
            "over_threshold": over,
            "date_of_birth": None,
            "method": "yoti_face",
            "check_types": ["AGE_OVER"] if over else ["AGE_UNDER"],
        }

    monkeypatch.setattr(age_verification, "create_session", fake_create)
    monkeypatch.setattr(age_verification, "fetch_outcome", fake_outcome)


async def _count(session_factory, model) -> int:
    async with session_factory() as db:
        return int(await db.scalar(select(func.count()).select_from(model)) or 0)


async def test_guardian_verification_own_table_no_collisions(
    client, session_factory, monkeypatch
) -> None:
    await _seed_plans(session_factory)
    _mock_provider(monkeypatch, session_id="sess-guard1", over=True)

    # A pre-existing adult account that happens to share the guardian's email:
    # the guardian flow must never touch this row.
    decoy = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": "015123456790",
            "email": "pat@example.com",
            "full_name": "Pat Adult",
            "password": "StrongPassword123",
            "country_code": "DE",
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert decoy.status_code == 201, decoy.text
    decoy_id = decoy.json()["user"]["id"]

    teen = await _register(client, country="GB", dob="2010-01-01", phone_local="07911123460")
    users_before = await _count(session_factory, User)

    req = await client.post(
        "/api/v1/auth/me/parental-consent/request",
        headers=headers(teen["access_token"]),
        json={"parent_name": "Pat Parent", "parent_email": "pat@example.com"},
    )
    assert req.status_code == 201, req.text
    start = await client.post(
        "/api/v1/auth/parental-consent/manage/verify", json={"token": req.json()["manage_token"]}
    )
    assert start.status_code == 200, start.text

    done = await client.post(
        "/api/v1/auth/age-assurance/callback", json={"provider_session_id": "sess-guard1"}
    )
    assert done.status_code == 200, done.text
    assert done.json() == {"status": "completed", "purpose": "parental"}

    async with session_factory() as db:
        guardian_rows = list(
            (await db.scalars(select(GuardianVerification))).all()
        )
        assert len(guardian_rows) == 1
        row = guardian_rows[0]
        assert row.status == "completed"
        assert row.method == "yoti_face"
        assert row.verified_at is not None
        assert row.provider_session_id == "sess-guard1"

        # The self-verification table stayed empty: no collision possible.
        assert await _count(session_factory, AgeVerificationSession) == 0

        teen_row = await db.get(User, teen["user"]["id"])
        assert teen_row is not None and teen_row.age_verified_at is None
        decoy_row = await db.get(User, decoy_id)
        assert decoy_row is not None and decoy_row.age_verified_at is None

    # No guardian account was created along the way.
    assert await _count(session_factory, User) == users_before

    # Callback replay is a no-op in the guardian ledger too.
    replay = await client.post(
        "/api/v1/auth/age-assurance/callback", json={"provider_session_id": "sess-guard1"}
    )
    assert replay.json() == {"status": "completed", "purpose": "parental"}


async def test_self_verification_writes_only_self_table(
    client, session_factory, monkeypatch
) -> None:
    _mock_provider(monkeypatch, session_id="sess-self-1", over=True)
    adult = await _register(client, country="DE", dob="1990-01-01", phone_local="015123456791")

    start = await client.post(
        "/api/v1/auth/age-assurance/session",
        headers=headers(adult["access_token"]),
        json={"purpose": "self"},
    )
    assert start.status_code == 200, start.text

    done = await client.post(
        "/api/v1/auth/age-assurance/callback", json={"provider_session_id": "sess-self-1"}
    )
    assert done.json() == {"status": "completed", "purpose": "self"}

    async with session_factory() as db:
        rows = list((await db.scalars(select(AgeVerificationSession))).all())
        assert len(rows) == 1
        assert rows[0].purpose == "self"
        user = await db.get(User, adult["user"]["id"])
        assert user is not None and user.age_verified_at is not None
    assert await _count(session_factory, GuardianVerification) == 0


async def test_manual_review_writes_guardian_ledger_row(client, session_factory) -> None:
    teen = await _register(client, country="GB", dob="2010-01-01", phone_local="07911123461")
    req = await client.post(
        "/api/v1/auth/me/parental-consent/request",
        headers=headers(teen["access_token"]),
        json={"parent_name": "Pat Parent", "parent_email": "pat@example.com"},
    )
    assert req.status_code == 201, req.text
    consent_id = req.json()["id"]

    admin = await _admin_token(client, session_factory)
    verified = await client.post(
        f"/api/v1/admin/parental-consents/{consent_id}/verify", headers=headers(admin)
    )
    assert verified.status_code == 200, verified.text

    async with session_factory() as db:
        rows = list((await db.scalars(select(GuardianVerification))).all())
        assert len(rows) == 1
        assert rows[0].provider == "manual"
        assert rows[0].method == "manual_review"
        assert rows[0].status == "completed"
        assert rows[0].provider_session_id is None
        assert rows[0].consent_id == consent_id
    assert await _count(session_factory, AgeVerificationSession) == 0


async def test_guardian_failed_outcome_grants_nothing(
    client, session_factory, monkeypatch
) -> None:
    _mock_provider(monkeypatch, session_id="sess-g-fail", over=False)
    teen = await _register(client, country="GB", dob="2010-01-01", phone_local="07911123462")
    req = await client.post(
        "/api/v1/auth/me/parental-consent/request",
        headers=headers(teen["access_token"]),
        json={"parent_name": "Pat Parent", "parent_email": "pat@example.com"},
    )
    assert req.status_code == 201, req.text
    start = await client.post(
        "/api/v1/auth/parental-consent/manage/verify", json={"token": req.json()["manage_token"]}
    )
    assert start.status_code == 200, start.text

    done = await client.post(
        "/api/v1/auth/age-assurance/callback", json={"provider_session_id": "sess-g-fail"}
    )
    assert done.json()["status"] == "failed"

    async with session_factory() as db:
        rows = list((await db.scalars(select(GuardianVerification))).all())
        assert len(rows) == 1 and rows[0].status == "failed"
        consent = await db.get(ParentalConsent, req.json()["id"])
        assert consent is not None and consent.status == "pending"
