"""Billing and entitlement endpoints.

Access model in one line: reading your own entitlements is authenticated,
defining plans / granting overrides is administrator-only, and a subscription
advances **only** through a signature-verified provider webhook.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_trusted_session
from app.core.deps import get_current_user, require_admin
from app.core.entitlements import evaluate as evaluate_entitlements
from app.core.payments import (
    PaymentProviderError,
    PaymentProviderNotConfigured,
    PaymentVerificationError,
    configured_provider_names,
    get_provider,
)
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.billing.schemas import (
    AuditEntry,
    CheckoutRequest,
    EntitlementView,
    OverrideCreate,
    OverrideOut,
    PlanCreate,
    PlanOut,
    StoreVerifyRequest,
)
from app.modules.billing.service import (
    apply_verified_event,
    audit_trail,
    create_plan,
    list_public_plans,
    payment_routes,
    revoke_override,
    set_override,
    start_checkout,
    verify_and_apply_store_purchase,
)

router = APIRouter(prefix="/billing", tags=["Billing"])


@router.get("/plans", response_model=list[PlanOut])
async def public_plans(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    """Operator-defined plans and the features each grants. No invented prices."""
    return await list_public_plans(db)


@router.get("/providers")
async def payment_providers() -> dict[str, Any]:
    """Checkout rails with keys configured, in precedence order (names only).

    The app renders exactly these choices; an empty/absent rail can never be
    started, only reported unavailable by /checkout's honest 503.
    """
    return {"providers": configured_provider_names()}


@router.get("/entitlements", response_model=EntitlementView)
async def my_entitlements(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EntitlementView:
    """What this account may do right now, evaluated from the database."""
    decision = await evaluate_entitlements(db, current_user)
    return EntitlementView(**decision.as_public_dict())


@router.post("/checkout")
async def checkout(
    payload: CheckoutRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Start a payment. Changes nothing about access by itself."""
    try:
        return await start_checkout(
            db, current_user, payload.plan_key, payload.provider, payload.channel
        )
    except PaymentProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except PaymentProviderNotConfigured as exc:
        # Honest 503 rather than a fake success the app could display.
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.get("/payment-routes")
async def get_payment_routes(
    country_code: str | None = Query(default=None),
    channel: str = Query(default="web"),
    goods_kind: str = Query(default="digital"),
) -> dict[str, Any]:
    """Which rail store policy allows for (country, channel, goods_kind).

    Pure policy lookup — no keys required, no state touched. Physical
    goods always resolve to the external gateway; digital goods on
    android/ios resolve to Play Billing / Apple IAP (US exceptions when
    the operator has enabled them)."""
    return payment_routes(country_code, channel, goods_kind)


@router.post("/store/{store}/verify")
async def verify_store_purchase_endpoint(
    store: str,
    payload: StoreVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Verify a Play/Apple purchase credential with the store and grant.

    The credential is confirmed against the store's server API first;
    grants go through the verified-event path and are idempotent on the
    store's transaction reference, so resubmitting cannot double-extend."""
    if store not in {"google_play", "apple"}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown store.")
    return await verify_and_apply_store_purchase(
        db, current_user, store=store, plan_key=payload.plan_key, credential=payload.credential
    )


async def _apply_webhook(db: AsyncSession, provider_name: str | None,
                         body: bytes, signature: str | None) -> dict[str, Any]:
    try:
        provider = get_provider(provider_name)
    except PaymentProviderNotConfigured as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    try:
        event = provider.verify_webhook(body, signature)
    except PaymentVerificationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return await apply_verified_event(db, event)


@router.post("/webhooks/{provider_name}")
async def payment_webhook_named(provider_name: str, request: Request,
                                db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Per-rail callback (Stripe dashboard / Interswitch portal point here)."""
    if provider_name.strip().lower() not in ("paystack", "stripe", "interswitch", "local_dev"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown payment provider.")
    body = await request.body()
    name = provider_name.strip().lower()
    if name == "stripe":
        signature = request.headers.get("stripe-signature")
    elif name == "interswitch":
        # The hash travels in the form body (and optionally a header mirror).
        signature = request.headers.get("x-interswitch-hash") or request.headers.get("hash")
    else:
        signature = (
            request.headers.get("x-paystack-signature")
            or request.headers.get("x-tradefair-signature")
            or request.headers.get("signature")
        )
    return await _apply_webhook(db, name, body, signature)


@router.post("/webhook")
async def payment_webhook(request: Request, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Provider callback. The signature over the raw body is the only authority.

    Replaying the same event is a no-op, and an unsigned or mis-signed body
    changes nothing at all — that is the difference between a payment system and
    a wish.
    """
    body = await request.body()
    signature = (
        request.headers.get("x-paystack-signature")
        or request.headers.get("stripe-signature")
        or request.headers.get("x-tradefair-signature")
        or request.headers.get("signature")
    )
    return await _apply_webhook(db, None, body, signature)


# ------------------------------------------------------------- admin ------


@router.post("/admin/plans", response_model=PlanOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_trusted_session)])
async def admin_create_plan(
    payload: PlanCreate,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    plan = await create_plan(
        db,
        actor,
        key=payload.key,
        name=payload.name,
        billing_interval=payload.billing_interval,
        price_minor_units=payload.price_minor_units,
        currency=payload.currency,
        description=payload.description,
        is_default=payload.is_default,
        features=payload.features,
    )
    return {
        "key": plan.key,
        "name": plan.name,
        "description": plan.description,
        "billing_interval": plan.billing_interval,
        "price_minor_units": plan.price_minor_units,
        "currency": plan.currency,
        "is_default": plan.is_default,
        "features": payload.features,
    }


@router.post("/admin/overrides", response_model=OverrideOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_trusted_session)])
async def admin_set_override(
    payload: OverrideCreate,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> OverrideOut:
    override = await set_override(
        db,
        actor,
        user_id=payload.user_id,
        effect=payload.effect,
        reason=payload.reason,
        expires_in_days=payload.expires_in_days,
    )
    return OverrideOut(
        id=override.id,
        user_id=override.user_id,
        effect=override.effect,
        reason=override.reason,
        expires_at=override.expires_at,
        is_active=override.is_active,
        created_by=override.created_by,
    )


@router.delete("/admin/overrides/{override_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_trusted_session)])
async def admin_revoke_override(
    override_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    await revoke_override(db, actor, override_id)


@router.get("/admin/audit/{user_id}", response_model=list[AuditEntry], dependencies=[Depends(require_trusted_session)])
async def admin_audit(
    user_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[AuditEntry]:
    rows = await audit_trail(db, user_id)
    return [
        AuditEntry(
            id=row.id,
            event=row.event,
            tier=row.tier,
            detail=row.detail,
            actor_id=row.actor_id,
            created_at=row.created_at,
        )
        for row in rows
    ]
