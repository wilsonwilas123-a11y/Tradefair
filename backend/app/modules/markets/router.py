from datetime import date, datetime
from enum import IntEnum
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext, get_current_user, require_business_access
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.markets import service
from app.modules.markets.models import Market
from app.modules.trade.models import Product
from sqlalchemy import select

router = APIRouter(tags=["Market intelligence"])


class PriceHistoryDays(IntEnum):
    DAYS_7 = 7
    DAYS_30 = 30
    DAYS_90 = 90


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MarketIn(_S):
    name: str = Field(..., min_length=2, max_length=120)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=60)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)


class PriceIn(_S):
    product_name: str = Field(..., min_length=2, max_length=160)
    unit: str = Field(..., min_length=1, max_length=16)
    price_minor: int = Field(..., gt=0, le=10_000_000_000)


class PlanItem(_S):
    product_id: str = Field(..., min_length=8, max_length=36)
    quantity: float = Field(..., gt=0)


class PlanIn(_S):
    items: list[PlanItem] = Field(..., min_length=1, max_length=30)
    origin_lat: float = Field(..., ge=-90, le=90)
    origin_lng: float = Field(..., ge=-180, le=180)
    cost_per_km_minor: int = Field(default=0, ge=0)
    max_age_days: int = Field(default=30, ge=1, le=180)


class PriceHistoryPoint(_S):
    observed_at: datetime
    price_minor: int
    market_id: str | None
    market: str | None
    report_count: int


class PriceHistoryOut(_S):
    product: str
    unit: str | None
    days: PriceHistoryDays
    source_date: date | None
    report_count: int
    confidence: Literal["high", "medium", "low"] | None
    median_price_minor: int | None
    lowest_price_minor: int | None
    highest_price_minor: int | None
    thin_data: bool
    reason: str
    points: list[PriceHistoryPoint]


def _market(m: Market) -> dict[str, Any]:
    return {"id": m.id, "name": m.name, "city": m.city, "state": m.state,
            "latitude": m.latitude, "longitude": m.longitude}


@router.post("/markets", status_code=status.HTTP_201_CREATED)
async def add_market(payload: MarketIn, user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return _market(await service.add_market(db, user, payload.model_dump()))


@router.get("/markets")
async def markets(state: str | None = Query(default=None, max_length=60), city: str | None = Query(default=None, max_length=80),
                  user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return [_market(m) for m in await service.list_markets(db, state, city)]


@router.post("/markets/{market_id}/prices", status_code=status.HTTP_201_CREATED)
async def report_price(market_id: str, payload: PriceIn, user: User = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    r = await service.report_price(db, user, market_id, payload.model_dump())
    return {"id": r.id, "product": r.product_name, "unit": r.unit, "price_minor": r.price_minor, "observed_at": r.observed_at}


@router.get("/markets/price-history", response_model=PriceHistoryOut)
async def market_price_history(
    product: str = Query(..., min_length=1, max_length=160),
    unit: str | None = Query(default=None, min_length=1, max_length=16),
    days: PriceHistoryDays = Query(default=PriceHistoryDays.DAYS_30),
    market_id: str | None = Query(default=None, max_length=36),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Daily price history from exact product-key matches in trader reports."""
    return await service.price_history(
        db, product=product, unit=unit, days=int(days), market_id=market_id
    )


@router.get("/markets/{market_id}/prices")
async def market_prices(market_id: str, product: str | None = Query(default=None, max_length=160),
                        user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return [{"product": r.product_name, "unit": r.unit, "price_minor": r.price_minor, "observed_at": r.observed_at}
            for r in await service.prices(db, market_id, product)]


@router.get("/locations/suggest")
async def suggest_locations(
    q: str = Query(..., min_length=1, max_length=60),
    kind: str | None = Query(default=None, max_length=20),
    state: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=8, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Autocomplete for the shop-location field: existing market and street names.

    Authenticated, but deliberately not business-scoped: this is called from business setup, when the
    caller has no business yet, so a `require_business_access` dependency would 403 the exact screen it
    serves. It returns location words only — never a business, an owner, or a shop number.
    """
    return await service.suggest_sites(db, term=q, kind=kind, state=state, limit=limit)


@router.get("/businesses/{business_id}/market-intel/recommendations")
async def recommendations(
    product_id: str | None = Query(default=None, max_length=36),
    product: str | None = Query(default=None, max_length=160),
    quantity: float = Query(default=1, gt=0),
    origin_lat: float | None = Query(default=None, ge=-90, le=90),
    origin_lng: float | None = Query(default=None, ge=-180, le=180),
    cost_per_km_minor: int = Query(default=0, ge=0),
    max_age_days: int = Query(default=30, ge=1, le=180),
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Markets ranked by estimated landed cost for a product, from reported prices."""
    own_cost, unit, name = None, None, product
    if product_id:
        p = await db.scalar(select(Product).where(Product.id == product_id, Product.business_id == ctx.business.id))
        if p is None:
            from fastapi import HTTPException
            raise HTTPException(404, "Product not found.")
        own_cost, unit, name = p.avg_cost_minor, p.unit, p.name
    if not name:
        from fastapi import HTTPException
        raise HTTPException(422, "Give a product_id or a product name.")
    origin = (origin_lat, origin_lng) if origin_lat is not None and origin_lng is not None else None
    return await service.recommend(db, product=name, unit=unit, quantity=quantity, origin=origin,
                                   cost_per_km_minor=cost_per_km_minor, max_age_days=max_age_days,
                                   own_cost_minor=own_cost)


@router.post("/businesses/{business_id}/market-intel/shopping-plan")
async def shopping_plan(payload: PlanIn, ctx: BusinessContext = Depends(require_business_access("reports:read")),
                        db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Cheapest reported market per item, one route through them, and the estimated total."""
    return await service.shopping_plan(
        db, ctx.business.id, items=[i.model_dump() for i in payload.items],
        origin=(payload.origin_lat, payload.origin_lng), cost_per_km_minor=payload.cost_per_km_minor,
        max_age_days=payload.max_age_days)

