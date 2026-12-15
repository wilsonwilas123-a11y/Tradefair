"""The dashboard figures, and the arithmetic they come from.

The brief is explicit that the dashboard must not present one number where there are
four different ones. So this module returns, separately and labelled:

    revenue_minor        invoices raised in the period (accrual; voided excluded)
    cogs_minor           cost of the goods actually sold, from the per-line cost snapshot
    gross_profit_minor   revenue - cogs
    expenses_minor       costs incurred in the period (accrual)
    net_profit_minor     gross profit - expenses
    cash_received_minor  money that arrived in the period (payments, net of refunds)
    cash_paid_out_minor  money that left (expense payments + supplier bill payments)
    cash_flow_minor      cash in - cash out
    receivables_minor    owed to the business, all-time (partial and unpaid invoices)
    payables_minor       owed to suppliers, all-time (unpaid bills)

Why gross profit is *not* revenue minus purchases: a trader who buys ₦500,000 of stock
and sells ₦120,000 of it did not make a ₦380,000 loss, and showing that number is how
people stop trusting the app. Purchases move cash and inventory; only the sold portion
touches profit, through `cogs_minor`.

`cash_paid_out_minor` deliberately includes supplier bill payments (stock restocking is
a real cash outflow) while *excluding* the expense rows that have not been paid yet.

Windows are Lagos days: the API takes naive dates, interprets them as Africa/Lagos
midnight, and converts to UTC before filtering. Doing it the other way round puts every
sale between 00:00 and 01:00 WAT into the previous UTC day, which is exactly how a
trader's month-end stops matching their own diary.
"""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import LAGOS_TZ, utc_now
from app.modules.businesses.models import Business
from app.modules.trade.models import (
    BillStatus,
    BillPayment,
    Customer,
    Expense,
    Product,
    RecordStatus,
    Sale,
    SaleItem,
    SalePayment,
    SaleStatus,
    StockMovement,
    Supplier,
    SupplierBill,
)


def window_bounds(
    date_from: date | None, date_to: date | None
) -> tuple[datetime, datetime, dict[str, str]]:
    """Half-open UTC range [start, end) plus the Lagos labels to show the user.

    A reversed range is refused rather than answered with an empty window. Returning
    zeros for `date_from=20th, date_to=1st` is the worst possible behaviour: the report
    looks like a bad month, and the trader believes it.
    """
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail=(
                f"date_from ({date_from.isoformat()}) is after date_to ({date_to.isoformat()})."
            ),
        )
    today = datetime.now(LAGOS_TZ).date()
    start_local = datetime.combine(date_from or today.replace(day=1), time.min, tzinfo=LAGOS_TZ)
    # `date_to` is inclusive of that day, so the bound is the following midnight.
    end_local = datetime.combine((date_to or today) + timedelta(days=1), time.min, tzinfo=LAGOS_TZ)
    return (
        start_local.astimezone(timezone.utc),
        end_local.astimezone(timezone.utc),
        {"from": start_local.date().isoformat(), "to": end_local.date().isoformat()},
    )


async def summarize(
    db: AsyncSession,
    business: Business,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    start, end, labels = window_bounds(date_from, date_to)
    business_id = business.id

    sales = list(
        await db.scalars(
            select(Sale).where(
                Sale.business_id == business_id,
                Sale.status != SaleStatus.VOIDED.value,
                Sale.occurred_at >= start,
                Sale.occurred_at < end,
            )
        )
    )
    revenue = sum(sale.total_minor for sale in sales)
    invoiced_gross = sum(sale.subtotal_minor for sale in sales)
    discounts = sum(sale.discount_minor for sale in sales)

    sale_ids = [sale.id for sale in sales]
    cogs = 0
    uncosted_lines = 0
    units_sold = Decimal("0")
    if sale_ids:
        rows = (
            await db.execute(
                select(
                    SaleItem.sale_id,
                    SaleItem.product_id,
                    SaleItem.description,
                    SaleItem.quantity,
                    SaleItem.unit_cost_minor,
                    SaleItem.line_total_minor,
                ).where(SaleItem.sale_id.in_(sale_ids))
            )
        ).all()
        for _sale_id, product_id, _description, quantity, unit_cost, _line_total in rows:
            units_sold += Decimal(str(quantity))
            if unit_cost is None:
                uncosted_lines += 1
                continue
            cogs += int((Decimal(str(quantity)) * Decimal(unit_cost)).to_integral_value(rounding="ROUND_HALF_UP"))
    else:
        rows = []

    cash_received = await db.scalar(
        select(func.coalesce(func.sum(SalePayment.amount_minor), 0)).where(
            SalePayment.business_id == business_id,
            SalePayment.paid_at >= start,
            SalePayment.paid_at < end,
        )
    )
    expenses_rows = list(
        await db.scalars(
            select(Expense).where(
                Expense.business_id == business_id,
                Expense.status != RecordStatus.VOIDED.value,
                Expense.incurred_at >= start,
                Expense.incurred_at < end,
            )
        )
    )
    expenses = sum(expense.amount_minor for expense in expenses_rows)
    expenses_paid_in_window = await db.scalar(
        select(func.coalesce(func.sum(Expense.amount_minor), 0)).where(
            Expense.business_id == business_id,
            Expense.status != RecordStatus.VOIDED.value,
            Expense.paid_at >= start,
            Expense.paid_at < end,
        )
    )
    bill_payments = await db.scalar(
        select(func.coalesce(func.sum(BillPayment.amount_minor), 0)).where(
            BillPayment.business_id == business_id,
            BillPayment.paid_at >= start,
            BillPayment.paid_at < end,
        )
    )

    # --- balances that are deliberately *not* window-bound -------------------
    all_open_sales = list(
        await db.scalars(
            select(Sale).where(
                Sale.business_id == business_id, Sale.status != SaleStatus.VOIDED.value
            )
        )
    )
    total_invoiced = sum(sale.total_minor for sale in all_open_sales)
    total_collected = await db.scalar(
        select(func.coalesce(func.sum(SalePayment.amount_minor), 0)).where(
            SalePayment.business_id == business_id
        )
    )
    open_bill_rows = list(
        await db.scalars(
            select(SupplierBill).where(
                SupplierBill.business_id == business_id,
                SupplierBill.status != BillStatus.VOIDED.value,
            )
        )
    )
    total_billed = sum(bill.amount_minor for bill in open_bill_rows)
    total_bill_paid = await db.scalar(
        select(func.coalesce(func.sum(BillPayment.amount_minor), 0)).where(
            BillPayment.business_id == business_id
        )
    )

    cash_in = int(cash_received or 0)
    cash_out = int(expenses_paid_in_window or 0) + int(bill_payments or 0)

    # --- what the trader also needs to see at a glance ----------------------
    top_products: list[dict[str, Any]] = []
    if rows:
        by_product: dict[str, dict[str, Any]] = {}
        for _sale_id, product_id, description, quantity, _unit_cost, line_total in rows:
            bucket = by_product.setdefault(
                str(product_id),
                {"product_id": str(product_id), "name": description,
                 "units": Decimal("0"), "revenue_minor": 0},
            )
            bucket["units"] += Decimal(str(quantity))
            bucket["revenue_minor"] += int(line_total)
        top_products = sorted(by_product.values(), key=lambda b: b["revenue_minor"], reverse=True)[:5]
        for bucket in top_products:
            bucket["units"] = float(bucket["units"])

    below_reorder = await _below_reorder_level(db, business_id)

    return {
        "business_id": business_id,
        "currency": business.currency,
        "period": {**labels, "timezone": "Africa/Lagos"},
        "revenue_minor": revenue,
        "invoiced_gross_minor": invoiced_gross,
        "discounts_minor": discounts,
        "cogs_minor": cogs,
        "uncosted_sale_lines": uncosted_lines,
        "gross_profit_minor": revenue - cogs,
        "expenses_minor": expenses,
        "net_profit_minor": (revenue - cogs) - expenses,
        "cash_received_minor": cash_in,
        "cash_paid_out_minor": cash_out,
        "cash_flow_minor": cash_in - cash_out,
        "receivables_minor": total_invoiced - int(total_collected or 0),
        "payables_minor": total_billed - int(total_bill_paid or 0),
        "sales_count": len(sales),
        "units_sold": float(units_sold),
        "average_sale_minor": int(revenue / len(sales)) if sales else 0,
        "top_products": top_products,
        "products_below_reorder": below_reorder,
        "generated_at": utc_now().isoformat(),
    }


async def _below_reorder_level(db: AsyncSession, business_id: str) -> list[dict[str, Any]]:
    """Products whose derived stock has fallen under their reorder point.

    Computed, not stored: the alternative is a flag that goes stale the moment a
    movement arrives.
    """
    products = list(
        await db.scalars(
            select(Product).where(
                Product.business_id == business_id,
                Product.is_active.is_(True),
                Product.track_stock.is_(True),
                Product.reorder_level.is_not(None),
            )
        )
    )
    if not products:
        return []
    sums = dict(
        (
            await db.execute(
                select(StockMovement.product_id, func.coalesce(func.sum(StockMovement.quantity), 0))
                .where(StockMovement.business_id == business_id)
                .group_by(StockMovement.product_id)
            )
        ).all()
    )
    flagged = []
    for product in products:
        on_hand = Decimal(str(sums.get(product.id, 0) or 0))
        threshold = Decimal(str(product.reorder_level))
        if on_hand <= threshold:
            flagged.append(
                {
                    "product_id": product.id,
                    "name": product.name,
                    "unit": product.unit,
                    "on_hand": float(on_hand),
                    "reorder_level": float(threshold),
                }
            )
    return sorted(flagged, key=lambda item: item["on_hand"])


async def debts(db: AsyncSession, business: Business, *, limit: int = 100) -> dict[str, Any]:
    """Who owes the business, and who the business owes."""
    business_id = business.id
    receivable_rows = (
        await db.execute(
            select(
                Sale.customer_id,
                Customer.name,
                func.count(Sale.id),
                func.sum(Sale.total_minor),
            )
            .join(Customer, Customer.id == Sale.customer_id)
            .where(Sale.business_id == business_id, Sale.status != SaleStatus.VOIDED.value)
            .group_by(Sale.customer_id, Customer.name)
        )
    ).all()

    owed: list[dict[str, Any]] = []
    for customer_id, name, _count, total in receivable_rows:
        paid = await db.scalar(
            select(func.coalesce(func.sum(SalePayment.amount_minor), 0))
            .join(Sale, Sale.id == SalePayment.sale_id)
            .where(Sale.business_id == business_id, Sale.customer_id == customer_id)
        )
        balance = int(total or 0) - int(paid or 0)
        if balance > 0:
            owed.append(
                {"customer_id": str(customer_id), "name": name, "outstanding_minor": balance}
            )

    payable_rows = (
        await db.execute(
            select(
                SupplierBill.supplier_id,
                func.sum(SupplierBill.amount_minor),
            )
            .where(
                SupplierBill.business_id == business_id,
                SupplierBill.status != BillStatus.VOIDED.value,
            )
            .group_by(SupplierBill.supplier_id)
        )
    ).all()

    owing: list[dict[str, Any]] = []
    for supplier_id, total in payable_rows:
        paid = await db.scalar(
            select(func.coalesce(func.sum(BillPayment.amount_minor), 0)).where(
                BillPayment.business_id == business_id, BillPayment.bill_id.in_(
                    select(SupplierBill.id).where(SupplierBill.supplier_id == supplier_id)
                )
            )
        )
        balance = int(total or 0) - int(paid or 0)
        if balance > 0:
            name = await db.scalar(select(Supplier.name).where(Supplier.id == supplier_id))
            owing.append(
                {"supplier_id": str(supplier_id), "name": name, "outstanding_minor": balance}
            )

    owed.sort(key=lambda item: item["outstanding_minor"], reverse=True)
    owing.sort(key=lambda item: item["outstanding_minor"], reverse=True)
    return {
        "currency": business.currency,
        "receivables": owed[:limit],
        "receivables_total_minor": sum(item["outstanding_minor"] for item in owed),
        "payables": owing[:limit],
        "payables_total_minor": sum(item["outstanding_minor"] for item in owing),
        "oldest_days": await _oldest_days(db, business_id),
    }


async def _oldest_days(db: AsyncSession, business_id: str) -> int | None:
    """Age of the oldest unpaid invoice, so credit risk has a number attached."""
    sale_ids = list(
        await db.scalars(
            select(Sale.id).where(
                Sale.business_id == business_id, Sale.status != SaleStatus.VOIDED.value
            )
        )
    )
    oldest: datetime | None = None
    for sale_id in sale_ids:
        paid = int(
            await db.scalar(
                select(func.coalesce(func.sum(SalePayment.amount_minor), 0)).where(
                    SalePayment.sale_id == sale_id
                )
            )
            or 0
        )
        total = int(await db.scalar(select(Sale.total_minor).where(Sale.id == sale_id)) or 0)
        if paid >= total:
            continue
        occurred = await db.scalar(select(Sale.occurred_at).where(Sale.id == sale_id))
        if occurred is None:
            continue
        if occurred.tzinfo is None:
            occurred = occurred.replace(tzinfo=timezone.utc)
        if oldest is None or occurred < oldest:
            oldest = occurred
    return (utc_now() - oldest).days if oldest else None
