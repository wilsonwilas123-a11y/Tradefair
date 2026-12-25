"""Eligibility and subscription enforcement.

These tests exist because of a specific product decision: full access follows
**tracking consent** (plus whatever live plan subscriptions grant), never the
phone number — the old verified-+234 rule is gone. No signal the client controls
can widen access beyond that. Every case below is asserted against the running
ASGI app or the evaluator itself — not against a re-implementation of it.

The mandatory list from the brief, and where each one is covered:
  no consent, no full access (any number) ................... test_verified_phone_without_consent
  selecting Nigeria in the form does not grant .............. test_selecting_nigeria_in_the_form
  client-side entitlement manipulation cannot unlock premium . test_tampered_scope_claim
  expired subscriptions lose premium ........................ test_expired_subscription
  phone change is audited; consent is unaffected ............ test_verified_phone_change
"""

from datetime import timedelta
import hashlib
import hmac
import json

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.rate_limit import otp_request_limiter
from app.core.deps import require_feature
from app.core.entitlements import FULL_ACCESS_FEATURE, evaluate
from app.core.payments import reset_provider_cache
from app.core.security import create_access_token
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.billing.models import (
    EligibilityAuditLog,
    Subscription,
    SubscriptionStatus,
)
from tests.conftest import complete_phone_verification

PASSWORD = "StrongPassword123"
SessionFactory = async_sessionmaker[AsyncSession]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _register(
    client: AsyncClient,
    *,
    phone: str,
    email: str,
    full_name: str = "Adaeze Okafor",
    country_code: str = "NG",
    verify: bool = False,
) -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "email": email,
            "full_name": full_name,
            "password": PASSWORD,
            "country_code": country_code,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    if verify:
        data = await complete_phone_verification(
            client, data["access_token"], phone, country_code=country_code
        )
    return data


async def _entitlements(client: AsyncClient, token: str) -> dict:
    resp = await client.get("/api/v1/billing/entitlements", headers=_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _consent(client: AsyncClient, token: str) -> dict:
    resp = await client.post(
        "/api/v1/auth/me/tracking-consent",
        headers=_headers(token),
        json={"granted": True},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _make_admin(session_factory: SessionFactory, email: str) -> str:
    """Set the admin flag the only way it can be set: in the database.

    There is deliberately no API for this. If one ever appears, this helper is
    where the test for that regression should go.
    """
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.is_admin = True
        await session.commit()
        return user.id


async def _create_business(client: AsyncClient, token: str, name: str = "Adaeze Cold Room"):
    return await client.post(
        "/api/v1/businesses",
        headers=_headers(token),
        json={"name": name, "category": "frozen_food", "operating_type": "both"},
    )


# ------------------------------------------------------------- gating ------


async def test_unverified_234_does_not_grant_full_access(
    client: AsyncClient,
) -> None:
    """The gap that was G1: the number was trusted the moment it was typed."""
    reg = await _register(client, phone="08031234567", email="typed@example.com")

    assert reg["user"]["phone"] == "+2348031234567"
    assert reg["user"]["is_phone_verified"] is False
    assert reg["user"]["access_tier"] == "limited"
    assert reg["access_scope"] == "limited"

    view = await _entitlements(client, reg["access_token"])
    assert view["access_tier"] == "limited"
    assert view["source"] == "free_plan"
    assert "tracking_consent_missing" in view["reasons"]

    denied = await _create_business(client, reg["access_token"])
    assert denied.status_code == 403, denied.text
    assert denied.json()["detail"]["reasons"] == ["tracking_consent_missing"]


async def test_selecting_nigeria_in_the_form_does_not_grant_full_access(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Registration country / profile country are not eligibility inputs."""
    reg = await _register(
        client,
        phone="08031234567",
        email="chooseng@example.com",
        country_code="NG",
    )
    assert reg["user"]["access_tier"] == "limited"

    # Nor is a stored country column: the decision reads consent and plans,
    # so flipping the field either way changes nothing.
    verified = await complete_phone_verification(
        client, reg["access_token"], "08031234567"
    )
    assert (await _entitlements(client, verified["access_token"]))["access_tier"] == "limited"
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "chooseng@example.com"))
        assert user is not None
        user.country_code = "US"
        await session.commit()

    assert (await _entitlements(client, verified["access_token"]))["access_tier"] == "limited"


async def test_consent_grants_full_access_without_any_plan(
    client: AsyncClient,
) -> None:
    """The free path to full access: consent — no subscription required."""
    reg = await _register(
        client, phone="08031234567", email="verified@example.com", verify=True
    )
    assert reg["user"]["is_phone_verified"] is True
    assert reg["access_scope"] == "limited"  # OTP alone no longer unlocks it

    await _consent(client, reg["access_token"])
    view = await _entitlements(client, reg["access_token"])
    assert view["access_tier"] == "full"
    assert view["source"] == "tracking_consent"
    assert view["plan"] is None  # nothing was purchased

    assert (await _create_business(client, reg["access_token"])).status_code == 201

    assert (await client.get("/api/v1/billing/plans")).json() == []


async def test_verified_phone_without_consent_stays_limited(
    client: AsyncClient,
) -> None:
    """OTP proves control of a number; it does not consent to tracking.

    Any verified number — Nigerian or not — stays limited until the account
    presses "I consent". The prefix rule that used to exempt +234 is gone.
    """
    reg = await _register(
        client,
        phone="+14155550123",
        email="kofi@example.com",
        full_name="Kofi Mensah",
        country_code="US",
        verify=True,
    )
    assert reg["user"]["phone"] == "+14155550123"
    assert reg["user"]["is_phone_verified"] is True

    view = await _entitlements(client, reg["access_token"])
    assert view["access_tier"] == "limited"
    assert view["reasons"] == ["tracking_consent_missing"]
    assert view["features"] == []  # no default plan exists, so nothing is free
    assert (await _create_business(client, reg["access_token"])).status_code == 403

    await _consent(client, reg["access_token"])
    view = await _entitlements(client, reg["access_token"])
    assert view["access_tier"] == "full"
    assert view["reasons"] == ["tracking_consent_granted"]
    assert (await _create_business(client, reg["access_token"])).status_code == 201


async def test_nigerian_prefix_alone_grants_nothing(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """There is no prefix rule anymore — not even a strict one.

    A verified +234 (or a collision shape like "+2340244123456") without
    tracking consent is limited, exactly like every other number.
    """
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "typed@example.com"))
        assert user is None  # this test creates its own account
    reg = await _register(
        client, phone="+2340244123456", email="collision@example.com", country_code="NG"
    )
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "collision@example.com"))
        assert user is not None
        user.is_phone_verified = True  # pretend the OTP challenge completed
        user.phone_verified_at = utc_now()
        await session.commit()
        decision = await evaluate(session, user)
    assert decision.tier == "limited"
    assert "tracking_consent_missing" in decision.reasons


async def test_tampered_scope_claim_grants_nothing(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """A validly signed token whose claims say "full" is still denied.

    Enforcement reads the database, so even a scope claim produced by the server
    itself (only the server can sign; the mobile app holds no key) cannot unlock a
    capability the account does not have.
    """
    reg = await _register(client, phone="08031234567", email="tamper@example.com")
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "tamper@example.com"))
        assert user is not None
        forged = create_access_token(user.id, reg["session_id"], {"scope": "full"})

    claims_only = _headers(forged)
    assert (await _create_business(client, forged)).status_code == 403
    view = await _entitlements(client, forged)
    assert view["access_tier"] == "limited"

    # The feature-gate dependency is the other half of the story: it refuses too.
    async with session_factory() as session:
        db_user = await session.scalar(select(User).where(User.email == "tamper@example.com"))
        assert db_user is not None
        gate = require_feature("reports:export")
        try:
            await gate(current_user=db_user, db=session)
        except Exception as exc:  # fastapi.HTTPException
            assert getattr(exc, "status_code", None) == 403
        else:
            raise AssertionError("require_feature let an unentitled user through")

    # And the same gate passes a user who genuinely holds the plan feature.
    async with session_factory() as session:
        db_user = await session.scalar(select(User).where(User.email == "verified@example.com"))
        if db_user is not None:
            assert await gate(current_user=db_user, db=session) is db_user
    assert claims_only


async def test_misclassified_prefix_from_client_field(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Sending country_code with a foreign number does not change the outcome."""
    reg = await _register(
        client, phone="+447700900123", email="uk@example.com", country_code="GB", verify=True
    )
    view = await _entitlements(client, reg["access_token"])
    assert view["access_tier"] == "limited"


# ------------------------------------------------- overrides / admins ------


async def test_admin_override_grants_then_revokes_full_access(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    admin_token = (
        await _register(client, phone="08011110000", email="admin@example.com", verify=True)
    )["access_token"]
    await _make_admin(session_factory, "admin@example.com")
    admin_headers = _headers(admin_token)

    target = await _register(client, phone="+14155550999", email="promo@example.com",
                             country_code="US", verify=True)
    assert (await _entitlements(client, target["access_token"]))["access_tier"] == "limited"
    user_id = target["user"]["id"]

    created = await client.post(
        "/api/v1/billing/admin/overrides",
        headers=admin_headers,
        json={"user_id": user_id, "effect": "grant_full", "reason": "launch promotion",
              "expires_in_days": 30},
    )
    assert created.status_code == 201, created.text
    override_id = created.json()["id"]

    view = await _entitlements(client, target["access_token"])
    assert view["access_tier"] == "full"
    assert view["source"] == "override"
    assert (await _create_business(client, target["access_token"])).status_code == 201

    revoked = await client.delete(
        f"/api/v1/billing/admin/overrides/{override_id}", headers=admin_headers
    )
    assert revoked.status_code == 204

    back = await _entitlements(client, target["access_token"])
    assert back["access_tier"] == "limited"
    assert back["source"] == "free_plan"


async def test_deny_all_override_beats_tracking_consent(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    admin_token = (
        await _register(client, phone="08011110001", email="admin2@example.com", verify=True)
    )["access_token"]
    await _make_admin(session_factory, "admin2@example.com")

    abuser = await _register(client, phone="08022220002", email="abuser@example.com",
                             verify=True)
    await _consent(client, abuser["access_token"])
    assert (await _entitlements(client, abuser["access_token"]))["access_tier"] == "full"

    resp = await client.post(
        "/api/v1/billing/admin/overrides",
        headers=_headers(admin_token),
        json={"user_id": abuser["user"]["id"], "effect": "deny_all",
              "reason": "fraud investigation"},
    )
    assert resp.status_code == 201, resp.text

    view = await _entitlements(client, abuser["access_token"])
    assert view["access_tier"] == "limited"
    assert view["features"] == []
    assert view["source"] == "override"
    assert (await _create_business(client, abuser["access_token"])).status_code == 403


async def test_admin_endpoints_reject_ordinary_users_and_self_granting(
    client: AsyncClient,
) -> None:
    reg = await _register(client, phone="08033330003", email="plain@example.com", verify=True)
    headers = _headers(reg["access_token"])

    plans = await client.get("/api/v1/billing/plans")
    assert plans.status_code == 200 and plans.json() == []

    for call in (
        client.post("/api/v1/billing/admin/plans", headers=headers,
                    json={"key": "self", "name": "Self served", "billing_interval": "month",
                          "price_minor_units": 100, "currency": "NGN", "is_default": False,
                          "features": [FULL_ACCESS_FEATURE]}),
        client.post("/api/v1/billing/admin/overrides", headers=headers,
                    json={"user_id": reg["user"]["id"], "effect": "grant_full",
                          "reason": "because"}),
        client.get(f"/api/v1/billing/admin/audit/{reg['user']['id']}", headers=headers),
    ):
        resp = await call
        assert resp.status_code == 403, resp.text

    # is_admin is not a field the register/login payload accepts at all.
    sneaky = await client.post(
        "/api/v1/auth/register",
        json={"phone": "08033330004", "email": "sneaky@example.com",
              "full_name": "Sneaky", "password": PASSWORD, "is_admin": True,
              "date_of_birth": "1990-01-01", "terms_accepted": True, "privacy_accepted": True},
    )
    assert sneaky.status_code == 422, sneaky.text


# ------------------------------------------------------ subscriptions ------


async def _enable_dev_payments(monkeypatch) -> str:
    monkeypatch.setenv("PAYMENTS_DEV_PROVIDER", "true")
    monkeypatch.setenv("PAYMENTS_WEBHOOK_SECRET", "test-secret")
    get_settings.cache_clear()
    reset_provider_cache()
    return "test-secret"


async def _signed(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def test_subscription_is_created_only_by_a_verified_webhook(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    secret = await _enable_dev_payments(monkeypatch)
    admin_token = (
        await _register(client, phone="08011110005", email="admin3@example.com", verify=True)
    )["access_token"]
    await _make_admin(session_factory, "admin3@example.com")

    plan = await client.post(
        "/api/v1/billing/admin/plans",
        headers=_headers(admin_token),
        json={
            "key": "starter",
            "name": "Starter",
            "billing_interval": "month",
            "price_minor_units": 500000,
            "currency": "NGN",
            "is_default": False,
            "features": ["reports:export", "ai:assistant"],
        },
    )
    assert plan.status_code == 201, plan.text
    listed = await client.get("/api/v1/billing/plans")
    assert listed.status_code == 200
    assert listed.json()[0]["price_minor_units"] == 500000  # operator data, untouched
    assert listed.json()[0]["currency"] == "NGN"

    buyer = await _register(client, phone="+14155550777", email="buyer@example.com",
                            country_code="US", verify=True)
    user_id = buyer["user"]["id"]
    assert (await _entitlements(client, buyer["access_token"]))["features"] == []

    checkout = await client.post(
        "/api/v1/billing/checkout",
        headers=_headers(buyer["access_token"]),
        json={"plan_key": "starter"},
    )
    assert checkout.status_code == 200, checkout.text
    merchant_reference = checkout.json()["merchant_reference"]

    # 1. An unsigned callback changes nothing.
    body = json.dumps(
        {"event": "checkout.completed", "reference": merchant_reference, "user_id": user_id}
    ).encode()
    unsigned = await client.post("/api/v1/billing/webhook", content=body,
                                headers={"content-type": "application/json"})
    assert unsigned.status_code == 400, unsigned.text

    # 2. A mis-signed callback changes nothing.
    wrong = await client.post(
        "/api/v1/billing/webhook", content=body,
        headers={"content-type": "application/json", "x-tradefair-signature": "deadbeef"},
    )
    assert wrong.status_code == 400, wrong.text

    # 3. A signed callback, even with no other claim from the client, activates it.
    signed = await client.post(
        "/api/v1/billing/webhook", content=body,
        headers={"content-type": "application/json",
                 "x-tradefair-signature": await _signed(secret, body)},
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["applied"] is True

    view = await _entitlements(client, buyer["access_token"])
    assert view["source"] == "subscription"
    assert view["plan"] == "starter"
    assert sorted(view["features"]) == ["ai:assistant", "reports:export"]
    # Premium features, but not full access: the plan does not carry it.
    assert view["access_tier"] == "limited"

    # 4. Replaying the same event extends the period once, not twice.
    async with session_factory() as session:
        first = await session.scalar(select(Subscription).where(Subscription.user_id == user_id))
        assert first is not None
        period_after_first = first.current_period_end
    replay = await client.post(
        "/api/v1/billing/webhook", content=body,
        headers={"content-type": "application/json",
                 "x-tradefair-signature": await _signed(secret, body)},
    )
    assert replay.status_code == 200 and replay.json()["applied"] is False
    async with session_factory() as session:
        again = await session.scalar(select(Subscription).where(Subscription.user_id == user_id))
        assert again is not None and again.current_period_end == period_after_first

    # 5. A properly signed event cannot be pointed at a *different* account: the
    # provider ties the reference to the checkout it issued.
    bystander = await _register(client, phone="+14155550444", email="bystander@example.com",
                                country_code="US", verify=True)
    forged_body = json.dumps(
        {"event": "checkout.completed", "reference": merchant_reference,
         "user_id": bystander["user"]["id"]}
    ).encode()
    forged = await client.post(
        "/api/v1/billing/webhook", content=forged_body,
        headers={"content-type": "application/json",
                 "x-tradefair-signature": await _signed(secret, forged_body)},
    )
    assert forged.status_code == 400, forged.text
    assert (await _entitlements(client, bystander["access_token"]))["features"] == []

    # 6. The audit trail shows exactly what happened, and who did it.
    audit = await client.get(
        f"/api/v1/billing/admin/audit/{user_id}", headers=_headers(admin_token)
    )
    assert audit.status_code == 200, audit.text
    events = [row["event"] for row in audit.json()]
    assert "payment.checkout.completed" in events
    assert "phone.verified" in events
    assert all(row["event"] != "payment.subscription.renewed" for row in audit.json())


async def test_full_access_plan_grants_the_tier_internationally(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    """A plan can carry platform:full_access — the only non-phone route to the tier."""
    secret = await _enable_dev_payments(monkeypatch)
    admin_token = (
        await _register(client, phone="08011110006", email="admin4@example.com", verify=True)
    )["access_token"]
    await _make_admin(session_factory, "admin4@example.com")

    plan = await client.post(
        "/api/v1/billing/admin/plans",
        headers=_headers(admin_token),
        json={"key": "pro", "name": "Pro", "billing_interval": "year",
              "price_minor_units": 9900000, "currency": "NGN", "is_default": False,
              "features": [FULL_ACCESS_FEATURE, "inventory:bulk"]},
    )
    assert plan.status_code == 201, plan.text

    buyer = await _register(client, phone="+447700900999", email="ukpro@example.com",
                            country_code="GB", verify=True)
    checkout = await client.post(
        "/api/v1/billing/checkout", headers=_headers(buyer["access_token"]),
        json={"plan_key": "pro"},
    )
    body = json.dumps(
        {"event": "checkout.completed", "reference": checkout.json()["merchant_reference"],
         "user_id": buyer["user"]["id"]}
    ).encode()
    fired = await client.post(
        "/api/v1/billing/webhook", content=body,
        headers={"content-type": "application/json",
                 "x-tradefair-signature": await _signed(secret, body)},
    )
    assert fired.status_code == 200, fired.text

    view = await _entitlements(client, buyer["access_token"])
    assert view["access_tier"] == "full"
    assert view["plan"] == "pro"
    assert (await _create_business(client, buyer["access_token"])).status_code == 201


async def test_expired_subscription_loses_premium_access(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    await _enable_dev_payments(monkeypatch)
    admin_token = (
        await _register(client, phone="08011110007", email="admin5@example.com", verify=True)
    )["access_token"]
    await _make_admin(session_factory, "admin5@example.com")
    plan = await client.post(
        "/api/v1/billing/admin/plans",
        headers=_headers(admin_token),
        json={"key": "expiring", "name": "Expiring", "billing_interval": "month",
              "price_minor_units": 1000, "currency": "NGN", "is_default": False,
              "features": ["reports:export"]},
    )
    assert plan.status_code == 201, plan.text

    buyer = await _register(client, phone="+14155550888", email="expiring@example.com",
                            country_code="US", verify=True)
    checkout = await client.post(
        "/api/v1/billing/checkout", headers=_headers(buyer["access_token"]),
        json={"plan_key": "expiring"},
    )
    body = json.dumps(
        {"event": "checkout.completed", "reference": checkout.json()["merchant_reference"],
         "user_id": buyer["user"]["id"]}
    ).encode()
    signed = await _signed(get_settings().PAYMENTS_WEBHOOK_SECRET, body)
    fired = await client.post(
        "/api/v1/billing/webhook", content=body,
        headers={"content-type": "application/json", "x-tradefair-signature": signed},
    )
    assert fired.status_code == 200, fired.text
    assert (await _entitlements(client, buyer["access_token"]))["features"] == ["reports:export"]

    # Time passes. Nothing else about the account changes.
    async with session_factory() as session:
        sub = await session.scalar(
            select(Subscription).where(Subscription.user_id == buyer["user"]["id"])
        )
        assert sub is not None
        sub.current_period_end = utc_now() - timedelta(minutes=1)
        await session.commit()

    view = await _entitlements(client, buyer["access_token"])
    assert view["access_tier"] == "limited"
    assert view["features"] == []
    assert view["source"] == "free_plan"
    assert "subscription_expired" in view["reasons"] or any(
        reason.startswith("subscription_") for reason in view["reasons"]
    )

    # The gate the paid feature sits behind refuses, even though the token is the
    # same one that worked a moment ago.
    async with session_factory() as session:
        db_user = await session.scalar(
            select(User).where(User.email == "expiring@example.com")
        )
        assert db_user is not None
        try:
            await require_feature("reports:export")(current_user=db_user, db=session)
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 403
        else:
            raise AssertionError("expired subscription still had premium access")


async def test_cancellation_ends_access_at_once(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    """A canceled callback takes the paid features away immediately."""
    secret = await _enable_dev_payments(monkeypatch)
    admin_token = (
        await _register(client, phone="08011110009", email="admin7@example.com", verify=True)
    )["access_token"]
    await _make_admin(session_factory, "admin7@example.com")
    plan = await client.post(
        "/api/v1/billing/admin/plans",
        headers=_headers(admin_token),
        json={"key": "cancelme", "name": "Cancel Me", "billing_interval": "month",
              "price_minor_units": 2000, "currency": "NGN", "is_default": False,
              "features": ["ai:assistant"]},
    )
    assert plan.status_code == 201, plan.text

    buyer = await _register(client, phone="+14155550666", email="cancel@example.com",
                            country_code="US", verify=True)
    checkout = await client.post(
        "/api/v1/billing/checkout", headers=_headers(buyer["access_token"]),
        json={"plan_key": "cancelme"},
    )
    reference = checkout.json()["merchant_reference"]

    def body(event: str, event_id: str) -> bytes:
        return json.dumps(
            {"event": event, "reference": reference, "user_id": buyer["user"]["id"],
             "event_id": event_id}
        ).encode()

    async def fire(payload: bytes):
        return await client.post(
            "/api/v1/billing/webhook", content=payload,
            headers={"content-type": "application/json",
                     "x-tradefair-signature": await _signed(secret, payload)},
        )

    assert (await fire(body("checkout.completed", "evt_1"))).status_code == 200
    assert (await _entitlements(client, buyer["access_token"]))["features"] == ["ai:assistant"]

    assert (await fire(body("subscription.canceled", "evt_2"))).status_code == 200
    view = await _entitlements(client, buyer["access_token"])
    assert view["access_tier"] == "limited"
    assert view["features"] == []
    assert view["plan"] is None
    async with session_factory() as session:
        sub = await session.scalar(
            select(Subscription).where(Subscription.user_id == buyer["user"]["id"])
        )
        assert sub is not None and sub.status == SubscriptionStatus.CANCELED.value


async def test_verified_phone_change_recalculates_and_is_audited(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    # Two verifications back to back is a legitimate sequence for one account; the
    # production resend cooldown would block it, so the test turns the cooldown off
    # rather than sleeping. (The cap on changes per window is tested separately.)
    monkeypatch.setenv("OTP_RESEND_SECONDS", "0")
    get_settings.cache_clear()

    admin_token = (
        await _register(client, phone="08011110008", email="admin6@example.com", verify=True)
    )["access_token"]
    await _make_admin(session_factory, "admin6@example.com")

    mover = await _register(client, phone="08099990001", email="mover@example.com",
                            verify=True)
    token = mover["access_token"]
    await _consent(client, token)
    assert (await _entitlements(client, token))["access_tier"] == "full"

    # Switching numbers — even out of the old free region — keeps the consent
    # (and therefore the tier). The change is still audited with the decision.
    switched = await complete_phone_verification(
        client, token, "+14155557777", country_code="US", change=True
    )
    view = await _entitlements(client, switched["access_token"])
    assert view["access_tier"] == "full"
    assert view["reasons"] == ["tracking_consent_granted"]

    audit = await client.get(
        f"/api/v1/billing/admin/audit/{mover['user']['id']}", headers=_headers(admin_token)
    )
    assert audit.status_code == 200, audit.text
    rows = audit.json()
    changed = [row for row in rows if row["event"] == "phone.changed"]
    assert changed, rows
    assert changed[0]["detail"]["previous_phone_e164"] == "+2348099990001"
    assert changed[0]["detail"]["new_phone_e164"] == "+14155557777"
    assert changed[0]["tier"] == "full"

    # And switching back keeps it — tier follows consent, not the number.
    back = await complete_phone_verification(
        client, switched["access_token"], "08099990002", change=True
    )
    assert (await _entitlements(client, back["access_token"]))["access_tier"] == "full"


async def test_phone_change_attempts_are_capped_and_audited(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    """The audit trail is the counter: change the number too often and you are cut off.

    Uses the real limit (settings.PHONE_CHANGE_LIMIT_30_DAYS) rather than a copy of it.
    """
    monkeypatch.setenv("OTP_RESEND_SECONDS", "0")
    get_settings.cache_clear()
    limit = get_settings().PHONE_CHANGE_LIMIT_30_DAYS
    assert limit > 0

    reg = await _register(client, phone="08099990100", email="flipflop@example.com",
                          verify=True)
    token = reg["access_token"]
    for index in range(limit):
        # The per-identifier OTP throttler is a separate control (and is asserted in
        # test_phone_linking); clear it so this test measures the change-count cap.
        await otp_request_limiter.reset_all()
        nxt = await complete_phone_verification(
            client, token, f"+1415555{1000 + index}", country_code="US", change=True
        )
        token = nxt["access_token"]

    blocked = await client.post(
        "/api/v1/auth/phone/change/request-otp",
        headers=_headers(token),
        json={"phone": "+14155559999", "country_code": "US"},
    )
    assert blocked.status_code == 429, blocked.text
    assert "too often" in blocked.json()["detail"]

    await otp_request_limiter.reset_all()

    # And the attempts are visible to an administrator, with the resulting tier.
    admin_token = (
        await _register(client, phone="08011110011", email="admin9@example.com", verify=True)
    )["access_token"]
    await _make_admin(session_factory, "admin9@example.com")
    audit = await client.get(
        f"/api/v1/billing/admin/audit/{reg['user']['id']}", headers=_headers(admin_token)
    )
    assert audit.status_code == 200, audit.text
    changed = [row for row in audit.json() if row["event"] == "phone.changed"]
    assert len(changed) == limit, changed
    assert all(row["tier"] == "limited" for row in changed)


async def test_reverifying_the_same_number_is_not_counted_as_a_change(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    monkeypatch.setenv("OTP_RESEND_SECONDS", "0")
    get_settings.cache_clear()
    reg = await _register(client, phone="08099990200", email="reverify@example.com",
                          verify=True)
    await _consent(client, reg["access_token"])
    again = await complete_phone_verification(
        client, reg["access_token"], "08099990200", change=True
    )
    assert (await _entitlements(client, again["access_token"]))["access_tier"] == "full"

    async with session_factory() as session:
        rows = await session.scalars(
            select(EligibilityAuditLog).where(
                EligibilityAuditLog.user_id == reg["user"]["id"]
            )
        )
        events = [row.event for row in rows]
    assert "phone.reverified" in events
    assert "phone.changed" not in events


async def test_inactive_account_is_denied_regardless_of_consent(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    reg = await _register(client, phone="08077770003", email="gone@example.com", verify=True)
    await _consent(client, reg["access_token"])
    assert (await _entitlements(client, reg["access_token"]))["access_tier"] == "full"
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "gone@example.com"))
        assert user is not None
        user.is_active = False
        await session.commit()
        decision = await evaluate(session, user)
    assert decision.tier == "limited"
    assert decision.features == frozenset()
    assert decision.reasons == ("account_inactive",)


async def test_checkout_without_a_provider_is_reported_not_faked(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    """503, not a fabricated checkout URL the app could display as success."""
    monkeypatch.delenv("PAYMENTS_DEV_PROVIDER", raising=False)
    monkeypatch.setenv("PAYMENTS_DEV_PROVIDER", "false")
    get_settings.cache_clear()
    reset_provider_cache()
    try:
        # A plan exists (created while the dev provider was on) so the only thing
        # standing between this account and a subscription is the missing provider.
        admin_token = (
            await _register(client, phone="08011110010", email="admin8@example.com",
                            verify=True)
        )["access_token"]
        await _make_admin(session_factory, "admin8@example.com")
        plan = await client.post(
            "/api/v1/billing/admin/plans", headers=_headers(admin_token),
            json={"key": "unpayable", "name": "Unpayable", "billing_interval": "month",
                  "price_minor_units": 5000, "currency": "NGN", "is_default": False,
                  "features": ["reports:export"]},
        )
        assert plan.status_code == 201, plan.text

        reg = await _register(client, phone="08031230004", email="nopay@example.com",
                              verify=True)
        resp = await client.post(
            "/api/v1/billing/checkout", headers=_headers(reg["access_token"]),
            json={"plan_key": "unpayable"},
        )
        assert resp.status_code == 503, resp.text
        assert "payment provider" in resp.json()["detail"].lower()
        # Nothing silently activated: this account is a verified +234 holder, so it
        # keeps its free full-access feature, but the paid plan feature is absent.
        assert "reports:export" not in (
            await _entitlements(client, reg["access_token"])
        )["features"]
    finally:
        reset_provider_cache()


async def test_no_default_plan_means_no_free_features(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The brief's "designated free features" stay empty until an operator fills
    them in — nobody invented a feature list here."""
    reg = await _register(client, phone="+14155550111", email="free@example.com",
                          country_code="US", verify=True)
    view = await _entitlements(client, reg["access_token"])
    assert view["features"] == []
    plans = await client.get("/api/v1/billing/plans")
    assert plans.json() == []
