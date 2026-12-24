import math
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import as_utc, utc_now
from app.modules.auth.models import User
from app.modules.markets.models import Market, PriceReport
from app.modules.trade.common import like_pattern, LIKE_ESCAPE
from app.modules.trade.models import Product

ROAD_FACTOR = 1.3          # straight line understates road distance; a stated assumption
MAX_REPORTS_PER_DAY = 100


def product_key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def integer_median(values: list[int]) -> int:
    ordered = sorted(values)
    if not ordered:
        return 0
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    average = (Decimal(ordered[middle - 1]) + Decimal(ordered[middle])) / Decimal("2")
    return int(average.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def km_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Straight-line distance (haversine) scaled by ROAD_FACTOR. An estimate, not a route."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h)) * ROAD_FACTOR


async def add_market(db: AsyncSession, user: User, payload: dict[str, Any]) -> Market:
    m = Market(created_by=user.id, **payload)
    db.add(m)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That market is already listed in this city.") from exc
    return m


async def list_markets(db: AsyncSession, state: str | None, city: str | None) -> list[Market]:
    stmt = select(Market).where(Market.is_active.is_(True)).order_by(Market.state, Market.city, Market.name)
    if state:
        stmt = stmt.where(func.lower(Market.state) == state.strip().lower())
    if city:
        stmt = stmt.where(func.lower(Market.city) == city.strip().lower())
    return list(await db.scalars(stmt.limit(200)))


async def report_price(db: AsyncSession, user: User, market_id: str, payload: dict[str, Any]) -> PriceReport:
    if await db.get(Market, market_id) is None:
        raise HTTPException(404, "Market not found.")
    recent = await db.scalar(select(func.count(PriceReport.id)).where(
        PriceReport.reporter_id == user.id, PriceReport.observed_at > utc_now() - timedelta(days=1)))
    if (recent or 0) >= MAX_REPORTS_PER_DAY:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Daily price-report limit reached.")
    r = PriceReport(market_id=market_id, product_key=product_key(payload["product_name"]),
                    product_name=payload["product_name"].strip(), unit=payload["unit"].strip().lower(),
                    price_minor=payload["price_minor"], reporter_id=user.id)
    db.add(r)
    await db.commit()
    return r


async def prices(db: AsyncSession, market_id: str, product: str | None) -> list[PriceReport]:
    stmt = select(PriceReport).where(PriceReport.market_id == market_id).order_by(PriceReport.observed_at.desc())
    if product:
        stmt = stmt.where(PriceReport.product_key.ilike(like_pattern(product_key(product)), escape=LIKE_ESCAPE))
    return list(await db.scalars(stmt.limit(100)))


async def price_history(
    db: AsyncSession,
    *,
    product: str,
    unit: str | None,
    days: int,
    market_id: str | None,
) -> dict[str, Any]:
    """Aggregate only exact-key trader reports into daily observed-price points."""
    key = product_key(product)
    if not key:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Product must not be blank.")

    cutoff = utc_now() - timedelta(days=days)
    stmt = (
        select(PriceReport, Market.name)
        .join(Market, Market.id == PriceReport.market_id)
        .where(PriceReport.product_key == key, PriceReport.observed_at >= cutoff)
        .order_by(PriceReport.observed_at)
    )
    if unit:
        stmt = stmt.where(PriceReport.unit == unit.strip().lower())
    if market_id:
        stmt = stmt.where(PriceReport.market_id == market_id)

    rows = (await db.execute(stmt)).all()
    by_day: dict[date, list[tuple[PriceReport, str]]] = {}
    timestamps: list[datetime] = []
    for report, market_name in rows:
        observed_at = as_utc(report.observed_at)
        if observed_at is None:
            continue
        timestamps.append(observed_at)
        by_day.setdefault(observed_at.date(), []).append((report, market_name))

    points: list[dict[str, Any]] = []
    for observed_date, day_rows in sorted(by_day.items()):
        reports = [row[0] for row in day_rows]
        market_ids = {report.market_id for report in reports}
        # Daily medians combine all matching reports. Identify the market only if unambiguous.
        only_market = len(market_ids) == 1
        points.append({
            "observed_at": max(as_utc(report.observed_at) for report in reports),
            "price_minor": integer_median([report.price_minor for report in reports]),
            "market_id": reports[0].market_id if only_market else None,
            "market": day_rows[0][1] if only_market else None,
            "report_count": len(reports),
        })

    report_count = len(timestamps)
    confidence = _confidence(report_count) if report_count else None
    thin_data = report_count < 5
    observed_units = {report.unit for report, _market_name in rows}
    if unit:
        resolved_unit = unit.strip().lower()
    elif len(observed_units) == 1:
        resolved_unit = next(iter(observed_units))
    else:
        resolved_unit = None
    if not report_count:
        reason = "No trader-reported prices were found for this product in the selected period."
    elif report_count < 5:
        reason = f"Thin data: {report_count} trader report(s); at least 5 are needed for high confidence."
    else:
        reason = f"Based on {report_count} trader reports in the selected period."

    values = [report.price_minor for report, _market_name in rows]
    return {
        "product": product.strip(),
        "unit": resolved_unit,
        "days": days,
        "source_date": max(timestamps).date() if timestamps else None,
        "report_count": report_count,
        "confidence": confidence,
        "median_price_minor": integer_median(values) if values else None,
        "lowest_price_minor": min(values) if values else None,
        "highest_price_minor": max(values) if values else None,
        "thin_data": thin_data,
        "reason": reason,
        "points": points,
    }


async def _market_prices(db: AsyncSession, key: str, unit: str | None, max_age_days: int) -> dict[str, list[PriceReport]]:
    stmt = select(PriceReport).where(PriceReport.product_key == key,
                                     PriceReport.observed_at >= utc_now() - timedelta(days=max_age_days))
    if unit:
        stmt = stmt.where(PriceReport.unit == unit)
    by: dict[str, list[PriceReport]] = {}
    for r in await db.scalars(stmt):
        by.setdefault(r.market_id, []).append(r)
    return by


def _confidence(n: int) -> str:
    return "high" if n >= 5 else "medium" if n >= 2 else "low"


async def recommend(db: AsyncSession, *, product: str, unit: str | None, quantity: float,
                    origin: tuple[float, float] | None, cost_per_km_minor: int, max_age_days: int,
                    own_cost_minor: int | None) -> dict[str, Any]:
    by = await _market_prices(db, product_key(product), unit, max_age_days)
    markets = {m.id: m for m in await db.scalars(select(Market).where(Market.id.in_(list(by) or [""]), Market.is_active.is_(True)))}
    rows = []
    for mid, reports in by.items():
        if mid not in markets:
            continue
        m = markets[mid]
        median = integer_median([r.price_minor for r in reports])
        km = km_between(origin, (m.latitude, m.longitude)) if origin else None
        transport = (
            int(
                (Decimal(str(km)) * Decimal(cost_per_km_minor) * Decimal("2")).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            )
            if km is not None
            else None
        )  # there and back
        goods = int(
            (Decimal(median) * Decimal(str(quantity))).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        rows.append({
            "market_id": mid, "market": m.name, "city": m.city, "state": m.state,
            "median_price_minor": median, "lowest_price_minor": min(r.price_minor for r in reports),
            "reports": len(reports), "confidence": _confidence(len(reports)),
            "latest_report_at": max(as_utc(r.observed_at) for r in reports),
            "unit": reports[0].unit,
            "distance_km": round(km, 1) if km is not None else None,
            "transport_cost_minor": transport, "goods_cost_minor": goods,
            "landed_cost_minor": goods + (transport or 0),
            "vs_my_cost_pct": round((median - own_cost_minor) * 100 / own_cost_minor, 1) if own_cost_minor else None,
        })
    rows.sort(key=lambda r: r["landed_cost_minor"])
    return {"product": product, "quantity": quantity,
            "transport_included": origin is not None and cost_per_km_minor > 0,
            "assumptions": {"road_factor": ROAD_FACTOR, "round_trip": True, "max_age_days": max_age_days},
            "markets": rows}


def plan_route(origin: tuple[float, float], stops: list[Market], cost_per_km_minor: int) -> dict[str, Any]:
    """Nearest-neighbour order from the origin and back. Good for a handful of stops."""
    remaining, here, order, total = list(stops), origin, [], 0.0
    while remaining:
        nxt = min(remaining, key=lambda m: km_between(here, (m.latitude, m.longitude)))
        leg = km_between(here, (nxt.latitude, nxt.longitude))
        order.append({"market_id": nxt.id, "market": nxt.name, "city": nxt.city, "leg_km": round(leg, 1)})
        total += leg
        here = (nxt.latitude, nxt.longitude)
        remaining.remove(nxt)
    if order:
        back = km_between(here, origin)
        order.append({"market_id": None, "market": "Back to start", "city": None, "leg_km": round(back, 1)})
        total += back
    transport_cost = int(
        (Decimal(str(total)) * Decimal(cost_per_km_minor)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    return {"stops": order, "total_km": round(total, 1), "transport_cost_minor": transport_cost}


async def shopping_plan(db: AsyncSession, business_id: str, *, items: list[dict[str, Any]],
                        origin: tuple[float, float], cost_per_km_minor: int, max_age_days: int) -> dict[str, Any]:
    products = {p.id: p for p in await db.scalars(select(Product).where(
        Product.business_id == business_id, Product.id.in_([i["product_id"] for i in items])))}
    if len(products) != len({i["product_id"] for i in items}):
        raise HTTPException(404, "Product not found.")
    chosen: list[dict[str, Any]] = []
    missing: list[str] = []
    stop_ids: dict[str, Market] = {}
    for item in items:
        p = products[item["product_id"]]
        rec = await recommend(db, product=p.name, unit=p.unit, quantity=item["quantity"], origin=None,
                              cost_per_km_minor=0, max_age_days=max_age_days, own_cost_minor=p.avg_cost_minor)
        if not rec["markets"]:
            missing.append(p.name)
            continue
        best = min(rec["markets"], key=lambda r: r["goods_cost_minor"])
        chosen.append({"product_id": p.id, "product": p.name, "quantity": item["quantity"], **{
            k: best[k] for k in ("market_id", "market", "median_price_minor", "goods_cost_minor", "reports", "confidence")}})
        stop_ids[best["market_id"]] = await db.get(Market, best["market_id"])
    route = plan_route(origin, list(stop_ids.values()), cost_per_km_minor)
    goods = sum(c["goods_cost_minor"] for c in chosen)
    return {"items": chosen, "no_price_data_for": missing, "route": route, "goods_cost_minor": goods,
            "estimated_total_minor": goods + route["transport_cost_minor"],
            "note": "Estimates from trader-reported prices; confirm at the stall before buying."}


SUGGEST_KINDS = ("market", "street", "area")


async def suggest_sites(db: AsyncSession, *, term: str, kind: str | None = None,
                        state: str | None = None, limit: int = 8) -> list[dict[str, Any]]:
    """Existing location words — markets, streets and areas — matched on the **prefix** typed.

    Why three sources and `kind` rather than a state's official LGA list. `markets` holds the curated,
    mapped names (seeded from OpenStreetMap). `businesses.market_name` and `.street_name` hold what
    traders typed, which includes the hundreds of unmarked markets, streets and junctions no mapping
    service knows about — the whole reason the setup screen asks for a shop position instead of dropping
    a map pin. `businesses.city` holds the areas, which is why the LGA / Area field completes from other
    traders too: Nigeria has 774 LGAs and every published list found on the open web disagreed with the
    others on spelling and membership, so shipping a transcription of one would invent administrative
    facts. Completing from real entered values gets the same convenience without the invention.

    `kind` is the caller's choice, because the field being filled decides what is a useful suggestion:
    offering "Ajdah Street" inside a *market* box is noise. `None` returns all three.

    Prefix, not substring: a trader typing "Ik" wants Ikeja, not every name containing those letters.
    The escape rules come from `prefix_pattern`, so a typed `%` stays a literal.

    What is deliberately *not* returned: the business, its owner, its `line_block`/shop number, or any
    contact field. A location word shared with other traders is what makes the list useful; the stall
    number is what would make it a directory of individual shops.
    """
    from app.modules.businesses.models import Business
    from app.modules.trade.common import LIKE_ESCAPE, prefix_pattern

    pattern = prefix_pattern(term)
    found: dict[tuple[str, str], dict[str, Any]] = {}

    def offer(kind: str, label: str | None, st: str | None, city: str | None, uses: int) -> None:
        label = (label or "").strip()
        if not label:
            return
        key = (kind, label.lower())
        row = found.get(key)
        if row is None:
            found[key] = {"kind": kind, "label": label, "state": st, "city": city, "uses": uses}
        else:
            row["uses"] = max(row["uses"], uses)
            row["state"] = row["state"] or st
            row["city"] = row["city"] or city

    if kind is not None and kind not in SUGGEST_KINDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"kind must be one of: {', '.join(SUGGEST_KINDS)}")
    want = kind is None
    want_market = want or kind == "market"
    want_street = want or kind == "street"
    want_area = want or kind == "area"

    if want_market:
        stmt = select(Market.name, Market.state, Market.city).where(
            Market.is_active.is_(True), Market.name.ilike(pattern, escape=LIKE_ESCAPE))
        if state:
            stmt = stmt.where(func.lower(Market.state) == state.strip().lower())
        for name, st, city in await db.execute(stmt):
            offer("market", name, st, city, 0)

        stmt = (select(Business.market_name, Business.state, Business.city, func.count())
                .where(Business.is_active.is_(True), Business.market_name.is_not(None),
                       Business.market_name.ilike(pattern, escape=LIKE_ESCAPE))
                .group_by(Business.market_name, Business.state, Business.city))
        if state:
            stmt = stmt.where(func.lower(Business.state) == state.strip().lower())
        for name, st, city, uses in await db.execute(stmt):
            offer("market", name, st, city, uses)

    if want_street:
        stmt = (select(Business.street_name, Business.state, Business.city, func.count())
                .where(Business.is_active.is_(True), Business.street_name.is_not(None),
                       Business.street_name.ilike(pattern, escape=LIKE_ESCAPE))
                .group_by(Business.street_name, Business.state, Business.city))
        if state:
            stmt = stmt.where(func.lower(Business.state) == state.strip().lower())
        for name, st, city, uses in await db.execute(stmt):
            offer("street", name, st, city, uses)

    if want_area:
        stmt = (select(Business.city, Business.state, func.count())
                .where(Business.is_active.is_(True), Business.city.is_not(None),
                       Business.city.ilike(pattern, escape=LIKE_ESCAPE))
                .group_by(Business.city, Business.state))
        if state:
            stmt = stmt.where(func.lower(Business.state) == state.strip().lower())
        for city, st, uses in await db.execute(stmt):
            offer("area", city, st, city, uses)

    ranked = sorted(found.values(), key=lambda r: (-r["uses"], r["label"].lower()))
    return ranked[: max(1, min(limit, 20))]
