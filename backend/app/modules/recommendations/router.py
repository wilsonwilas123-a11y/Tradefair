"""Recommendation endpoints.

Three conventions decide what a client can rely on:

**Nothing here is authoritative about money.** These endpoints rank and explain; they never price, never
reserve stock and never gate an order. A wrong recommendation is embarrassing, so none of them are allowed
to be something a trader's day depends on.

**Every response carries its own thresholds.** `config` comes back with the list, so the device can compute
the same answer offline from events already on the handset, and so a support conversation has the numbers
that produced a disputed list sitting in the same payload. This is how "the thresholds live in backend
config" survives contact with an app that has to work with no signal.

**Seller routes are workspace-scoped.** They sit under `/businesses/{business_id}/…` and run through
`require_business_access`, the same shape the market-intelligence routes use. A "what to restock" list is a
view onto stock levels and sales velocity, which the storefront endpoints deliberately keep private — so a
staff member with no ledger access must not read it either.
"""

from typing import Any

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext, get_current_user, require_business_access
from app.core.time import utc_now
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.recommendations import service
from app.modules.recommendations.models import KNOWN_KINDS
from app.modules.recommendations.schemas import EventIn, EventsIn

router = APIRouter(tags=["Recommendations"])


def _config() -> dict[str, Any]:
    return service.RecConfig.from_settings().public()


@router.post("/businesses/{business_id}/recommendations/events", status_code=status.HTTP_201_CREATED)
async def record_events(
    payload: EventsIn,
    # Membership only, deliberately: there is no analytics key in ALL_PERMISSIONS, and inventing one
    # would silently deny every staff role while looking like a real gate. Recording that a product was
    # looked at is not a financial act; the reads below are, because they expose velocity and stock.
    ctx: BusinessContext = Depends(require_business_access()),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Append interaction events.

    A list rather than one-at-a-time because the offline queue replays a day of taps in a single batch, and
    a partially-applied batch would quietly change the ratios the scorers read.

    `occurred_at` is kept when the device supplies it, and clamped to no later than now: an offline handset
    with a fast clock must not be able to park an event in the future and have it outscore everything real.
    """
    written = await service.log_events(
        db,
        business_id=ctx.business.id,
        user_id=user.id,
        events=[event.model_dump() for event in payload.events],
        now=utc_now(),
        backfilled=payload.backfilled,
    )
    return {
        "recorded": written,
        # A non-zero `ignored` means the client sent a kind this build does not know: worth surfacing
        # rather than swallowing, because the alternative is a queue that drains and shows nothing.
        "ignored": len(payload.events) - written,
        "known_kinds": sorted(KNOWN_KINDS),
    }


@router.get("/businesses/{business_id}/recommendations/quick-sell")
async def quick_sell(
    ctx: BusinessContext = Depends(require_business_access("sales:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """What this shop should push today, from its own recent activity."""
    body = await service.quick_sell(db, ctx.business.id, now=utc_now())
    body["config"] = _config()
    return body


@router.get("/businesses/{business_id}/recommendations/restock")
async def restock(
    ctx: BusinessContext = Depends(require_business_access("sales:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Restock warnings. Empty, with a reason, until the sales-history floor is met."""
    body = await service.restock(db, ctx.business, now=utc_now())
    body["config"] = _config()
    return body


@router.post("/recommendations/events", status_code=status.HTTP_201_CREATED)
async def record_own_events(
    payload: EventsIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Record what *this* account did against products it does not own.

    Needed because the workspace route below cannot serve a marketplace browser: they are not a member of
    the shop they are looking at, so `/businesses/{id}/…` answers 404 and the buyer feed would stay empty
    forever. The seller is derived here from the product row, so the caller can state what it interacted
    with and never what shop it belongs to.
    """
    counts = await service.log_buyer_events(
        db,
        user_id=user.id,
        events=[event.model_dump() for event in payload.events],
        now=utc_now(),
        backfilled=payload.backfilled,
    )
    return {**counts, "known_kinds": sorted(KNOWN_KINDS)}


@router.get("/recommendations/feed")
async def buyer_feed(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """The buyer's feed, or the popular-and-nearby fallback when their own signal is thin.

    No workspace: a buyer browsing the marketplace is not acting as a shop, and requiring a business here
    would lock out exactly the account this feed is for.
    """
    body = await service.buyer_feed(db, user, now=utc_now())
    body["config"] = _config()
    return body


@router.get("/recommendations/also-bought/{product_id}")
async def also_bought(
    product_id: str = Path(..., min_length=8, max_length=36),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Co-ordered products. Refuses, naming its thresholds, until the platform is large enough for it."""
    body = await service.also_bought(db, [product_id], now=utc_now())
    body["config"] = _config()
    return body


@router.get("/recommendations/config")
async def thresholds(
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """The numbers the device needs to score its own cached events.

    Read-only and deliberately small. The collaborative thresholds are absent because that scorer never
    runs on a handset — shipping its gates would invite a client to reimplement a decision that is made
    against platform-wide counts it cannot see.
    """
    return _config()
