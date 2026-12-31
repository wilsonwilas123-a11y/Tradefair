"""Invoices, statements and reports built on the trade ledger.

Nothing here writes. Every figure is derived from the same rows the dashboard uses, so a
report can never disagree with the screen the trader checks it against. Amounts stay in
minor units; voided records never count. Branch scoping follows the caller's pin the
same way the list endpoints do. Records with no branch column (supplier bills,
customers, the catalogue) are business-wide — see docs/BUSINESS_SCOPE.md.
"""

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.businesses.models import Branch, Business
from app.modules.trade.common import stock_on_hand
from app.modules.trade.counterparties import get_customer
from app.modules.trade.models import (
    BillStatus,
    Expense,
    Product,
    RecordStatus,
    Sale,
    SaleStatus,
    SupplierBill,
    Supplier,
)
from app.modules.trade.sales import _sale_out, get_sale  # noqa: F401  (get_sale is re-exported)

_AGING_BUCKETS = (("current", 0, 30), ("31_60", 31, 60), ("61_90", 61, 90), ("over_90", 91, None))


_SAFE_CSV_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe_cell(value: Any) -> Any:
    if not isinstance(value, str) or not value:
        return value
    if value[0] in _FORMULA_PREFIXES or value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def as_csv(filename: str, rows: list[dict[str, Any]]) -> Response:
    safe_name = _SAFE_CSV_FILENAME_RE.sub("_", filename.strip()) or "report.csv"
    out = io.StringIO()
    if rows:
        writer = csv.DictWriter(out, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for row in rows:
            # Neutralize spreadsheet formula triggers (= + - @ tab CR or whitespace-padded).
            writer.writerow({k: _csv_safe_cell(v) for k, v in row.items()})
    return Response(
        out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------ invoices ----


async def invoice(
    db: AsyncSession, business: Business, sale_id: str, *, branch_pin: str | None
) -> dict[str, Any]:
    """A printable view of one sale: seller, buyer, lines, payments, amount due."""
    sale = await db.scalar(
        select(Sale)
        .where(Sale.id == sale_id, Sale.business_id == business.id)
        .options(selectinload(Sale.items), selectinload(Sale.payments), selectinload(Sale.customer))
    )
    if sale is None or (branch_pin is not None and sale.branch_id != branch_pin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sale not found.")
    out = _sale_out(sale)
    branch = await db.get(Branch, sale.branch_id)
    customer = sale.customer
    return {
        "invoice_number": sale.receipt_number,
        "status": sale.status,
        "currency": sale.currency,
        "issued_at": sale.occurred_at,
        "seller": {
            "name": business.name,
            "address": (branch.address if branch and branch.address else business.address),
            "phone": (branch.phone if branch and branch.phone else business.phone),
            "branch": branch.name if branch else None,
        },
        "bill_to": (
            {"name": customer.name, "phone": customer.phone, "email": customer.email,
             "address": customer.address}
            if customer else None
        ),
        "lines": [
            {k: line[k] for k in ("description", "quantity", "unit_price_minor", "line_total_minor")}
            for line in out["items"]
        ],
        "subtotal_minor": out["subtotal_minor"],
        "discount_minor": out["discount_minor"],
        "total_minor": out["total_minor"],
        "paid_minor": out["received_minor"],
        "amount_due_minor": 0 if sale.status == SaleStatus.VOIDED.value else out["balance_minor"],
        "payments": [
            {k: p[k] for k in ("paid_at", "method", "amount_minor", "reference")}
            for p in out["payments"]
        ],
        "notes": sale.notes,
        "voided": sale.status == SaleStatus.VOIDED.value,
        "void_reason": sale.void_reason,
    }


async def customer_statement(
    db: AsyncSession, business: Business, customer_id: str,
    *, start: datetime | None, end: datetime | None,
) -> dict[str, Any]:
    """Invoices and payments in date order with a running balance."""
    customer = await get_customer(db, business.id, customer_id)
    stmt = (
        select(Sale)
        .where(Sale.business_id == business.id, Sale.customer_id == customer_id,
               Sale.status != SaleStatus.VOIDED.value)
        .options(selectinload(Sale.payments))
    )
    sales = list(await db.scalars(stmt))
    events: list[dict[str, Any]] = []
    for sale in sales:
        events.append({"at": _utc(sale.occurred_at), "type": "invoice",
                       "reference": sale.receipt_number, "debit_minor": sale.total_minor,
                       "credit_minor": 0})
        for p in sale.payments:
            events.append({"at": _utc(p.paid_at), "type": "payment" if p.amount_minor > 0 else "refund",
                           "reference": p.reference or sale.receipt_number,
                           "debit_minor": max(-p.amount_minor, 0),
                           "credit_minor": max(p.amount_minor, 0)})
    events.sort(key=lambda e: e["at"])
    balance = 0
    opening = 0
    rows = []
    for e in events:
        balance += e["debit_minor"] - e["credit_minor"]
        if start and e["at"] < start:
            opening = balance
            continue
        if end and e["at"] >= end:
            continue
        rows.append({**e, "balance_minor": balance})
    return {
        "customer": {"id": customer.id, "name": customer.name},
        "currency": business.currency,
        "opening_balance_minor": opening,
        "closing_balance_minor": rows[-1]["balance_minor"] if rows else opening,
        "entries": rows,
    }


# ------------------------------------------------------------------- reports ----


async def sales_report(
    db: AsyncSession, business_id: str, *, start: datetime, end: datetime,
    group_by: str, branch_id: str | None,
) -> list[dict[str, Any]]:
    stmt = (
        select(Sale)
        .where(Sale.business_id == business_id, Sale.status != SaleStatus.VOIDED.value,
               Sale.occurred_at >= start, Sale.occurred_at < end)
        .options(selectinload(Sale.items), selectinload(Sale.payments), selectinload(Sale.customer))
    )
    if branch_id:
        stmt = stmt.where(Sale.branch_id == branch_id)
    sales = list(await db.scalars(stmt))
    groups: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"sales": 0, "units": Decimal("0"), "revenue_minor": 0, "cogs_minor": 0,
                 "discount_minor": 0}
    )
    from app.core.time import LAGOS_TZ

    branch_names: dict[str, str] = {}
    if group_by == "branch":
        branch_names = {b.id: b.name for b in await db.scalars(
            select(Branch).where(Branch.business_id == business_id))}

    for sale in sales:
        if group_by == "day":
            g = groups[_utc(sale.occurred_at).astimezone(LAGOS_TZ).date().isoformat()]
            g["sales"] += 1
        elif group_by == "customer":
            g = groups[sale.customer.name if sale.customer else "Walk-in"]
            g["sales"] += 1
        elif group_by == "branch":
            g = groups[branch_names.get(sale.branch_id, sale.branch_id)]
            g["sales"] += 1
        elif group_by == "payment_method":
            for p in sale.payments:
                if p.amount_minor > 0:
                    groups[p.method]["revenue_minor"] += p.amount_minor
                    groups[p.method]["sales"] += 1
            continue
        else:  # product: lines, not whole sales
            for item in sale.items:
                g = groups[item.description]
                g["sales"] += 1
                g["units"] += Decimal(str(item.quantity))
                g["revenue_minor"] += item.line_total_minor
                g["cogs_minor"] += int(
                    (Decimal(str(item.quantity)) * (item.unit_cost_minor or 0)).quantize(
                        Decimal("1"), ROUND_HALF_UP))
            continue
        g["revenue_minor"] += sale.total_minor
        g["discount_minor"] += sale.discount_minor
        for item in sale.items:
            g["units"] += Decimal(str(item.quantity))
            g["cogs_minor"] += int(
                (Decimal(str(item.quantity)) * (item.unit_cost_minor or 0)).quantize(
                    Decimal("1"), ROUND_HALF_UP))
    rows = []
    for key in sorted(groups):
        g = groups[key]
        rows.append({
            group_by: key, "sales": g["sales"], "units": float(g["units"]),
            "revenue_minor": g["revenue_minor"], "discount_minor": g["discount_minor"],
            "cogs_minor": g["cogs_minor"],
            "gross_profit_minor": g["revenue_minor"] - g["cogs_minor"],
        })
    if group_by == "product":
        rows.sort(key=lambda r: r["revenue_minor"], reverse=True)
    return rows


async def stock_valuation(
    db: AsyncSession, business_id: str, *, branch_id: str | None
) -> dict[str, Any]:
    products = list(await db.scalars(
        select(Product).where(Product.business_id == business_id, Product.is_active.is_(True),
                              Product.track_stock.is_(True)).order_by(Product.name)))
    on_hand = await stock_on_hand(db, business_id, [p.id for p in products], branch_id=branch_id)
    rows, cost_total, retail_total = [], 0, 0
    for p in products:
        qty = on_hand[p.id]
        unit_cost = p.avg_cost_minor if p.avg_cost_minor is not None else (p.cost_price_minor or 0)
        cost = int((qty * unit_cost).quantize(Decimal("1"), ROUND_HALF_UP))
        retail = int((qty * (p.sale_price_minor or 0)).quantize(Decimal("1"), ROUND_HALF_UP))
        cost_total += cost
        retail_total += retail
        rows.append({
            "product_id": p.id, "name": p.name, "sku": p.sku, "unit": p.unit,
            "on_hand": float(qty), "unit_cost_minor": unit_cost,
            "cost_value_minor": cost, "retail_value_minor": retail,
            "reorder_level": float(p.reorder_level) if p.reorder_level is not None else None,
            "low_stock": p.reorder_level is not None and qty <= p.reorder_level,
        })
    return {"currency": None, "cost_value_minor": cost_total,
            "retail_value_minor": retail_total, "products": rows}


async def expense_report(
    db: AsyncSession, business_id: str, *, start: datetime, end: datetime,
    group_by: str, branch_id: str | None,
) -> list[dict[str, Any]]:
    stmt = select(Expense).where(
        Expense.business_id == business_id, Expense.status != RecordStatus.VOIDED.value,
        Expense.incurred_at >= start, Expense.incurred_at < end)
    if branch_id:
        stmt = stmt.where(Expense.branch_id == branch_id)
    from app.core.time import LAGOS_TZ

    groups: dict[str, dict[str, int]] = defaultdict(lambda: {"count": 0, "total_minor": 0,
                                                              "paid_minor": 0, "unpaid_minor": 0})
    for e in await db.scalars(stmt):
        key = (_utc(e.incurred_at).astimezone(LAGOS_TZ).date().isoformat()
               if group_by == "day" else e.category)
        g = groups[key]
        g["count"] += 1
        g["total_minor"] += e.amount_minor
        g["paid_minor" if e.paid_at else "unpaid_minor"] += e.amount_minor
    return [{group_by: k, **groups[k]} for k in sorted(groups)]


def _bucket(days: int) -> str:
    for name, low, high in _AGING_BUCKETS:
        if days >= low and (high is None or days <= high):
            return name
    return "current"


async def receivables_aging(
    db: AsyncSession, business_id: str, *, branch_id: str | None, today: date
) -> dict[str, Any]:
    stmt = (select(Sale).where(Sale.business_id == business_id,
                               Sale.status.in_([SaleStatus.UNPAID.value, SaleStatus.PARTIAL.value]))
            .options(selectinload(Sale.payments), selectinload(Sale.customer)))
    if branch_id:
        stmt = stmt.where(Sale.branch_id == branch_id)
    buckets = {name: 0 for name, _, _ in _AGING_BUCKETS}
    invoices = []
    for sale in await db.scalars(stmt):
        due = sale.total_minor - sum(p.amount_minor for p in sale.payments)
        if due <= 0:
            continue
        age = max((today - _utc(sale.occurred_at).date()).days, 0)
        buckets[_bucket(age)] += due
        invoices.append({"invoice_number": sale.receipt_number,
                         "customer": sale.customer.name if sale.customer else "Walk-in",
                         "age_days": age, "outstanding_minor": due})
    invoices.sort(key=lambda i: i["age_days"], reverse=True)
    return {"as_of": today.isoformat(), "buckets_minor": buckets,
            "total_minor": sum(buckets.values()), "invoices": invoices}


async def payables_aging(db: AsyncSession, business_id: str, *, today: date) -> dict[str, Any]:
    """Supplier bills are business-wide (no branch column), so this never takes a branch."""
    bills = list(await db.scalars(
        select(SupplierBill).where(
            SupplierBill.business_id == business_id,
            SupplierBill.status.in_([BillStatus.UNPAID.value, BillStatus.PARTIAL.value]))
        .options(selectinload(SupplierBill.payments))))
    names = {s.id: s.name for s in await db.scalars(
        select(Supplier).where(Supplier.business_id == business_id))}
    buckets = {name: 0 for name, _, _ in _AGING_BUCKETS}
    rows = []
    for bill in bills:
        due = bill.amount_minor - sum(p.amount_minor for p in bill.payments)
        if due <= 0:
            continue
        basis = _utc(bill.due_date or bill.bill_date).date()
        overdue = max((today - basis).days, 0)
        buckets[_bucket(overdue)] += due
        rows.append({"bill_number": bill.bill_number, "supplier": names.get(bill.supplier_id),
                     "days_overdue": overdue, "outstanding_minor": due})
    rows.sort(key=lambda r: r["days_overdue"], reverse=True)
    return {"as_of": today.isoformat(), "buckets_minor": buckets,
            "total_minor": sum(buckets.values()), "bills": rows}
