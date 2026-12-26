"""The AI's closed tool set — the ONLY way the assistant reaches data.

Stage-1 hardening boundary: the model never generates SQL, never sees a
database handle, and cannot invent capabilities. Every fact it may return
comes through one of the functions registered in ``AI_TOOLS`` below, and
the registry is closed — there is no generic query tool and no way to add
one at runtime.

Rules every tool obeys:

* ``user_id`` is supplied ONLY by the server from the authenticated session
  (`get_current_user` in the router). It is a required keyword argument on
  user-scoped tools and is never accepted from the model's output, a tool
  call, or the user's message. Public tools take no ``user_id`` at all.
* Private data is fetched through the caller's own rows in SQL
  (``buyer_id = user_id``; shops through active memberships) — the same
  object-level scoping the app's own screens use, enforced inside the
  query, not filtered after the fact.
* Outputs are plain dicts with an explicit field allowlist: exactly what
  the user already sees in the app for their own data, and for public
  search exactly what the public storefront publishes (a stock *boolean*,
  never a count; cost never leaves the seller's side).
* `get_order_status` is the only tool that accepts an identifier from the
  conversation, and it re-checks entitlement (buyer or member of the
  selling business) before returning anything; strangers get ``None``.

``context.py`` builds the model's context exclusively by calling these
tools; it contains no queries of its own (a test enforces that).
"""

from __future__ import annotations

import time
from collections import OrderedDict
from datetime import date, datetime, timezone as dt_timezone
from typing import Any, Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.businesses.models import Business, BusinessMembership
from app.modules.marketplace.models import Listing, Order, OrderItem, OrderStatus
from app.modules.trade.dashboard import summarize
from app.modules.trade.models import Product

#: Marketplace-wide counts change slowly; two minutes keeps "what's trending"
#: honest without turning every question into four aggregate queries.
PULSE_TTL_SECONDS = 120

MAX_LISTINGS = 8
MAX_SELLERS = 4
MAX_RECENT_ORDERS = 5
MAX_BUSINESS_BLOCKS = 2

NAIRA = "₦"


def naira(minor: Optional[int]) -> str:
    """`4500000` → `₦45,000.00`. Money is only ever shown with its unit attached."""
    if minor is None:
        return f"{NAIRA}0.00"
    value = int(minor) / 100
    return f"{NAIRA}{value:,.2f}"


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(dt_timezone.utc).isoformat(timespec="seconds") if value.tzinfo else value.isoformat(
            timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")


def _location(seller: dict[str, Any]) -> str:
    parts = [str(seller.get("city") or "").strip(), str(seller.get("state") or "").strip()]
    return ", ".join(p for p in parts if p) or "not stated"


# ------------------------------------------------------------------ pulse


_pulse_cache: "OrderedDict[str, tuple[float, dict[str, Any]]]" = OrderedDict()


def _cached_pulse(key: str, now: float) -> Optional[dict[str, Any]]:
    entry = _pulse_cache.get(key)
    if entry and entry[0] > now:
        _pulse_cache.move_to_end(key)
        return entry[1]
    if entry:
        _pulse_cache.pop(key, None)
    return None


def _store_pulse(key: str, value: dict[str, Any], now: float) -> None:
    _pulse_cache[key] = (now + PULSE_TTL_SECONDS, value)
    _pulse_cache.move_to_end(key)
    while len(_pulse_cache) > 32:
        _pulse_cache.popitem(last=False)


def reset_pulse_cache() -> None:
    """For tests, and for a deploy that just changed the catalogue."""
    _pulse_cache.clear()


async def get_marketplace_pulse(
    db: AsyncSession, *, region: str = "", now: Optional[float] = None
) -> dict[str, Any]:
    """Public marketplace-wide counts (no user data): listings, sellers,
    bulk deals, trending today. Cached two minutes; key includes region."""
    now = time.time() if now is None else now
    key = f"pulse:{region.strip().lower()}"
    cached = _cached_pulse(key, now)
    if cached is not None:
        return cached

    visible = (
        Listing.is_published.is_(True),
        Product.is_active.is_(True),
        Business.is_active.is_(True),
        Business.is_discoverable.is_(True),
    )
    stmt = (
        select(func.count(Listing.id), func.count(func.distinct(Listing.business_id)))
        .join(Product, Product.id == Listing.product_id)
        .join(Business, Business.id == Listing.business_id)
        .where(*visible)
    )
    if region.strip():
        pat = f"%{region.strip().lower()}%"
        stmt = stmt.where(func.lower(Business.state).ilike(pat) | func.lower(Business.city).ilike(pat))
    listings, sellers = (await db.execute(stmt)).one()

    bulk_stmt = (
        select(func.count(func.distinct(Listing.id)))
        .join(Product, Product.id == Listing.product_id)
        .join(Business, Business.id == Listing.business_id)
        .where(*visible, Listing.min_order_quantity > 1)
    )
    if region.strip():
        pat = f"%{region.strip().lower()}%"
        bulk_stmt = bulk_stmt.where(func.lower(Business.state).ilike(pat) | func.lower(Business.city).ilike(pat))
    bulk_deals = await db.scalar(bulk_stmt)

    today = datetime.now(dt_timezone.utc).date()
    trending = (
        await db.execute(
            select(OrderItem.description, func.count(OrderItem.id).label("orders"),
                   func.sum(OrderItem.quantity).label("units"))
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.created_at >= datetime.combine(today, datetime.min.time(), tzinfo=dt_timezone.utc))
            .group_by(OrderItem.description)
            .order_by(func.count(OrderItem.id).desc())
            .limit(5)
        )
    ).all()

    pulse = {
        "active_listings": int(listings or 0),
        "active_sellers": int(sellers or 0),
        "listings_with_bulk_discount": int(bulk_deals or 0),
        "trending_today": [
            {"item": str(name)[:80], "orders": int(count or 0), "units": float(units or 0)}
            for name, count, units in trending
        ],
        "as_at": datetime.now(dt_timezone.utc).isoformat(timespec="seconds"),
    }
    if region.strip():
        pulse["region"] = region.strip()
    _store_pulse(key, pulse, now)
    return pulse


# ------------------------------------------------------------- public search


async def search_public_listings(
    db: AsyncSession, *, keywords: Sequence[str], region: str = ""
) -> list[dict[str, Any]]:
    """Up to eight live listings matching keywords, via the platform's own
    public search — same visibility rules and fields as the storefront.
    `in_stock` is a boolean, never a count; cost never leaves the seller."""
    from app.modules.marketplace.service import search_listings

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for term in keywords:
        result = await search_listings(
            db, q=term, category=None, state=None,
            city=region or None, seller_code=None, min_price=None, max_price=None,
            wholesale=None, in_stock=None, sort="newest", limit=MAX_LISTINGS, offset=0,
        )
        for item in result.get("items", []):
            listing_id = str(item.get("id"))
            if listing_id in seen:
                continue
            seen.add(listing_id)
            tiers = item.get("wholesale_tiers") or []
            rows.append({
                "item": str(item.get("name") or "")[:120],
                "category": item.get("category"),
                "unit": item.get("unit"),
                "price": naira(item.get("retail_price_minor")),
                "bulk_price": naira(tiers[0]["unit_price_minor"]) if tiers else None,
                "min_order": float(item.get("min_order_quantity") or 1),
                "seller": str((item.get("seller") or {}).get("name") or "")[:120],
                "location": _location((item.get("seller") or {})),
                "in_stock": bool(item.get("in_stock")),
            })
            if len(rows) >= MAX_LISTINGS:
                return rows
    return rows


async def search_public_sellers(
    db: AsyncSession, *, keywords: Sequence[str]
) -> list[dict[str, Any]]:
    """Up to four public seller cards matching keywords (public fields only)."""
    from app.modules.marketplace.service import search_sellers

    rows: list[dict[str, Any]] = []
    codes: set[str] = set()
    for term in keywords:
        result = await search_sellers(
            db, q=term, state=None, city=None, category=None, operating_type=None,
            limit=MAX_SELLERS, offset=0,
        )
        for item in result.get("items", []):
            code = str(item.get("seller_code") or item.get("id") or "")
            if code in codes:
                continue
            codes.add(code)
            rows.append({
                "seller": str(item.get("name") or "")[:120],
                "seller_code": code,
                "listings": int(item.get("listings") or 0),
                "location": _location(item),
                "tagline": str(item.get("tagline") or "")[:140],
            })
            if len(rows) >= MAX_SELLERS:
                return rows
    return rows


# ------------------------------------------------------------- caller's own


async def get_my_orders(db: AsyncSession, *, user_id: str) -> list[dict[str, Any]]:
    """The caller's own recent orders. Scoped by `buyer_id` in SQL."""
    rows = (
        await db.execute(
            select(Order)
            .where(Order.buyer_id == user_id)
            .order_by(Order.created_at.desc())
            .limit(MAX_RECENT_ORDERS)
        )
    ).scalars().all()
    return [
        {
            "order": o.order_number,
            "status": o.status,
            "total": naira(o.total_minor),
            "placed": _iso(o.created_at),
        }
        for o in rows
    ]


async def get_order_status(db: AsyncSession, *, user_id: str, order_id: str) -> Optional[dict[str, Any]]:
    """One order's status — only if the caller bought it or belongs to the
    selling business. Any other caller (including a guessed/leaked order
    id) gets None; the existence of the order is not confirmed."""
    order = await db.get(Order, order_id)
    if order is None:
        return None
    if order.buyer_id != user_id:
        membership = await db.scalar(
            select(BusinessMembership.id).where(
                BusinessMembership.user_id == user_id,
                BusinessMembership.business_id == order.business_id,
                BusinessMembership.is_active.is_(True),
            )
        )
        if membership is None:
            return None
    return {
        "order": order.order_number,
        "status": order.status,
        "total": naira(order.total_minor),
        "placed": _iso(order.created_at),
    }


async def _caller_businesses(db: AsyncSession, user_id: str) -> list[Business]:
    memberships = (
        await db.execute(
            select(Business)
            .join(BusinessMembership, BusinessMembership.business_id == Business.id)
            .where(
                BusinessMembership.user_id == user_id,
                BusinessMembership.is_active.is_(True),
                Business.is_active.is_(True),
            )
            .order_by(BusinessMembership.created_at.desc())
            .limit(MAX_BUSINESS_BLOCKS)
        )
    ).scalars().all()
    return list(memberships)


async def _business_performance(db: AsyncSession, business: Business) -> dict[str, Any]:
    """Today at one of the caller's shops, via the seller dashboard's own
    `summarize` — the identical figures the owner's app screen shows."""
    today = date.today()
    summary = await summarize(db, business, date_from=today, date_to=today)
    open_orders = await db.scalar(
        select(func.count(Order.id)).where(
            Order.business_id == business.id,
            Order.status.in_([OrderStatus.REQUESTED, OrderStatus.APPROVED]),
        )
    )
    return {
        "shop": business.name,
        "date": today.isoformat(),
        "sales_count": int(summary.get("sales_count") or 0),
        "revenue": naira(summary.get("revenue_minor")),
        "net_profit": naira(summary.get("net_profit_minor")),
        "open_orders": int(open_orders or 0),
        "owed_to_shop": naira(summary.get("receivables_minor")),
        "low_stock": _low_stock_names(summary),
        "top_products_today": [
            {"item": str(p.get("name") or "")[:80], "units": float(p.get("units") or 0)}
            for p in (summary.get("top_products") or [])[:5]
        ],
    }


def _low_stock_names(summary: dict[str, Any]) -> list[str]:
    rows = summary.get("products_below_reorder") or []
    return [str(row.get("name") or "")[:80] for row in rows[:5] if row.get("name")]


async def get_my_shop_summary(db: AsyncSession, *, user_id: str) -> list[dict[str, Any]]:
    """Performance blocks for businesses the caller is an active member of
    (most recent memberships first, capped) — the caller's own takings,
    and nobody else's."""
    businesses = await _caller_businesses(db, user_id)
    return [await _business_performance(db, business) for business in businesses]


#: The closed registry. Stage 2's tool-call validation checks attempted
#: calls against exactly these names; nothing may be added at runtime.
AI_TOOLS = {
    "get_my_orders": get_my_orders,
    "get_my_shop_summary": get_my_shop_summary,
    "get_order_status": get_order_status,
    "search_public_listings": search_public_listings,
    "search_public_sellers": search_public_sellers,
    "get_marketplace_pulse": get_marketplace_pulse,
}

AI_TOOL_NAMES = frozenset(AI_TOOLS)
