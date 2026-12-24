"""Demand trends, stock forecasts, profit insights and purchasing suggestions.

Everything is arithmetic on the ledger, and every number comes with the inputs that
produced it (units sold, days observed, on hand) so a trader can check it. There is no
model to be wrong in a way nobody can see: a forecast is recent average daily sales,
and a recommendation is that rate times the days you want to be covered, minus what you
hold. Voided sales never count. Units are summed for the whole business unless a branch
is given.
"""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.time import LAGOS_TZ, utc_now
from app.modules.trade.common import stock_on_hand
from app.modules.trade.models import Expense, Product, RecordStatus, Sale, SaleStatus


def _aware(d: datetime) -> datetime:
    from datetime import timezone
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


async def _lines(db: AsyncSession, business_id: str, since: datetime, branch_id: str | None):
    stmt = (select(Sale).where(Sale.business_id == business_id, Sale.status != SaleStatus.VOIDED.value,
                               Sale.occurred_at >= since)
            .options(selectinload(Sale.items)))
    if branch_id:
        stmt = stmt.where(Sale.branch_id == branch_id)
    for sale in await db.scalars(stmt):
        for item in sale.items:
            yield sale, item


def _slope(values: list[float]) -> float:
    """Least-squares slope per period; 0 when there is nothing to fit."""
    n = len(values)
    if n < 2:
        return 0.0
    mean_x, mean_y = (n - 1) / 2, sum(values) / n
    den = sum((i - mean_x) ** 2 for i in range(n))
    return sum((i - mean_x) * (v - mean_y) for i, v in enumerate(values)) / den if den else 0.0


async def demand_trends(db: AsyncSession, business_id: str, *, weeks: int,
                        branch_id: str | None) -> list[dict[str, Any]]:
    now = utc_now()
    start = now - timedelta(weeks=weeks)
    weekly: dict[str, list[float]] = defaultdict(lambda: [0.0] * weeks)
    names: dict[str, str] = {}
    async for sale, item in _lines(db, business_id, start, branch_id):
        idx = min(int((_aware(sale.occurred_at) - start).days // 7), weeks - 1)
        weekly[item.product_id][idx] += float(item.quantity)
        names[item.product_id] = item.description
    rows = []
    for pid, series in weekly.items():
        avg = sum(series) / weeks
        slope = _slope(series)
        change = slope / avg if avg else 0.0
        rows.append({
            "product_id": pid, "name": names[pid], "weekly_units": series,
            "total_units": sum(series), "avg_weekly_units": round(avg, 2),
            # Over 10% of the average per week counts as a trend; less is noise.
            "trend": "rising" if change > 0.10 else "falling" if change < -0.10 else "steady",
            "weekly_change_pct": round(change * 100, 1),
        })
    rows.sort(key=lambda r: r["total_units"], reverse=True)
    return rows


async def stock_forecast(db: AsyncSession, business_id: str, *, days: int,
                         branch_id: str | None) -> list[dict[str, Any]]:
    start = utc_now() - timedelta(days=days)
    sold: dict[str, Decimal] = defaultdict(Decimal)
    async for _, item in _lines(db, business_id, start, branch_id):
        sold[item.product_id] += Decimal(str(item.quantity))
    products = list(await db.scalars(select(Product).where(
        Product.business_id == business_id, Product.is_active.is_(True), Product.track_stock.is_(True))))
    on_hand = await stock_on_hand(db, business_id, [p.id for p in products], branch_id=branch_id)
    today = datetime.now(LAGOS_TZ).date()
    rows = []
    for p in products:
        qty = on_hand[p.id]
        rate = sold[p.id] / days
        cover = float(qty / rate) if rate > 0 else None
        if qty <= 0:
            state = "out_of_stock"
        elif cover is None:
            state = "no_recent_sales"
        else:
            state = "critical" if cover < 7 else "low" if cover < 14 else "healthy"
        rows.append({
            "product_id": p.id, "name": p.name, "unit": p.unit, "on_hand": float(qty),
            "units_sold": float(sold[p.id]), "days_observed": days,
            "avg_daily_units": round(float(rate), 3),
            "days_of_cover": round(cover, 1) if cover is not None else None,
            "stockout_date": (today + timedelta(days=int(cover))).isoformat() if cover is not None and qty > 0 else None,
            "status": state,
        })
    order = {"out_of_stock": 0, "critical": 1, "low": 2, "healthy": 3, "no_recent_sales": 4}
    rows.sort(key=lambda r: (order[r["status"]], r["days_of_cover"] if r["days_of_cover"] is not None else 1e9))
    return rows


async def profit_insights(db: AsyncSession, business_id: str, *, days: int,
                          branch_id: str | None) -> dict[str, Any]:
    start = utc_now() - timedelta(days=days)
    per: dict[str, dict[str, Any]] = {}
    revenue = cogs = 0
    async for _, item in _lines(db, business_id, start, branch_id):
        cost = int(
            (Decimal(str(item.quantity)) * Decimal(item.unit_cost_minor or 0)).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        r = per.setdefault(item.product_id, {"name": item.description, "units": 0.0, "revenue_minor": 0, "cogs_minor": 0})
        r["units"] += float(item.quantity)
        r["revenue_minor"] += item.line_total_minor
        r["cogs_minor"] += cost
        revenue += item.line_total_minor
        cogs += cost
    stmt = select(Expense).where(Expense.business_id == business_id,
                                 Expense.status != RecordStatus.VOIDED.value, Expense.incurred_at >= start)
    if branch_id:
        stmt = stmt.where(Expense.branch_id == branch_id)
    expenses = sum(e.amount_minor for e in await db.scalars(stmt))
    products = []
    for pid, r in per.items():
        gp = r["revenue_minor"] - r["cogs_minor"]
        products.append({"product_id": pid, **r, "gross_profit_minor": gp,
                         "margin_pct": round(gp * 100 / r["revenue_minor"], 1) if r["revenue_minor"] else None})
    products.sort(key=lambda r: r["gross_profit_minor"], reverse=True)
    gross = revenue - cogs
    notes = []
    for r in products:
        if r["gross_profit_minor"] < 0:
            notes.append(f"{r['name']} sold below cost: you lost money on every unit. Raise the price or renegotiate cost.")
        elif r["margin_pct"] is not None and r["margin_pct"] < 10 and r["revenue_minor"] > 0:
            notes.append(f"{r['name']} earns under 10% margin. Check its price against your latest cost.")
    if revenue and expenses > gross:
        notes.append("Expenses were higher than gross profit in this period.")
    return {
        "days": days, "revenue_minor": revenue, "cogs_minor": cogs, "gross_profit_minor": gross,
        "gross_margin_pct": round(gross * 100 / revenue, 1) if revenue else None,
        "expenses_minor": expenses, "net_profit_minor": gross - expenses,
        "top_products": products[:5], "weakest_products": list(reversed(products[-5:])) if products else [],
        "notes": notes,
    }


async def purchase_recommendations(db: AsyncSession, business_id: str, *, days: int, lead_time_days: int,
                                   cover_days: int, branch_id: str | None) -> dict[str, Any]:
    forecast = await stock_forecast(db, business_id, days=days, branch_id=branch_id)
    costs = {p.id: (p.avg_cost_minor if p.avg_cost_minor is not None else p.cost_price_minor or 0)
             for p in await db.scalars(select(Product).where(Product.business_id == business_id))}
    items, total = [], 0
    for f in forecast:
        if f["units_sold"] <= 0:
            continue
        # From the exact totals, not the rounded daily figure shown to the user.
        target = Decimal(str(f["units_sold"])) * (lead_time_days + cover_days) / f["days_observed"]
        need = target - Decimal(str(f["on_hand"]))
        if need <= 0:
            continue
        qty = need.quantize(Decimal("1"), rounding="ROUND_CEILING")
        est = int(
            (qty * Decimal(costs[f["product_id"]])).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        total += est
        items.append({
            "product_id": f["product_id"], "name": f["name"], "unit": f["unit"],
            "on_hand": f["on_hand"], "avg_daily_units": f["avg_daily_units"],
            "suggested_quantity": float(qty), "estimated_cost_minor": est, "status": f["status"],
            "reason": (f"Sells about {f['avg_daily_units']:g} {f['unit']}/day; to cover {lead_time_days} days "
                       f"of delivery plus {cover_days} days of selling you need {float(target):.0f}, you hold {f['on_hand']:g}."),
        })
    items.sort(key=lambda i: {"out_of_stock": 0, "critical": 1, "low": 2}.get(i["status"], 3))
    return {"lead_time_days": lead_time_days, "cover_days": cover_days,
            "estimated_total_minor": total, "items": items}
