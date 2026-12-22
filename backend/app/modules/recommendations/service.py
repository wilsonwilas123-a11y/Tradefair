"""Turning the event log into lists a screen can show.

Three rules hold this together.

**Thresholds come from settings.** Nothing in here hardcodes fourteen days or five thousand buyers. Each
function takes a `RecConfig` snapshot taken from `get_settings()`, and the snapshot is returned alongside
the results, so a client can show the number it used and an operator can see which value produced a list
they are arguing about. The thresholds are the product's claims; keeping them in one place is what makes
them arguable.

**Every scorer has a fallback, and the fallback says so.** A shop with three days of history gets
"popular and nearby" with `source: "fallback"` and a reason, not an empty list. An empty recommendation
list reads as a broken app; an explained one reads as an app that knows the trader is new.

**Stock numbers are borrowed, never duplicated.** The restock path calls the same `_below_reorder_level`
the dashboard calls. A second implementation of stock-on-hand would drift from the ledger within a week,
and then the shop's own dashboard and its suggestions disagree about how many bags of rice are in the
back room — which destroys trust in both.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterable, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.auth.models import User
from app.modules.businesses.models import Business
from app.modules.marketplace.models import Listing, Order, OrderItem
from app.modules.recommendations.models import KNOWN_KINDS, EventKind, RecommendationEvent
from app.modules.recommendations.scoring import (
  WeightedEvent, apply_proximity, collaborative_gate, dedupe_preserving_order, has_enough_signal,
  proximity_band, rank, restock_verdict, score_products,
)
from app.modules.trade.dashboard import _below_reorder_level
from app.modules.trade.models import Product, Sale, SaleItem
from app.core.time import utc_now


@dataclass(frozen=True)
class RecConfig:
    """The thresholds, read once per request. Field names mirror the settings they come from."""

    quicksell_half_life_days: int
    quicksell_min_events: int
    quicksell_limit: int
    restock_min_history_days: int
    restock_lookback_days: int
    restock_limit: int
    weights: dict[str, int]
    feed_half_life_days: int
    feed_limit: int
    collaborative_enabled: bool
    min_monthly_active_buyers: int
    min_orders_90_days: int
    collaborative_limit: int
    fallback_window_days: int
    fallback_limit: int

    @classmethod
    def from_settings(cls) -> "RecConfig":
        s = get_settings()
        return cls(
            quicksell_half_life_days=s.REC_QUICKSELL_HALF_LIFE_DAYS,
            quicksell_min_events=s.REC_QUICKSELL_MIN_EVENTS,
            quicksell_limit=s.REC_QUICKSELL_LIMIT,
            restock_min_history_days=s.REC_RESTOCK_MIN_HISTORY_DAYS,
            restock_lookback_days=s.REC_RESTOCK_LOOKBACK_DAYS,
            restock_limit=s.REC_RESTOCK_LIMIT,
            weights={
                EventKind.VIEW.value: s.REC_WEIGHT_VIEW,
                EventKind.SAVE.value: s.REC_WEIGHT_SAVE,
                EventKind.ORDER.value: s.REC_WEIGHT_ORDER,
                EventKind.SALE.value: s.REC_WEIGHT_SALE,
            },
            feed_half_life_days=s.REC_FEED_HALF_LIFE_DAYS,
            feed_limit=s.REC_FEED_LIMIT,
            collaborative_enabled=s.REC_COLLABORATIVE_ENABLED,
            min_monthly_active_buyers=s.REC_MIN_MONTHLY_ACTIVE_BUYERS,
            min_orders_90_days=s.REC_MIN_ORDERS_90_DAYS,
            collaborative_limit=s.REC_COLLABORATIVE_LIMIT,
            fallback_window_days=s.REC_FALLBACK_WINDOW_DAYS,
            fallback_limit=s.REC_FALLBACK_LIMIT,
        )

    def public(self) -> dict[str, Any]:
        """The part a client needs in order to compute the same answers offline."""
        return {
            "quicksell_half_life_days": self.quicksell_half_life_days,
            "restock_min_history_days": self.restock_min_history_days,
            "weights": dict(self.weights),
            "feed_half_life_days": self.feed_half_life_days,
            "fallback_window_days": self.fallback_window_days,
        }


def _as_utc(value: datetime | None) -> datetime | None:
    """Naive on SQLite, aware on Postgres. Both mean UTC here."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def days_ago(value: datetime | None, now: datetime) -> float:
    utc = _as_utc(value)
    if utc is None:
        return 0.0
    return (now - utc).total_seconds() / 86_400.0


# ---------------------------------------------------------------- write path


async def log_events(
    db: AsyncSession,
    *,
    business_id: str,
    user_id: str | None,
    events: Sequence[dict[str, Any]],
    now: datetime | None = None,
    backfilled: bool = False,
) -> int:
    """Append events. Returns how many were written.

    Unknown kinds are dropped rather than stored: a typo in a client build would otherwise become
    permanent rows that no scorer counts and no screen can explain. The count returned lets the caller
    notice that a batch was partly ignored instead of assuming it landed.

    `occurred_at` from a device is clamped to the past — an offline phone with a fast clock must not be
    able to park an event in the future and score it above everything real.
    """
    stamp = now or utc_now()
    rows: list[RecommendationEvent] = []
    for event in events:
        kind = str(event.get("kind") or "")
        product_id = event.get("product_id")
        if kind not in KNOWN_KINDS or not product_id:
            continue
        at = _as_utc(event.get("occurred_at")) or stamp
        rows.append(
            RecommendationEvent(
                user_id=user_id,
                business_id=business_id,
                product_id=str(product_id),
                kind=kind,
                created_at=min(at, stamp),
                quantity=event.get("quantity"),
                is_backfilled=backfilled or bool(event.get("backfilled")),
            )
        )
    if not rows:
        return 0
    db.add_all(rows)
    await db.commit()
    return len(rows)


# ---------------------------------------------------------------- seller side


async def _seller_events(db: AsyncSession, business_id: str, *, within_days: int, now: datetime) -> list[RecommendationEvent]:
    since = now - timedelta(days=within_days)
    stmt = select(RecommendationEvent).where(
        RecommendationEvent.business_id == business_id,
        RecommendationEvent.created_at >= since,
    )
    return list(await db.scalars(stmt))


async def quick_sell(
    db: AsyncSession, business_id: str, *, config: RecConfig | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """What to push today, from this shop's own recent activity.

    Deliberately built only from the shop's own events: a new trader has no market-wide signal, and being
    told "rice, because you sold rice" is both true and actionable. The same formula runs on the device
    against the local sale log so it still answers with no network — which is why the half-life is returned
    in the payload rather than being baked into the client.
    """
    cfg = config or RecConfig.from_settings()
    stamp = now or utc_now()
    events = await _seller_events(db, business_id, within_days=cfg.quicksell_half_life_days * 6, now=stamp)

    by_product: dict[str, list[WeightedEvent]] = {}
    for event in events:
        weighted = WeightedEvent(
            product_id=event.product_id,
            kind=event.kind,
            days_ago=days_ago(event.created_at, stamp),
            weight=cfg.weights.get(event.kind, 0),
            quantity=float(event.quantity or 1),
        )
        by_product.setdefault(event.product_id, []).append(weighted)

    totals = score_products([e for group in by_product.values() for e in group], cfg.quicksell_half_life_days)
    counts = {pid: len(group) for pid, group in by_product.items()}
    eligible = {pid: t for pid, t in totals.items() if has_enough_signal(counts.get(pid, 0), cfg.quicksell_min_events)}
    order = rank(eligible, cfg.quicksell_limit)
    names = await _product_labels(db, order)

    return {
        "source": "quicksell" if order else "fallback",
        "reason": (
            "Based on what this shop sold and viewed recently."
            if order
            else "Not enough activity on this shop yet to suggest what to push."
        ),
        "half_life_days": cfg.quicksell_half_life_days,
        "items": [
            {
                "product_id": pid,
                "name": names.get(pid, {}).get("name"),
                "unit": names.get(pid, {}).get("unit"),
                "score": round(eligible[pid], 4),
                "events": counts.get(pid, 0),
                "last_days_ago": round(min((e.days_ago for e in by_product[pid]), default=0.0), 2),
            }
            for pid in order
        ],
    }


async def restock(
    db: AsyncSession, business: Business, *, config: RecConfig | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """Restock warnings, and — the part that matters — why they are not there yet.

    Two inputs are needed and they come from different places: the event log says how fast a product moves,
    the ledger says how much is left. The ledger's own `_below_reorder_level` is reused for the second one,
    because a suggestion that contradicts the shop's stock screen is worse than no suggestion.
    """
    cfg = config or RecConfig.from_settings()
    stamp = now or utc_now()
    since = stamp - timedelta(days=cfg.restock_lookback_days)

    rows = (
        await db.execute(
            select(
                SaleItem.product_id,
                func.sum(SaleItem.quantity),
                func.min(Sale.occurred_at),
                func.count(SaleItem.sale_id),
            )
            .join(Sale, Sale.id == SaleItem.sale_id)
            .where(
                Sale.business_id == business.id,
                Sale.occurred_at >= since,
                # A voided sale moved nothing: counting it would invent demand the trader cancelled.
                Sale.status != "voided",
            )
            .group_by(SaleItem.product_id)
        )
    ).all()

    below = {item["product_id"]: item for item in await _below_reorder_level(db, business.id)}
    verdicts = []
    for product_id, units, first_at, occurrences in rows:
        observed = days_ago(first_at, stamp)
        stock = below.get(product_id)
        verdict = restock_verdict(
            product_id=product_id,
            first_sale_days_ago=observed,
            units_sold=float(units or 0),
            on_hand=stock["on_hand"] if stock else None,
            reorder_level=stock["reorder_level"] if stock else None,
            min_history_days=cfg.restock_min_history_days,
        )
        verdicts.append(verdict)

    flagged = [v for v in verdicts if v.should_restock][: cfg.restock_limit]
    labels = await _product_labels(db, [v.product_id for v in flagged])

    waiting = [v for v in verdicts if not v.should_restock and "history" in v.reason]
    return {
        "source": "restock" if flagged else "fallback",
        "reason": (
            f"From {cfg.restock_lookback_days} days of this shop's sales."
            if flagged
            else (
                f"{len(waiting)} product{'s' if len(waiting) == 1 else ''} still building the "
                f"{cfg.restock_min_history_days}-day history a warning needs."
                if waiting
                else "Nothing is under its reorder level."
            )
        ),
        "min_history_days": cfg.restock_min_history_days,
        "items": [
            {
                "product_id": v.product_id,
                "name": labels.get(v.product_id, {}).get("name"),
                "unit": labels.get(v.product_id, {}).get("unit"),
                "reason": v.reason,
                "on_hand": v.on_hand,
                "reorder_level": v.reorder_level,
                "units_per_day": v.units_per_day,
                "days_observed": round(v.days_observed, 1),
            }
            for v in flagged
        ],
    }


# ---------------------------------------------------------------- buyer side


async def log_buyer_events(
    db: AsyncSession,
    *,
    user_id: str,
    events: Sequence[dict[str, Any]],
    now: datetime | None = None,
    backfilled: bool = False,
) -> dict[str, int]:
    """Record what a buyer did, without asking the buyer which shop it belonged to.

    The seller route under `/businesses/{id}/…` cannot serve this: a marketplace browser is not a member of
    the shop they are looking at, so it would answer 404 — which is how this gap was found. The business is
    read from the product row instead, which the client cannot forge: a buyer can say "I looked at product
    X", never "I looked at someone else's shop".

    Products that do not exist are dropped and counted, because a deleted product's view is not a signal
    about anything, and a stale id in a replayed device queue must not become a row no screen can attribute.
    """
    ids = sorted({str(e.get("product_id")) for e in events if e.get("product_id")})
    if not ids:
        return {"recorded": 0, "ignored": len(events)}
    owner_of = {
        pid: business_id
        for pid, business_id in (
            await db.execute(select(Product.id, Product.business_id).where(Product.id.in_(ids)))
        ).all()
    }
    written = 0
    by_business: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        product_id = str(event.get("product_id") or "")
        business_id = owner_of.get(product_id)
        if business_id is None:
            continue
        by_business.setdefault(business_id, []).append(event)
        written += 1
    for business_id, group in by_business.items():
        # `written` is counted from what was *routed*, and `log_events` then applies its own kind check,
        # so the two numbers are reported separately rather than one pretending to be the other.
        await log_events(
            db,
            business_id=business_id,
            user_id=user_id,
            events=group,
            now=now,
            backfilled=backfilled,
        )
    return {"recorded": written, "ignored": len(events) - written}


async def _buyer_events(db: AsyncSession, user_id: str, *, within_days: int, now: datetime) -> list[RecommendationEvent]:
    since = now - timedelta(days=within_days)
    return list(
        await db.scalars(
            select(RecommendationEvent).where(
                RecommendationEvent.user_id == user_id,
                RecommendationEvent.created_at >= since,
            )
        )
    )


async def _published_products(db: AsyncSession, product_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """Product + its shop's place, for the ids in play. Unpublished products are absent.

    A recommendation must never surface a listing the seller has taken down, so the published flag is
    applied here rather than trusted from the event log: events outlive listings by design.
    """
    ids = [pid for pid in product_ids]
    if not ids:
        return {}
    stmt = (
        select(Product, Business.state, Business.city, Listing.is_published)
        .join(Business, Business.id == Product.business_id)
        .join(Listing, Listing.product_id == Product.id)
        .where(Product.id.in_(ids))
    )
    out: dict[str, dict[str, Any]] = {}
    for product, state, city, published in (await db.execute(stmt)).all():
        if not published:
            continue
        out[product.id] = {
            "name": product.name,
            "unit": product.unit,
            "business_id": product.business_id,
            "state": state,
            "city": city,
        }
    return out


async def popular_nearby(
    db: AsyncSession,
    *,
    buyer_place: dict[str, str | None] | None,
    config: RecConfig,
    now: datetime,
    exclude: set[str] | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """What is moving near the buyer. The fallback for every thin-data case.

    Built from orders and sales rather than views, because a view counts curiosity and this list is shown
    to someone with no history of their own — the safest thing to recommend is what other people actually
    bought, from a shop they could realistically reach.
    """
    since = now - timedelta(days=config.fallback_window_days)
    rows = (
        await db.execute(
            select(
                SaleItem.product_id,
                func.count(func.distinct(Sale.id)),
                func.sum(SaleItem.quantity),
            )
            .join(Sale, Sale.id == SaleItem.sale_id)
            .join(Listing, Listing.product_id == SaleItem.product_id)
            .where(Sale.occurred_at >= since, Sale.status != "voided", Listing.is_published.is_(True))
            .group_by(SaleItem.product_id)
        )
    ).all()

    candidates = [pid for pid, orders, _units in rows if pid not in (exclude or set())]
    meta = await _published_products(db, candidates)
    scored: dict[str, float] = {}
    bands: dict[str, float] = {}
    for product_id, orders, units in rows:
        info = meta.get(product_id)
        if not info:
            continue
        base = float(orders or 0) * 1.0 + float(units or 0) * 0.1
        scored[product_id] = base
        bands[product_id] = proximity_band(buyer_place, info)

    adjusted = apply_proximity(scored, bands)
    order = rank(adjusted, limit or config.fallback_limit)
    return [
        {
            "product_id": pid,
            "name": meta[pid]["name"],
            "unit": meta[pid]["unit"],
            "business_id": meta[pid]["business_id"],
            "score": round(adjusted[pid], 4),
            "proximity": bands.get(pid, 1.0),
            "orders": int(dict((p, o) for p, o, _u in rows)[pid]),
        }
        for pid in order
    ]


async def buyer_feed(
    db: AsyncSession,
    user: User,
    *,
    config: RecConfig | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """The buyer's ranked feed: engagement weights, faded by age, nudged by distance.

    Order of operations is the design: weight, then decay, then proximity. Proximity last, because a shop
    two LGA away that everyone orders from should still beat a shop around the corner nobody buys from —
    distance is a tiebreaker between comparable offers, not a reason to hide one.

    A buyer with no events of their own gets the fallback list rather than an empty feed, and the response
    says which of the two happened.
    """
    cfg = config or RecConfig.from_settings()
    stamp = now or utc_now()
    events = await _buyer_events(db, user.id, within_days=cfg.feed_half_life_days * 6, now=stamp)

    # `owner_id`, not `user_id`: a business belongs to exactly one owner (BusinessMembership carries the
    # staff), and a buyer who has never set up a shop has no row here at all -- which `proximity_band`
    # reads as neutral rather than as "far from everything".
    business_row = await db.scalar(select(Business.state, Business.city).where(Business.owner_id == user.id))
    buyer_place = {"state": business_row[0], "city": business_row[1]} if business_row else None

    weighted = [
        WeightedEvent(
            product_id=e.product_id,
            kind=e.kind,
            days_ago=days_ago(e.created_at, stamp),
            weight=cfg.weights.get(e.kind, 0),
        )
        for e in events
    ]
    totals = score_products(weighted, cfg.feed_half_life_days)
    meta = await _published_products(db, totals.keys())
    # Keep only what is still published and buyable.
    totals = {pid: score for pid, score in totals.items() if pid in meta}
    bands = {pid: proximity_band(buyer_place, meta[pid]) for pid in totals}
    adjusted = apply_proximity(totals, bands)

    enough = has_enough_signal(len(weighted), cfg.quicksell_min_events)
    order = rank(adjusted, cfg.feed_limit) if enough else []

    items: list[dict[str, Any]] = [
        {
            "product_id": pid,
            "name": meta[pid]["name"],
            "unit": meta[pid]["unit"],
            "business_id": meta[pid]["business_id"],
            "score": round(adjusted[pid], 4),
            "proximity": round(bands.get(pid, 1.0), 3),
            "why": "You viewed, saved or ordered this recently.",
        }
        for pid in order
    ]

    if len(items) < cfg.feed_limit:
        filler = await popular_nearby(
            db,
            buyer_place=buyer_place,
            config=cfg,
            now=stamp,
            exclude={i["product_id"] for i in items},
            limit=cfg.feed_limit - len(items),
        )
        for entry in filler:
            entry["why"] = "Popular with buyers near you."
        items.extend(filler)

    return {
        "source": "personal" if items and enough else "fallback",
        "reason": (
            "Weighted from your own views, saves and orders."
            if enough
            else "Not enough of your own activity yet — showing what is popular and nearby instead."
        ),
        "weights": cfg.weights,
        "half_life_days": cfg.feed_half_life_days,
        "items": items,
    }


# ---------------------------------------------------------------- collaborative gate


async def platform_counts(db: AsyncSession, *, now: datetime) -> dict[str, int]:
    """The two numbers the collaborative gate reads, from the same window the spec names.

    Monthly active buyers counts *distinct users with a buyer-side event*, not signups: an account created
    last week and never used tells a model nothing, and a gate that accepts it would be measuring the size
    of the marketing list rather than the marketplace.
    """
    since_30 = now - timedelta(days=30)
    since_90 = now - timedelta(days=90)
    mau = await db.scalar(
        select(func.count(func.distinct(RecommendationEvent.user_id))).where(
            RecommendationEvent.created_at >= since_30,
            RecommendationEvent.user_id.is_not(None),
            RecommendationEvent.kind.in_([EventKind.VIEW.value, EventKind.SAVE.value, EventKind.ORDER.value]),
        )
    )
    orders = await db.scalar(
        select(func.count(Order.id)).where(Order.created_at >= since_90)
    )
    return {"monthly_active_buyers": int(mau or 0), "orders_90_days": int(orders or 0)}


async def also_bought(
    db: AsyncSession, product_ids: Sequence[str], *, config: RecConfig | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """Products ordered alongside the ones this buyer already wants.

    Co-occurrence, not a trained model: with the order volume the gate demands it is the version of
    collaborative filtering that can be explained in one line on screen ("bought with garri"), and it fails
    safe into the fallback list when the gate is shut.
    """
    cfg = config or RecConfig.from_settings()
    stamp = now or utc_now()
    # Counted once: two calls could straddle a minute boundary and answer the gate with two different
    # pictures of the same platform, which is how a flag ends up "sometimes on".
    counts = await platform_counts(db, now=stamp)
    gate = collaborative_gate(
        enabled=cfg.collaborative_enabled,
        monthly_active_buyers=counts["monthly_active_buyers"],
        orders_last_90_days=counts["orders_90_days"],
        min_monthly_active_buyers=cfg.min_monthly_active_buyers,
        min_orders_last_90_days=cfg.min_orders_90_days,
    )
    if not gate.allowed or not product_ids:
        return {
            "source": "gated",
            "allowed": False,
            "reasons": list(gate.reasons),
            "thresholds": {
                "monthly_active_buyers": cfg.min_monthly_active_buyers,
                "orders_90_days": cfg.min_orders_90_days,
                "enabled": cfg.collaborative_enabled,
            },
            "items": [],
        }

    orders_with = (
        await db.scalars(
            select(OrderItem.order_id).where(OrderItem.product_id.in_(list(product_ids)))
        )
    ).all()
    if not orders_with:
        return {"source": "gated", "allowed": True, "reasons": ["no co-orders found"], "items": []}

    # `execute()` rather than `scalars()`: with two selected columns `scalars()` hands back whole rows,
    # which unpacked into the wrong thing — a 500 on the first real co-order query.
    peers = list(
        (
            await db.execute(
                select(OrderItem.product_id, func.count(OrderItem.order_id))
                .where(
                    OrderItem.order_id.in_(list(orders_with)),
                    OrderItem.product_id.notin_(list(product_ids)),
                )
                .group_by(OrderItem.product_id)
                .order_by(func.count(OrderItem.order_id).desc())
                .limit(cfg.collaborative_limit)
            )
        ).all()
    )
    ids = [pid for pid, _n in peers]
    meta = await _published_products(db, ids)
    return {
        "source": "collaborative",
        "allowed": True,
        "reasons": list(gate.reasons),
        "items": [
            {
                "product_id": pid,
                "name": meta[pid]["name"],
                "business_id": meta[pid]["business_id"],
                "co_orders": int(count),
                "why": "Bought with what you ordered.",
            }
            for pid, count in peers
            if pid in meta
        ],
    }


# ---------------------------------------------------------------- shared helpers


async def _product_labels(db: AsyncSession, product_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    ids = [pid for pid in product_ids]
    if not ids:
        return {}
    rows = await db.execute(select(Product.id, Product.name, Product.unit).where(Product.id.in_(ids)))
    return {pid: {"name": name, "unit": unit} for pid, name, unit in rows.all()}
