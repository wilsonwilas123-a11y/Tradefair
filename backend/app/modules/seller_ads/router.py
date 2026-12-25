"""Seller ad endpoints: business-owned campaign management + public serving."""

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.age_policy import require_service_access
from app.core.deps import BusinessContext, get_current_user, require_business_access, require_workspace_access
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.seller_ads import service
from app.modules.seller_ads.schemas import (
    SellerAdCreate,
    SellerAdFeedOut,
    SellerAdOut,
    SellerAdPurchaseIn,
    SellerAdStatusIn,
)

business_router = APIRouter(
    prefix="/businesses/{business_id}/seller-ads",
    tags=["Seller ads"],
    dependencies=[Depends(require_workspace_access)],
)
public_router = APIRouter(prefix="/ads", tags=["Seller ads"])


@business_router.post("", response_model=SellerAdOut, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    payload: SellerAdCreate,
    ctx: BusinessContext = Depends(require_business_access("business:manage")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Draft a campaign. It serves nothing until its checkout is paid for."""
    campaign = await service.create_campaign(db, ctx.business, user.id, payload)
    return service.campaign_out(campaign)


@business_router.get("", response_model=list[SellerAdOut])
async def my_campaigns(
    ctx: BusinessContext = Depends(require_business_access("business:manage")),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await service.list_campaigns(db, ctx.business)


@business_router.patch("/{campaign_id}", response_model=SellerAdOut)
async def set_campaign_status(
    campaign_id: str,
    payload: SellerAdStatusIn,
    ctx: BusinessContext = Depends(require_business_access("business:manage")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Pause or resume a paid flight (resume only inside its paid window)."""
    return await service.set_campaign_status(db, ctx.business, campaign_id, payload.status)


@business_router.post("/{campaign_id}/purchase")
async def purchase_campaign(
    campaign_id: str,
    payload: SellerAdPurchaseIn | None = None,
    ctx: BusinessContext = Depends(require_business_access("business:manage")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Start payment for a pending campaign at the flat ₦100/day rate.

    Answers 503 when no rail is configured — the campaign stays unpaid and
    nothing is served. Activation happens only via the signed webhook.
    """
    # Paying for ads is an adult service in strict-age countries: 18+, or
    # a verified parent/guardian consent (no-op outside them).
    await require_service_access(db, user, "seller_ads")
    return await service.start_purchase(
        db, ctx.business, campaign_id,
        user_id=user.id, email=user.email,
        provider_name=payload.provider if payload else None,
    )


# ------------------------------------------------------------ public serving ----

@public_router.get("/feed", response_model=list[SellerAdFeedOut])
async def ad_feed(limit: int = Query(default=3, ge=1, le=10),
                  db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    """Live seller campaigns for Feed/Discover slots (guests included)."""
    return await service.feed(db, limit=limit)


@public_router.post("/{campaign_id}/impression", status_code=status.HTTP_204_NO_CONTENT)
async def ad_impression(campaign_id: str, db: AsyncSession = Depends(get_db)) -> None:
    await service.record(db, campaign_id, click=False)


@public_router.post("/{campaign_id}/click", status_code=status.HTTP_204_NO_CONTENT)
async def ad_click(campaign_id: str, db: AsyncSession = Depends(get_db)) -> None:
    await service.record(db, campaign_id, click=True)
