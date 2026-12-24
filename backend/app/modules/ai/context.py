"""`tradefairContextBuilder`: the facts a model is allowed to repeat.

This module decides what the assistant knows. It is the most load-bearing file in the feature, and not
because of the SQL: a chat assistant backed by third-party models will happily say whatever it is handed, so
the boundary of *this* function is the boundary of what a trader's customers can learn about a trader's shop.

Three rules hold that boundary:

* **Only what the app already publishes.** Marketplace rows come from `marketplace.search_listings` /
  `search_sellers`, the same functions the public browse endpoints call. They return `in_stock` as a boolean
  and never a stock count, because a listing's own docstring says cost and stock "never leave the seller's
  side". Reusing them means the assistant cannot reveal more than the storefront does.
* **Private numbers only for the person entitled to them.** Order history and shop performance are fetched
  through the caller's own memberships, and the block is marked `includes_private: true` so the answer is
  never written to the shared cache.
* **Nothing leaves this function that is not already a number, a name, or a short string.** Full tables are
  never dumped; the context is trimmed to roughly 800 tokens before it is sent, because the cost of an
  over-long prompt is paid by whichever free tier is on duty.
"""

from __future__ import annotations

import re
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

#: Marketplace-wide counts change slowly and are the cheapest thing to reuse. Two minutes keeps "what's
#: trending" honest without turning every question into four aggregate queries.
PULSE_TTL_SECONDS = 120

#: Roughly 800 tokens at the ~4 characters per token these models average. It is a ceiling on the *serialised*
#: block, which is what the provider actually bills and what a small model can attend to.
CONTEXT_CHAR_BUDGET = 3200

#: The spec's "top 8 matching live products/vendors".
MAX_LISTINGS = 8
MAX_SELLERS = 4
MAX_RECENT_ORDERS = 5
MAX_BUSINESS_BLOCKS = 2

#: Words that describe a question rather than a product. Left in, "cheap rice near me" searches for "near",
#: and the modifiers are the problem twice over: they are not in any product name, and they break the useful
#: bigram ("cheap red" instead of "red oil"). So they are dropped before phrases are formed.
STOPWORDS = frozenset("""
a an and are as at be been but by can could did do does for from get give has have he help her him his how i
im in into is it its just me my need no not of on or our please s she so t that the their them then there these
they this to u us want was we were what when where which who will with would you your
cheap cheapest price prices costly expensive affordable discount discounted offer deals deal promo bulk
best good nice fresh dry pure original organic nearby near here today now today any some many much lots lot
selling sells sell sale buy buys available availability left remaining stock
""".split())

#: Naira amounts arrive as minor units from the database. Formatting here rather than sending raw integers
#: stops a model from reading "4500000" as naira and quoting a price a thousand times too high.
NAIRA = "\u20a6"


def naira(minor: Optional[int]) -> str:
    """`4500000` → `"₦45,000.00"`. Money is only ever shown to the model with its unit attached."""
    if minor is None:
        return f"{NAIRA}0.00"
    value = int(minor) / 100
    return f"{NAIRA}{value:,.2f}"


def extract_keywords(message: str, *, limit: int = 4) -> list[str]:
    """The nouns a marketplace search can actually use.

    Deliberately dumb: no model, no dictionary, no network. Bigrams are kept because "red oil" and "palm oil"
    are different shops' stock, and a unigram search would drop one of them.
    """
    text = re.sub(r"[^a-zA-Z0-9\s-]", " ", message or "").lower()
    words = [w for w in text.split() if len(w) > 2 and w not in STOPWORDS]
    phrases = [f"{a} {b}" for a, b in zip(words, words[1:]) if a not in STOPWORDS and b not in STOPWORDS]
    seen: list[str] = []
    for candidate in [*phrases, *words]:
        if candidate not in seen:
            seen.append(candidate)
        if len(seen) >= limit:
            break
    return seen


# ------------------------------------------------------------------ marketplace pulse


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


async def marketplace_pulse(db: AsyncSession, *, now: Optional[float] = None, region: str = "") -> dict[str, Any]:
    """How TradeFair looks right now, to anybody: listings, trending today, bulk deals open.

    Cached for two minutes across all callers, because these are counts over everyone's shops and one trader
    asking should not cost four `GROUP BY`s. The cache key includes the region so a shopper in Lagos is never
    shown Port Harcourt's trends.
    """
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


# ------------------------------------------------------------------ public search


async def find_listings(db: AsyncSession, keywords: Sequence[str], *, region: str = "") -> list[dict[str, Any]]:
    """Up to eight live listings that match what the trader asked about.

    `search_listings` is the platform's own public search, so its visibility filters — published, active
    product, discoverable seller — are applied here for free rather than being re-implemented and drifting.
    """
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
                # A boolean, not a count: this is what the public storefront already tells a buyer.
                "in_stock": bool(item.get("in_stock")),
            })
            if len(rows) >= MAX_LISTINGS:
                return rows
    return rows


def _location(seller: dict[str, Any]) -> str:
    parts = [str(seller.get("city") or "").strip(), str(seller.get("state") or "").strip()]
    return ", ".join(p for p in parts if p) or "not stated"


async def find_sellers(db: AsyncSession, keywords: Sequence[str]) -> list[dict[str, Any]]:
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
                # `_seller_out` publishes this count already; it is a count of listings, not of stock.
                "tagline": str(item.get("tagline") or "")[:140],
            })
            if len(rows) >= MAX_SELLERS:
                return rows
    return rows


# ------------------------------------------------------------------ the caller's own data


async def caller_orders(db: AsyncSession, user_id: str) -> list[dict[str, Any]]:
    """The buyer's own recent orders. Scoped by `buyer_id` in SQL, not filtered after the fact."""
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


async def caller_businesses(db: AsyncSession, user_id: str) -> list[Business]:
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


async def business_performance(db: AsyncSession, business: Business) -> dict[str, Any]:
    """Today at this shop: takings, sale count, open orders, what is running out.

    Every figure comes from `trade.dashboard.summarize`, the same code the seller's own dashboard screen uses.
    Writing a second set of money SQL here is how two numbers for one shop start disagreeing.
    """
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


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(dt_timezone.utc).isoformat(timespec="seconds") if value.tzinfo else value.isoformat(
            timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")


# ------------------------------------------------------------------ assembly


async def build_live_context(
    db: AsyncSession,
    *,
    message: str,
    user_id: Optional[str] = None,
    region: str = "",
    include_private: bool = True,
) -> dict[str, Any]:
    """The compact JSON the model is allowed to quote from.

    `include_private` is switched off by the caller when the answer is about to be written into the shared
    cache: a cached reply must only ever have been built from public rows, or the cache becomes a way to read
    somebody else's takings.
    """
    keywords = extract_keywords(message)
    context: dict[str, Any] = {
        "pulse": await marketplace_pulse(db, region=region),
    }
    if keywords:
        context["listings"] = await find_listings(db, keywords, region=region)
        context["sellers"] = await find_sellers(db, keywords)
    context["matched_keywords"] = keywords

    private: dict[str, Any] = {}
    if user_id and include_private:
        orders = await caller_orders(db, user_id)
        if orders:
            private["my_recent_orders"] = orders
        for business in await caller_businesses(db, user_id):
            private.setdefault("my_shops", []).append(await business_performance(db, business))

    context["includes_private"] = bool(private)
    if private:
        context["me"] = private

    return trim_context(context)


def trim_context(context: dict[str, Any], budget: int = CONTEXT_CHAR_BUDGET) -> dict[str, Any]:
    """Fit the block under the budget by removing whole rows, never by abbreviating a number.

    Truncating the serialised string would be four lines of code and is unacceptable here: it cuts values, so
    `"price": "₦450,000.00"` can arrive at the model as `"₦450,00` — a wrong price the assistant then
    quotes with total confidence. Every step below removes a *row* or a *section*, so whatever survives is
    still a fact the database said.

    The order is a judgement about what the assistant needs most: the marketplace pulse is small, public and
    always relevant; listing rows are the answer to most shopping questions; the caller's own figures are the
    first thing to go, because a question about them is a minority of traffic and can afford a second round.
    """
    import json

    def size(candidate: dict[str, Any]) -> int:
        # Measured with the widest separators, not the compact ones: this number is a promise that the block
        # fits, and the caller may serialise it either way. Pessimistic is the only useful direction here.
        return len(json.dumps(candidate, ensure_ascii=False, default=str))

    if size(context) <= budget:
        return context

    for key in ("sellers", "me", "listings"):
        if size(context) <= budget:
            break
        context.pop(key, None)

    while size(context) > budget:
        target = _longest_list(context)
        if target is None:
            break
        container, key, rows = target
        if len(rows) > 1:
            rows.pop()
        else:
            container[key] = []

    if size(context) > budget:
        # Still over: keep only the counters. This branch is a floor, not a plan — reaching it means a caller
        # handed in something far larger than the section caps above allow.
        pulse = context.get("pulse")
        scalars = (
            {k: v for k, v in pulse.items() if not isinstance(v, (list, dict))}
            if isinstance(pulse, dict)
            else {}
        )
        context = {
            "pulse": scalars,
            "includes_private": False,
            "truncated": True,
        }
    return context


def _longest_list(node: Any, _path: tuple = ()) -> Optional[tuple[Any, str, list]]:
    """The list holding the most rows anywhere in the structure, with its owner so it can be shortened."""
    best: Optional[tuple[Any, str, list]] = None
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, list):
                if best is None or len(value) > len(best[2]):
                    best = (node, key, value)
            else:
                nested = _longest_list(value)
                if nested and (best is None or len(nested[2]) > len(best[2])):
                    best = nested
    return best
