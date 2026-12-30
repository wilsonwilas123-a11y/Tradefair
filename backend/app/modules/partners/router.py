import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_trusted_session
from app.core.age_policy import require_service_access
from app.core.deps import BusinessContext, get_current_user, require_admin, require_business_access
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.partners import service
from app.modules.partners.models import Partner

router = APIRouter(tags=["Partners"])
PERIOD = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PartnerIn(_S):
    slug: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]{1,38}$")
    name: str = Field(..., min_length=2, max_length=120)
    kind: Literal["delivery", "bank"]
    fee_flat_minor: int = Field(default=0, ge=0)
    fee_bps: int = Field(default=0, ge=0, le=5000)
    region: str | None = Field(default=None, max_length=120)


class PartnerPatch(_S):
    region: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None
    fee_flat_minor: int | None = Field(default=None, ge=0)
    fee_bps: int | None = Field(default=None, ge=0, le=5000)


class DeliveryIn(_S):
    order_id: str = Field(..., min_length=8, max_length=36)
    partner_id: str = Field(..., min_length=8, max_length=36)
    pickup_address: str = Field(..., min_length=5, max_length=255)
    dropoff_address: str = Field(..., min_length=5, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=20)
    weight_kg: float | None = Field(default=None, gt=0, le=1000)
    # Chosen courier service from the rates picker (service_code or courier
    # name as returned by GET .../rates). Omitted = cheapest available.
    courier_service: str | None = Field(default=None, max_length=120)
    pickup_point_code: str | None = Field(default=None, max_length=60)  # Bob Go Pargo/Bob Box point


class Settle(_S):
    status: Literal["invoiced", "paid"]


# --------------------------------------------------------------- platform admin ----


@router.post("/admin/partners", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_trusted_session)])
async def add_partner(payload: PartnerIn, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.create_partner(db, payload.model_dump())


@router.get("/admin/partners", dependencies=[Depends(require_trusted_session)])
async def all_partners(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return [service.partner_out(p) for p in await db.scalars(select(Partner).order_by(Partner.name))]


@router.patch("/admin/partners/{partner_id}", dependencies=[Depends(require_trusted_session)])
async def edit_partner(partner_id: str, payload: PartnerPatch, _: User = Depends(require_admin),
                       db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    p = await db.get(Partner, partner_id)
    if p is None:
        raise HTTPException(404, "Partner not found.")
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    await db.commit()
    return service.partner_out(p)


@router.get("/admin/partners/{partner_id}/billing", dependencies=[Depends(require_trusted_session)])
async def partner_billing(partner_id: str, period: str = PERIOD, _: User = Depends(require_admin),
                          db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.billing(db, partner_id=partner_id, business_id=None, period=period)


@router.post("/admin/partners/{partner_id}/billing/{period}/settle", dependencies=[Depends(require_trusted_session)])
async def settle_billing(partner_id: str, period: str, payload: Settle, _: User = Depends(require_admin),
                         db: AsyncSession = Depends(get_db)) -> dict[str, int]:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
        raise HTTPException(422, "Period must be YYYY-MM.")
    return {"updated": await service.settle(db, partner_id, period, payload.status)}


# ------------------------------------------------------------------ businesses ----


@router.get("/businesses/{business_id}/partners")
async def my_partners(ctx: BusinessContext = Depends(require_business_access("orders:manage")),
                      db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return await service.business_partners(db, ctx.business)


@router.put("/businesses/{business_id}/partners/{partner_id}", status_code=status.HTTP_204_NO_CONTENT)
async def enable_partner(partner_id: str, ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                         db: AsyncSession = Depends(get_db)) -> None:
    await service.set_enabled(db, ctx.business, partner_id, True)


@router.delete("/businesses/{business_id}/partners/{partner_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disable_partner(partner_id: str, ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                          db: AsyncSession = Depends(get_db)) -> None:
    await service.set_enabled(db, ctx.business, partner_id, False)


@router.post("/businesses/{business_id}/deliveries", status_code=status.HTTP_201_CREATED)
async def request_delivery(payload: DeliveryIn, ctx: BusinessContext = Depends(require_business_access("orders:manage")),
                           user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    if ctx.branch_pin is not None:
        raise HTTPException(403, "Branch-assigned staff cannot handle business-wide orders.")
    # Booking a courier is an 18+ service in strict-age countries: a teen
    # needs a verified parent/guardian consent first (no-op outside them).
    await require_service_access(db, user, "delivery_booking")
    return await service.request_delivery(db, ctx.business, user, payload.model_dump())


@router.get("/businesses/{business_id}/partners/{partner_id}/rates")
async def delivery_rates(partner_id: str, weight_kg: float | None = None,
                         pickup_address: str = "", dropoff_address: str = "",
                         pickup_point_code: str | None = None,
                         ctx: BusinessContext = Depends(require_business_access("orders:manage")),
                         db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Live courier rates when the partner is an API provider (Shipbubble/Bob Go/Sendcloud/Easyship).

    `configured: false` with no options means manual pricing still applies.
    """
    return await service.delivery_rates(
        db, ctx.business, partner_id, weight_kg=weight_kg,
        pickup_address=pickup_address, dropoff_address=dropoff_address,
        pickup_point_code=pickup_point_code,
    )


@router.get("/businesses/{business_id}/deliveries")
async def my_deliveries(ctx: BusinessContext = Depends(require_business_access("orders:manage")),
                        db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return await service.business_deliveries(db, ctx.business)


@router.get("/businesses/{business_id}/partners/billing")
async def my_partner_billing(period: str = PERIOD, ctx: BusinessContext = Depends(require_business_access("financials:read")),
                             db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.billing(db, partner_id=None, business_id=ctx.business.id, period=period)


# --------------------------------------------------------------- partner callback ----


@router.post("/partners/{slug}/webhook")
async def partner_webhook(slug: str, request: Request,
                          x_tradefair_timestamp: str = Header(default=""),
                          x_tradefair_signature: str = Header(default=""),
                          db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Status callbacks. Signature: hex HMAC-SHA256 of `<timestamp>.<raw body>` with the partner's secret."""
    body = await request.body()
    if len(body) > 8192:
        raise HTTPException(413, "Body too large.")
    # API providers (Shipbubble today) authenticate with their own signature
    # scheme; everyone else uses the generic TradeFair callback contract.
    from app.modules.partners.providers import ShippingProvider, provider_by_slug

    provider = provider_by_slug(slug)
    if (
        provider is not None
        and provider.configured
        and type(provider).verify_webhook is not ShippingProvider.verify_webhook
    ):
        return await service.apply_provider_callback(db, provider, slug, body, dict(request.headers))
    return await service.apply_callback(db, slug, x_tradefair_timestamp, x_tradefair_signature, body)
