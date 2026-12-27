"""Entitlement and subscription management.

Every mutation here is either (a) performed by a platform administrator, or
(b) the result of a payment event that the provider adapter verified
cryptographically. There is no endpoint that accepts "the user paid" from a
client, and no endpoint that sets `is_admin`.
"""

from datetime import timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import store_billing
from app.core.age_policy import require_service_access
from app.core.attestation import PAYMENT_CHECKOUT_ACTION, require_attestation
from app.core.config import get_settings
from app.core.entitlements import audit as audit_entitlement, evaluate as evaluate_entitlements
from app.core.payments import VerifiedPaymentEvent
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.billing.models import (
    BillingInterval,
    EligibilityAuditLog,
    EntitlementOverride,
    PaymentEvent,
    Plan,
    PlanFeature,
    PlanStatus,
    Subscription,
    SubscriptionStatus,
)

# Calendar-rough periods. Deliberately simple and visible: a real provider
# adapter should take the period from the provider's own billing anchor.
_INTERVAL_DAYS = {BillingInterval.MONTH.value: 30, BillingInterval.YEAR.value: 365}


def _plan_or_404(plan_id: str, plan: Plan | None) -> Plan:
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
    return plan


async def list_public_plans(db: AsyncSession) -> list[dict[str, Any]]:
    """Active plans, with the features each one grants.

    Prices are shown exactly as an operator configured them; nothing is filled
    in here. A plan with no price renders as "not priced yet", which is the
    truthful state before a payment provider exists.
    """
    plans = await db.scalars(
        select(Plan).where(Plan.status == PlanStatus.ACTIVE.value).order_by(Plan.key)
    )
    out: list[dict[str, Any]] = []
    for plan in plans:
        features = await db.scalars(
            select(PlanFeature.feature_key).where(PlanFeature.plan_id == plan.id)
        )
        out.append(
            {
                "key": plan.key,
                "name": plan.name,
                "description": plan.description,
                "billing_interval": plan.billing_interval,
                "price_minor_units": plan.price_minor_units,
                "currency": plan.currency,
                "is_default": plan.is_default,
                "features": sorted(features),
            }
        )
    return out


async def create_plan(
    db: AsyncSession,
    actor: User,
    *,
    key: str,
    name: str,
    billing_interval: str,
    price_minor_units: int | None,
    currency: str | None,
    description: str | None,
    is_default: bool,
    features: list[str],
) -> Plan:
    existing = await db.scalar(select(Plan).where(Plan.key == key))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Plan key already exists.")
    if price_minor_units is not None and price_minor_units < 0:
        raise HTTPException(status_code=422, detail="Price cannot be negative.")
    if price_minor_units is not None and not currency:
        raise HTTPException(status_code=422, detail="A price requires a currency.")

    plan = Plan(
        key=key,
        name=name,
        description=description,
        billing_interval=billing_interval,
        price_minor_units=price_minor_units,
        currency=currency,
        is_default=is_default,
        status=PlanStatus.ACTIVE.value,
    )
    db.add(plan)
    await db.flush()
    for feature in dict.fromkeys(features):  # dedupe, keep order
        db.add(PlanFeature(plan_id=plan.id, feature_key=feature))
    from app.modules.admin.service import append_audit

    await append_audit(
        db,
        actor,
        action="billing_plan.created",
        entity_type="plan",
        entity_id=plan.id,
        detail={"key": key, "is_default": is_default, "feature_count": len(set(features))},
    )
    await db.commit()
    await db.refresh(plan)
    return plan


def payment_routes(country_code: str | None, channel: str, goods_kind: str) -> dict[str, Any]:
    """Which payment rail store policy allows for this purchase.

    The matrix (docs/STORE_POLICIES_AGE_PAYMENTS.md):
    - physical goods/services (orders, delivery): external gateway on
      every channel — store billing is forbidden for them;
    - digital goods on web: external gateway;
    - digital goods on android: Google Play Billing, except US
      alternative billing once enrolled;
    - digital goods on ios: Apple IAP, except the US storefront
      external-purchase exception once enabled.
    """
    settings = get_settings()
    code = (country_code or "").upper()
    if goods_kind != "digital" or channel == "web":
        rail, reason = "external_gateway", "External payment gateway (card/bank rails)."
    elif channel == "android":
        if code == "US" and settings.GOOGLE_PLAY_ALT_BILLING_US:
            rail, reason = "google_play_alt_billing", "Google Play alternative billing (US program)."
        else:
            rail, reason = "google_play_billing", "Google Play Billing (required for digital goods)."
    elif channel == "ios":
        if code == "US" and settings.APPLE_EXTERNAL_PURCHASE_US:
            rail, reason = "apple_external_purchase", "External purchase link (US storefront exception)."
        else:
            rail, reason = "apple_iap", "Apple In-App Purchase (required for digital goods)."
    else:
        rail, reason = "external_gateway", "External payment gateway (card/bank rails)."
    return {
        "country_code": code or None,
        "channel": channel,
        "goods_kind": goods_kind,
        "required_rail": rail,
        "reason": reason,
        "available_rails": [
            "external_gateway",
            "google_play_billing",
            "google_play_alt_billing",
            "apple_iap",
            "apple_external_purchase",
        ],
    }


async def start_checkout(db: AsyncSession, user: User, plan_key: str,
                         provider_name: str | None = None,
                         channel: str = "web") -> dict[str, Any]:
    """Ask the configured provider for a checkout handle.

    Nothing about the subscription changes here. An abandoned checkout, a
    fabricated client claim, or a provider that is not configured cannot widen
    access — only `apply_verified_event` (reached from the signed webhook) can.
    Store-billing channels answer with the store flow instead; the grant
    happens only after `verify_and_apply_store_purchase` confirms with the
    store itself.
    """
    from app.core.payments import get_provider

    await require_service_access(db, user, "checkout")
    # Device attestation gate for money-adjacent actions: no-op until
    # ATTESTATION_REQUIRED is enabled with store keys live (see
    # app/core/attestation.py); then a fresh genuine-device grant is demanded.
    await require_attestation(db, user, PAYMENT_CHECKOUT_ACTION)
    plan = await db.scalar(select(Plan).where(Plan.key == plan_key))
    if plan is None or plan.status != PlanStatus.ACTIVE.value:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
    goods_kind = plan.goods_kind or "digital"
    routes = payment_routes(user.country_code, channel, goods_kind)
    rail = routes["required_rail"]

    if rail == "google_play_billing":
        if not store_billing.play_configured():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Google Play Billing is not configured yet.",
            )
        return {
            "provider": "google_play_billing",
            "required_rail": rail,
            "plan": plan.key,
            "product_id": plan.key,
            "checkout": {"state": "awaiting_store_purchase"},
        }
    if rail == "apple_iap":
        if not store_billing.apple_configured():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Apple In-App Purchase is not configured yet.",
            )
        return {
            "provider": "apple_iap",
            "required_rail": rail,
            "plan": plan.key,
            "product_id": plan.key,
            "checkout": {"state": "awaiting_store_purchase"},
        }

    provider = get_provider(provider_name)
    session = await provider.create_checkout(
        user_id=user.id,
        plan_key=plan.key,
        amount_minor=plan.price_minor_units,
        currency=plan.currency,
        email=user.email,
    )
    return {
        "provider": provider.name,
        "required_rail": rail,
        "merchant_reference": f"{plan.key}:{user.id}:{session.reference}",
        "plan": plan.key,
        "checkout": session.public_payload,
    }


async def verify_and_apply_store_purchase(
    db: AsyncSession, user: User, *, store: str, plan_key: str, credential: str
) -> dict[str, Any]:
    """Confirm a store purchase with the store, then grant via the same
    verified-event path webhooks use (idempotent on the transaction ref)."""
    await require_service_access(db, user, "store_purchase")
    plan = await db.scalar(select(Plan).where(Plan.key == plan_key))
    if plan is None or plan.status != PlanStatus.ACTIVE.value:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
    try:
        result = await store_billing.verify_store_purchase(store, credential, plan.key)
    except store_billing.StoreBillingNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except store_billing.StorePurchaseInvalid as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    provider_name = "google_play_billing" if store == "google_play" else "apple_iap"
    txn_ref = str(result["transaction_reference"])
    event = VerifiedPaymentEvent(
        provider=provider_name,
        provider_event_id=txn_ref,
        event_type="checkout.completed",
        reference=f"{plan.key}:{user.id}:{txn_ref}",
        external_reference=txn_ref,
        occurred_at=utc_now(),
    )
    return await apply_verified_event(db, event)


async def set_override(
    db: AsyncSession,
    actor: User,
    *,
    user_id: str,
    effect: str,
    reason: str,
    expires_in_days: int | None,
) -> EntitlementOverride:
    target = await db.scalar(select(User).where(User.id == user_id))
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if reason.strip().__len__() < 5:
        raise HTTPException(status_code=422, detail="An override needs a real reason.")

    # Only one active override per effect type; a second grant would silently
    # stack and make the audit trail ambiguous.
    active = await db.scalars(
        select(EntitlementOverride).where(
            EntitlementOverride.user_id == user_id,
            EntitlementOverride.is_active.is_(True),
        )
    )
    for row in active:
        row.is_active = False

    override = EntitlementOverride(
        user_id=user_id,
        effect=effect,
        reason=reason.strip(),
        expires_at=(utc_now() + timedelta(days=expires_in_days)) if expires_in_days else None,
        created_by=actor.id,
    )
    db.add(override)
    await db.flush()

    decision = await evaluate_entitlements(db, target)
    await audit_entitlement(
        db, user_id, f"override.{effect}", decision, actor_id=actor.id
    )
    from app.modules.admin.service import append_audit

    await append_audit(
        db,
        actor,
        action="entitlement_override.created",
        entity_type="entitlement_override",
        entity_id=override.id,
        detail={
            "user_id": user_id,
            "effect": effect,
            "expires_at": override.expires_at.isoformat() if override.expires_at else None,
        },
    )
    await db.commit()
    await db.refresh(override)
    return override


async def revoke_override(db: AsyncSession, actor: User, override_id: str) -> None:
    override = await db.scalar(
        select(EntitlementOverride).where(EntitlementOverride.id == override_id)
    )
    if override is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Override not found.")
    override.is_active = False
    target = await db.scalar(select(User).where(User.id == override.user_id))
    if target is not None:
        decision = await evaluate_entitlements(db, target)
        await audit_entitlement(db, target.id, "override.revoked", decision, actor_id=actor.id)
    from app.modules.admin.service import append_audit

    await append_audit(
        db,
        actor,
        action="entitlement_override.revoked",
        entity_type="entitlement_override",
        entity_id=override.id,
        detail={"user_id": override.user_id},
    )
    await db.commit()


async def audit_trail(db: AsyncSession, user_id: str, limit: int = 50) -> list[EligibilityAuditLog]:
    rows = await db.scalars(
        select(EligibilityAuditLog)
        .where(EligibilityAuditLog.user_id == user_id)
        .order_by(EligibilityAuditLog.created_at.desc())
        .limit(limit)
    )
    return list(rows)


async def apply_verified_event(db: AsyncSession, event: VerifiedPaymentEvent) -> dict[str, Any]:
    """Move a subscription forward from a signature-verified provider event.

    Idempotent on (provider, provider_event_id): a webhook redelivered five times
    extends the period once. That is the whole reason the events are stored.
    """
    seen = await db.scalar(
        select(PaymentEvent).where(
            PaymentEvent.provider == event.provider,
            PaymentEvent.provider_event_id == event.provider_event_id,
        )
    )
    if seen is not None:
        return {"applied": False, "reason": "duplicate event", "event_id": event.provider_event_id}

    # The merchant reference is "<plan_key>:<user_id>:<provider reference>", set
    # in start_checkout. A real adapter resolves the same two facts from the
    # provider's own object ids — either way they come from the verified payload,
    # never from anything a client posted to a different endpoint.
    parts = (event.reference or "").split(":")
    plan_key = parts[0] if parts else None
    user_id = parts[1] if len(parts) > 1 else None
    if not plan_key or not user_id:
        raise HTTPException(status_code=422, detail="Verified event lacks plan/user context.")

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    # Seller-ad checkouts ride the same rails: their plan_key is
    # "seller-ad-<campaign_id>", and a verified completion opens that
    # campaign's flight window instead of touching subscriptions.
    if plan_key.startswith("seller-ad-"):
        if event.event_type != "checkout.completed":
            return {"applied": False, "reason": f"unhandled event type {event.event_type!r}"}
        from app.modules.seller_ads.service import activate_campaign

        campaign = await activate_campaign(
            db,
            campaign_id=plan_key.removeprefix("seller-ad-"),
            user_id=user_id,
            payment_ref=parts[2] if len(parts) > 2 else None,
            provider_name=event.provider,
        )
        db.add(PaymentEvent(
            provider=event.provider,
            provider_event_id=event.provider_event_id,
            event_type=event.event_type,
            payload={"reference": event.reference, "occurred_at": event.occurred_at.isoformat()},
            processed_at=utc_now(),
        ))
        await db.commit()
        return {"applied": True, "campaign_id": campaign.id, "status": campaign.status}

    plan = await db.scalar(select(Plan).where(Plan.key == plan_key))
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")

    now = utc_now()
    # One row per (user, plan): purchases are additive, so renewing plan A must
    # extend A's row even when the user's most recent purchase was plan B.
    subscription = await db.scalar(
        select(Subscription).where(
            Subscription.user_id == user_id,
            Subscription.plan_id == plan.id,
        ).order_by(Subscription.created_at.desc()).limit(1)
    )
    if subscription is None:
        subscription = Subscription(user_id=user_id, plan_id=plan.id, status=SubscriptionStatus.ACTIVE.value)
        db.add(subscription)

    if event.event_type == "subscription.canceled":
        subscription.status = SubscriptionStatus.CANCELED.value
        subscription.current_period_end = now
    else:
        days = _INTERVAL_DAYS.get(plan.billing_interval)
        start = now
        base = _aware(subscription.current_period_end)
        if base is not None and base > now and subscription.status == SubscriptionStatus.ACTIVE.value:
            start = base  # renewal stacks on the unpaid remainder
        subscription.status = SubscriptionStatus.ACTIVE.value
        subscription.current_period_start = start
        subscription.current_period_end = (start + timedelta(days=days)) if days else None
    subscription.provider = event.provider
    subscription.external_reference = event.external_reference

    db.add(
        PaymentEvent(
            provider=event.provider,
            provider_event_id=event.provider_event_id,
            event_type=event.event_type,
            payload={"reference": event.reference, "occurred_at": event.occurred_at.isoformat()},
            processed_at=now,
        )
    )
    await db.flush()
    decision = await evaluate_entitlements(db, user)
    await audit_entitlement(
        db, user_id, f"payment.{event.event_type}", decision,
        extra={"provider": event.provider, "event_id": event.provider_event_id},
    )
    await db.commit()
    return {"applied": True, "tier": decision.tier, "plan": plan.key}


def _aware(value):
    return value if (value is None or value.tzinfo) else value.replace(tzinfo=utc_now().tzinfo)


# ---------------------------------------------------------------------------
# Operator catalog
#
# The purchasable products. Purchases are additive — each plan is its own
# subscription row and entitlements union the features of every live one —
# so an account can hold e.g. ai-max + chat-persist + remove-ads at once.
# `seed_catalog` is idempotent: run `python scripts/seed_billing_catalog.py`
# after migrations; prices/features here are the single source the app's
# pricing screen renders (nothing is priced in the client).
# ---------------------------------------------------------------------------

CATALOG: tuple[dict[str, Any], ...] = (
    {
        "key": "free",
        "name": "Free",
        "description": "Core selling, marketplace and 20 AI questions a day.",
        "billing_interval": BillingInterval.NONE.value,
        "price_minor_units": None,
        "currency": None,
        "is_default": True,
        "features": ["ai:daily:20"],
    },
    {
        "key": "ai-lite",
        "name": "AI Lite",
        "description": "200 AI questions a day.",
        "billing_interval": BillingInterval.MONTH.value,
        "price_minor_units": 50000,
        "currency": "NGN",
        "is_default": False,
        "features": ["ai:daily:200"],
    },
    {
        "key": "ai-max",
        "name": "AI Max",
        "description": "1,000 AI questions a day.",
        "billing_interval": BillingInterval.MONTH.value,
        "price_minor_units": 100000,
        "currency": "NGN",
        "is_default": False,
        "features": ["ai:daily:1000"],
    },
    {
        "key": "ai-unlimited",
        "name": "AI Unlimited",
        "description": "Unlimited AI questions.",
        "billing_interval": BillingInterval.MONTH.value,
        "price_minor_units": 300000,
        "currency": "NGN",
        "is_default": False,
        "features": ["ai:daily:unlimited"],
    },
    {
        "key": "chat-persist",
        "name": "Chat Saver",
        "description": "Your chats stay saved like WhatsApp instead of clearing every 5 hours.",
        "billing_interval": BillingInterval.MONTH.value,
        "price_minor_units": 400000,
        "currency": "NGN",
        "is_default": False,
        "features": ["chat:persist"],
    },
    {
        "key": "remove-ads",
        "name": "Remove Ads",
        "description": "No ads in TradeFair, billed monthly.",
        "billing_interval": BillingInterval.MONTH.value,
        "price_minor_units": 50000,
        "currency": "NGN",
        "is_default": False,
        "features": ["ads:none"],
    },
    {
        "key": "verified-seller",
        "name": "Verified Seller",
        "description": "A verified badge on your storefront and your products shown at the top.",
        "billing_interval": BillingInterval.NONE.value,
        "price_minor_units": 100000,
        "currency": "NGN",
        "is_default": False,
        "features": ["seller:verified"],
    },
)


async def seed_catalog(db: AsyncSession) -> list[Plan]:
    """Create or update every catalog plan by key. Idempotent; caller commits."""
    plans: list[Plan] = []
    for entry in CATALOG:
        plan = await db.scalar(select(Plan).where(Plan.key == entry["key"]))
        if plan is None:
            plan = Plan(key=entry["key"])
            db.add(plan)
        plan.name = entry["name"]
        plan.description = entry["description"]
        plan.billing_interval = entry["billing_interval"]
        plan.price_minor_units = entry["price_minor_units"]
        plan.currency = entry["currency"]
        plan.is_default = entry["is_default"]
        plan.status = PlanStatus.ACTIVE.value
        await db.flush()
        existing = list(await db.scalars(
            select(PlanFeature).where(PlanFeature.plan_id == plan.id)
        ))
        for row in existing:
            await db.delete(row)
        if existing:
            await db.flush()  # deletes must land before the re-inserts (unique key)
        for feature_key in entry["features"]:
            db.add(PlanFeature(plan_id=plan.id, feature_key=feature_key))
        plans.append(plan)
    await db.flush()
    return plans
