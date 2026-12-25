"""Self-serve seller ads: create -> pay via billing checkout -> serve in Feed.

Money follows the same rule as subscriptions: creating a campaign changes
nothing; only a signature-verified billing webhook (`activate_campaign`,
called from billing's apply_verified_event for `seller-ad-<id>` references)
opens the flight window. Serving is read-only apart from counters.
"""

from datetime import timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.payments import (
    PaymentProviderError,
    PaymentProviderNotConfigured,
    get_provider,
)
from app.core.time import utc_now
from app.modules.businesses.models import Business
from app.modules.seller_ads.models import SellerAdCampaign
from app.modules.seller_ads.schemas import SellerAdCreate

PENDING = "pending_payment"
ACTIVE = "active"
PAUSED = "paused"
ENDED = "ended"


def _aware(value):
    return value if (value is None or value.tzinfo) else value.replace(tzinfo=utc_now().tzinfo)


def effective_status(campaign: SellerAdCampaign) -> str:
    """Stored status, with expiry computed: paid flights end by the clock."""
    if campaign.status == ACTIVE and campaign.ends_at is not None:
        if _aware(campaign.ends_at) <= utc_now():
            return ENDED
    return campaign.status


def campaign_out(campaign: SellerAdCampaign) -> dict[str, Any]:
    return {
        "id": campaign.id,
        "business_id": campaign.business_id,
        "title": campaign.title,
        "body": campaign.body,
        "image_url": campaign.image_url,
        "link_url": campaign.link_url,
        "daily_rate_minor": campaign.daily_rate_minor,
        "days": campaign.days,
        "amount_minor": campaign.amount_minor,
        "status": effective_status(campaign),
        "starts_at": campaign.starts_at,
        "ends_at": campaign.ends_at,
        "impressions": campaign.impressions,
        "clicks": campaign.clicks,
        "created_at": campaign.created_at,
    }


def plan_key_for(campaign_id: str) -> str:
    """Billing plan_key namespace for campaign checkouts (hyphen, so the
    verified-event reference keeps its `<plan>:<user>:<ref>` shape)."""
    return f"seller-ad-{campaign_id}"


async def create_campaign(db: AsyncSession, business: Business, actor_id: str,
                          payload: SellerAdCreate) -> SellerAdCampaign:
    settings = get_settings()
    daily = int(settings.SELLER_AD_DAILY_RATE_MINOR)
    campaign = SellerAdCampaign(
        business_id=business.id,
        created_by=actor_id,
        title=payload.title.strip(),
        body=payload.body.strip(),
        image_url=(payload.image_url or "").strip() or None,
        link_url=(payload.link_url or "").strip() or None,
        daily_rate_minor=daily,
        days=payload.days,
        amount_minor=daily * payload.days,
        status=PENDING,
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


async def list_campaigns(db: AsyncSession, business: Business) -> list[dict[str, Any]]:
    rows = list(await db.scalars(
        select(SellerAdCampaign)
        .where(SellerAdCampaign.business_id == business.id)
        .order_by(SellerAdCampaign.created_at.desc())
        .limit(100)
    ))
    return [campaign_out(c) for c in rows]


async def _owned_campaign(db: AsyncSession, business: Business, campaign_id: str) -> SellerAdCampaign:
    campaign = await db.scalar(select(SellerAdCampaign).where(
        SellerAdCampaign.id == campaign_id, SellerAdCampaign.business_id == business.id))
    if campaign is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found.")
    return campaign


async def set_campaign_status(db: AsyncSession, business: Business, campaign_id: str,
                              new_status: str) -> dict[str, Any]:
    campaign = await _owned_campaign(db, business, campaign_id)
    current = effective_status(campaign)
    if new_status == PAUSED:
        if current != ACTIVE:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only an active campaign can be paused.")
        campaign.status = PAUSED
    elif new_status == ACTIVE:
        if campaign.status != PAUSED:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only a paused campaign can be resumed.")
        if campaign.ends_at is not None and _aware(campaign.ends_at) <= utc_now():
            raise HTTPException(status.HTTP_409_CONFLICT, "This campaign has ended; create a new one.")
        campaign.status = ACTIVE
    else:  # schema restricts to active|paused; belt and braces
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown status.")
    await db.commit()
    await db.refresh(campaign)
    return campaign_out(campaign)


async def start_purchase(db: AsyncSession, business: Business, campaign_id: str, *,
                         user_id: str, email: str | None,
                         provider_name: str | None) -> dict[str, Any]:
    """Ask the configured rail for a checkout. Changes nothing about the
    campaign until the signed webhook lands (`activate_campaign`)."""
    campaign = await _owned_campaign(db, business, campaign_id)
    if campaign.status != PENDING:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only an unpaid campaign can be purchased. Create a new campaign to run more ads.",
        )
    try:
        provider = get_provider(provider_name)
    except PaymentProviderNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    try:
        session = await provider.create_checkout(
            user_id=user_id,
            plan_key=plan_key_for(campaign.id),
            amount_minor=campaign.amount_minor,
            currency=get_settings().SELLER_AD_CURRENCY,
            email=email,
        )
    except PaymentProviderError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    campaign.provider = provider.name
    campaign.payment_ref = session.reference
    await db.commit()
    await db.refresh(campaign)
    return {
        "provider": provider.name,
        "campaign": campaign_out(campaign),
        "checkout": session.public_payload,
    }


async def activate_campaign(db: AsyncSession, *, campaign_id: str, user_id: str,
                            payment_ref: str | None, provider_name: str) -> SellerAdCampaign:
    """Open the flight window after a verified payment. Idempotent: a
    redelivered webhook for an already-active campaign is a no-op."""
    campaign = await db.get(SellerAdCampaign, campaign_id)
    if campaign is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found.")
    if campaign.created_by != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Campaign belongs to a different account.")
    if campaign.status == ACTIVE:
        return campaign
    if campaign.status != PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Campaign is not awaiting payment.")
    now = utc_now()
    campaign.status = ACTIVE
    campaign.starts_at = now
    campaign.ends_at = now + timedelta(days=campaign.days)
    campaign.provider = provider_name
    if payment_ref:
        campaign.payment_ref = payment_ref
    await db.flush()
    return campaign


async def feed(db: AsyncSession, *, limit: int) -> list[dict[str, Any]]:
    """Active, unexpired campaigns for the public Feed/Discover slots."""
    now = utc_now()
    rows = (await db.execute(
        select(SellerAdCampaign, Business.name, Business.seller_code)
        .join(Business, Business.id == SellerAdCampaign.business_id)
        .where(
            SellerAdCampaign.status == ACTIVE,
            SellerAdCampaign.ends_at.is_not(None),
            SellerAdCampaign.ends_at > now,
        )
        .order_by(SellerAdCampaign.created_at.desc())
        .limit(limit)
    )).all()
    return [
        {
            "id": c.id,
            "title": c.title,
            "body": c.body,
            "image_url": c.image_url,
            "link_url": c.link_url,
            "business_name": name,
            "seller_code": code,
        }
        for c, name, code in rows
    ]


async def record(db: AsyncSession, campaign_id: str, *, click: bool) -> None:
    """Count one impression/click — only while the flight is actually live."""
    now = utc_now()
    column = SellerAdCampaign.clicks if click else SellerAdCampaign.impressions
    result = await db.execute(
        update(SellerAdCampaign)
        .where(
            SellerAdCampaign.id == campaign_id,
            SellerAdCampaign.status == ACTIVE,
            SellerAdCampaign.ends_at.is_not(None),
            SellerAdCampaign.ends_at > now,
        )
        .values({column.key: column + 1})
    )
    if result.rowcount != 1:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found.")
    await db.commit()
